"""Stationary temperature learning, target controls and calibration lifecycle."""

import math
from asyncio import Event, create_task
from copy import deepcopy
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import Event as HassEvent
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry
from sqlalchemy.exc import SQLAlchemyError

from custom_components.havrv import async_remove_entry
from custom_components.havrv.const import DOMAIN
from custom_components.havrv.diagnostics import async_get_config_entry_diagnostics
from custom_components.havrv.tire import tire_positions
from custom_components.havrv.tire_calibration import (
    ATMOSPHERE_KPA,
    FitWindow,
    StationaryGate,
    TireCalibration,
    TireCalibrations,
    _recorded_states,
    gps_coordinates,
    storage_key,
)
from custom_components.havrv.tire_target import TireReferenceNumber

PRESSURE = "number.template_radio_pressure"
TEMPERATURE = "input_number.radio_temperature"
RECEPTION = "sensor.radio_last_received"


def profile(units="us_customary", gps=False, reception=False):
    """Create nonuniform source mappings, including helper and template domains."""
    return MockConfigEntry(
        domain=DOMAIN,
        version=3,
        title="RV",
        data={
            "name": "RV",
            "measurement_system": units,
            "rear_axle_count": 1,
            "main_rear_wheel_configuration": "single",
        },
        options={
            "tire_entity_mappings": {
                "front_left_pressure": PRESSURE,
                "front_left_temperature": TEMPERATURE,
                **({"front_left_last_received": RECEPTION} if reception else {}),
            },
            "operations_sources": {"location": "device_tracker.gps"} if gps else {},
        },
    )


def entity_id(hass, entry, domain, key, position="front_left"):
    """Resolve stable identities rather than assuming generated entity IDs."""
    result = er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{entry.entry_id}_tire_{position}_{key}"
    )
    assert result is not None
    return result


