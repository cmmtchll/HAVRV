"""Sensor platform for mapped HAVRV source entities."""

import math
from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfArea,
    UnitOfTemperature,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    EventStateReportedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    AreaConverter,
    BaseUnitConverter,
    DistanceConverter,
    ElectricCurrentConverter,
    ElectricPotentialConverter,
    EnergyConverter,
    FrequencyConverter,
    MassConverter,
    PowerConverter,
    PressureConverter,
    SpeedConverter,
    TemperatureConverter,
    VolumeConverter,
)

from . import HavrvConfigEntry
from .chassis import (
    WINDOWS,
    ChassisHistory,
    change_value,
    chassis_entity_keys,
    profile_value,
)
from .const import (
    CONF_COACH_BUILDER,
    CONF_COACH_IDENTIFIER,
    CONF_COACH_YEAR,
    CONF_MAIN_REAR_WHEEL_CONFIGURATION,
    CONF_MAKE,
    CONF_MANUFACTURER,
    CONF_MEASUREMENT_SYSTEM,
    CONF_MODEL,
    CONF_OPERATIONS_SOURCES,
    CONF_REAR_AXLE_COUNT,
    CONF_STORAGE_ZONE_ID,
    CONF_TAG_AXLE_PRESENT,
    CONF_TAG_AXLE_WHEEL_CONFIGURATION,
    CONF_TANK_ENTITY_MAPPINGS,
    CONF_TANK_THRESHOLDS,
    DEFAULT_TANK_THRESHOLDS,
    DOMAIN,
    POWER_LOCATIONS,
    SHORE_LOCATIONS,
    TANK_EMPTY_PERCENT,
    TANK_FRESH_WATER,
    TANK_FULL_PERCENT,
    TANK_PROBLEM,
    TANK_TYPES,
    TANK_WARNING,
    TIRE_LAST_RECEIVED,
    TIRE_PRESSURE,
    TIRE_TEMPERATURE,
    UNIT_SYSTEM_METRIC,
)
from .entity import HavrvSourceEntity, async_add_source_entities
from .operations import HavrvOperationsSource, finite_number
from .power import (
    HavrvPowerSourceEntity,
    PowerSource,
    power_device_info,
    power_numeric_metrics,
    power_settings,
    power_sources,
)
from .powertrain import sensors as powertrain_sensors
from .tank import (
    STATUS_OPTIONS,
    TANK_DEFINITIONS,
    defined_tanks,
    tank_percent,
    tank_status,
)
from .tire import (
    HavrvTireEntity,
    TireMonitorGroup,
    TireMonitorHistory,
    TirePosition,
    is_boolean_battery_source,
    pressure_in_profile_units,
    source_entity_id,
    temperature_in_profile_units,
    tire_monitor_groups,
    tire_monitor_readings,
    tire_monitor_spread,
    tire_positions,
)
from .tire_target import TireAdjustedSensor

PARALLEL_UPDATES = 0

_PROFILE_UNITS: tuple[tuple[type[BaseUnitConverter], str, str], ...] = (
    (DistanceConverter, "m", "ft"),
    (VolumeConverter, "L", "gal"),
    (PressureConverter, "kPa", "psi"),
    (TemperatureConverter, UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT),
    (MassConverter, "kg", "lb"),
    (AreaConverter, UnitOfArea.SQUARE_METERS, UnitOfArea.SQUARE_FEET),
    (SpeedConverter, "km/h", "mph"),
)

_PROFILE_SENSOR_DESCRIPTIONS = (
    SensorEntityDescription(
        key=CONF_COACH_YEAR,
        translation_key=CONF_COACH_YEAR,
    ),
    SensorEntityDescription(
        key=CONF_MANUFACTURER,
        translation_key=CONF_MANUFACTURER,
    ),
    SensorEntityDescription(
        key=CONF_COACH_BUILDER,
        translation_key=CONF_COACH_BUILDER,
    ),
    SensorEntityDescription(
        key=CONF_MAKE,
        translation_key=CONF_MAKE,
    ),
    SensorEntityDescription(
        key=CONF_MODEL,
        translation_key=CONF_MODEL,
    ),
    SensorEntityDescription(
        key=CONF_COACH_IDENTIFIER,
        translation_key=CONF_COACH_IDENTIFIER,
    ),
    SensorEntityDescription(
        key=CONF_STORAGE_ZONE_ID,
        translation_key=CONF_STORAGE_ZONE_ID,
    ),
    SensorEntityDescription(
        key=CONF_MEASUREMENT_SYSTEM,
        translation_key=CONF_MEASUREMENT_SYSTEM,
    ),
    SensorEntityDescription(
        key=CONF_REAR_AXLE_COUNT,
        translation_key=CONF_REAR_AXLE_COUNT,
    ),
    SensorEntityDescription(
        key=CONF_MAIN_REAR_WHEEL_CONFIGURATION,
        translation_key=CONF_MAIN_REAR_WHEEL_CONFIGURATION,
    ),
    SensorEntityDescription(
        key=CONF_TAG_AXLE_PRESENT,
        translation_key=CONF_TAG_AXLE_PRESENT,
    ),
    SensorEntityDescription(
        key=CONF_TAG_AXLE_WHEEL_CONFIGURATION,
        translation_key=CONF_TAG_AXLE_WHEEL_CONFIGURATION,
    ),
)


