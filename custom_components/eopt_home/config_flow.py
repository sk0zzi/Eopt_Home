"""Config flow for Eopt Home integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from sensio_lib import (
    Hub,
    SensioApi,
    SensioAuthenticationError,
    SensioConnectionError,
    SensioException,
)

from .const import (
    CONF_ENABLE_POWER_REPORTING,
    CONF_HUB_IP,
    CONF_PASSWORD,
    CONF_PROJECT_ID,
    CONF_PROJECT_NAME,
    CONF_USE_HA_PILOT,
    CONF_USERNAME,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .helpers import get_environment

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HUB_IP): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_USE_HA_PILOT, default=False): bool,
        vol.Optional(CONF_ENABLE_POWER_REPORTING, default=True): bool,
    }
)


class EoptHomeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Eopt Home."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._user_input: dict[str, Any] = {}
        self._projects: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Get the options flow for this handler."""
        return EoptHomeOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step — collect hub IP, credentials, and projects."""
        errors: dict[str, str] = {}

        if user_input is not None:
            hub_ip = user_input[CONF_HUB_IP]
            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]
            use_ha_pilot = user_input.get(CONF_USE_HA_PILOT, False)
            environment = get_environment(use_ha_pilot)

            try:
                async with SensioApi(username, password, environment) as api:
                    projects = await api.login()
            except SensioAuthenticationError:
                errors["base"] = "invalid_auth"
            except (SensioConnectionError, SensioException):
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception during config flow")
                errors["base"] = "unknown"
            else:
                if not projects:
                    errors["base"] = "no_projects"
                else:
                    try:
                        await Hub(hub_ip).validate_connection()
                    except SensioConnectionError:
                        errors["base"] = "invalid_hub"
                    except Exception:
                        _LOGGER.exception("Unexpected exception validating hub")
                        errors["base"] = "unknown"
                    else:
                        self._user_input = dict(user_input)
                        self._projects = dict(projects)
                        return await self.async_step_project()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_project(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose which Sensio project belongs to this hub."""
        if not self._projects or not self._user_input:
            return await self.async_step_user()

        errors: dict[str, str] = {}
        project_names = list(self._projects)

        if user_input is not None:
            data = self._user_input
            hub_ip = data[CONF_HUB_IP]
            username = data[CONF_USERNAME]
            password = data[CONF_PASSWORD]
            use_ha_pilot = data.get(CONF_USE_HA_PILOT, False)
            enable_power_reporting = data.get(CONF_ENABLE_POWER_REPORTING, True)
            environment = get_environment(use_ha_pilot)

            project_name = user_input[CONF_PROJECT_NAME]
            project_id = self._projects[project_name]
            unique_id = f"{hub_ip}_{project_id}"

            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()

            try:
                async with SensioApi(username, password, environment) as api:
                    await api.login()
                    functions_data = await api.get_devices(project_id)
            except SensioAuthenticationError:
                errors["base"] = "invalid_auth"
            except (SensioConnectionError, SensioException):
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception fetching project devices")
                errors["base"] = "unknown"
            else:
                store = Store(
                    self.hass,
                    STORAGE_VERSION,
                    f"{STORAGE_KEY}_{unique_id}",
                )
                await store.async_save(functions_data)

                return self.async_create_entry(
                    title=f"Eopt Home ({project_name})",
                    data={
                        CONF_HUB_IP: hub_ip,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_PROJECT_ID: project_id,
                        CONF_PROJECT_NAME: project_name,
                        CONF_USE_HA_PILOT: use_ha_pilot,
                        CONF_ENABLE_POWER_REPORTING: enable_power_reporting,
                    },
                    options={
                        CONF_ENABLE_POWER_REPORTING: enable_power_reporting,
                    },
                )

        return self.async_show_form(
            step_id="project",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROJECT_NAME, default=project_names[0]): vol.In(
                        project_names
                    )
                }
            ),
            errors=errors,
        )


class EoptHomeOptionsFlow(OptionsFlow):
    """Handle options flow for Eopt Home."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage Eopt Home options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_enable_power = self.config_entry.options.get(
            CONF_ENABLE_POWER_REPORTING,
            self.config_entry.data.get(CONF_ENABLE_POWER_REPORTING, True),
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_ENABLE_POWER_REPORTING,
                        default=current_enable_power,
                    ): bool,
                }
            ),
        )

