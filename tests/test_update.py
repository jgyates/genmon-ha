"""Test Genmon software update reporting."""
from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.update import ATTR_INSTALLED_VERSION, ATTR_LATEST_VERSION
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.genmon import STALE_AFTER, async_refresh_entities
from custom_components.genmon.const import DOMAIN

from .conftest import FakeGenmonApi


async def test_software_update(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_api: FakeGenmonApi
) -> None:
    """Report the offered version on push and clear it once installed."""
    entry_id = init_integration.entry_id
    entity_id = er.async_get(hass).async_get_entity_id(
        "update", DOMAIN, f"{entry_id}_genmon_software"
    )
    assert entity_id
    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == "2.0.4"
    assert state.attributes[ATTR_LATEST_VERSION] == "2.0.4"

    stats = mock_api.state["Monitor"]["Generator Monitor Stats"]
    gui = mock_api.state["gui_status"]
    stats.update({"Update Available": "Yes", "Update Version": "2.0.5"})
    gui["UpdateAvailable"] = True
    await mock_api.ws_connected.wait()
    await mock_api.push({"type": "state_update", "state": mock_api.state})

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_INSTALLED_VERSION] == "2.0.4"
    assert state.attributes[ATTR_LATEST_VERSION] == "2.0.5"

    coordinator = hass.data[DOMAIN][entry_id]
    for now in (0, STALE_AFTER):
        await async_refresh_entities(hass, init_integration, coordinator, now)
    assert er.async_get(hass).async_get(entity_id) is not None

    # The cached /api/info response still has the old version.
    stats.update({
        "Generator Monitor Version": "2.0.5",
        "Update Available": "No",
        "Update Version": "",
    })
    gui.update({"version": "2.0.5", "UpdateAvailable": False})
    await coordinator.async_refresh()

    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == "2.0.5"
    assert state.attributes[ATTR_LATEST_VERSION] == "2.0.5"


async def test_update_version_excluded(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_api: FakeGenmonApi
) -> None:
    """Leave the update state unknown if Genmon reports an update without a version."""
    entry_id = init_integration.entry_id
    entity_id = er.async_get(hass).async_get_entity_id(
        "update", DOMAIN, f"{entry_id}_genmon_software"
    )
    assert entity_id
    coordinator = hass.data[DOMAIN][entry_id]
    mock_api.state.pop("Monitor")
    mock_api.state["gui_status"]["UpdateAvailable"] = True
    await coordinator.async_refresh()

    state = hass.states.get(entity_id)
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_INSTALLED_VERSION] == "2.0.4"
    assert state.attributes[ATTR_LATEST_VERSION] is None
