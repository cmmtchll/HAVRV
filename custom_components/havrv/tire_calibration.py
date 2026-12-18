"""Stationary tire temperature learning, independent of the inflation target."""

from __future__ import annotations

import logging
import math
from asyncio import CancelledError, Lock, Task, current_task, sleep
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)
from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.location import distance
from sqlalchemy.exc import SQLAlchemyError

from .const import (
    CONF_OPERATIONS_SOURCES,
    DOMAIN,
    TIRE_LAST_RECEIVED,
    UNIT_SYSTEM_METRIC,
)
from .operations import finite_number
from .tire import (
    pressure_in_profile_units,
    source_entity_id,
    temperature_in_profile_units,
    tire_positions,
    tire_timestamp,
)

if TYPE_CHECKING:
    from . import HavrvConfigEntry

_LOGGER = logging.getLogger(__name__)
ATMOSPHERE_KPA = 101.325
FRESH_SECONDS = 900
PAIR_SKEW_SECONDS = 120
COOLDOWN_SECONDS = 3600
SAMPLE_SECONDS = 300
HISTORY_DAYS = 7
_PARKED_MODES = {"storage", "campsite_full_service", "campsite_minimal"}
_MAX_WINDOWS = 64
_MAX_HISTORY_STATES = 100000


def _recorded_states(
    hass: HomeAssistant, start: datetime, end: datetime, entity_ids: list[str]
) -> list[State]:
    """Fetch and sort bounded selected-source history on Recorder's executor."""
    from homeassistant.components.recorder.history import get_significant_states

    history = get_significant_states(
        hass, start, end, entity_ids=entity_ids, significant_changes_only=False
    )
    if sum(len(rows) for rows in history.values()) > _MAX_HISTORY_STATES:
        raise ValueError("calibration history exceeds the 100000-state replay limit")
    return sorted(
        (
            state
            for rows in history.values()
            for state in rows
            if isinstance(state, State)
        ),
        key=lambda state: state.last_updated,
    )


def storage_key(entry_id: str) -> str:
    """Return the private calibration store key."""
    return f"{DOMAIN}.tire_calibration.{entry_id}"


@dataclass
class FitWindow:
    """Sufficient statistics for one uninterrupted stationary UTC-day segment."""

    start: float
    end: float
    count: int = 0
    minimum: float = math.inf
    maximum: float = -math.inf
    sums: list[float] = field(default_factory=lambda: [0.0] * 9)

    def add(self, time: float, pressure: float, kelvin: float) -> None:
        """Accumulate log absolute pressure, temperature and an independent drift."""
        x, y, t = (
            math.log(kelvin / 293.15),
            math.log(pressure + ATMOSPHERE_KPA),
            (time - self.start) / 86400,
        )
        self.end = time
        self.count += 1
        self.minimum = min(self.minimum, kelvin)
        self.maximum = max(self.maximum, kelvin)
        values = (x, y, t, x * x, y * y, t * t, x * y, x * t, y * t)
        self.sums = [a + b for a, b in zip(self.sums, values, strict=True)]

    def residuals(self) -> tuple[float, float, float]:
        """Remove both the segment intercept and linear time-dependent loss."""
        x, y, t, xx, yy, tt, xy, xt, yt = self.sums
        n = self.count
        xx, yy, tt = xx - x * x / n, yy - y * y / n, tt - t * t / n
        xy, xt, yt = xy - x * y / n, xt - x * t / n, yt - y * t / n
        if tt <= 1e-12:
            return 0, 0, 0
        return max(0, xx - xt * xt / tt), max(0, yy - yt * yt / tt), (xy - xt * yt / tt)