class HavrvSensor(HavrvSourceEntity, SensorEntity):
    """Expose a mapped source sensor."""

    @property
    def name(self) -> str | None:
        """Return the source sensor name."""
        return self.source_name

    @property
    def _source_value(self) -> float | str | None:
        """Return the unconverted source state without fabricating invalid readings."""
        state = self._source_state
        if state is None or not self.available:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return state.state
        return value if math.isfinite(value) else None

    @property
    def _unit_conversion(self) -> tuple[type[BaseUnitConverter], str, str] | None:
        """Resolve compatible numeric units using the profile's measurement system."""
        unit = self.source_attributes.get("unit_of_measurement")
        if not isinstance(unit, str):
            return None
        for converter, metric, customary in _PROFILE_UNITS:
            if unit in converter.VALID_UNITS:
                target = (
                    metric
                    if self._entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
                    else customary
                )
                return converter, unit, target
        return None

    @property
    def native_value(self) -> float | str | None:
        """Convert compatible numeric readings to profile units."""
        value = self._source_value
        conversion = self._unit_conversion
        if isinstance(value, float) and conversion is not None:
            converter, source, target = conversion
            return converter.convert(value, source, target)
        return value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Report compatible profile units without changing unsupported units."""
        if conversion := self._unit_conversion:
            return conversion[2]
        unit = self.source_attributes.get("unit_of_measurement")
        return unit if isinstance(unit, str) else None

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Prefer profile units while retaining explicit per-entity overrides."""
        return conversion[2] if (conversion := self._unit_conversion) else None

    @property
    def icon(self) -> str | None:
        """Return the source icon."""
        return self.source_icon

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Return the source sensor device class."""
        device_class = self.source_attributes.get("device_class")
        return (
            SensorDeviceClass(device_class) if isinstance(device_class, str) else None
        )

    @property
    def state_class(self) -> SensorStateClass | None:
        """Return the source sensor state class."""
        state_class = self.source_attributes.get("state_class")
        return SensorStateClass(state_class) if isinstance(state_class, str) else None

    @property
    def suggested_display_precision(self) -> int | None:
        """Return the source sensor's suggested display precision."""
        precision = self.source_attributes.get("suggested_display_precision")
        return precision if isinstance(precision, int) else None


class HavrvTravelSensor(HavrvOperationsSource, SensorEntity):
    """Read an explicit travel source, converting only declared compatible units."""

    def __init__(self, entry: HavrvConfigEntry, metric: str) -> None:
        """Initialize a stable optional Operations reading."""
        super().__init__(entry, metric)
        self._metric = metric
        self._metric_units = entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
        self._attr_translation_key = f"detected_{metric}"
        self._attr_native_unit_of_measurement = (
            ("m" if self._metric_units else "ft")
            if metric == "altitude"
            else ("km/h" if self._metric_units else "mph")
            if metric == "speed"
            else "°"
        )
        self._attr_suggested_unit_of_measurement = self._attr_native_unit_of_measurement
        self._attr_device_class = {
            "altitude": SensorDeviceClass.DISTANCE,
            "speed": SensorDeviceClass.SPEED,
            "direction": None,
        }[metric]
        self._attr_state_class = (
            SensorStateClass.MEASUREMENT_ANGLE
            if metric == "direction"
            else SensorStateClass.MEASUREMENT
        )

    async def async_added_to_hass(self) -> None:
        """Refresh HA's cached default units without changing explicit user options."""
        await super().async_added_to_hass()
        # HA persists suggested units separately from explicit sensor preferences.
        # Profile edits must refresh that default when this stable entity reloads.
        defaults = self.get_initial_entity_options()
        assert defaults is not None
        er.async_get(self.hass).async_update_entity_options(
            self.entity_id, "sensor.private", defaults["sensor.private"]
        )
        self.async_registry_entry_updated()

    @property
    def native_value(self) -> float | None:
        """Require finite, explicitly unit-bearing readings without inferring motion."""
        state = self._source_state
        if state is None or not super().available:
            return None
        value = finite_number(state.state)
        if value is None:
            return None
        unit = self.source_attributes.get("unit_of_measurement")
        if self._metric == "direction":
            return value if unit == "°" and 0 <= value < 360 else None
        converter = DistanceConverter if self._metric == "altitude" else SpeedConverter
        if (
            not isinstance(unit, str)
            or unit not in converter.VALID_UNITS
            or self._metric == "speed"
            and value < 0
        ):
            return None
        converted = converter.convert(
            value, unit, self._attr_native_unit_of_measurement
        )
        return converted if math.isfinite(converted) else None

    @property
    def available(self) -> bool:
        """Keep invalid values and incompatible source units unavailable."""
        return self.native_value is not None


