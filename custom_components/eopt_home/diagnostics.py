"""Diagnostics support for Eopt Home."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from sensio_lib import Hub

from .const import (
    CONF_HUB_IP,
    CONF_PASSWORD,
    CONF_PROJECT_ID,
    CONF_USERNAME,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)

TO_REDACT = {
    CONF_HUB_IP,
    CONF_PASSWORD,
    CONF_PROJECT_ID,
    CONF_USERNAME,
    "ip",
    "mac",
    "serial",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.unique_id}")
    functions_data = await store.async_load()

    hub_info: dict[str, Any] | None = None
    entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if entry_data is not None and (hub := entry_data.get("hub")) is not None:
        hub_info = _serialize_hub(hub)

    return {
        "entry": {
            "version": entry.version,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "hub": hub_info,
        "functions_data": functions_data,
    }


def _serialize_hub(hub: Hub) -> dict[str, Any]:
    """Serialize live hub identity, zones, and parsed devices."""
    identity = (
        async_redact_data(asdict(hub.hub_identity), TO_REDACT)
        if hub.hub_identity is not None
        else None
    )
    return {
        "identity": identity,
        "zones": hub.get_zones(),
        "devices": {
            "lights": [
                {
                    "unique_id": light.unique_id,
                    "name": light.name,
                    "zone_id": light.zone_id,
                    "zone_name": light.zone_name,
                    "state": light.state.value,
                }
                for light in hub.get_lights()
            ],
            "switches": [
                {
                    "unique_id": switch.unique_id,
                    "name": switch.name,
                    "zone_id": switch.zone_id,
                    "zone_name": switch.zone_name,
                    "state": switch.state.value,
                }
                for switch in hub.get_switches()
            ],
            "dimmers": [
                {
                    "unique_id": dimmer.unique_id,
                    "name": dimmer.name,
                    "zone_id": dimmer.zone_id,
                    "zone_name": dimmer.zone_name,
                    "state": dimmer.state.value,
                    "brightness": dimmer.brightness,
                }
                for dimmer in hub.get_dimmers()
            ],
            "thermostats": [
                {
                    "unique_id": thermostat.unique_id,
                    "name": thermostat.name,
                    "zone_id": thermostat.zone_id,
                    "zone_name": thermostat.zone_name,
                    "state": thermostat.state.value,
                    "current_temperature": thermostat.current_temperature,
                    "target_temperature": thermostat.target_temperature,
                    "local_offset": thermostat.local_offset,
                    "effective_target_temperature": thermostat.effective_target_temperature,
                    "in_error_mode": thermostat.in_error_mode,
                    "last_hour_heating": thermostat.last_hour_heating,
                    "has_humidity": thermostat.has_humidity,
                    "humidity": thermostat.humidity,
                }
                for thermostat in hub.get_thermostats()
            ],
            "sensors": [
                {
                    "unique_id": sensor.unique_id,
                    "name": sensor.name,
                    "kind": sensor.kind.value,
                    "unit": sensor.unit,
                    "zone_id": sensor.zone_id,
                    "zone_name": sensor.zone_name,
                    "state": sensor.state.value,
                    "value": sensor.value,
                }
                for sensor in hub.get_sensors()
            ],
            "scenes": [
                {
                    "unique_id": scene.unique_id,
                    "name": scene.name,
                    "zone_id": scene.zone_id,
                    "zone_name": scene.zone_name,
                }
                for scene in hub.get_scenes()
            ],
        },
    }
