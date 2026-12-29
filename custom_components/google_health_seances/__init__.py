"""Exercise sessions from Google Health, using the built-in integration's sign-in."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import ExerciseConfigEntry, ExerciseCoordinator, RuntimeData
from .health import HealthCoordinator

_PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ExerciseConfigEntry) -> bool:
    """Set up the integration from a config entry."""
    coordinator = ExerciseCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    health = HealthCoordinator(hass, entry)
    # Not a reason to hold back the sessions, it is tried again every hour.
    await health.async_refresh()
    entry.runtime_data = RuntimeData(coordinator, health)
    await hass.config_entries.async_forward_entry_setups(entry, _PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ExerciseConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, _PLATFORMS)