class HavrvChassisSensor(SensorEntity):
    """Expose source-owned chassis totals and explicitly historical changes."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"trend", "trend_unit"})

    def __init__(
        self, entry: HavrvConfigEntry, history: ChassisHistory, metric: str, period: str
    ) -> None:
        """Keep identities stable across source remappings and profile-unit edits."""
        self._entry = entry
        self._history = history
        self._metric = metric
        self._period = period
        self._attr_unique_id = f"{entry.entry_id}_chassis_counter_{metric}_{period}"
        parent = entry.runtime_data.device_id
        if parent is None:
            raise RuntimeError("RV device must be registered before platform setup")
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_chassis")},
            "name": "Chassis",
            "via_device_id": parent,
        }
        self._attr_translation_key = (
            f"chassis_total_{metric}"
            if period == "total"
            else f"chassis_latest_{metric}"
            if period == "latest"
            else f"chassis_change_{metric}"
        )
        self._attr_translation_placeholders = {"period": period}
        metric_units = entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
        self._attr_native_unit_of_measurement = {
            "distance": "km" if metric_units else "mi",
            "fuel": "L" if metric_units else "gal",
            "engine_hours": "h",
            "fuel_rate": "L/h" if metric_units else "gal/h",
            "economy": "L/100km" if metric_units else "mpg",
        }[metric]
        self._attr_suggested_unit_of_measurement = self._attr_native_unit_of_measurement
        self._attr_device_class = {
            "distance": SensorDeviceClass.DISTANCE,
            "fuel": SensorDeviceClass.VOLUME,
            "engine_hours": SensorDeviceClass.DURATION,
            "fuel_rate": SensorDeviceClass.VOLUME_FLOW_RATE,
            "economy": None,
        }[metric]
        self._attr_state_class = (
            SensorStateClass.TOTAL_INCREASING
            if period == "total"
            else None
            if metric == "fuel"
            else SensorStateClass.MEASUREMENT
        )
        self._attr_suggested_display_precision = 3 if metric == "fuel" else 1

    async def async_added_to_hass(self) -> None:
        """Subscribe once and refresh suggested units without overwriting overrides."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._history.signal, self.async_write_ha_state
            )
        )
        defaults = self.get_initial_entity_options()
        assert defaults is not None
        er.async_get(self.hass).async_update_entity_options(
            self.entity_id, "sensor.private", defaults["sensor.private"]
        )
        self.async_registry_entry_updated()

    @property
    def native_value(self) -> float | None:
        """Never expose a retained total as a current source reading."""
        if self._period == "total":
            value = self._history.current.get(self._metric)
            return (
                profile_value(
                    value, self._metric, self._entry.runtime_data.measurement_system
                )
                if value is not None
                else None
            )
        return change_value(
            self._history.change(self._metric, self._period),
            self._metric,
            self._entry.runtime_data.measurement_system,
        )

    @property
    def available(self) -> bool:
        """Keep historical results available only while their ratios are defined."""
        return self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Describe actual endpoints and bounded trend data, not imaginary coverage."""
        attributes: dict[str, Any] = {
            "chassis_metric": self._metric,
            "period": self._period,
        }
        if self._period == "total":
            attributes["source_entity_id"] = self._history.sources[self._metric]
            sample = self._history.last_valid.get(self._metric)
            if sample is not None:
                attributes.update(
                    last_valid_value=profile_value(
                        sample.values[self._metric],
                        self._metric,
                        self._entry.runtime_data.measurement_system,
                    ),
                    last_valid_unit=self.native_unit_of_measurement,
                    last_valid_time=dt_util.utc_from_timestamp(sample.time).isoformat(),
                )
        elif change := self._history.change(self._metric, self._period):
            attributes.update(
                interval_start=dt_util.utc_from_timestamp(
                    change.start.time
                ).isoformat(),
                interval_end=dt_util.utc_from_timestamp(change.end.time).isoformat(),
                covered_seconds=change.duration,
            )
            if self._period in WINDOWS:
                attributes["requested_seconds"] = WINDOWS[self._period]
        if self._period == "5m":
            attributes["trend"] = self._history.trend(self._metric)
            attributes["trend_unit"] = self.native_unit_of_measurement
        return attributes

    @property
    def capability_attributes(self) -> dict[str, Any]:
        """Use HA's unavailable-safe hook for mapping and historical metadata."""
        attributes = dict(super().capability_attributes or {})
        if not self.available:
            attributes.update(self.extra_state_attributes)
        return attributes


class HavrvTankLevelSensor(HavrvSensor):
    """Expose a selected tank-level source on its own tank device."""

    entity_description = SensorEntityDescription(
        key="tank_level",
        name="Level",
        translation_key="tank_level",
    )

    def __init__(
        self,
        entry: HavrvConfigEntry,
        tank: str,
        tank_name: str,
        source_entity_id: str | None,
    ) -> None:
        """Initialize a tank level sensor."""
        parent_device_id = entry.runtime_data.device_id
        if parent_device_id is None:
            raise RuntimeError("RV device must be registered before platform setup")
        super().__init__(entry, "water", source_entity_id, parent_device_id)
        self._profile_unit = (
            "L"
            if entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
            else "gal"
        )
        self._attr_unique_id = f"{entry.entry_id}_tank_{tank}_level"
        self._attr_device_info = _tank_device_info(entry, tank, tank_name)

    @property
    def name(self) -> str | None:
        """Use the translated level name instead of the source entity name."""
        return None

    @property
    def native_value(self) -> float | str | None:
        """Return the level, converting volumes to the RV profile unit."""
        value = self._source_value
        source_unit = self.source_attributes.get("unit_of_measurement")
        if (
            isinstance(value, float)
            and source_unit in VolumeConverter.VALID_UNITS
            and self._profile_unit != source_unit
        ):
            return VolumeConverter.convert(value, source_unit, self._profile_unit)
        return value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Report volumes in the RV profile unit; keep other units unchanged."""
        source_unit = self.source_attributes.get("unit_of_measurement")
        unit = source_unit if isinstance(source_unit, str) else None
        return self._profile_unit if unit in VolumeConverter.VALID_UNITS else unit

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Display volumes in the RV profile unit instead of the HA system unit."""
        unit = self.native_unit_of_measurement
        return unit if unit == self._profile_unit else None


