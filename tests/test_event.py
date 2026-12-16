"""Tests for the Eopt Home dynamic push-button EventEntity platform."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    frame,
)
from homeassistant.helpers.entity_platform import EntityPlatform
from sensio_lib import Hub

from custom_components.eopt_home import async_setup_entry as integration_setup_entry
from custom_components.eopt_home.const import DOMAIN
from custom_components.eopt_home.event import (
    EVENT_TYPES,
    async_setup_entry as event_async_setup_entry,
)
from custom_components.eopt_home.helpers import device_info, device_info_kwargs

VALID_CONNECT_XML = '<connect sn="SN1" ip="10.0.0.1" mac="aa:bb" fw="1.0" pid="X1"/>'


def test_dynamic_input_events_repeated_presses_and_address_shift():
    """First press creates EventEntity; repeated presses and address shifts reuse it."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.data.setdefault("integrations", {})
            frame.async_setup(hass)
            dr.async_setup(hass)
            await dr.async_load(hass, load_empty=True)
            await er.async_load(hass)
            hass.config_entries = ConfigEntries(hass, {})

            entry = ConfigEntry(
                version=2,
                minor_version=1,
                domain=DOMAIN,
                title="Eopt",
                data={"hub_ip": "127.0.0.1", "project_name": "Hub"},
                source="user",
                unique_id="u1",
                entry_id="entry1",
                discovery_keys={},
                options={},
                subentries_data=(),
            )
            hass.config_entries._entries[entry.entry_id] = entry

            hub = Hub("127.0.0.1")
            hub._parse_devices(
                {
                    "functions": [
                        {
                            "address": 162633,
                            "subType": "binaryStatus",
                            "name": "IN_Vaskerom_Drstatus",
                            "displayName": "Dør status",
                            "zoneId": "z1",
                            "subGroupId": 135,
                        }
                    ]
                }
            )
            hub._handle_message(VALID_CONNECT_XML)

            with (
                patch("custom_components.eopt_home.Store") as mock_store_cls,
                patch("custom_components.eopt_home.Hub", return_value=hub),
                patch.object(hub, "connect", new=AsyncMock()),
                patch.object(hub, "query_state", new=AsyncMock()),
                patch.object(
                    hass.config_entries, "async_forward_entry_setups", new=AsyncMock()
                ),
            ):
                mock_store_cls.return_value.async_load = AsyncMock(
                    return_value={"functions": []}
                )
                assert await integration_setup_entry(hass, entry)

            platform = EntityPlatform(
                hass=hass,
                logger=logging.getLogger("test_eopt_home_event"),
                domain="event",
                platform_name=DOMAIN,
                platform=None,
                scan_interval=timedelta(seconds=30),
                entity_namespace=None,
            )
            platform.config_entry = entry

            await event_async_setup_entry(
                hass, entry, platform._async_schedule_add_entities
            )
            await hass.async_block_till_done()

            # Snapshots and binaryStatus door contacts do not create event entities.
            hub._handle_message("SSN 161676 IN_Lasdorer 11 0 0 0")
            hub._handle_message("RSN 162483 IN_Vaskerom_Drstatus 11 0 1 0")
            await hass.async_block_till_done()
            assert hass.states.async_entity_ids("event") == []

            # First real press creates entity and fires initial event.
            hub._handle_message("RSN 161676 IN_Lasdorer 11 0 1 0")
            await hass.async_block_till_done()

            entity_ids = hass.states.async_entity_ids("event")
            assert len(entity_ids) == 1
            entity_id = entity_ids[0]
            state1 = hass.states.get(entity_id)
            assert state1 is not None
            assert state1.attributes["event_type"] == "short_up"
            assert state1.attributes["event_types"] == EVENT_TYPES
            assert state1.attributes["address"] == 161676

            # Repeated short_down updates timestamp state each time, even at a new address.
            hub._handle_message("RSN 161676 IN_Lasdorer 11 0 0 0")
            await hass.async_block_till_done()
            state2 = hass.states.get(entity_id)
            assert state2 is not None and state2.attributes["event_type"] == "short_down"

            hub._handle_message("RSN 161700 IN_Lasdorer 11 0 0 0")
            await hass.async_block_till_done()
            state3 = hass.states.get(entity_id)
            assert state3 is not None
            assert state3.state != state2.state
            assert state3.attributes["event_type"] == "short_down"
            assert state3.attributes["address"] == 161700
            assert len(hass.states.async_entity_ids("event")) == 1

            # Hold up start/stop.
            hub._handle_message("RSN 161700 IN_Lasdorer 11 0 2 0")
            await hass.async_block_till_done()
            assert hass.states.get(entity_id).attributes["event_type"] == "hold_up_start"

            hub._handle_message("RSN 161700 IN_Lasdorer 11 0 3 0")
            await hass.async_block_till_done()
            assert hass.states.get(entity_id).attributes["event_type"] == "hold_up_stop"

            await hass.async_stop()

    asyncio.run(exercise())


def test_event_entities_restored_from_entity_registry_on_startup():
    """Previously discovered input entities are recreated at boot before any press."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            frame.async_setup(hass)
            dr.async_setup(hass)
            await dr.async_load(hass, load_empty=True)
            await er.async_load(hass)
            hass.config_entries = ConfigEntries(hass, {})

            entry = ConfigEntry(
                version=2,
                minor_version=1,
                domain=DOMAIN,
                title="Eopt",
                data={"project_name": "Hub"},
                source="user",
                unique_id="u1",
                entry_id="entry1",
                discovery_keys={},
                options={},
                subentries_data=(),
            )
            hass.config_entries._entries[entry.entry_id] = entry

            dev_reg = dr.async_get(hass)
            dev_reg.async_get_or_create(
                config_entry_id=entry.entry_id,
                **device_info_kwargs(device_info(entry)),
            )

            ent_reg = er.async_get(hass)
            ent_reg.async_get_or_create(
                "event",
                DOMAIN,
                f"{DOMAIN}_{entry.entry_id}_input_IN_Lasdorer",
                config_entry=entry,
            )

            hub = Mock(set_input_callback=Mock())
            hass.data[DOMAIN] = {
                entry.entry_id: {"hub": hub, "input_handler": None}
            }
            add_entities = Mock()

            await event_async_setup_entry(hass, entry, add_entities)
            add_entities.assert_called_once()
            [restored] = add_entities.call_args.args[0]
            assert restored.name == "Lasdorer"
            assert restored.unique_id == f"{DOMAIN}_{entry.entry_id}_input_IN_Lasdorer"

            await hass.async_stop()

    asyncio.run(exercise())


def test_event_platform_noop_when_hub_lacks_input_callback():
    """Older sensio_lib without set_input_callback skips setup gracefully."""
    entry = SimpleNamespace(entry_id="entry1", data={})
    hass = SimpleNamespace(data={DOMAIN: {"entry1": {"hub": object()}}})
    add_entities = Mock()

    asyncio.run(event_async_setup_entry(hass, entry, add_entities))
    add_entities.assert_not_called()
