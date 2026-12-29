"""Config flow: nothing to enter, the Google Health sign-in is reused."""

from typing import Any

import probatio
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import DAYS, DOMAIN
from .coordinator import ExerciseConfigEntry, async_get_api

_MINUTES = NumberSelector(
    NumberSelectorConfig(
        min=0,
        max=120,
        step=1,
        unit_of_measurement="min",
        mode=NumberSelectorMode.BOX,
    )
)
OPTIONS_SCHEMA = probatio.Schema(
    {probatio.Required(day, default=0): _MINUTES for day in DAYS}
)


class ExerciseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ExerciseConfigEntry,
    ) -> OptionsFlowWithReload:
        """Return the options flow."""
        return ExerciseOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for confirmation, then create the entry."""
        if async_get_api(self.hass) is None:
            return self.async_abort(reason="google_health_not_loaded")
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Séances de sport", data={})


class ExerciseOptionsFlow(OptionsFlowWithReload):
    """Set the goal of each day."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the form, then save the goals."""
        if user_input is not None:
            return self.async_create_entry(
                data={day: int(minutes) for day, minutes in user_input.items()}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
