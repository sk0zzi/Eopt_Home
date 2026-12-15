"""Helper functions for the Eopt Home integration."""

from __future__ import annotations

import inspect
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from sensio_lib import SensioEnvironment

from .const import CONF_PROJECT_NAME, DOMAIN


def get_environment(use_ha_pilot: bool) -> SensioEnvironment:
    """Return the SensioEnvironment based on the user's choice."""
    return SensioEnvironment.HA_PILOT if use_ha_pilot else SensioEnvironment.UNITY


def supports_via_device_id() -> bool:
    """Return True if this Home Assistant version supports DeviceInfo.via_device_id."""
    if hasattr(DeviceInfo, "as_dict"):
        return True
    if "via_device_id" in getattr(DeviceInfo, "__optional_keys__", ()):
        return True
    try:
        return (
            "via_device_id"
            in inspect.signature(dr.DeviceRegistry.async_get_or_create).parameters
        )
    except (TypeError, ValueError):
        return False


def device_info_kwargs(info: DeviceInfo) -> dict[str, Any]:
    """Return DeviceInfo as a plain dict without deprecated unpacking."""
    if hasattr(info, "as_dict"):
        return info.as_dict()
    return dict(info)


def device_info(
    entry: ConfigEntry,
    zone_id: str | None = None,
    zone_name: str | None = None,
    *,
    via_device_id: str | None = None,
) -> DeviceInfo:
    """Return DeviceInfo for the controller or a specific Sensio zone."""
    controller = (DOMAIN, entry.entry_id)
    if not zone_id or not zone_name:
        return DeviceInfo(
            identifiers={controller},
            name=f"Eopt Home ({entry.data.get(CONF_PROJECT_NAME, 'Hub')})",
            manufacturer="Eopt Home",
            model="Sensio Controller",
        )

    kwargs: dict[str, Any] = {
        "identifiers": {(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
        "name": zone_name,
        "manufacturer": "Eopt Home",
        "model": "Zone",
    }
    if supports_via_device_id():
        if via_device_id is not None:
            kwargs["via_device_id"] = via_device_id
    else:
        kwargs["via_device"] = controller

    return DeviceInfo(**kwargs)