class HavrvProfileSensor(SensorEntity):
    """Expose one configured RV profile value on its RV device."""

    entity_description: SensorEntityDescription
    _attr_has_entity_name = True
    _attr_entity_category: EntityCategory | None = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        entry: HavrvConfigEntry,
        description: SensorEntityDescription,
        native_value: str | int | float | bool,
        unit: str | None = None,
    ) -> None:
        """Initialize a configured profile sensor."""
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_profile_{description.key}"
        self._native_value = native_value
        self._attr_native_unit_of_measurement = unit
        self._attr_suggested_unit_of_measurement = unit
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
        }

    @property
    def native_value(self) -> str | int | float | bool:
        """Return the configured profile value."""
        return self._native_value


class HavrvPowerSensor(HavrvPowerSourceEntity, SensorEntity):
    """Expose a declared electrical reading in its standard electrical unit."""

    def __init__(
        self, entry: HavrvConfigEntry, source: PowerSource, metric: str
    ) -> None:
        """Initialize a stable, read-only bank or AC output reading."""
        super().__init__(entry, source, metric)
        kind = metric.removeprefix("line_2_")
        self._converter, unit, device_class = {
            "voltage": (ElectricPotentialConverter, "V", SensorDeviceClass.VOLTAGE),
            "current": (ElectricCurrentConverter, "A", SensorDeviceClass.CURRENT),
            "frequency": (FrequencyConverter, "Hz", SensorDeviceClass.FREQUENCY),
            "power": (PowerConverter, "W", SensorDeviceClass.POWER),
            "energy": (EnergyConverter, "kWh", SensorDeviceClass.ENERGY),
        }[kind]
        self.entity_description = SensorEntityDescription(
            key=metric,
            translation_key=(
                f"shore_{metric}" if source.key == "shore_power" else f"power_{metric}"
            ),
            device_class=device_class,
            state_class=(
                SensorStateClass.TOTAL_INCREASING
                if kind == "energy"
                else SensorStateClass.MEASUREMENT
            ),
            native_unit_of_measurement=unit,
            suggested_unit_of_measurement=unit,
        )

    @property
    def available(self) -> bool:
        """Reject unavailable, nonnumeric, nonfinite, or incompatible readings."""
        return self.native_value is not None

    @property
    def native_value(self) -> float | None:
        """Convert compatible units; unitless helpers use the field's unit."""
        state = self._source_state
        if state is None:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        unit = self.entity_description.native_unit_of_measurement
        source_unit = state.attributes.get("unit_of_measurement") or unit
        if (
            not isinstance(source_unit, str)
            or source_unit not in self._converter.VALID_UNITS
            or unit is None
        ):
            return None
        converted = self._converter.convert(value, source_unit, unit)
        if (
            self.entity_description.device_class == SensorDeviceClass.ENERGY
            and converted < 0
        ):
            return None
        return converted if math.isfinite(converted) else None


class HavrvPowerSpecificationSensor(HavrvProfileSensor):
    """Expose declared specifications and dashboard placement, never readings."""

    def __init__(
        self,
        entry: HavrvConfigEntry,
        source: PowerSource,
        metric: str,
        value: str | int | float,
    ) -> None:
        """Initialize a diagnostic value on its independent source device."""
        unit = {"nominal_voltage": "V", "nominal_capacity": "Ah"}.get(metric)
        super().__init__(
            entry,
            SensorEntityDescription(
                key=metric,
                translation_key=f"power_{metric}",
                device_class=(
                    SensorDeviceClass.ENUM
                    if metric == "location"
                    else SensorDeviceClass.VOLTAGE
                    if metric == "nominal_voltage"
                    else None
                ),
                options=(
                    list(
                        SHORE_LOCATIONS
                        if source.key == "shore_power"
                        else POWER_LOCATIONS
                    )
                    if metric == "location"
                    else None
                ),
            ),
            value,
            unit,
        )
        self._attr_unique_id = f"{entry.entry_id}_source_{source.key}_{metric}"
        self._attr_device_info = power_device_info(entry, source)


class HavrvTankCapacitySensor(HavrvProfileSensor):
    """Expose an optional profile capacity on its corresponding tank device."""

    entity_description = SensorEntityDescription(
        key="tank_capacity",
        name="Capacity",
        translation_key="tank_capacity",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
    )
    _attr_entity_category = None

    def __init__(
        self,
        entry: HavrvConfigEntry,
        tank: str,
        tank_name: str,
        capacity_key: str,
        capacity: float | int,
    ) -> None:
        """Initialize a tank capacity sensor."""
        super().__init__(
            entry,
            self.entity_description,
            capacity,
            _tank_capacity_unit(entry),
        )
        self._attr_unique_id = f"{entry.entry_id}_tank_{tank}_capacity"
        self._attr_device_info = _tank_device_info(entry, tank, tank_name)


