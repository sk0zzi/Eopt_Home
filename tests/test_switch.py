"""Exercise the Eopt switch platform without connecting to an X1."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest

from sensio_lib.message import RsnMessage

from custom_components.eopt_home import PLATFORMS
from custom_components.eopt_home.const import DOMAIN
from custom_components.eopt_home.switch import async_setup_entry


def test_output_entity_uses_confirmed_state_and_existing_update_map():
    Relay = pytest.importorskip("sensio_lib.relay").Relay

    async def exercise():
        socket_manager = AsyncMock()
        relay = Relay("output_zone_8", "Coffee", "zone", 10, 11, socket_manager, 12, "Kitchen")
        entry = SimpleNamespace(entry_id="test-entry", data={})
        entity_map = {}
        hub = Mock(get_switches=Mock(return_value=[relay]))
        hass = SimpleNamespace(data={DOMAIN: {entry.entry_id: {"hub": hub, "entity_map": entity_map}}})
        add_entities = Mock()
        assert "switch" in PLATFORMS
        await async_setup_entry(hass, entry, add_entities)
        [entity] = add_entities.call_args.args[0]
        assert entity.name == "Coffee"
        assert entity.device_info["name"] == "Kitchen"
        assert entity.should_poll is False
        await entity.async_added_to_hass()
        assert entity_map[relay] is entity

        await entity.async_turn_on()
        assert entity.is_on is None
        relay.update_from_rsn(RsnMessage(12, "Output_Status", 8, 1, 1, 0))
        assert entity.is_on is True
        await entity.async_turn_off()
        assert entity.is_on is True
        relay.update_from_rsn(RsnMessage(12, "Output_Status", 8, 1, 0, 0))
        assert entity.is_on is False
        assert socket_manager.send_command.await_args_list == [
            call("new_state 10 0"), call("new_state 11 0"),
        ]
        await entity.async_will_remove_from_hass()
        assert entity_map == {}

    asyncio.run(exercise())


def test_switch_platform_can_load_before_the_library_is_released():
    entry = SimpleNamespace(entry_id="test-entry")
    hass = SimpleNamespace(data={DOMAIN: {entry.entry_id: {"hub": object()}}})
    add_entities = Mock()
    asyncio.run(async_setup_entry(hass, entry, add_entities))
    add_entities.assert_not_called()
