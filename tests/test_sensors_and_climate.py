"""Tests for analogue/energy sensors and thermostat offset attributes."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from sensio_lib import Sensor, SensorKind, Thermostat
from sensio_lib.message import RsnMessage

from custom_components.eopt_home.climate import SensioThermostatEntity
from custom_components.eopt_home.const import CONF_ENABLE_POWER_REPORTING, DOMAIN
from custom_components.eopt_home.sensor import async_setup_entry


def _make_sensor(
    addr: int,
    name: str,
    kind: SensorKind,
    zone_id: str = "z1",
    zone_name: str | None = "Kjøkken",
) -> Sensor:
    unit_map = {
        SensorKind.POWER: "W",
        SensorKind.ENERGY: "kWh",
        SensorKind.CURRENT: "A",
        SensorKind.TEMPERATURE: "°C",
        SensorKind.HUMIDITY: "%",
    }
    return Sensor(
        unique_id=str(addr),
        name=name,
        zone_id=zone_id,
        address=addr,
        kind=kind,
        unit=unit_map[kind],
        socket_manager=AsyncMock(),
        zone_name=zone_name,
    )


def test_analogue_sensors_metadata_disambiguation_and_updates():
    async def exercise():
        s_power = _make_sensor(12161, "Varmepumpe kjeller", SensorKind.POWER, "z-vp", "Varmepumpe")
        s_energy = _make_sensor(12598, "Varmepumpe kjeller", SensorKind.ENERGY, "z-vp", "Varmepumpe")
        s_current = _make_sensor(12409, "Varmepumpe kjeller", SensorKind.CURRENT, "z-vp", "Varmepumpe")
        s_temp = _make_sensor(20426, "Temp VV fuktvifte", SensorKind.TEMPERATURE, "z-fan", None)
        s_hum = _make_sensor(20373, "Fuktighet kjeller", SensorKind.HUMIDITY, "z-cellar", "Kald kjeller")

        entry = SimpleNamespace(
            entry_id="test-entry",
            data={CONF_ENABLE_POWER_REPORTING: True},
            options={},
        )
        entity_map = {}
        hub = Mock(
            get_thermostats=Mock(return_value=[]),
            get_sensors=Mock(return_value=[s_power, s_energy, s_current, s_temp, s_hum]),
        )
        hass = SimpleNamespace(
            data={
                DOMAIN: {
                    entry.entry_id: {
                        "hub": hub,
                        "entity_map": entity_map,
                        "sensor_entities": {},
                    }
                }
            }
        )
        add_entities = Mock()

        await async_setup_entry(hass, entry, add_entities)
        entities = add_entities.call_args.args[0]
        assert len(entities) == 5

        by_uid = {e.unique_id: e for e in entities}

        # Same-name sensors in same zone get disambiguated
        assert by_uid[f"{DOMAIN}_12161_power"].name == "Varmepumpe kjeller Power"
        assert by_uid[f"{DOMAIN}_12161_power"].device_class == SensorDeviceClass.POWER
        assert by_uid[f"{DOMAIN}_12161_power"].native_unit_of_measurement == UnitOfPower.WATT
        assert by_uid[f"{DOMAIN}_12161_power"].state_class == SensorStateClass.MEASUREMENT

        assert by_uid[f"{DOMAIN}_12598_energy"].name == "Varmepumpe kjeller Energy"
        assert by_uid[f"{DOMAIN}_12598_energy"].device_class == SensorDeviceClass.ENERGY
        assert by_uid[f"{DOMAIN}_12598_energy"].native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
        assert by_uid[f"{DOMAIN}_12598_energy"].state_class == SensorStateClass.TOTAL_INCREASING

        assert by_uid[f"{DOMAIN}_12409_current"].name == "Varmepumpe kjeller Current"
        assert by_uid[f"{DOMAIN}_12409_current"].device_class == SensorDeviceClass.CURRENT
        assert by_uid[f"{DOMAIN}_12409_current"].native_unit_of_measurement == UnitOfElectricCurrent.AMPERE

        # Unique names keep original displayName
        assert by_uid[f"{DOMAIN}_20426_temperature"].name == "Temp VV fuktvifte"
        assert by_uid[f"{DOMAIN}_20426_temperature"].native_unit_of_measurement == UnitOfTemperature.CELSIUS

        assert by_uid[f"{DOMAIN}_20373_humidity"].name == "Fuktighet kjeller"
        assert by_uid[f"{DOMAIN}_20373_humidity"].native_unit_of_measurement == PERCENTAGE

        # Registration & live state update
        await by_uid[f"{DOMAIN}_12161_power"].async_added_to_hass()
        assert entity_map[s_power] is by_uid[f"{DOMAIN}_12161_power"]
        s_power.update_from_rsn(RsnMessage(12161, "M_WattVarmepumpekjeller", 23, 1, 0.0, 1483.5))
        assert by_uid[f"{DOMAIN}_12161_power"].native_value == 1483.5

        await by_uid[f"{DOMAIN}_12161_power"].async_will_remove_from_hass()
        assert s_power not in entity_map

    asyncio.run(exercise())


def test_power_reporting_disabled_skips_power_sensors_but_keeps_env_sensors():
    async def exercise():
        s_power = _make_sensor(19104, "Oppvaskmaskin", SensorKind.POWER)
        s_energy = _make_sensor(18536, "OppvaskmaskinEnergi", SensorKind.ENERGY)
        s_current = _make_sensor(12409, "Varmepumpe", SensorKind.CURRENT)
        s_temp = _make_sensor(20426, "Temp VV", SensorKind.TEMPERATURE)
        s_hum = _make_sensor(20373, "Fuktighet", SensorKind.HUMIDITY)

        entry = SimpleNamespace(
            entry_id="test-entry",
            data={CONF_ENABLE_POWER_REPORTING: False},
            options={},
        )
        hub = Mock(
            get_thermostats=Mock(return_value=[]),
            get_sensors=Mock(return_value=[s_power, s_energy, s_current, s_temp, s_hum]),
        )
        hass = SimpleNamespace(
            data={
                DOMAIN: {
                    entry.entry_id: {
                        "hub": hub,
                        "entity_map": {},
                        "sensor_entities": {},
                    }
                }
            }
        )
        add_entities = Mock()

        mock_ent_reg = MagicMock()
        reg_entries = [
            SimpleNamespace(domain="sensor", unique_id=f"{DOMAIN}_19104_power", entity_id="sensor.oppvask_power"),
            SimpleNamespace(domain="sensor", unique_id=f"{DOMAIN}_12409_current", entity_id="sensor.vp_current"),
            SimpleNamespace(domain="sensor", unique_id=f"{DOMAIN}_20426_temperature", entity_id="sensor.temp_vv"),
        ]
        with (
            patch("custom_components.eopt_home.sensor.er.async_get", return_value=mock_ent_reg),
            patch("custom_components.eopt_home.sensor.er.async_entries_for_config_entry", return_value=reg_entries),
        ):
            await async_setup_entry(hass, entry, add_entities)

        entities = add_entities.call_args.args[0]
        assert {e.unique_id for e in entities} == {
            f"{DOMAIN}_20426_temperature",
            f"{DOMAIN}_20373_humidity",
        }
        removed = [c.args[0] for c in mock_ent_reg.async_remove.call_args_list]
        assert removed == ["sensor.oppvask_power", "sensor.vp_current"]

    asyncio.run(exercise())


def test_thermostat_exposes_local_offset_and_effective_target_attributes():
    t = Thermostat(
        unique_id="47352",
        name="Guest room Thermostat",
        zone_id="z-guest",
        thermostat_address=47352,
        therm_sc_address=47353,
        set_heat_address=47354,
        socket_manager=AsyncMock(),
        zone_name="Guest room",
    )
    entry = SimpleNamespace(entry_id="test-entry", data={})
    entity = SensioThermostatEntity(t, entry, {})

    assert entity.extra_state_attributes == {
        "local_offset": None,
        "effective_target_temperature": None,
        "active_mode": None,
        "comfort_temperature": None,
        "saving_temperature": None,
        "frost_protection_temperature": None,
    }

    t.update_from_rsn(RsnMessage(47352, "TH_Gjesterom021", 7, 1, 0.0, 20.0, 17.7, -3.1))
    assert entity.target_temperature == 20.0
    assert entity.current_temperature == 17.7
    assert entity.extra_state_attributes == {
        "local_offset": -3.1,
        "effective_target_temperature": 16.9,
        "active_mode": None,
        "comfort_temperature": None,
        "saving_temperature": None,
        "frost_protection_temperature": None,
    }


def _guest_thermostat(socket_manager):
    return Thermostat(
        unique_id="47352",
        name="Guest room Thermostat",
        zone_id="z-guest",
        thermostat_address=47352,
        therm_sc_address=47353,
        set_heat_address=47354,
        therm_cur_address=47355,
        socket_manager=socket_manager,
        zone_name="Guest room",
    )


def test_thermostat_exposes_mode_setpoints_and_active_mode():
    t = _guest_thermostat(AsyncMock())
    entity = SensioThermostatEntity(t, SimpleNamespace(entry_id="test-entry", data={}), {})

    t.update_from_rsn(RsnMessage(47353, "M_Gjesterom021_Sc", 23, 1, 0.0, 21.0, 18.0, 10.0))
    t.update_from_rsn(RsnMessage(47355, "M_Gjesterom021_Cur", 23, 1, 0.0, 1.0))

    attrs = entity.extra_state_attributes
    assert attrs["active_mode"] == "saving"
    assert (attrs["comfort_temperature"], attrs["saving_temperature"], attrs["frost_protection_temperature"]) == (
        21.0,
        18.0,
        10.0,
    )


def test_set_mode_temperature_writes_the_requested_slot():
    sm = MagicMock()
    sm.send_command = AsyncMock()
    t = _guest_thermostat(sm)
    entity = SensioThermostatEntity(t, SimpleNamespace(entry_id="test-entry", data={}), {})

    t.update_from_rsn(RsnMessage(47355, "M_Gjesterom021_Cur", 23, 1, 0.0, 0.0))  # Comfort active
    asyncio.run(entity.async_set_mode_temperature("saving", 17.0))

    sent = [c.args[0] for c in sm.send_command.call_args_list]
    assert sent[0] == "set_value 47353 1 17"
    assert "new_state 47354 0" not in sent  # Comfort is active; Saving is stored, not activated


def test_set_mode_temperature_rejects_out_of_range():
    from homeassistant.exceptions import ServiceValidationError
    import pytest

    t = _guest_thermostat(AsyncMock())
    entity = SensioThermostatEntity(t, SimpleNamespace(entry_id="test-entry", data={}), {})

    with pytest.raises(ServiceValidationError):
        asyncio.run(entity.async_set_mode_temperature("comfort", 40.0))


async def test_set_mode_temperature_service_is_registered(hass):
    from custom_components.eopt_home.climate import async_setup_services

    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, "set_mode_temperature")
