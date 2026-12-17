"""Per-tire temperature-model recalibration buttons."""

from collections.abc import Callable

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity

from . import HavrvConfigEntry
from .tire import tire_positions
from .tire_target import TireRecalibrateButton

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HavrvConfigEntry,
    async_add_entities: Callable[[list[Entity]], None],
) -> None:
    """Expose one recalibration action on each configured tire device."""
    async_add_entities(
        [
            TireRecalibrateButton(entry, position)
            for position in tire_positions(entry.data)
        ]
    )
