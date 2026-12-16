"""Event platform for Eopt Home push-button inputs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .helpers import device_info

if TYPE_CHECKING:
    from sensio_lib import InputEvent

EVENT_TYPES: list[str] = [
    "short_down",
    "short_up",
    "hold_up_start",
    "hold_up_stop",
    "hold_down_start",
    "hold_down_stop",
]


def _input_unique_id(entry: ConfigEntry, input_name: str) -> str:
    """Build a stable unique_id keyed by internal input name."""
    return f"{DOMAIN}_{entry.entry_id}_input_{input_name}"


def _format_input_display_name(input_name: str) -> str:
    """Format an internal Sensio IN_* name for display in Home Assistant."""
    stripped = input_name.removeprefix("IN_").replace("_", " ").strip()
    return stripped or input_name


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up dynamic event entities for Sensio type-11 push-button inputs."""
    data = hass.data[DOMAIN][entry.entry_id]
    hub = data["hub"]
    if getattr(hub, "set_input_callback", None) is None:
        return

    entities_by_name: dict[str, SensioInputEventEntity] = {}
    unique_prefix = _input_unique_id(entry, "")

    ent_reg = er.async_get(hass)
    restored: list[SensioInputEventEntity] = []
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if reg_entry.domain != "event" or not reg_entry.unique_id.startswith(
            unique_prefix
        ):
            continue
        input_name = reg_entry.unique_id.removeprefix(unique_prefix)
        if not input_name or input_name in entities_by_name:
            continue
        entity = SensioInputEventEntity(input_name, entry)
        entities_by_name[input_name] = entity
        restored.append(entity)

    if restored:
        async_add_entities(restored)

    @callback
    def _handle_input_event(input_event: InputEvent) -> None:
        """Route a live InputEvent to an existing or newly discovered EventEntity."""
        entity = entities_by_name.get(input_event.name)
        if entity is not None:
            entity.handle_input_event(input_event)
            return

        entity = SensioInputEventEntity(
            input_event.name, entry, pending_event=input_event
        )
        entities_by_name[input_event.name] = entity
        async_add_entities([entity])

    data["input_handler"] = _handle_input_event


class SensioInputEventEntity(EventEntity):
    """Stateless Home Assistant EventEntity for a Sensio type-11 push button."""

    _attr_has_entity_name = True
    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = EVENT_TYPES

    def __init__(
        self,
        input_name: str,
        entry: ConfigEntry,
        *,
        pending_event: InputEvent | None = None,
    ) -> None:
        """Initialize the input event entity attached to the controller hub."""
        self._input_name = input_name
        self._pending_event = pending_event
        self._attr_unique_id = _input_unique_id(entry, input_name)
        self._attr_name = _format_input_display_name(input_name)
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Trigger the initial event if this entity was created on first press."""
        await super().async_added_to_hass()
        if self._pending_event is not None:
            event = self._pending_event
            self._pending_event = None
            self._trigger_input_event(event)

    @callback
    def handle_input_event(self, input_event: InputEvent) -> None:
        """Record a new input press/hold/release event and update HA state."""
        self._trigger_input_event(input_event)
        self.schedule_update_ha_state()

    def _trigger_input_event(self, input_event: InputEvent) -> None:
        """Trigger HA's EventEntity machinery with event attributes."""
        attrs: dict[str, Any] = {
            "address": input_event.address,
            "raw_code": input_event.raw_code,
        }
        self._trigger_event(str(input_event.action), attrs)
