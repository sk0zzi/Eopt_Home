"""Regression tests for Issue #13: entities disappearing when assigning an area."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components.config import entity_registry as config_er
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    frame,
)
from homeassistant.helpers.entity_platform import EntityPlatform
from sensio_lib import Dimmer, Light, Sensor, SensorKind, Thermostat
from sensio_lib.relay import Relay

from custom_components.eopt_home import async_setup_entry as integration_async_setup_entry
from custom_components.eopt_home.climate import async_setup_entry as climate_async_setup_entry
from custom_components.eopt_home.const import CONF_ENABLE_POWER_REPORTING, DOMAIN
from custom_components.eopt_home.helpers import device_info, device_info_kwargs
from custom_components.eopt_home.light import async_setup_entry as light_async_setup_entry
from custom_components.eopt_home.sensor import async_setup_entry as sensor_async_setup_entry
from custom_components.eopt_home.switch import async_setup_entry


def test_zone_entity_survives_area_assignment_and_entity_id_rename(caplog):
    """Assigning an area / renaming entity_id must not fail with via_device RuntimeError."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.data.setdefault("integrations", {})
            frame.async_setup(hass)
            dr.async_setup(hass)
            await dr.async_load(hass, load_empty=True)
            await er.async_load(hass)
            hass.config_entries = ConfigEntries(hass, {})
            await ar.async_load(hass)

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
            controller_device = dev_reg.async_get_or_create(
                config_entry_id=entry.entry_id,
                **device_info(entry),
            )

            relay = Relay(
                "output_1",
                "Varmepumpe 1. etg",
                "z1",
                10,
                11,
                AsyncMock(),
                12,
                "Stue",
            )
            hub = Mock(get_switches=Mock(return_value=[relay]))
            hass.data[DOMAIN] = {
                entry.entry_id: {
                    "hub": hub,
                    "entity_map": {},
                    "controller_device_id": controller_device.id,
                }
            }

            platform = EntityPlatform(
                hass=hass,
                logger=logging.getLogger("test_eopt_home"),
                domain="switch",
                platform_name=DOMAIN,
                platform=None,
                scan_interval=timedelta(seconds=30),
                entity_namespace=None,
            )
            platform.config_entry = entry

            await async_setup_entry(hass, entry, platform._async_schedule_add_entities)
            await hass.async_block_till_done()

            old_entity_id = "switch.stue_varmepumpe_1_etg"
            assert hass.states.get(old_entity_id) is not None

            area_reg = ar.async_get(hass)
            area = area_reg.async_create("Stue")
            ent_reg = er.async_get(hass)
            ent_entry = ent_reg.async_get(old_entity_id)
            assert ent_entry is not None
            assert ent_entry.device_id is not None

            zone_device = dev_reg.async_get(ent_entry.device_id)
            assert zone_device is not None
            assert zone_device.via_device_id == controller_device.id

            dev_reg.async_update_device(zone_device.id, area_id=area.id)

            new_entity_id = "switch.stue_renamed"
            ws_conn = Mock()
            config_er.websocket_update_entity(
                hass,
                ws_conn,
                {
                    "id": 1,
                    "type": "config/entity_registry/update",
                    "entity_id": old_entity_id,
                    "new_entity_id": new_entity_id,
                },
            )
            await hass.async_block_till_done()

            assert hass.states.get(new_entity_id) is not None
            assert "deprecated `via_device`" not in caplog.text

            await hass.async_stop()

    asyncio.run(exercise())


def test_device_info_backwards_compatibility_and_as_dict():
    """Verify legacy via_device fallback and DeviceInfo.as_dict() support."""
    entry = SimpleNamespace(entry_id="entry1", data={"project_name": "Hub"})

    modern = device_info(entry, "z1", "Stue", via_device_id="dev-ctrl-1")
    assert modern["via_device_id"] == "dev-ctrl-1"
    assert "via_device" not in modern

    with patch(
        "custom_components.eopt_home.helpers.supports_via_device_id",
        return_value=False,
    ):
        legacy = device_info(entry, "z1", "Stue", via_device_id="dev-ctrl-1")
        assert legacy["via_device"] == (DOMAIN, "entry1")
        assert "via_device_id" not in legacy

    class FakeModernDeviceInfo:
        def keys(self):  # pragma: no cover - would fail if unpacked directly
            raise AssertionError("DeviceInfo.keys() should not be called")

        def as_dict(self):
            return {"identifiers": {(DOMAIN, "entry1")}, "name": "Hub"}

    assert device_info_kwargs(FakeModernDeviceInfo()) == {
        "identifiers": {(DOMAIN, "entry1")},
        "name": "Hub",
    }


def test_all_zone_platforms_receive_controller_via_device_id():
    """Controller setup and all zone platforms use via_device_id instead of via_device."""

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
                data={
                    "hub_ip": "127.0.0.1",
                    "project_name": "Hub",
                    CONF_ENABLE_POWER_REPORTING: True,
                },
                source="user",
                unique_id="u1",
                entry_id="entry1",
                discovery_keys={},
                options={},
                subentries_data=(),
            )
            hass.config_entries._entries[entry.entry_id] = entry
            fake_hub = Mock()
            fake_hub.connect = AsyncMock()
            fake_hub.query_state = AsyncMock()
            fake_hub.close = AsyncMock()
            fake_hub.get_lights = Mock(
                return_value=[Light("l1", "Spot", "z1", 1, 2, AsyncMock(), 3, "Stue")]
            )
            fake_hub.get_dimmers = Mock(
                return_value=[Dimmer("d1", "Dim", "z1", 4, 5, AsyncMock(), "Stue")]
            )
            fake_hub.get_thermostats = Mock(
                return_value=[
                    Thermostat("t1", "Stue Thermostat", "z1", 6, 7, 8, AsyncMock(), zone_name="Stue")
                ]
            )
            fake_hub.get_sensors = Mock(
                return_value=[
                    Sensor("s1", "Power", "z1", 9, SensorKind.POWER, "W", AsyncMock(), "Stue")
                ]
            )
            fake_hub.get_switches = Mock(
                return_value=[Relay("r1", "Pump", "z1", 10, 11, AsyncMock(), 12, "Stue")]
            )

            with (
                patch("custom_components.eopt_home.Store") as mock_store_cls,
                patch("custom_components.eopt_home.Hub", return_value=fake_hub),
                patch.object(
                    hass.config_entries,
                    "async_forward_entry_setups",
                    new=AsyncMock(),
                ),
            ):
                mock_store_cls.return_value.async_load = AsyncMock(
                    return_value={"functions": []}
                )
                assert await integration_async_setup_entry(hass, entry)

            ctrl_id = hass.data[DOMAIN][entry.entry_id]["controller_device_id"]
            assert ctrl_id is not None

            for setup_fn in (
                light_async_setup_entry,
                climate_async_setup_entry,
                sensor_async_setup_entry,
                async_setup_entry,
            ):
                added = Mock()
                await setup_fn(hass, entry, added)
                entities = added.call_args.args[0]
                assert entities
                for entity in entities:
                    assert entity.device_info["via_device_id"] == ctrl_id
                    assert "via_device" not in entity.device_info

            await hass.async_stop()

    asyncio.run(exercise())
