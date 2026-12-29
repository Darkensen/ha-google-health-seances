"""Config flow: nothing to enter, the Google Health sign-in is reused."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN
from .coordinator import async_get_api


class ExerciseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for confirmation, then create the entry."""
        if async_get_api(self.hass) is None:
            return self.async_abort(reason="google_health_not_loaded")
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Séances de sport", data={})
