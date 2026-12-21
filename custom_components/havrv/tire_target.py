"""Device-local tire reference controls and temperature-adjusted readings."""

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN, UNIT_SYSTEM_METRIC
from .tire import HavrvTireEntity, TirePosition
from .tire_calibration import TireCalibrations

if TYPE_CHECKING:
    from . import HavrvConfigEntry


class TireTargetEntity(HavrvTireEntity):
    """Subscribe to one shared controller instead of duplicating source history."""

    _attr_should_poll = False

    def __init__(
        self, entry: HavrvConfigEntry, position: TirePosition, key: str
    ) -> None:
        """Associate the control or reading with its stable tire device."""
        super().__init__(entry, position)
        controller = entry.runtime_data.tire_calibrations
        assert controller is not None
        self.controller: TireCalibrations = controller
        self._key = key
        self._metric = entry.runtime_data.measurement_system == UNIT_SYSTEM_METRIC
        self._attr_unique_id = f"{entry.entry_id}_tire_{position.key}_{key}"
        self._attr_translation_key = f"tire_{key}"

    async def async_added_to_hass(self) -> None:
        """Subscribe to inputs, expiration, fit and recalibration changes."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.controller.signal, self.async_write_ha_state
            )
        )

    @property
    def _source_entity_ids(self) -> list[str]:
        """Let the controller own subscriptions for all target entities."""
        return []

    @property
    def available(self) -> bool:
        """Do not present a partially restored calibration as successful."""
        return self.controller.error is None


class TireReferenceNumber(TireTargetEntity, NumberEntity):
    """Persist desired pressure/temperature independently of the learned model."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 0.1

    def __init__(
        self, entry: HavrvConfigEntry, position: TirePosition, metric: str
    ) -> None:
        """Expose profile-unit inputs without guessing the desired inflation."""
        super().__init__(entry, position, f"reference_{metric}")
        self._reference_metric = metric
        pressure = metric == "pressure"
        self._attr_device_class = (
            NumberDeviceClass.PRESSURE if pressure else NumberDeviceClass.TEMPERATURE
        )
        self._attr_native_unit_of_measurement = (
            ("kPa" if self._metric else "psi")
            if pressure
            else ("°C" if self._metric else "°F")
        )
        self._attr_native_min_value = (
            0.1 if pressure else (-100 if self._metric else -148)
        )
        self._attr_native_max_value = (
            (10000 if self._metric else 10000 / 6.894757293168)
            if pressure
            else (200 if self._metric else 392)
        )

    async def async_added_to_hass(self) -> None:
        """Respect explicit number temperature overrides over the profile default."""
        await super().async_added_to_hass()
        if self._reference_metric != "temperature":
            return
        assert self.registry_entry is not None
        options: Mapping[str, Any] = self.registry_entry.options.get("number", {})
        current = options.get("unit_of_measurement")
        if current is None or current == options.get("havrv_profile_unit"):
            er.async_get(self.hass).async_update_entity_options(
                self.entity_id,
                "number",
                {
                    **options,
                    "unit_of_measurement": self.native_unit_of_measurement,
                    "havrv_profile_unit": self.native_unit_of_measurement,
                },
            )
            self.async_registry_entry_updated()

    @property
    def native_value(self) -> float | None:
        """Convert the stored canonical reference, including after profile changes."""
        model = self.controller.models[self._position.key]
        value: float | None = getattr(model, self._reference_metric)
        if value is None:
            return None
        if self._reference_metric == "pressure":
            return value if self._metric else value / 6.894757293168
        celsius = value - 273.15
        return celsius if self._metric else celsius * 9 / 5 + 32

    async def async_set_native_value(self, value: float) -> None:
        """Validate native input before saving and publishing a new reference."""
        if not math.isfinite(value) or not (
            self.native_min_value <= value <= self.native_max_value
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_numeric_setting"
            )
        canonical = (
            (value if self._metric else value * 6.894757293168)
            if self._reference_metric == "pressure"
            else (value if self._metric else (value - 32) * 5 / 9) + 273.15
        )
        await self.controller.async_set_reference(
            self._position.key, self._reference_metric, canonical
        )


class TireAdjustedSensor(TireTargetEntity, SensorEntity):
    """Expose the adjusted target and actual-minus-target pressure deviation."""

    _attr_device_class = SensorDeviceClass.PRESSURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(
        self, entry: HavrvConfigEntry, position: TirePosition, key: str
    ) -> None:
        """Keep pressure differences in pressure units, never percentages."""
        super().__init__(entry, position, key)
        self._attr_native_unit_of_measurement = "kPa" if self._metric else "psi"
        self._attr_suggested_unit_of_measurement = self.native_unit_of_measurement

    @property
    def available(self) -> bool:
        """Never reuse an unavailable or stale source as a current reading."""
        return super().available and self.native_value is not None

    @property
    def native_value(self) -> float | None:
        """Calculate a signed deviation without changing existing alarm semantics."""
        states = self.controller.states()
        now = dt_util.utcnow().timestamp()
        temperature = self.controller.read_value(
            self._position.key, "temperature", states, now
        )
        if temperature is None:
            return None
        model = self.controller.models[self._position.key]
        target = model.target(temperature[0])
        if target is None:
            return None
        if self._key == "adjusted_target":
            return target if self._metric else target / 6.894757293168
        pair = self.controller.read_pair(self._position.key, states, now)
        if pair is None:
            return None
        value = pair[0] - target
        return value if self._metric else value / 6.894757293168

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Make prior-versus-learned behavior visible on each reading."""
        model = self.controller.models[self._position.key]
        return {
            "calibration_model": (
                "learned" if model.reason == "learned" else "ideal_gas_prior"
            ),
            "learning_status": self.controller.gate.reason,
            "fit_reason": model.reason,
        }

    @property
    def capability_attributes(self) -> dict[str, Any]:
        """Retain the live failure reason even when HA drops unavailable extras."""
        return {
            **(super().capability_attributes or {}),
            **self.extra_state_attributes,
            "availability_reason": self.controller.availability_reason(
                self._position.key,
                self.controller.states(),
                dt_util.utcnow().timestamp(),
                deviation=self._key == "adjusted_deviation",
            ),
        }


class TireRecalibrateButton(TireTargetEntity, ButtonEntity):
    """Rebuild one tire's calibration from eligible history, retaining its inputs."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: HavrvConfigEntry, position: TirePosition) -> None:
        """Create a stable button on the tire, not the main RV device."""
        super().__init__(entry, position, "recalibrate")

    async def async_press(self) -> None:
        """Reset the internal coefficient and re-evaluate stationary history."""
        await self.controller.async_recalibrate(self._position.key)