async def setup(hass, entry):
    """Set up real platforms and their shared controller."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.tire_calibrations


async def reference(hass, entry, pressure=100, temperature=70):
    """Set the two per-tire inputs through Home Assistant services."""
    for metric, value in (("pressure", pressure), ("temperature", temperature)):
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": entity_id(hass, entry, "number", f"reference_{metric}"),
                "value": value,
            },
            blocking=True,
        )
    await hass.async_block_till_done()


def sources(hass, pressure=103, temperature=80, units=("psi", "°F")):
    """Publish a coherent real source pair."""
    for entity, value, unit in (
        (PRESSURE, pressure, units[0]),
        (TEMPERATURE, temperature, units[1]),
    ):
        hass.states.async_set(
            entity,
            str(value),
            {"unit_of_measurement": unit} if unit is not None else {},
        )


def trained_model(coefficient=1.5, loss=0):
    """Simulate a natural temperature cycle with independent gradual air loss."""
    model = TireCalibration(pressure=700, temperature=293.15)
    start = dt_util.utcnow().replace(hour=0, minute=0, second=0).timestamp() - 86400
    for index in range(145):
        time = start + index * 300
        kelvin = 293.15 + 8 * math.sin(index / 144 * 2 * math.pi)
        absolute_pressure = (700 + ATMOSPHERE_KPA) * (kelvin / 293.15) ** coefficient
        absolute_pressure *= math.exp(-loss * index / 144)
        model.record(time, absolute_pressure - ATMOSPHERE_KPA, kelvin)
    return model


@pytest.mark.parametrize("loss", [0, 0.02, 0.05])
def test_learns_temperature_not_slow_loss(loss):
    """Detrending estimates sensitivity without absorbing a sustained pressure loss."""
    model = trained_model(1.6, loss)
    assert model.reason == "learned"
    assert model.coefficient == pytest.approx(1.6, abs=1e-6)
    assert model.r_squared == pytest.approx(1)
    assert model.target(293.15) == pytest.approx(700)
    assert model.target(303.15) > 700


def test_fit_readiness_rejections_and_expiration():
    """Insufficient, unobservable and implausible fits keep the physical prior."""
    model = TireCalibration()
    assert model.target(293.15) is None
    assert FitWindow(0, 0, count=1).residuals() == (0, 0, 0)
    for index in range(25):
        kelvin = 293.15 + index / 3
        # Exactly linear log-temperature/time is indistinguishable from a leak.
        kelvin = 293.15 * math.exp(index / 1000)
        model.record(index * 300, 700, kelvin)
    assert model.coefficient == 1
    assert model.reason != "learned"
    model = trained_model(-0.2)
    assert model.reason == "poor_fit_or_implausible_coefficient"
    assert model.coefficient == 1
    model = trained_model()
    model.fit(model.windows[-1].end + 8 * 86400)
    assert not model.windows
    assert model.coefficient == 1


def test_refill_outlier_duplicate_and_gap_start_new_segments():
    """A pressure step never becomes a temperature-response training interval."""
    model = TireCalibration()
    model.record(1000, 700, 293.15)
    model.record(1000, 701, 293.15)
    model.record(1100, 701, 293.15)
    assert model.windows[0].count == 1
    model.record(1300, 800, 293.15)
    assert model.rejected["pressure_step_or_outlier"] == 1
    model.record(1600, 800, 294.15)
    assert len(model.windows) == 2
    model.record(3000, 800, 294.15)
    assert len(model.windows) == 3


def gps(time, latitude=40, longitude=-90, **attributes):
    """Create a Recorder-like state with a genuine observation timestamp."""
    return State(
        "device_tracker.gps",
        "not_home",
        {"latitude": latitude, "longitude": longitude, "gps_accuracy": 5, **attributes},
        last_updated=time,
        last_changed=time,
        last_reported=time,
    )


def test_operations_first_gps_veto_and_cooldown():
    """Manual parked evidence is required; mapped movement/unknown GPS vetoes it."""
    gate = StationaryGate()
    now = dt_util.utcnow()
    time = now.timestamp()
    assert not gate.ready(time, None, None, False)
    assert not gate.ready(time, "driving", None, False)
    assert not gate.ready(time, "maintenance", None, False)
    assert not gate.ready(time, "storage", None, False)
    assert gate.ready(time + 3600, "storage", None, False)
    assert not gate.ready(time + 3601, "storage", None, True)
    assert gate.reason == "gps_missing_stale_or_invalid"
    assert not gate.ready(time + 3602, "storage", gps(now), True)
    assert not gate.ready(
        time + 3603, "campsite_minimal", gps(now + timedelta(hours=1)), True
    )
    assert not gate.ready(
        time + 3604, "storage", gps(now + timedelta(hours=1), latitude=40.01), True
    )
    assert gate.reason == "gps_movement"
    for seconds in range(3900, 7501, 300):
        stamp = now + timedelta(seconds=seconds)
        ready = gate.ready(
            stamp.timestamp(), "storage", gps(stamp, latitude=40.01), True
        )
    assert ready
    assert not gate.ready(time + 8502, "storage", gps(now), True)
    assert gate.since is None


@pytest.mark.parametrize(
    "attributes",
    [
        {"latitude": None},
        {"latitude": 91},
        {"longitude": -181},
        {"gps_accuracy": -1},
        {"gps_accuracy": 101},
        {"latitude": "nan"},
    ],
)
def test_invalid_gps_is_not_stationary(attributes):
    """Invalid or too imprecise fixes do not supply stationary evidence."""
    now = dt_util.utcnow()
    state = gps(now)
    state = State(
        state.entity_id,
        state.state,
        {**state.attributes, **attributes},
        last_reported=now,
    )
    assert gps_coordinates(state, now.timestamp()) is None
    assert gps_coordinates(None, now.timestamp()) is None


@pytest.mark.parametrize(
    ("units", "ha_units", "pressure", "temperature", "target_unit"),
    [
        ("us_customary", METRIC_SYSTEM, 100, 70, "psi"),
        ("metric", US_CUSTOMARY_SYSTEM, 689.4757293168, 21.1111111111, "kPa"),
    ],
)
async def test_device_controls_prior_units_live_driving_and_outages(
    hass, freezer, units, ha_units, pressure, temperature, target_unit
):
    """Reference inputs and independent readings honor profile, source and HA units."""
    hass.config.units = ha_units
    sources(hass)
    entry = profile(units)
    controller = await setup(hass, entry)
    target_id = entity_id(hass, entry, "sensor", "adjusted_target")
    deviation_id = entity_id(hass, entry, "sensor", "adjusted_deviation")
    assert hass.states.get(target_id).state == "unavailable"
    await reference(hass, entry, pressure, temperature)
    expected_psi = (100 + 14.6959487755) * (
        ((80 - 32) * 5 / 9 + 273.15) / ((70 - 32) * 5 / 9 + 273.15)
    ) - 14.6959487755
    factor = 1 if units == "us_customary" else 6.894757293168
    assert float(hass.states.get(target_id).state) == pytest.approx(
        expected_psi * factor
    )
    assert float(hass.states.get(deviation_id).state) == pytest.approx(
        (103 - expected_psi) * factor
    )
    assert hass.states.get(target_id).attributes["unit_of_measurement"] == target_unit
    assert (
        hass.states.get(target_id).attributes["calibration_model"] == "ideal_gas_prior"
    )
    registry = er.async_get(hass)
    assert (
        registry.async_get(target_id).device_id
        == registry.async_get(entity_id(hass, entry, "button", "recalibrate")).device_id
    )
    entry.runtime_data.operation_mode = "driving"
    controller.capture()
    assert hass.states.get(target_id).state != "unavailable"
    assert not controller.models["front_left"].windows
    hass.states.async_set(PRESSURE, "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get(target_id).state != "unavailable"
    assert hass.states.get(deviation_id).state == "unavailable"
    hass.states.async_set(TEMPERATURE, "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get(target_id).state == "unavailable"
    sources(hass)
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=16))
    controller.capture()
    assert hass.states.get(target_id).state == "unavailable"
    assert hass.states.get(deviation_id).state == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_learned_signed_deviation_and_input_validation(hass):
    """Learned response changes only the target; the sign is actual minus target."""
    sources(hass, pressure=103)
    entry = profile()
    controller = await setup(hass, entry)
    await reference(hass, entry)
    model = trained_model(1.8)
    model.pressure = 100 * 6.894757293168
    model.temperature = (70 - 32) * 5 / 9 + 273.15
    controller.models["front_left"] = model
    controller.capture()
    target = float(
        hass.states.get(entity_id(hass, entry, "sensor", "adjusted_target")).state
    )
    deviation = float(
        hass.states.get(entity_id(hass, entry, "sensor", "adjusted_deviation")).state
    )
    assert target > 103
    assert deviation == pytest.approx(103 - target)
    number = TireReferenceNumber(entry, tire_positions(entry.data)[0], "temperature")
    for invalid in (math.nan, math.inf, -149, 393):
        with pytest.raises(ServiceValidationError):
            await number.async_set_native_value(invalid)
    with patch.object(controller.store, "async_save", side_effect=OSError("disk")):
        with pytest.raises(OSError):
            await controller.async_set_reference("front_left", "temperature", 300)
    assert model.temperature == pytest.approx((70 - 32) * 5 / 9 + 273.15)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    fit = diagnostics["tire_calibration"]["tires"]["front_left"]
    assert fit["model"] == "learned"
    assert fit["partial_r_squared"] > 0.99
    assert fit["sample_count"] > 100
    assert "template_radio_pressure" not in str(diagnostics)
    assert "radio_temperature" not in str(diagnostics)


async def test_inputs_fit_restart_remap_units_and_recalibration(hass):
    """Persistent canonical inputs survive units/remapping; only affected fits reset."""
    sources(hass)
    entry = profile()
    controller = await setup(hass, entry)
    await reference(hass, entry)
    model = trained_model()
    model.pressure = 100 * 6.894757293168
    model.temperature = 294.2611111111
    controller.models["front_left"] = model
    await controller.async_save()
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "measurement_system": "metric"}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    restored = entry.runtime_data.tire_calibrations
    assert restored.models["front_left"].coefficient == pytest.approx(1.5)
    assert restored.gate.since is None
    assert float(
        hass.states.get(entity_id(hass, entry, "number", "reference_pressure")).state
    ) == pytest.approx(689.4757293168)
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id(hass, entry, "button", "recalibrate")},
        blocking=True,
    )
    assert not restored.models["front_left"].windows
    assert restored.models["front_left"].pressure == pytest.approx(689.4757293168)
    assert "recorder_unavailable" in restored.recalibration["front_left"]
    saved = restored.serialize()
    saved["tires"]["front_left"] = model.serialize()
    saved["sources"]["front_left"]["pressure"] = "sensor.remapped"
    with patch.object(restored.store, "async_load", return_value=saved):
        changed = TireCalibrations(hass, entry)
        await changed.async_load()
    assert not changed.models["front_left"].windows
    assert changed.models["front_left"].pressure == pytest.approx(689.4757293168)
    await restored.store.async_remove()
    assert storage_key(entry.entry_id).endswith(entry.entry_id)


async def test_incremental_reports_pairing_and_stationary_exclusion(hass, freezer):
    """Asynchronous pair updates stay in one window; moving readings never train."""
    freezer.move_to("2026-03-01T00:00:00Z")
    sources(hass, 100, 70)
    entry = profile()
    controller = await setup(hass, entry)
    entry.runtime_data.operation_mode = "storage"
    controller.capture()
    for index in range(61):
        freezer.tick(timedelta(minutes=5))
        temperature = 70 + 15 * math.sin(index / 20)
        pressure = (100 + 14.6959487755) * (
            ((temperature - 32) * 5 / 9 + 273.15) / 294.2611111111
        ) ** 1.4 - 14.6959487755
        hass.states.async_set(PRESSURE, str(pressure), {"unit_of_measurement": "psi"})
        await hass.async_block_till_done()
        freezer.tick(timedelta(seconds=10))
        hass.states.async_set(
            TEMPERATURE, str(temperature), {"unit_of_measurement": "°F"}
        )
        await hass.async_block_till_done()
        controller.capture()
    model = controller.models["front_left"]
    assert model.reason == "learned"
    assert model.coefficient == pytest.approx(1.4, abs=1e-5)
    assert len(model.windows) == 1
    count = model.windows[0].count
    entry.runtime_data.operation_mode = "driving"
    freezer.tick(timedelta(minutes=5))
    sources(hass, 110, 100)
    await hass.async_block_till_done()
    assert model.windows[0].count == count
    assert controller.gate.reason == "operation_mode_not_parked"


async def test_packet_reception_keeps_unchanged_values_current(hass, freezer):
    """Unchanged TPMS channels stay available only while their tire receives data."""
    freezer.move_to("2026-03-01T00:00:00Z")
    sources(hass, pressure=101.2, temperature=60.8)
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    entry = profile(reception=True)
    controller = await setup(hass, entry)
    await reference(hass, entry, pressure=105, temperature=70)
    target_id = entity_id(hass, entry, "sensor", "adjusted_target")
    deviation_id = entity_id(hass, entry, "sensor", "adjusted_deviation")
    target = float(hass.states.get(target_id).state)
    assert target == pytest.approx(
        (105 + ATMOSPHERE_KPA / 6.894757293168) * ((60.8 + 459.67) / (70 + 459.67))
        - ATMOSPHERE_KPA / 6.894757293168
    )
    initial_report = hass.states.get(TEMPERATURE).last_reported
    entry.runtime_data.operation_mode = "storage"
    controller.capture()
    for _ in range(25):
        freezer.tick(timedelta(minutes=5))
        hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
        await hass.async_block_till_done()
        assert float(hass.states.get(target_id).state) == pytest.approx(target)
        assert float(hass.states.get(deviation_id).state) == pytest.approx(
            101.2 - target
        )
    assert hass.states.get(TEMPERATURE).last_reported == initial_report
    model = controller.models["front_left"]
    assert len(model.windows) == 1
    assert model.windows[0].count >= 12
    assert not model.rejected
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set(PRESSURE, "100.8", {"unit_of_measurement": "psi"})
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    await hass.async_block_till_done()
    assert float(hass.states.get(deviation_id).state) == pytest.approx(100.8 - target)
    fit = controller.diagnostics()["tires"]["front_left"]
    assert fit["freshness_basis"] == "last_received"
    assert fit["availability"] == {"target": "ready", "deviation": "ready"}
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert RECEPTION not in str(diagnostics)
    freezer.tick(timedelta(minutes=16))
    controller.capture()
    assert hass.states.get(target_id).state == "unavailable"
    assert hass.states.get(deviation_id).state == "unavailable"
    assert hass.states.get(deviation_id).attributes["availability_reason"] == (
        "pressure_observation_stale_or_future"
    )
    assert hass.states.get(deviation_id).attributes["calibration_model"] == (
        "ideal_gas_prior"
    )


async def test_packet_clock_cannot_refresh_another_tires_unpaired_sources(
    hass, freezer
):
    """Unmapped tires retain their own source-age and pairing requirements."""
    freezer.move_to("2026-03-01T00:00:00Z")
    sources(hass)
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    base = profile(reception=True)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        data=base.data,
        options={
            **base.options,
            "tire_entity_mappings": {
                **base.options["tire_entity_mappings"],
                "front_right_pressure": PRESSURE,
                "front_right_temperature": TEMPERATURE,
            },
        },
    )
    controller = await setup(hass, entry)
    await reference(hass, entry)
    await controller.async_set_reference("front_right", "pressure", 700)
    await controller.async_set_reference("front_right", "temperature", 293.15)
    left = entity_id(hass, entry, "sensor", "adjusted_deviation")
    right = entity_id(
        hass, entry, "sensor", "adjusted_deviation", position="front_right"
    )
    assert hass.states.get(right).state != "unavailable"
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set(PRESSURE, "104", {"unit_of_measurement": "psi"})
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    await hass.async_block_till_done()
    assert hass.states.get(left).state != "unavailable"
    assert hass.states.get(right).state == "unavailable"
    assert hass.states.get(right).attributes["availability_reason"] == (
        "source_timestamp_skew"
    )
    freezer.tick(timedelta(minutes=16))
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    await hass.async_block_till_done()
    assert hass.states.get(left).state != "unavailable"
    assert hass.states.get(right).state == "unavailable"
    assert hass.states.get(right).attributes["availability_reason"] == (
        "pressure_observation_stale_or_future"
    )


@pytest.mark.parametrize(
    "timestamp",
    [None, "unknown", "unavailable", "2026-03-01T00:00:00", "2026-03-01T01:00:00Z"],
)
async def test_packet_clock_must_be_present_valid_and_not_future(
    hass, freezer, timestamp
):
    """A bad mapped clock cannot fall back to fresh raw numerical reports."""
    freezer.move_to("2026-03-01T00:00:00Z")
    sources(hass)
    if timestamp is not None:
        hass.states.async_set(RECEPTION, timestamp)
    entry = profile(reception=True)
    controller = await setup(hass, entry)
    await reference(hass, entry)
    deviation_id = entity_id(hass, entry, "sensor", "adjusted_deviation")
    assert hass.states.get(deviation_id).state == "unavailable"
    assert (
        "reception_timestamp_missing_or_invalid"
        in (hass.states.get(deviation_id).attributes["availability_reason"])
    )
    hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
    await hass.async_block_till_done()
    assert hass.states.get(deviation_id).state != "unavailable"
    hass.states.async_set(PRESSURE, "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get(deviation_id).state == "unavailable"
    assert hass.states.get(deviation_id).attributes["availability_reason"] == (
        "pressure_source_unavailable_or_nonnumeric"
    )
    assert (
        controller.diagnostics()["tires"]["front_left"]["availability"]["target"]
        == "ready"
    )


async def test_source_events_are_batched_and_unload_cancels_pending_capture(hass):
    """A source-event batch publishes once and cannot finish after entry unload."""
    sources(hass)
    entry = profile(reception=True)
    controller = await setup(hass, entry)
    await reference(hass, entry)
    with patch.object(controller, "capture", wraps=controller.capture) as capture:
        sources(hass, pressure=104, temperature=82)
        hass.states.async_set(RECEPTION, dt_util.utcnow().isoformat())
        await hass.async_block_till_done()
        assert capture.call_count == 1
    controller._event(HassEvent("state_changed", {"entity_id": PRESSURE}))
    pending = controller._pending
    assert pending is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert pending.cancelled()
    assert controller._pending is None


async def test_packet_clock_identity_preserves_inputs_and_rebuilds_old_fits(hass):
    """Adding/remapping packet timing resets dependent fits, not desired inputs."""
    entry = profile()
    controller = await setup(hass, entry)
    model = trained_model()
    model.pressure, model.temperature = 700, 293.15
    controller.models["front_left"] = model
    saved = deepcopy(controller.serialize())
    for mapping in saved["sources"].values():
        mapping.pop("last_received")
    legacy = TireCalibrations(hass, entry)
    with patch.object(legacy.store, "async_load", return_value=saved):
        await legacy.async_load()
    assert legacy.error is None
    assert legacy.models["front_left"].coefficient == pytest.approx(1.5)
    hass.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            "tire_entity_mappings": {
                **entry.options["tire_entity_mappings"],
                "front_left_last_received": RECEPTION,
            },
        },
    )
    changed = TireCalibrations(hass, entry)
    with patch.object(changed.store, "async_load", return_value=saved):
        await changed.async_load()
    assert changed.error is None
    assert not changed.models["front_left"].windows
    assert changed.models["front_left"].pressure == 700
    assert changed.models["front_left"].temperature == 293.15


async def test_recorder_changed_only_channels_and_packet_clock(hass, freezer):
    """Replay packet-timed quantized values without stale/skew fragmentation."""
    freezer.move_to("2026-03-02T00:00:00Z")
    entry = profile(reception=True)
    controller = await setup(hass, entry)
    start = dt_util.utcnow() - timedelta(hours=14)
    history = [
        State(controller._mode_id, "storage", last_updated=start, last_reported=start)
    ]
    previous = {}
    for index in range(145):
        stamp = start + timedelta(minutes=5 * index)
        celsius = 20 + round(8 * math.sin(index / 144 * 2 * math.pi))
        pressure = (
            round(
                (
                    (700 + ATMOSPHERE_KPA) * ((celsius + 273.15) / 293.15) ** 1.7
                    - ATMOSPHERE_KPA
                )
                / 2.5
            )
            * 2.5
        )
        # Reception can be recorded before either changed numerical channel.
        for source, value, attrs in (
            (RECEPTION, stamp.isoformat(), {}),
            (PRESSURE, str(pressure), {"unit_of_measurement": "kPa"}),
            (TEMPERATURE, str(celsius), {"unit_of_measurement": "°C"}),
        ):
            if previous.get(source) == value:
                continue
            previous[source] = value
            history.append(
                State(source, value, attrs, last_updated=stamp, last_reported=stamp)
            )
    executor = AsyncMock(return_value=history)
    recorder = type("Recorder", (), {"async_add_executor_job": executor})()
    hass.config.components.add("recorder")
    with patch(
        "custom_components.havrv.tire_calibration.get_instance", return_value=recorder
    ):
        await controller._history()
    hass.config.components.remove("recorder")
    assert RECEPTION in executor.call_args.args[0].args[3]
    model = controller.models["front_left"]
    assert model.reason == "learned"
    assert model.coefficient == pytest.approx(1.7, abs=0.01)
    assert len(model.windows) == 1
    assert model.windows[0].count > 100
    assert not model.rejected


async def test_real_mode_and_gps_events_override_parked_evidence(hass, freezer):
    """Actual mode/GPS subscriptions gate learning and retain no coordinates."""
    freezer.move_to("2026-03-01T00:00:00Z")
    sources(hass)
    hass.states.async_set(
        "device_tracker.gps",
        "home",
        {"latitude": 40, "longitude": -90, "gps_accuracy": 5},
    )
    entry = profile(gps=True)
    controller = await setup(hass, entry)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": controller._mode_id, "option": "storage"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert controller.gate.reason == "cooldown"
    for _ in range(13):
        freezer.tick(timedelta(minutes=5))
        sources(hass)
        hass.states.async_set(
            "device_tracker.gps",
            "home",
            {"latitude": 40, "longitude": -90, "gps_accuracy": 5},
        )
        await hass.async_block_till_done()
        controller.capture()
    assert controller.gate.reason == "stationary"
    assert controller.models["front_left"].windows
    before = sum(w.count for w in controller.models["front_left"].windows)
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set(
        "device_tracker.gps",
        "home",
        {"latitude": 40.01, "longitude": -90, "gps_accuracy": 5},
    )
    hass.states.async_set(
        "device_tracker.gps",
        "home",
        {"latitude": 40, "longitude": -90, "gps_accuracy": 5},
    )
    await hass.async_block_till_done()
    sources(hass)
    await hass.async_block_till_done()
    assert controller.gate.reason == "cooldown"
    assert sum(w.count for w in controller.models["front_left"].windows) == before
    assert controller.gate.since is not None
    freezer.tick(timedelta(minutes=16))
    controller.capture()
    assert controller.gate.reason == "gps_missing_stale_or_invalid"
    assert "latitude" not in str(controller.serialize())
    assert "longitude" not in str(controller.diagnostics())
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not controller._active
    await async_remove_entry(hass, entry)
    assert await controller.store.async_load() is None


async def test_reference_temperature_override_and_failed_reset(hass):
    """Explicit entity units survive profile defaults and failed resets roll back."""
    sources(hass)
    entry = profile()
    controller = await setup(hass, entry)
    await reference(hass, entry)
    number_id = entity_id(hass, entry, "number", "reference_temperature")
    registry = er.async_get(hass)
    registry.async_update_entity_options(
        number_id, "number", {"unit_of_measurement": "°C"}
    )
    await hass.async_block_till_done()
    assert hass.states.get(number_id).attributes["unit_of_measurement"] == "°C"
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number_id, "value": 20}, blocking=True
    )
    assert controller.models["front_left"].temperature == pytest.approx(293.15)
    model = trained_model()
    controller.models["front_left"] = model
    with patch.object(controller.store, "async_save", side_effect=OSError("disk")):
        with pytest.raises(OSError):
            await controller.async_recalibrate("front_left")
    assert controller.models["front_left"] is model
    assert not controller._replaying


async def test_unload_cancels_pending_recalibration_without_late_writes(hass):
    """Unloading joins a cancelled replay and saves the previous complete model."""
    entry = profile()
    controller = await setup(hass, entry)
    model = trained_model()
    controller.models["front_left"] = model
    entered, blocked = Event(), Event()

    async def history(_key):
        """Hold an executor response until cancellation."""
        entered.set()
        await blocked.wait()

    with patch.object(controller, "_history", side_effect=history):
        task = create_task(controller.async_recalibrate("front_left"))
        await entered.wait()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert task.cancelled()
    assert controller.models["front_left"] is model
    assert not controller._subscriptions
    saved = await controller.store.async_load()
    assert saved["tires"]["front_left"]["windows"]


@pytest.mark.parametrize(
    ("metric", "value", "unit"),
    [
        ("pressure", "nan", "psi"),
        ("pressure", "-1", "psi"),
        ("pressure", "100", "W"),
        ("temperature", "80", "K"),
        ("temperature", "-300", "°C"),
        ("temperature", "100", []),
    ],
)
async def test_invalid_source_pairs(hass, metric, value, unit):
    """Unsupported units and invalid physical readings cannot train or derive."""
    sources(hass)
    entry = profile()
    controller = await setup(hass, entry)
    source = PRESSURE if metric == "pressure" else TEMPERATURE
    hass.states.async_set(source, value, {"unit_of_measurement": unit})
    await hass.async_block_till_done()
    assert (
        controller.read_pair(
            "front_left", controller.states(), dt_util.utcnow().timestamp()
        )
        is None
    )


async def test_recorder_bootstrap_batched_and_recalibrate(hass, freezer):
    """One bounded off-loop query replays parked history using the same fit rules."""
    freezer.move_to("2026-03-02T00:00:00Z")
    sources(hass)
    entry = profile()
    controller = await setup(hass, entry)
    start = dt_util.utcnow() - timedelta(hours=14)
    mode = State(
        controller._mode_id,
        "storage",
        last_changed=start,
        last_updated=start,
        last_reported=start,
    )
    history = {controller._mode_id: [mode], PRESSURE: [], TEMPERATURE: []}
    for index in range(145):
        stamp = start + timedelta(minutes=5 * index)
        kelvin = 293.15 + 8 * math.sin(index / 144 * 2 * math.pi)
        pressure = (700 + ATMOSPHERE_KPA) * (kelvin / 293.15) ** 1.7 - ATMOSPHERE_KPA
        for source, value, unit in (
            (PRESSURE, pressure, "kPa"),
            (TEMPERATURE, kelvin - 273.15, "°C"),
        ):
            history[source].append(
                State(
                    source,
                    str(value),
                    {"unit_of_measurement": unit},
                    last_changed=stamp,
                    last_updated=stamp,
                    last_reported=stamp,
                )
            )
    executor = AsyncMock(
        return_value=sorted(
            (state for rows in history.values() for state in rows),
            key=lambda state: state.last_updated,
        )
    )
    recorder = type("Recorder", (), {"async_add_executor_job": executor})()
    hass.config.components.add("recorder")
    with patch(
        "custom_components.havrv.tire_calibration.get_instance", return_value=recorder
    ):
        await controller._history()
        assert controller.history_status == "loaded"
        assert controller.models["front_left"].coefficient == pytest.approx(
            1.7, abs=1e-5
        )
        request = executor.call_args.args[0]
        assert set(request.args[3]) == {
            PRESSURE,
            TEMPERATURE,
            controller._mode_id,
        }
        assert request.args[2] - request.args[1] == timedelta(days=7)
        await controller.async_recalibrate("front_left")
        assert controller.models["front_left"].coefficient == pytest.approx(
            1.7, abs=1e-5
        )
        assert executor.await_count == 2
        controller.capture()
        assert executor.await_count == 2
        executor.side_effect = SQLAlchemyError("database unavailable")
        await controller.async_recalibrate("front_left")
        assert controller.history_status == "recorder_query_failed"
        assert controller.models["front_left"].coefficient == 1
    hass.config.components.remove("recorder")


async def test_history_worker_limit_and_no_history(hass):
    """The executor selects required attributes and rejects excessive replay work."""
    now = dt_util.utcnow()
    with patch(
        "homeassistant.components.recorder.history.get_significant_states",
        return_value={"sensor.example": [State("sensor.example", "1")]},
    ) as query:
        rows = _recorded_states(hass, now - timedelta(days=7), now, ["sensor.example"])
        assert len(rows) == 1
        assert query.call_args.kwargs == {
            "entity_ids": ["sensor.example"],
            "significant_changes_only": False,
        }
        query.return_value = {"sensor.example": [None] * 100001}
        with pytest.raises(ValueError, match="replay limit"):
            _recorded_states(hass, now - timedelta(days=7), now, ["sensor.example"])
    entry = profile()
    controller = await setup(hass, entry)
    hass.config.components.add("recorder")
    executor = AsyncMock(return_value=[])
    recorder = type("Recorder", (), {"async_add_executor_job": executor})()
    with patch(
        "custom_components.havrv.tire_calibration.get_instance", return_value=recorder
    ):
        await controller._history()
        assert controller.history_status == "no_recorded_history"
        executor.side_effect = ValueError("replay limit")
        await controller._history()
        assert controller.history_status == "recorder_history_limit_exceeded"
    hass.config.components.remove("recorder")


@pytest.mark.parametrize(
    "mutation",
    [
        lambda raw: raw.update(tires=[]),
        lambda raw: raw["tires"].update(front_left=1),
        lambda raw: raw["tires"]["front_left"].update(pressure=-1),
        lambda raw: raw["tires"]["front_left"].update(temperature=1e-300),
        lambda raw: raw["tires"]["front_left"].update(windows={}),
        lambda raw: raw["tires"]["front_left"]["windows"][0].update(count=0),
        lambda raw: raw["tires"]["front_left"]["windows"][0].update(sums=[0]),
    ],
)
async def test_corrupt_storage_is_explicit_and_never_overwritten(hass, mutation):
    """Corrupt calibration storage remains intact and every mutation fails clearly."""
    entry = profile()
    controller = await setup(hass, entry)
    controller.models["front_left"] = trained_model()
    raw = deepcopy(controller.serialize())
    mutation(raw)
    restored = TireCalibrations(hass, entry)
    with patch.object(restored.store, "async_load", return_value=raw):
        await restored.async_load()
    assert restored.error.startswith("Unable to restore tire calibration")
    with patch.object(restored.store, "async_save") as save:
        await restored.async_save()
        save.assert_not_called()
    with pytest.raises(HomeAssistantError):
        await restored.async_recalibrate("front_left")
    with pytest.raises(HomeAssistantError):
        await restored.async_set_reference("front_left", "pressure", 700)