class HavrvTankDerivedSensor(HavrvSourceEntity, SensorEntity):
    """Base for values derived from a tank-level source."""

    entity_description: SensorEntityDescription

    def __init__(
        self,
        entry: HavrvConfigEntry,
        tank: str,
        tank_name: str,
        capacity_key: str,
        source_entity_id: str | None,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize a derived tank sensor."""
        parent_device_id = entry.runtime_data.device_id
        if parent_device_id is None:
            raise RuntimeError("RV device must be registered before platform setup")
        super().__init__(entry, "water", source_entity_id, parent_device_id)
        self.entity_description = description
        self._tank = tank
        self._capacity = entry.data.get(capacity_key)
        self._capacity_unit = _tank_capacity_unit(entry)
        self._attr_unique_id = f"{entry.entry_id}_tank_{tank}_{description.key}"
        self._attr_device_info = _tank_device_info(entry, tank, tank_name)

    @property
    def available(self) -> bool:
        """Return whether a fill percentage can be derived."""
        return self._percent() is not None

    def _percent(self) -> float | None:
        """Return the fill percentage derived from the source, if possible."""
        state = self._source_state
        if state is None:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        return tank_percent(
            value,
            state.attributes.get("unit_of_measurement"),
            self._capacity,
            self._capacity_unit,
        )


class HavrvTankPercentageSensor(HavrvTankDerivedSensor):
    """Expose a tank's fill percentage."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> float | None:
        """Return the fill percentage."""
        return self._percent()


class HavrvTankStatusSensor(HavrvTankDerivedSensor):
    """Expose ok/warning/problem from user-configured thresholds."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(STATUS_OPTIONS)

    def __init__(
        self,
        entry: HavrvConfigEntry,
        tank: str,
        tank_name: str,
        capacity_key: str,
        source_entity_id: str | None,
        description: SensorEntityDescription,
        warning: float,
        problem: float,
    ) -> None:
        """Initialize a tank status sensor."""
        super().__init__(
            entry, tank, tank_name, capacity_key, source_entity_id, description
        )
        self._warning = warning
        self._problem = problem

    @property
    def native_value(self) -> str | None:
        """Return the status for the current fill percentage."""
        return tank_status(self._tank, self._percent(), self._warning, self._problem)


class HavrvTankHistorySensor(HavrvTankDerivedSensor, RestoreEntity):
    """Record when a tank was last filled or emptied."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    _last_percent: float | None = None
    _last_event: datetime | None = None

    @property
    def available(self) -> bool:
        """Stay available so the last event is kept while the source is down."""
        return True

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the last detected event."""
        return self._last_event

    def _observe(self) -> None:
        """Detect a fill or empty transition between consecutive readings."""
        percent = self._percent()
        if percent is None:
            return
        previous = self._last_percent
        self._last_percent = percent
        if previous is None:
            return
        if self._tank == TANK_FRESH_WATER:
            event = previous < TANK_FULL_PERCENT <= percent
        else:
            event = previous > TANK_EMPTY_PERCENT >= percent
        if event:
            self._last_event = dt_util.utcnow()

    @callback
    def async_on_source_state_changed(
        self, event: Event[EventStateChangedData]
    ) -> None:
        """Track the transition, then write state."""
        self._observe()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Restore the last event and seed the baseline reading."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            self._last_event = dt_util.parse_datetime(last_state.state)
        self._last_percent = self._percent()


def _tire_timestamp(value: object) -> datetime | None:
    """Accept only actual timezone-aware timestamps that are not in the future."""
    if not isinstance(value, str):
        return None
    try:
        timestamp = dt_util.parse_datetime(value)
    except ValueError:
        return None
    if (
        timestamp is None
        or timestamp.utcoffset() is None
        or timestamp > dt_util.utcnow()
    ):
        return None
    return timestamp


class HavrvTireLastReceivedSensor(HavrvTireEntity, SensorEntity):
    """Mirror an explicitly mapped reception timestamp, never a pressure update."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "tire_last_received"

    def __init__(self, entry: HavrvConfigEntry, position: TirePosition) -> None:
        """Associate a stable optional timestamp sensor with its tire."""
        super().__init__(entry, position)
        self._attr_unique_id = (
            f"{entry.entry_id}_tire_{position.key}_{TIRE_LAST_RECEIVED}"
        )

    @property
    def native_value(self) -> datetime | None:
        """Read a valid ISO datetime only from a sensor-domain timestamp source."""
        source = source_entity_id(self._entry, self._position, TIRE_LAST_RECEIVED)
        if source is None or source.partition(".")[0] != "sensor":
            return None
        state = self._source_state(TIRE_LAST_RECEIVED)
        return None if state is None else _tire_timestamp(state.state)

    @property
    def available(self) -> bool:
        """Keep unavailable and malformed timestamps unavailable."""
        return self.native_value is not None


class HavrvTireSensor(HavrvTireEntity, SensorEntity, RestoreEntity):
    """Expose a configured source reading on its generated tire device."""

    entity_description: SensorEntityDescription

    def __init__(
        self,
        entry: HavrvConfigEntry,
        position: TirePosition,
        metric: str,
    ) -> None:
        """Initialize a tire reading sensor."""
        super().__init__(entry, position)
        descriptions = {
            "pressure": "tire_pressure",
            "temperature": "tire_temperature",
            "battery": "tire_battery",
        }
        self.entity_description = SensorEntityDescription(
            key=metric,
            translation_key=descriptions[metric],
        )
        self._metric = metric
        self._attr_unique_id = f"{entry.entry_id}_tire_{position.key}_{metric}"
        self._last_valid: dict[str, Any] = {}

    async def async_added_to_hass(self) -> None:
        """Restore only historical metadata, then capture a real current sample."""
        await super().async_added_to_hass()
        if self._metric not in (TIRE_PRESSURE, TIRE_TEMPERATURE):
            return
        if (state := await self.async_get_last_state()) is not None:
            attributes = state.attributes
            source = source_entity_id(self._entry, self._position, self._metric)
            value = attributes.get("last_valid_value")
            unit = attributes.get("last_valid_unit")
            timestamp = _tire_timestamp(attributes.get("last_valid_time"))
            converter = (
                PressureConverter
                if self._metric == TIRE_PRESSURE
                else TemperatureConverter
            )
            target = self.native_unit_of_measurement
            if (
                source is not None
                and attributes.get("last_valid_source") == source
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
                and isinstance(unit, str)
                and unit in converter.VALID_UNITS
                and timestamp is not None
            ):
                converted = converter.convert(value, unit, target)
                if math.isfinite(converted):
                    self._last_valid = {
                        "last_valid_value": converted,
                        "last_valid_unit": target,
                        "last_valid_time": timestamp.isoformat(),
                        "last_valid_source": source,
                    }
        # Refresh HA's cached suggested units after profile edits; explicit user
        # preferences remain in the separate public sensor options.
        defaults = self.get_initial_entity_options()
        assert defaults is not None
        er.async_get(self.hass).async_update_entity_options(
            self.entity_id, "sensor.private", defaults["sensor.private"]
        )
        self.async_registry_entry_updated()
        self._capture_last_valid()
        if source := source_entity_id(self._entry, self._position, self._metric):
            self.async_on_remove(
                async_track_state_report_event(
                    self.hass, [source], self._async_on_source_reported
                )
            )

    @callback
    def _async_on_source_reported(self, event: Event[EventStateReportedData]) -> None:
        """Capture identical reports too, without using unrelated channel times."""
        self._capture_last_valid()
        self.async_write_ha_state()

    @callback
    def _capture_last_valid(self) -> None:
        """Retain finite real samples using the source's report/update time."""
        if self._metric not in (TIRE_PRESSURE, TIRE_TEMPERATURE):
            return
        state = self._source_state(self._metric)
        value = self.native_value
        if (
            state is None
            or not isinstance(value, (float, int))
            or not math.isfinite(value)
        ):
            return
        timestamp = state.last_reported or state.last_updated
        if timestamp.utcoffset() is None or timestamp > dt_util.utcnow():
            return
        self._last_valid = {
            "last_valid_value": value,
            "last_valid_unit": self.native_unit_of_measurement,
            "last_valid_time": timestamp.isoformat(),
            "last_valid_source": source_entity_id(
                self._entry, self._position, self._metric
            ),
        }

    @callback
    def async_on_source_state_changed(
        self, event: Event[EventStateChangedData]
    ) -> None:
        """Capture only this channel's real reports, never an outage timestamp."""
        if event.data["entity_id"] == source_entity_id(
            self._entry, self._position, self._metric
        ):
            self._capture_last_valid()
        super().async_on_source_state_changed(event)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose historical native-unit metadata even while unavailable."""
        return self._last_valid

    @property
    def capability_attributes(self) -> dict[str, Any]:
        """Expose current mapping and retain metadata even while unavailable."""
        attributes = dict(super().capability_attributes or {})
        # HA 2026.10 drops extra_state_attributes for unavailable entities.
        # Its capability-attribute hook is still included; keep the mirror
        # unavailable and publish only historical metadata through that hook.
        if not self.available:
            attributes.update(self._last_valid)
        attributes["source_entity_id"] = source_entity_id(
            self._entry, self._position, self._metric
        )
        return attributes

    @property
    def native_value(self) -> float | str | None:
        """Return the source reading converted to the RV profile unit."""
        state = self._source_state(self._metric)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        if self._metric == "battery" and is_boolean_battery_source(
            self._entry, self._position
        ):
            return state.state if state.state in ("on", "off") else None
        try:
            value = float(state.state)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        unit = state.attributes.get("unit_of_measurement")
        system = self._entry.runtime_data.measurement_system
        if self._metric == "pressure":
            normalized = pressure_in_profile_units(value, unit, system)
        elif self._metric == "temperature":
            normalized = temperature_in_profile_units(value, unit, system)
        else:
            normalized = value
        return (
            normalized if normalized is not None and math.isfinite(normalized) else None
        )

    @property
    def available(self) -> bool:
        """Return whether the configured source has a usable reading."""
        return self.native_value is not None

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the RV profile unit for pressure and temperature."""
        metric = self._entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
        if self._metric == "pressure":
            return "kPa" if metric else "psi"
        if self._metric == "temperature":
            return "°C" if metric else "°F"
        if is_boolean_battery_source(self._entry, self._position):
            return None
        return self._source_attributes(self._metric).get("unit_of_measurement")

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Display pressure and temperature in the RV profile unit."""
        if self._metric in ("pressure", "temperature"):
            return self.native_unit_of_measurement
        return None

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Forward the configured source device class."""
        if self._metric == "battery" and is_boolean_battery_source(
            self._entry, self._position
        ):
            return None
        value = self._source_attributes(self._metric).get("device_class")
        return None if value is None else SensorDeviceClass(value)

    @property
    def state_class(self) -> SensorStateClass | None:
        """Forward the configured source state class."""
        if self._metric == "battery" and is_boolean_battery_source(
            self._entry, self._position
        ):
            return None
        value = self._source_attributes(self._metric).get("state_class")
        return None if value is None else SensorStateClass(value)


class HavrvTireMonitorSensor(SensorEntity):
    """Analyze comparable tire readings on an axle or across the whole RV."""

    entity_description: SensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        entry: HavrvConfigEntry,
        group: TireMonitorGroup,
        metric: str,
        analysis: str,
    ) -> None:
        """Initialize a spread or relative-outlier sensor."""
        self._entry = entry
        self._group = group
        self._metric = metric
        self._analysis = analysis
        self._history = TireMonitorHistory()
        metric_name = "pressure" if metric == TIRE_PRESSURE else "temperature"
        if analysis == "spread":
            name = f"{group.name} {metric_name} spread"
            icon = "mdi:chart-bell-curve-cumulative"
            # A temperature spread is a delta, not an absolute temperature.
            device_class = (
                SensorDeviceClass.PRESSURE if metric == TIRE_PRESSURE else None
            )
            state_class = SensorStateClass.MEASUREMENT
        else:
            name = f"{group.name} {metric_name} outlier tire"
            icon = "mdi:tire"
            device_class = None
            state_class = None
        self.entity_description = SensorEntityDescription(
            key=f"tire_monitor_{metric}_{analysis}",
            name=name,
            translation_key=f"tire_monitor_{metric}_{analysis}",
            icon=icon,
            device_class=device_class,
            state_class=state_class,
            suggested_display_precision=1 if analysis == "spread" else None,
        )
        self._attr_translation_placeholders = {"group": group.name}
        self._attr_unique_id = (
            f"{entry.entry_id}_tire_monitor_{group.key}_{metric}_{analysis}"
        )
        device_id = entry.runtime_data.device_id
        if device_id is None:
            raise RuntimeError("RV device must be registered before tire monitor setup")
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_tire_monitor")},
            "name": "All Tire Monitor",
            "via_device_id": device_id,
        }

    @property
    def _source_entity_ids(self) -> list[str]:
        """Return source entities used by this comparison group."""
        return list(
            dict.fromkeys(
                entity_id
                for position in self._group.positions
                if (entity_id := source_entity_id(self._entry, position, self._metric))
                is not None
            )
        )

    @callback
    def async_on_source_state_changed(
        self, event: Event[EventStateChangedData]
    ) -> None:
        """Record changed readings and recalculate the comparison."""
        entity_id = event.data["entity_id"]
        now = dt_util.utcnow()
        readings = dict(
            (position.key, value)
            for position, value in tire_monitor_readings(
                self.hass, self._entry, self._group, self._metric
            )
        )
        for position in self._group.positions:
            if (
                source_entity_id(self._entry, position, self._metric) == entity_id
                and position.key in readings
            ):
                self._history.record(position, now, readings[position.key])
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Seed histories from current readings and subscribe to source changes."""
        await super().async_added_to_hass()
        now = dt_util.utcnow()
        for position, value in tire_monitor_readings(
            self.hass, self._entry, self._group, self._metric
        ):
            self._history.record(position, now, value)
        if self._source_entity_ids:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass,
                    self._source_entity_ids,
                    self.async_on_source_state_changed,
                )
            )

    @property
    def _minimum_readings(self) -> int:
        """Return the minimum number of current peer readings."""
        return 2

    @property
    def _readings(self) -> list[tuple[TirePosition, float]]:
        """Return currently usable normalized readings."""
        return tire_monitor_readings(self.hass, self._entry, self._group, self._metric)

    @property
    def available(self) -> bool:
        """Require enough comparable readings and prior history if needed."""
        readings = self._readings
        if len(readings) < self._minimum_readings:
            return False
        return self._analysis == "spread" or self._history.can_analyze(
            readings, dt_util.utcnow()
        )

    @property
    def native_value(self) -> float | str | None:
        """Return a spread value or the unique tire identified as an outlier."""
        if not self.available:
            return None
        if self._analysis == "spread":
            return tire_monitor_spread(
                self.hass, self._entry, self._group, self._metric
            )
        return self._history.outlier(self._readings, dt_util.utcnow())

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the RV profile unit for a numeric spread."""
        if self._analysis != "spread":
            return None
        metric = self._entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
        if self._metric == TIRE_PRESSURE:
            return "kPa" if metric else "psi"
        return "°C" if metric else "°F"

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Keep spreads in the RV profile's unit instead of HA's display unit."""
        if self._analysis == "spread":
            return self.native_unit_of_measurement
        return None

    @property
    def extra_state_attributes(self) -> dict[str, int | str]:
        """Describe the usable and expected readings in this comparison."""
        attributes = {
            "valid_readings": len(self._readings),
            "compared_tires": len(self._group.positions),
            "minimum_readings": self._minimum_readings,
            "analysis": (
                "maximum minus minimum"
                if self._analysis == "spread"
                else "modified z-score greater than 3.5 against each tire's 12-hour "
                "median absolute deviation baseline"
            ),
        }
        if self._analysis == "outlier":
            attributes["minimum_history_readings"] = 3
            attributes["history_window_hours"] = 12
        return attributes


def _tank_capacity_unit(entry: HavrvConfigEntry) -> str:
    """Return the profile's tank capacity unit."""
    metric = entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
    return "L" if metric else "gal"


