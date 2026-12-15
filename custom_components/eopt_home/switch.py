"""Non-lighting output switches for Eopt Home."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from sensio_lib import Hub

from .const import DOMAIN
from .helpers import device_info

if TYPE_CHECKING:
    from sensio_lib import Relay


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches for outputs discovered by the Sensio library."""
    data = hass.data[DOMAIN][entry.entry_id]
    hub: Hub = data["hub"]
    get_switches = getattr(hub, "get_switches", None)
    if get_switches is None:
        # sensio_lib 1.6.2 does not yet expose these outputs.
        return
    controller_device_id = data.get("controller_device_id")
    async_add_entities(
        [
            SensioSwitchEntity(
                relay,
                entry,
                data["entity_map"],
                via_device_id=controller_device_id,
            )
            for relay in get_switches()
        ]
    )


class SensioSwitchEntity(SwitchEntity):
    """Switch backed by an X1 relay with confirmed on/off state."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        relay: Relay,
        entry: ConfigEntry,
        entity_map: dict,
        *,
        via_device_id: str | None = None,
    ) -> None:
        """Initialize and associate the switch with its Sensio zone."""
        self._relay = relay
        self._entity_map = entity_map
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_{relay.unique_id}"
        self._attr_name = relay.name
        self._attr_device_info = device_info(
            entry, relay.zone_id, relay.zone_name, via_device_id=via_device_id
        )

    async def async_added_to_hass(self) -> None:
        """Register the entity for state updates from the hub."""
        self._entity_map[self._relay] = self

    async def async_will_remove_from_hass(self) -> None:
        """Unregister the entity from hub state updates."""
        self._entity_map.pop(self._relay, None)

    @property
    def is_on(self) -> bool | None:
        """Return the last confirmed state, or None before feedback arrives."""
        return self._relay.is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the output."""
        await self._relay.turn_on()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the output."""
        await self._relay.turn_off()
