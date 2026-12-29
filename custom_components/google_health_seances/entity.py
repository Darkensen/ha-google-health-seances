"""Base entity for Google Health exercise sessions."""

from collections.abc import Iterable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ExerciseConfigEntry, ExerciseCoordinator


@callback
def async_remove_goal_entities(
    hass: HomeAssistant,
    entry: ExerciseConfigEntry,
    platform: str,
    descriptions: Iterable[EntityDescription],
) -> None:
    """Remove the goal entities once every goal was set to zero."""
    registry = er.async_get(hass)
    for description in descriptions:
        if entity_id := registry.async_get_entity_id(
            platform, DOMAIN, f"{entry.entry_id}_{description.key}"
        ):
            registry.async_remove(entity_id)


class ExerciseEntity(CoordinatorEntity[ExerciseCoordinator]):
    """Base class for the entities."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ExerciseCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, entry_id)},
            name="Séances de sport",
        )