def _tank_device_info(entry: HavrvConfigEntry, tank: str, tank_name: str) -> DeviceInfo:
    """Return stable device information for a tank."""
    parent_device_id = entry.runtime_data.device_id
    if parent_device_id is None:
        raise RuntimeError("RV device must be registered before platform setup")
    return {
        "identifiers": {(DOMAIN, f"{entry.entry_id}_tank_{tank}")},
        "name": tank_name,
        "via_device_id": parent_device_id,
    }


def _tank_entities(entry: HavrvConfigEntry) -> list[Entity]:
    """Create tank devices from configured capacities and mapped level sources."""
    mappings = entry.options.get(CONF_TANK_ENTITY_MAPPINGS, {})
    entities: list[Entity] = []
    active_tanks = defined_tanks(entry.data, mappings)
    for tank in TANK_TYPES:
        if tank not in active_tanks:
            continue
        name, capacity_key = TANK_DEFINITIONS[tank]
        capacity = entry.data.get(capacity_key)
        if capacity is not None:
            entities.append(
                HavrvTankCapacitySensor(entry, tank, name, capacity_key, capacity)
            )
        source_entity_id = mappings.get(tank)
        entities.append(HavrvTankLevelSensor(entry, tank, name, source_entity_id))

        def derived(key: str, translation_key: str) -> SensorEntityDescription:
            return SensorEntityDescription(
                key=key,
                name=key.replace("_", " ").capitalize(),
                translation_key=translation_key,
            )

        args = (entry, tank, name, capacity_key, source_entity_id)
        entities.append(
            HavrvTankPercentageSensor(*args, derived("percentage", "tank_percentage"))
        )
        thresholds = entry.options.get(CONF_TANK_THRESHOLDS, {}).get(tank)
        warning, problem = (
            (thresholds[TANK_WARNING], thresholds[TANK_PROBLEM])
            if thresholds is not None
            else DEFAULT_TANK_THRESHOLDS[tank]
        )
        entities.append(
            HavrvTankStatusSensor(
                *args, derived("status", "tank_status"), warning, problem
            )
        )
        history_key = "last_filled" if tank == TANK_FRESH_WATER else "last_emptied"
        entities.append(
            HavrvTankHistorySensor(*args, derived(history_key, f"tank_{history_key}"))
        )
    return entities


