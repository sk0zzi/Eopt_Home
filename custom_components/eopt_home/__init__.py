"""The Eopt Home integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from sensio_lib import (
    Hub,
    SensioApi,
    SensioAuthenticationError,
    SensioConnectionError,
    SensioException,
)

from .const import (
    CONF_HUB_IP,
    CONF_PASSWORD,
    CONF_PROJECT_ID,
    CONF_USE_HA_PILOT,
    CONF_USERNAME,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .helpers import device_info, device_info_kwargs, get_environment

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the integration's services (eopt_home.set_mode_temperature)."""
    from .climate import async_setup_services

    async_setup_services(hass)
    return True


PLATFORMS: list[str] = [
    "light",
    "scene",
    "button",
    "climate",
    "sensor",
    "switch",
    "event",
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eopt Home from a config entry."""
    hub_ip = entry.data[CONF_HUB_IP]

    store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.unique_id}")
    functions_data = await store.async_load()

    if functions_data is None:
        # No cached data — fetch from cloud (first boot or cache cleared)
        _LOGGER.info("No cached device data, fetching from Sensio cloud")
        functions_data = await _fetch_from_cloud(entry)
        await store.async_save(functions_data)

    hub = Hub(hub_ip)

    try:
        await hub.connect(functions_data)
    except SensioConnectionError as err:
        await hub.close()
        _LOGGER.error("Cannot connect to Eopt Home hub at %s: %s", hub_ip, err)
        raise ConfigEntryNotReady(
            f"Cannot connect to hub at {hub_ip}"
        ) from err
    except Exception as err:
        await hub.close()
        _LOGGER.exception("Unexpected error setting up Eopt Home")
        raise ConfigEntryNotReady(
            f"Unexpected error setting up hub at {hub_ip}"
        ) from err

    device_registry = dr.async_get(hass)
    controller_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        **device_info_kwargs(device_info(entry)),
    )

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "hub": hub,
        "entity_map": {},  # Device -> primary Entity
        "sensor_entities": {},  # Thermostat -> list of sensor entities
        "controller_device_id": controller_device.id,
        "input_handler": None,
    }

    def _on_state_change(device):
        """Forward library state changes to HA entities."""
        entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        if entry_data is None:
            return
        entity = entry_data["entity_map"].get(device)
        if entity is not None:
            entity.schedule_update_ha_state()
        for sensor_entity in entry_data["sensor_entities"].get(device, ()):
            sensor_entity.schedule_update_ha_state()

    def _on_input_event(input_event):
        """Forward library type-11 input events to the event platform."""
        entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        if entry_data is None:
            return
        handler = entry_data.get("input_handler")
        if handler is not None:
            handler(input_event)

    hub.set_state_callback(_on_state_change)
    if (set_input_callback := getattr(hub, "set_input_callback", None)) is not None:
        set_input_callback(_on_input_event)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    try:
        await hub.query_state()
    except SensioException as err:
        _LOGGER.warning("Failed to query initial device states from hub: %s", err)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Eopt Home config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        hub: Hub = data["hub"]
        await hub.close()

    return unload_ok


async def _fetch_from_cloud(entry: ConfigEntry) -> dict:
    """Fetch device data from the Sensio cloud API."""
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    project_id = entry.data[CONF_PROJECT_ID]
    environment = get_environment(entry.data.get(CONF_USE_HA_PILOT, False))

    try:
        async with SensioApi(username, password, environment) as api:
            await api.login()
            data = await api.get_devices(project_id)
            _LOGGER.debug("Retrieved %s devices from Sensio cloud", len(data))
            return data
    except SensioAuthenticationError as err:
        raise ConfigEntryNotReady(
            f"Cloud authentication failed: {err}"
        ) from err
    except SensioConnectionError as err:
        raise ConfigEntryNotReady(
            f"Cannot reach Sensio cloud: {err}"
        ) from err


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate old config entries to the current version.

    v1 -> v2: Add use_ha_pilot flag (defaults to False for backwards
    compatibility — existing installs use the Unity environment).
    """
    if config_entry.version == 1:
        _LOGGER.debug("Migrating config entry %s from version 1 to 2", config_entry.entry_id)
        new_data = {**config_entry.data, CONF_USE_HA_PILOT: False}
        hass.config_entries.async_update_entry(config_entry, data=new_data, version=2)
        _LOGGER.info("Migration of config entry %s to version 2 successful", config_entry.entry_id)

    return True

