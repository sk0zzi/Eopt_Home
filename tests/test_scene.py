"""Tests for the Eopt Home scene platform including CustomScene entries."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from sensio_lib import Hub

from custom_components.eopt_home.const import DOMAIN
from custom_components.eopt_home.scene import async_setup_entry


def test_scene_platform_sets_up_and_activates_custom_scenes():
    """CustomScene entries from sensio_lib should become activatable HA scenes."""

    async def exercise() -> None:
        hub = Hub("127.0.0.1")
        hub._socket_manager = AsyncMock()
        hub._parse_devices(
            {
                "functions": [
                    {
                        "address": 138403,
                        "subType": "house_in",
                        "name": "B_HouseMode_In",
                        "displayName": "House In Scene",
                        "zoneId": "z-house",
                        "subGroupId": -1,
                    },
                    {
                        "address": 136895,
                        "subType": "CustomScene",
                        "name": "B_Scene_HusALTAV",
                        "displayName": "ALT AV",
                        "zoneId": "z-house",
                        "subGroupId": 18,
                    },
                    {
                        "address": 137138,
                        "subType": "CustomScene",
                        "name": "B_Scene_HusALTP",
                        "displayName": "ALT PÅ ",
                        "zoneId": "z-house",
                        "subGroupId": 19,
                    },
                ]
            }
        )

        entry = SimpleNamespace(entry_id="entry1", data={})
        hass = SimpleNamespace(data={DOMAIN: {"entry1": {"hub": hub}}})
        add_entities = Mock()

        await async_setup_entry(hass, entry, add_entities)
        entities = add_entities.call_args.args[0]
        assert [e.name for e in entities] == ["House Home", "ALT AV", "ALT PÅ"]

        await entities[1].async_activate()
        hub._socket_manager.send_command.assert_awaited_once_with("new_state 136895 0")

    asyncio.run(exercise())