def _profile_sensors(entry: HavrvConfigEntry) -> list[HavrvProfileSensor]:
    """Create sensors for configured RV profile fields."""
    profile_data = entry.data
    sensors: list[HavrvProfileSensor] = []
    for description in _PROFILE_SENSOR_DESCRIPTIONS:
        value = profile_data.get(description.key)
        if description.key == CONF_MEASUREMENT_SYSTEM:
            value = entry.runtime_data.measurement_system
        elif description.key == CONF_TAG_AXLE_PRESENT:
            value = "Yes" if profile_data.get(CONF_TAG_AXLE_PRESENT, False) else "No"
        if value is not None:
            sensors.append(HavrvProfileSensor(entry, description, value))
    return sensors


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HavrvConfigEntry,
    async_add_entities: Callable[[list[Entity]], None],
) -> None:
    """Set up mapped sensor entities."""
    history = ChassisHistory(hass, entry)
    await history.async_setup()
    if history.sources:
        entry.runtime_data.chassis_history = history
        async_add_entities(
            [
                HavrvChassisSensor(entry, history, metric, period)
                for metric, period in chassis_entity_keys(history.sources)
            ]
        )
    async_add_source_entities(entry, "sensor", HavrvSensor, async_add_entities)
    async_add_entities(list(_profile_sensors(entry)))
    async_add_entities(_tank_entities(entry))
    async_add_entities(list(powertrain_sensors(hass, entry)))
    async_add_entities(
        [
            HavrvTravelSensor(entry, metric)
            for metric in ("altitude", "speed", "direction")
            if entry.options.get(CONF_OPERATIONS_SOURCES, {}).get(metric)
        ]
    )
    power_entities: list[Entity] = []
    for source in power_sources(entry.data):
        settings = power_settings(entry, source)
        power_entities.extend(
            HavrvPowerSensor(entry, source, metric)
            for metric in power_numeric_metrics(source, settings)
            if settings.get(metric) is not None
        )
        power_entities.extend(
            HavrvPowerSpecificationSensor(entry, source, metric, settings[metric])
            for metric in ("location", "nominal_voltage", "nominal_capacity")
            if settings.get(metric) is not None
        )
    async_add_entities(power_entities)
    async_add_entities(
        [
            HavrvTireSensor(entry, position, metric)
            for position in tire_positions(entry.data)
            for metric in ("pressure", "temperature", "battery")
        ]
    )
    async_add_entities(
        [
            TireAdjustedSensor(entry, position, key)
            for position in tire_positions(entry.data)
            for key in ("adjusted_target", "adjusted_deviation")
        ]
    )
    async_add_entities(
        [
            HavrvTireLastReceivedSensor(entry, position)
            for position in tire_positions(entry.data)
            if source_entity_id(entry, position, TIRE_LAST_RECEIVED) is not None
        ]
    )
    async_add_entities(
        [
            HavrvTireMonitorSensor(entry, group, metric, analysis)
            for metric in (TIRE_PRESSURE, TIRE_TEMPERATURE)
            for group in tire_monitor_groups(dict(entry.data), metric)
            for analysis in ("spread", "outlier")
        ]
    )