@dataclass
class TireCalibration:
    """Canonical per-tire inputs and bounded, incremental fit statistics."""

    pressure: float | None = None
    temperature: float | None = None
    windows: list[FitWindow] = field(default_factory=list)
    coefficient: float = 1.0
    reason: str = "insufficient_samples"
    r_squared: float | None = None
    previous: tuple[float, float, float] | None = None
    new_segment: bool = True
    rejected: Counter[str] = field(default_factory=Counter)

    def record(self, time: float, pressure: float, kelvin: float) -> None:
        """Fit temperature sensitivity without ever fitting the desired target."""
        if self.previous is not None:
            then, old_pressure, old_kelvin = self.previous
            if time <= then or time - then < SAMPLE_SECONDS:
                return
            if time - then > FRESH_SECONDS:
                self.new_segment = True
            residual = math.log(
                (pressure + ATMOSPHERE_KPA) / (old_pressure + ATMOSPHERE_KPA)
            ) - self.coefficient * math.log(kelvin / old_kelvin)
            if abs(residual) > 0.02:
                self.rejected["pressure_step_or_outlier"] += 1
                self.previous = (time, pressure, kelvin)
                self.new_segment = True
                return
        self.previous = (time, pressure, kelvin)
        if (
            not self.windows
            or self.new_segment
            or int(time // 86400) != int(self.windows[-1].start // 86400)
        ):
            self.windows.append(FitWindow(time, time))
        self.new_segment = False
        self.windows[-1].add(time, pressure, kelvin)
        self.fit(time)

    def fit(self, now: float) -> None:
        """Require observable temperature curvature, sample count and partial R²."""
        self.windows = [
            window
            for window in self.windows[-_MAX_WINDOWS:]
            if window.start >= now - HISTORY_DAYS * 86400
        ]
        windows = [
            window
            for window in self.windows
            if window.count >= 12
            and window.end - window.start >= 7200
            and window.maximum - window.minimum >= 5
        ]
        self.coefficient = 1.0
        self.r_squared = None
        self.reason = "insufficient_samples_or_temperature_spread"
        if not windows:
            return
        residuals = [window.residuals() for window in windows]
        xx, yy, xy = (sum(row[i] for row in residuals) for i in range(3))
        count = sum(window.count for window in windows)
        if xx < count * (0.5 / 293.15) ** 2 or yy <= 1e-12:
            self.reason = "temperature_confounded_with_time"
            return
        coefficient = xy / xx
        self.r_squared = max(0, min(1, xy * xy / (xx * yy)))
        if not 0.25 <= coefficient <= 2 or self.r_squared < 0.8:
            self.reason = "poor_fit_or_implausible_coefficient"
            return
        self.coefficient = coefficient
        self.reason = "learned"

    def target(self, kelvin: float) -> float | None:
        """Apply a dimensionless sensitivity to gauge pressure and absolute K."""
        if self.pressure is None or self.temperature is None:
            return None
        target = (self.pressure + ATMOSPHERE_KPA) * (
            kelvin / self.temperature
        ) ** self.coefficient - ATMOSPHERE_KPA
        return target if math.isfinite(target) and target >= 0 else None

    def serialize(self) -> dict[str, Any]:
        """Persist inputs and sufficient statistics, never raw travel coordinates."""
        return {
            "pressure": self.pressure,
            "temperature": self.temperature,
            "windows": [asdict(window) for window in self.windows],
            "rejected": dict(self.rejected),
        }


class StationaryGate:
    """Require explicit parked mode, a GPS veto and a continuous cooldown."""

    def __init__(self) -> None:
        """Start with no stationary evidence."""
        self.since: float | None = None
        self.last_check: float | None = None
        self.anchor: tuple[float, float, float] | None = None
        self.reason = "operation_mode_not_parked"
        self.exclusions: Counter[str] = Counter()
        self.last_exclusion: str | None = None

    def ready(
        self, now: float, mode: str | None, gps: State | None, gps_mapped: bool
    ) -> bool:
        """Reject unknown/stale GPS and movement beyond reported accuracy."""
        reason: str | None = None
        if mode not in _PARKED_MODES:
            reason = "operation_mode_not_parked"
            self.anchor = None
        elif gps_mapped:
            coordinates = gps_coordinates(gps, now)
            if coordinates is None:
                reason = "gps_missing_stale_or_invalid"
                self.anchor = None
            else:
                if self.last_check is None or now - self.last_check > FRESH_SECONDS:
                    self.since = None
                    self.anchor = None
                if self.anchor is not None:
                    lat, lon, accuracy = coordinates
                    old_lat, old_lon, old_accuracy = self.anchor
                    displacement = distance(lat, lon, old_lat, old_lon)
                    if displacement is None:
                        reason = "gps_distance_unavailable"
                    elif displacement > max(50, accuracy + old_accuracy):
                        reason = "gps_movement"
                        self.anchor = coordinates
                else:
                    self.anchor = coordinates
        self.last_check = now
        if reason is not None:
            self.since = None
            self.reason = reason
            self.last_exclusion = reason
            self.exclusions[reason] += 1
            return False
        if self.since is None:
            self.since = now
        self.reason = (
            "stationary" if now - self.since >= COOLDOWN_SECONDS else "cooldown"
        )
        return self.reason == "stationary"


def gps_coordinates(
    state: State | None, now: float
) -> tuple[float, float, float] | None:
    """Read a fresh valid fix without retaining it in diagnostics or storage."""
    if state is None or state.state in ("unknown", "unavailable"):
        return None
    if not 0 <= now - state.last_reported.timestamp() <= FRESH_SECONDS:
        return None
    lat = finite_number(state.attributes.get("latitude"))
    lon = finite_number(state.attributes.get("longitude"))
    accuracy = finite_number(state.attributes.get("gps_accuracy", 50))
    if (
        lat is None
        or lon is None
        or accuracy is None
        or not -90 <= lat <= 90
        or not -180 <= lon <= 180
        or not 0 <= accuracy <= 100
    ):
        return None
    return lat, lon, accuracy


class TireCalibrations:
    """Share one Recorder bootstrap, local fit state and source subscriptions."""

    def __init__(self, hass: HomeAssistant, entry: HavrvConfigEntry) -> None:
        """Create per-position models with source-independent identities."""
        self.hass = hass
        self.entry = entry
        self.positions = tire_positions(entry.data)
        self.models = {position.key: TireCalibration() for position in self.positions}
        self.sources = {
            position.key: {
                metric: source_entity_id(entry, position, metric)
                for metric in ("pressure", "temperature", TIRE_LAST_RECEIVED)
            }
            for position in self.positions
        }
        self.gps_id: str | None = entry.options.get(CONF_OPERATIONS_SOURCES, {}).get(
            "location"
        )
        self.signal = f"{DOMAIN}_tire_calibration_{entry.entry_id}"
        self.store = Store[dict[str, Any]](hass, 1, storage_key(entry.entry_id))
        self.gate = StationaryGate()
        self.history_status = "not_requested"
        self.error: str | None = None
        self._lock = Lock()
        self._mode_id: str | None = None
        self._active = False
        self._replaying = False
        self.recalibration: dict[str, str] = {}
        self.history_selection: dict[str, Any] = {}
        self._subscriptions: list[Callable[[], None]] = []
        self._recalibration_task: Task[Any] | None = None
        self._pending: Task[None] | None = None

    async def async_load(self) -> None:
        """Restore validated inputs and matching fit statistics before entities."""
        saved = await self.store.async_load()
        if saved is None:
            return
        try:
            if not isinstance(saved, dict) or not isinstance(saved.get("tires"), dict):
                raise ValueError("invalid calibration store")
            recalibration = saved.get("recalibration", {})
            if not isinstance(recalibration, dict) or any(
                not isinstance(value, str) or len(value) > 300
                for value in recalibration.values()
            ):
                raise ValueError("invalid recalibration outcome")
            self.recalibration = {
                key: value for key, value in recalibration.items() if key in self.models
            }
            for key, model in self.models.items():
                raw = saved["tires"].get(key)
                if raw is None:
                    continue
                if not isinstance(raw, dict):
                    raise ValueError("invalid tire calibration")
                for field_name in ("pressure", "temperature"):
                    value = raw.get(field_name)
                    if value is not None and (
                        finite_number(value) is None
                        or not isinstance(value, (int, float))
                        or not (
                            0 < value <= 10000
                            if field_name == "pressure"
                            else 173.15 <= value <= 473.15
                        )
                    ):
                        raise ValueError("invalid reference input")
                    setattr(model, field_name, value)
                saved_sources = saved.get("sources", {}).get(key, {})
                if (
                    not isinstance(saved_sources, dict)
                    or any(
                        saved_sources.get(metric) != source
                        for metric, source in self.sources[key].items()
                    )
                    or saved.get("gps") != self.gps_id
                ):
                    continue
                windows = raw["windows"]
                if not isinstance(windows, list) or len(windows) > _MAX_WINDOWS:
                    raise ValueError("invalid fit windows")
                rejected = raw.get("rejected", {})
                if not isinstance(rejected, dict) or any(
                    key
                    not in {
                        "pressure_step_or_outlier",
                        "invalid_stale_or_unpaired_sources",
                    }
                    or not isinstance(value, int)
                    or value < 0
                    for key, value in rejected.items()
                ):
                    raise ValueError("invalid sample rejection counts")
                model.rejected.update(rejected)
                for item in windows:
                    window = FitWindow(**item)
                    values = [
                        window.start,
                        window.end,
                        window.minimum,
                        window.maximum,
                        *window.sums,
                    ]
                    if (
                        len(window.sums) != 9
                        or not all(finite_number(value) is not None for value in values)
                        or not isinstance(window.count, int)
                        or not 1 <= window.count <= 100000
                        or not 0
                        <= window.start
                        <= window.end
                        <= dt_util.utcnow().timestamp()
                        or not 0 < window.minimum <= window.maximum <= 473.15
                    ):
                        raise ValueError("invalid fit statistics")
                    model.windows.append(window)
                model.fit(dt_util.utcnow().timestamp())
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            self.error = f"Unable to restore tire calibration: {err}"
            _LOGGER.error("%s", self.error)

    async def async_setup(self) -> None:
        """Bootstrap history off-loop, then maintain incremental cached statistics."""
        self._mode_id = er.async_get(self.hass).async_get_entity_id(
            "select", DOMAIN, f"{self.entry.entry_id}_operations_mode"
        )
        ids = {
            source
            for mapping in self.sources.values()
            for source in mapping.values()
            if source
        }
        ids.update(source for source in (self._mode_id, self.gps_id) if source)
        if self.error is None:
            await self._history()
        self._active = True
        self.entry.async_on_unload(self._cancel)
        if ids:
            self._subscriptions.append(
                async_track_state_change_event(self.hass, list(ids), self._event)
            )
            self._subscriptions.append(
                async_track_state_report_event(self.hass, list(ids), self._event)
            )
        self._subscriptions.append(
            async_track_time_interval(self.hass, self._tick, timedelta(minutes=1))
        )
        self._subscriptions.append(
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._stop)
        )
        # A restart never counts unobserved downtime toward the cooldown.
        self.gate = StationaryGate()
        self.capture()

    async def _stop(self, _event: Event[Any]) -> None:
        """Flush pending learned statistics at Home Assistant shutdown."""
        await self.async_close()
        await self.async_save()

    @callback
    def _cancel(self) -> None:
        """Prevent callbacks from publishing after unload."""
        self._active = False
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        if (
            self._recalibration_task is not None
            and self._recalibration_task is not current_task()
        ):
            self._recalibration_task.cancel()
        for unsubscribe in self._subscriptions:
            unsubscribe()
        self._subscriptions.clear()

    async def async_close(self) -> None:
        """Cancel and join an in-flight replay before another entry can restore."""
        tasks = (self._recalibration_task, self._pending)
        self._cancel()
        for task in tasks:
            if task is not None and task is not current_task():
                with suppress(CancelledError):
                    await task

    @callback
    def _event(self, event: Event[Any]) -> None:
        """Batch tire publications without coalescing away a motion veto."""
        if not self._active:
            return
        if event.data["entity_id"] in (self._mode_id, self.gps_id):
            self.capture()
        elif self._pending is None:
            self._pending = self.hass.async_create_task(self._capture_pending())

    async def _capture_pending(self) -> None:
        """Observe the completed event-loop batch rather than partial source pairs."""
        try:
            await sleep(0)
            self.capture()
        finally:
            if self._pending is current_task():
                self._pending = None

    @callback
    def _tick(self, _now: datetime) -> None:
        """Expire stale observations without manufacturing source timestamps."""
        self.capture()

    def _observe(
        self,
        states: dict[str, State],
        now: float,
        mode: str | None,
        selected: set[str] | None = None,
    ) -> None:
        """Apply identical motion, pairing and fit rules to history and live data."""
        ready = self.gate.ready(
            now,
            mode,
            states.get(self.gps_id) if self.gps_id else None,
            self.gps_id is not None,
        )
        for key, model in self.models.items():
            if selected is not None and key not in selected:
                continue
            if not ready:
                model.new_segment = True
                model.previous = None
                continue
            pair = self.read_pair(key, states, now)
            if pair is None:
                model.rejected["invalid_stale_or_unpaired_sources"] += 1
                if any(
                    self.read_value(key, metric, states, now) is None
                    for metric in ("pressure", "temperature")
                ):
                    model.new_segment = True
                    model.previous = None
                continue
            pressure, kelvin, report_time = pair
            if (
                self.gate.since is not None
                and report_time < self.gate.since + COOLDOWN_SECONDS
            ):
                continue
            model.record(report_time, pressure, kelvin)

    def read_pair(
        self, key: str, states: dict[str, State], now: float
    ) -> tuple[float, float, float] | None:
        """Normalize fresh coherent measurements into kPa gauge and absolute K."""
        return self._read_pair(key, states, now)[0]

    def _read_pair(
        self, key: str, states: dict[str, State], now: float
    ) -> tuple[tuple[float, float, float] | None, str]:
        """Share pairing validation and its explicit failure reason."""
        values: list[float] = []
        times: list[float] = []
        for metric in ("pressure", "temperature"):
            reading, reason = self._read_value(key, metric, states, now)
            if reading is None:
                return None, f"{metric}_{reason}"
            values.append(reading[0])
            times.append(reading[1])
        if abs(times[0] - times[1]) > PAIR_SKEW_SECONDS:
            return None, "source_timestamp_skew"
        return (values[0], values[1], min(times)), "ready"

    def read_value(
        self, key: str, metric: str, states: dict[str, State], now: float
    ) -> tuple[float, float] | None:
        """Read a canonical value timed by its tire's reception or source report."""
        return self._read_value(key, metric, states, now)[0]

    def _read_value(
        self, key: str, metric: str, states: dict[str, State], now: float
    ) -> tuple[tuple[float, float] | None, str]:
        """Use an explicitly mapped packet clock without reviving invalid readings."""
        source = self.sources[key][metric]
        state = states.get(source) if source else None
        if (
            source is None
            or source.partition(".")[0] not in ("sensor", "number", "input_number")
            or state is None
        ):
            return None, "source_missing_or_invalid_domain"
        value = finite_number(state.state)
        if value is None:
            return None, "source_unavailable_or_nonnumeric"
        report_time = state.last_reported.timestamp()
        if reception_id := self.sources[key][TIRE_LAST_RECEIVED]:
            reception = states.get(reception_id)
            timestamp = tire_timestamp(reception.state, now) if reception else None
            if reception_id.partition(".")[0] != "sensor" or timestamp is None:
                return None, "reception_timestamp_missing_or_invalid"
            report_time = timestamp.timestamp()
        if not 0 <= now - report_time <= FRESH_SECONDS:
            return None, "observation_stale_or_future"
        unit = state.attributes.get("unit_of_measurement")
        if unit is not None and not isinstance(unit, str):
            return None, "source_unit_unsupported"
        # Unitless helpers follow the profile, matching tire passthrough.
        profile = self.entry.runtime_data.measurement_system
        converted = (
            pressure_in_profile_units(value, unit, profile)
            if metric == "pressure"
            else temperature_in_profile_units(value, unit, profile)
        )
        if converted is None:
            return None, "source_unit_unsupported"
        if profile != UNIT_SYSTEM_METRIC:
            converted = (
                converted * 6.894757293168
                if metric == "pressure"
                else (converted - 32) * 5 / 9
            )
        if metric == "temperature":
            converted += 273.15
        if not math.isfinite(converted) or (
            converted < 0 if metric == "pressure" else not 0 < converted <= 473.15
        ):
            return None, "source_value_out_of_range"
        return (converted, report_time), "ready"

    def availability_reason(
        self, key: str, states: dict[str, State], now: float, *, deviation: bool
    ) -> str:
        """Explain live output availability independently of learning readiness."""
        if self.error is not None:
            return "calibration_storage_error"
        model = self.models[key]
        if model.pressure is None or model.temperature is None:
            return "reference_inputs_missing"
        if deviation:
            pair, reason = self._read_pair(key, states, now)
            if pair is None:
                return reason
            temperature = pair[1]
        else:
            reading, reason = self._read_value(key, "temperature", states, now)
            if reading is None:
                return f"temperature_{reason}"
            temperature = reading[0]
        return "ready" if model.target(temperature) is not None else "invalid_target"

    def states(self) -> dict[str, State]:
        """Take one consistent event-loop snapshot for all tires."""
        ids = {
            source
            for mapping in self.sources.values()
            for source in mapping.values()
            if source
        }
        if self.gps_id:
            ids.add(self.gps_id)
        return {key: state for key in ids if (state := self.hass.states.get(key))}

    @callback
    def capture(self) -> None:
        """Update cached learning and notify entities without scanning history."""
        if not self._active:
            return
        if self.error is None and not self._replaying:
            now = dt_util.utcnow().timestamp()
            for model in self.models.values():
                model.fit(now)
            self._observe(self.states(), now, self.entry.runtime_data.operation_mode)
            self.store.async_delay_save(self.serialize, 60)
        async_dispatcher_send(self.hass, self.signal)

    async def _history(self, only: str | None = None) -> None:
        """Query only required entities for seven days, once per bootstrap/reset."""
        if "recorder" not in self.hass.config.components:
            self.history_status = "recorder_unavailable_live_learning_only"
            return
        selected = {
            key
            for key, model in self.models.items()
            if (key == only if only is not None else not model.windows)
            and all(self.sources[key][metric] for metric in ("pressure", "temperature"))
        }
        if not selected:
            self.history_status = "restored_or_no_complete_source_mappings"
            return
        ids = {
            source
            for key, mapping in self.sources.items()
            if key in selected
            for source in mapping.values()
            if source
        }
        if self._mode_id:
            ids.add(self._mode_id)
        if self.gps_id:
            ids.add(self.gps_id)
        end = dt_util.utcnow()
        self.history_status = "loading"
        try:
            history = await get_instance(self.hass).async_add_executor_job(
                partial(
                    _recorded_states,
                    self.hass,
                    end - timedelta(days=HISTORY_DAYS),
                    end,
                    sorted(ids),
                )
            )
        except (SQLAlchemyError, HomeAssistantError, OSError) as err:
            self.history_status = "recorder_query_failed"
            _LOGGER.warning("Unable to load tire calibration history: %s", err)
            return
        except ValueError as err:
            self.history_status = "recorder_history_limit_exceeded"
            _LOGGER.warning("Unable to replay tire calibration history: %s", err)
            return
        states: dict[str, State] = {}
        self._replaying = True
        self.gate = StationaryGate()
        try:
            for index, state in enumerate(history):
                states[state.entity_id] = state
                if (
                    state.entity_id in (self._mode_id, self.gps_id)
                    or index + 1 == len(history)
                    or history[index + 1].last_updated != state.last_updated
                ):
                    mode_state = states.get(self._mode_id) if self._mode_id else None
                    self._observe(
                        states,
                        state.last_updated.timestamp(),
                        mode_state.state if mode_state else None,
                        selected,
                    )
                if index % 256 == 0:
                    await sleep(0)
            self.history_status = "loaded" if history else "no_recorded_history"
            self.history_selection = {
                "start": (end - timedelta(days=HISTORY_DAYS)).isoformat(),
                "end": end.isoformat(),
                "state_count": len(history),
                "selected_tires": sorted(selected),
                "excluded_motion_evaluations": dict(self.gate.exclusions),
            }
        finally:
            self._replaying = False
            for model in self.models.values():
                model.previous = None
                model.new_segment = True
            self.gate = StationaryGate()

    def serialize(self) -> dict[str, Any]:
        """Return source-tied fits and source-independent desired references."""
        return {
            "sources": self.sources,
            "gps": self.gps_id,
            "recalibration": dict(self.recalibration),
            "tires": {key: model.serialize() for key, model in self.models.items()},
        }

    async def async_save(self) -> None:
        """Flush state without overwriting an unreadable calibration store."""
        if self.error is None:
            await self.store.async_save(self.serialize())

    async def async_set_reference(self, key: str, metric: str, value: float) -> None:
        """Persist a validated canonical reference without reloading the profile."""
        async with self._lock:
            if self.error:
                raise HomeAssistantError(self.error)
            model = self.models[key]
            old = getattr(model, metric)
            setattr(model, metric, value)
            try:
                await self.async_save()
            except HomeAssistantError, OSError, CancelledError:
                setattr(model, metric, old)
                raise
            self.capture()

    async def async_recalibrate(self, key: str) -> None:
        """Forget this tire's fit, replay eligible history and retain its target."""
        async with self._lock:
            if self.error:
                raise HomeAssistantError(self.error)
            model = self.models[key]
            previous_outcome = dict(self.recalibration)
            self._replaying = True
            self._recalibration_task = current_task()
            try:
                self.models[key] = TireCalibration(model.pressure, model.temperature)
                await self._history(key)
                self.recalibration[key] = (
                    f"{dt_util.utcnow().isoformat()}: {self.history_status}; "
                    f"{self.models[key].reason}"
                )
                await self.async_save()
            except HomeAssistantError, OSError, CancelledError:
                self.models[key] = model
                self.recalibration = previous_outcome
                raise
            finally:
                self._replaying = False
                self._recalibration_task = None
                self.gate = StationaryGate()
            self.capture()

    def diagnostics(self) -> dict[str, Any]:
        """Expose selection and fit decisions without source IDs or GPS fixes."""
        states = self.states()
        now = dt_util.utcnow().timestamp()
        return {
            "error": self.error,
            "last_recalibration": dict(self.recalibration),
            "history_status": self.history_status,
            "history_selection": dict(self.history_selection),
            "history_days": HISTORY_DAYS,
            "maximum_history_states": _MAX_HISTORY_STATES,
            "stationary_reason": self.gate.reason,
            "last_stationary_exclusion": self.gate.last_exclusion,
            "stationary_exclusion_evaluations": dict(self.gate.exclusions),
            "cooldown_seconds": COOLDOWN_SECONDS,
            "maximum_source_age_seconds": FRESH_SECONDS,
            "maximum_pair_skew_seconds": PAIR_SKEW_SECONDS,
            "sample_interval_seconds": SAMPLE_SECONDS,
            "fit_requirements": {
                "minimum_segment_samples": 12,
                "minimum_segment_span_seconds": 7200,
                "minimum_temperature_spread_kelvin": 5,
                "minimum_residual_temperature_kelvin": 0.5,
                "minimum_partial_r_squared": 0.8,
                "coefficient_range": [0.25, 2],
                "pressure_step_residual_fraction": 0.02,
            },
            "coefficient_units": "dimensionless d(log absolute kPa)/d(log K)",
            "atmospheric_pressure_kpa": ATMOSPHERE_KPA,
            "tires": {
                key: {
                    "reference_configured": model.pressure is not None
                    and model.temperature is not None,
                    "coefficient": model.coefficient,
                    "model": "learned"
                    if model.reason == "learned"
                    else "ideal_gas_prior",
                    "fit_reason": model.reason,
                    "partial_r_squared": model.r_squared,
                    "sample_count": sum(w.count for w in model.windows),
                    "window_count": len(model.windows),
                    "temperature_spread_kelvin": max(
                        (w.maximum - w.minimum for w in model.windows),
                        default=0,
                    ),
                    "rejected": dict(model.rejected),
                    "freshness_basis": (
                        "last_received"
                        if self.sources[key][TIRE_LAST_RECEIVED]
                        else "source_report"
                    ),
                    "availability": {
                        "target": self.availability_reason(
                            key, states, now, deviation=False
                        ),
                        "deviation": self.availability_reason(
                            key, states, now, deviation=True
                        ),
                    },
                }
                for key, model in self.models.items()
            },
        }
