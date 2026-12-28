"""Tests for the Eopt Home config flow project selection (Issue #17)."""

from __future__ import annotations

import asyncio
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant import data_entry_flow
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from sensio_lib import (
    SensioAuthenticationError,
    SensioConnectionError,
    SensioException,
)

from custom_components.eopt_home.config_flow import EoptHomeConfigFlow
from custom_components.eopt_home.const import (
    CONF_ENABLE_POWER_REPORTING,
    CONF_HUB_IP,
    CONF_PASSWORD,
    CONF_PROJECT_ID,
    CONF_PROJECT_NAME,
    CONF_USE_HA_PILOT,
    CONF_USERNAME,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)


def _build_flow(hass: HomeAssistant) -> EoptHomeConfigFlow:
    """Create an initialized EoptHomeConfigFlow bound to hass."""
    flow = EoptHomeConfigFlow()
    flow.hass = hass
    flow.handler = DOMAIN
    flow.context = {"source": "user"}
    return flow


def _make_mock_api(projects: dict[str, str], functions_data: dict | None = None):
    """Build an async context-manager mock for SensioApi."""
    api = AsyncMock()
    api.login = AsyncMock(return_value=projects)
    api.get_devices = AsyncMock(return_value=functions_data or {"functions": []})
    api.__aenter__ = AsyncMock(return_value=api)
    api.__aexit__ = AsyncMock(return_value=False)
    return api


def _extract_project_field(result):
    """Return (default_value, options_list) from the project dropdown schema."""
    schema = result["data_schema"].schema
    for key, validator in schema.items():
        if key == CONF_PROJECT_NAME:
            default_val = key.default() if callable(key.default) else key.default
            return default_val, list(validator.container)
    raise AssertionError("CONF_PROJECT_NAME missing from project step schema")


def test_multiple_projects_allows_selecting_non_first_project():
    """Users with multiple projects can select any project from a dropdown."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.config_entries = ConfigEntries(hass, {})
            flow = _build_flow(hass)

            api = _make_mock_api(
                {"Home": "proj-1", "Cabin": "proj-2"},
                functions_data={"functions": [{"id": "cabin-fn"}]},
            )
            hub = MagicMock()
            hub.validate_connection = AsyncMock()
            store_instance = MagicMock()
            store_instance.async_save = AsyncMock()

            user_input = {
                CONF_HUB_IP: "192.168.1.50",
                CONF_USERNAME: "user@example.com",
                CONF_PASSWORD: "secret",
                CONF_USE_HA_PILOT: False,
                CONF_ENABLE_POWER_REPORTING: False,
            }

            with (
                patch("custom_components.eopt_home.config_flow.SensioApi", return_value=api),
                patch("custom_components.eopt_home.config_flow.Hub", return_value=hub),
                patch(
                    "custom_components.eopt_home.config_flow.Store",
                    return_value=store_instance,
                ) as store_cls,
            ):
                result = await flow.async_step_user(user_input=user_input)
                assert result["type"] == FlowResultType.FORM
                assert result["step_id"] == "project"

                default_val, options = _extract_project_field(result)
                assert options == ["Home", "Cabin"]
                assert default_val == "Home"
                api.get_devices.assert_not_awaited()

                result = await flow.async_step_project(
                    user_input={CONF_PROJECT_NAME: "Cabin"}
                )

            assert result["type"] == FlowResultType.CREATE_ENTRY
            assert result["title"] == "Eopt Home (Cabin)"
            assert result["data"] == {
                CONF_HUB_IP: "192.168.1.50",
                CONF_USERNAME: "user@example.com",
                CONF_PASSWORD: "secret",
                CONF_PROJECT_ID: "proj-2",
                CONF_PROJECT_NAME: "Cabin",
                CONF_USE_HA_PILOT: False,
                CONF_ENABLE_POWER_REPORTING: False,
            }
            assert result["options"] == {CONF_ENABLE_POWER_REPORTING: False}
            api.get_devices.assert_awaited_once_with("proj-2")
            store_cls.assert_called_once_with(
                hass, STORAGE_VERSION, f"{STORAGE_KEY}_192.168.1.50_proj-2"
            )
            store_instance.async_save.assert_awaited_once_with(
                {"functions": [{"id": "cabin-fn"}]}
            )

            await hass.async_stop()

    asyncio.run(exercise())


def test_single_project_still_shows_dropdown_with_default_selected():
    """Single-project accounts still see the project dropdown pre-selected."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.config_entries = ConfigEntries(hass, {})
            flow = _build_flow(hass)

            api = _make_mock_api({"Only Home": "proj-only"})
            hub = MagicMock()
            hub.validate_connection = AsyncMock()
            store_instance = MagicMock()
            store_instance.async_save = AsyncMock()

            user_input = {
                CONF_HUB_IP: "192.168.1.60",
                CONF_USERNAME: "user@example.com",
                CONF_PASSWORD: "secret",
                CONF_USE_HA_PILOT: True,
                CONF_ENABLE_POWER_REPORTING: True,
            }

            with (
                patch("custom_components.eopt_home.config_flow.SensioApi", return_value=api),
                patch("custom_components.eopt_home.config_flow.Hub", return_value=hub),
                patch(
                    "custom_components.eopt_home.config_flow.Store",
                    return_value=store_instance,
                ),
            ):
                result = await flow.async_step_user(user_input=user_input)
                assert result["type"] == FlowResultType.FORM
                assert result["step_id"] == "project"

                default_val, options = _extract_project_field(result)
                assert options == ["Only Home"]
                assert default_val == "Only Home"

                result = await flow.async_step_project(
                    user_input={CONF_PROJECT_NAME: "Only Home"}
                )

            assert result["type"] == FlowResultType.CREATE_ENTRY
            assert result["title"] == "Eopt Home (Only Home)"
            assert result["data"][CONF_PROJECT_ID] == "proj-only"
            assert result["data"][CONF_PROJECT_NAME] == "Only Home"
            assert result["data"][CONF_USE_HA_PILOT] is True
            api.get_devices.assert_awaited_once_with("proj-only")

            await hass.async_stop()

    asyncio.run(exercise())


def test_no_projects_prevents_completing_setup():
    """Accounts returning no projects must stay on the user form with an error."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.config_entries = ConfigEntries(hass, {})
            flow = _build_flow(hass)

            api = _make_mock_api({})
            hub = MagicMock()
            hub.validate_connection = AsyncMock()

            user_input = {
                CONF_HUB_IP: "192.168.1.70",
                CONF_USERNAME: "user@example.com",
                CONF_PASSWORD: "secret",
            }

            with (
                patch("custom_components.eopt_home.config_flow.SensioApi", return_value=api),
                patch("custom_components.eopt_home.config_flow.Hub", return_value=hub),
            ):
                result = await flow.async_step_user(user_input=user_input)

            assert result["type"] == FlowResultType.FORM
            assert result["step_id"] == "user"
            assert result["errors"] == {"base": "no_projects"}
            hub.validate_connection.assert_not_awaited()
            api.get_devices.assert_not_awaited()

            await hass.async_stop()

    asyncio.run(exercise())


def test_project_step_handles_device_fetch_errors_and_duplicate_entries():
    """Project step surfaces errors cleanly and aborts on duplicate hub+project."""

    async def exercise() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hass = HomeAssistant(tmp)
            hass.config_entries = ConfigEntries(hass, {})
            existing = ConfigEntry(
                version=2,
                minor_version=1,
                domain=DOMAIN,
                title="Eopt Home (Home)",
                data={},
                source="user",
                unique_id="192.168.1.50_proj-1",
                entry_id="existing-1",
                discovery_keys={},
                options={},
                subentries_data=(),
            )
            hass.config_entries._entries[existing.entry_id] = existing

            flow = _build_flow(hass)
            api = _make_mock_api({"Home": "proj-1", "Cabin": "proj-2"})
            hub = MagicMock()
            hub.validate_connection = AsyncMock()

            user_input = {
                CONF_HUB_IP: "192.168.1.50",
                CONF_USERNAME: "user@example.com",
                CONF_PASSWORD: "secret",
            }

            with (
                patch("custom_components.eopt_home.config_flow.SensioApi", return_value=api),
                patch("custom_components.eopt_home.config_flow.Hub", return_value=hub),
            ):
                result = await flow.async_step_user(user_input=user_input)
                assert result["type"] == FlowResultType.FORM
                assert result["step_id"] == "project"

                # Duplicate hub+project aborts cleanly.
                with pytest.raises(data_entry_flow.AbortFlow) as exc_info:
                    await flow.async_step_project(
                        user_input={CONF_PROJECT_NAME: "Home"}
                    )
                assert exc_info.value.reason == "already_configured"

                # Errors during get_devices keep user on project form.
                flow2 = _build_flow(hass)
                for err, expected_key in (
                    (SensioAuthenticationError("bad"), "invalid_auth"),
                    (SensioConnectionError("offline"), "cannot_connect"),
                    (SensioException("api 500"), "cannot_connect"),
                ):
                    api.get_devices = AsyncMock(side_effect=err)
                    await flow2.async_step_user(user_input=user_input)
                    err_result = await flow2.async_step_project(
                        user_input={CONF_PROJECT_NAME: "Cabin"}
                    )
                    assert err_result["type"] == FlowResultType.FORM
                    assert err_result["step_id"] == "project"
                    assert err_result["errors"] == {"base": expected_key}

            await hass.async_stop()

    asyncio.run(exercise())
