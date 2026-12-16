"""Test Genmon software update reporting."""
from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.update import ATTR_INSTALLED_VERSION, ATTR_LATEST_VERSION
from homeassistant.const import (
    EVENT_HOMEASSISTANT_FINAL_WRITE,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.genmon import STALE_AFTER, async_refresh_entities
from custom_components.genmon.const import DOMAIN

from .conftest import HOST, FakeGenmonApi, GenmonConnectionError
from .test_notifications import _notifications
from .test_sensor import poll, push_state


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
    notification_id = f"genmon_{entry_id}_update"
    assert notification_id not in _notifications(hass)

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
    notification = _notifications(hass)[notification_id]
    assert "2.0.5 is available" in notification["message"]
    assert "Installed version is 2.0.4" in notification["message"]
    assert f"[GenMon web interface](http://{HOST}:8000)" in notification["message"]

    await poll(hass, init_integration)
    assert _notifications(hass)[notification_id] == notification
    mock_api.error = GenmonConnectionError("down")
    await poll(hass, init_integration)
    assert _notifications(hass)[notification_id] == notification
    mock_api.error = None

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
    assert notification_id not in _notifications(hass)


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
    message = _notifications(hass)[f"genmon_{entry_id}_update"]["message"]
    assert "A Genmon software update is available" in message
    assert f"[GenMon web interface](http://{HOST}:8000)" in message


async def test_update_notification_dismissal_survives_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_api: FakeGenmonApi,
    hass_storage: dict,
) -> None:
    """Notify for an update at startup and keep a dismissed version hidden."""
    entry_id = config_entry.entry_id
    notification_id = f"genmon_{entry_id}_update"
    storage_key = "genmon.update_dismissals"
    stats = mock_api.state["Monitor"]["Generator Monitor Stats"]
    stats.update({"Update Available": "Yes", "Update Version": "2.0.5"})
    mock_api.state["gui_status"]["UpdateAvailable"] = True

    assert await hass.config_entries.async_setup(entry_id)
    await hass.async_block_till_done()
    assert notification_id in _notifications(hass)

    await hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": notification_id},
        blocking=True,
    )
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    assert hass_storage[storage_key]["data"] == {entry_id: "2.0.5"}

    assert await hass.config_entries.async_unload(entry_id)
    hass.data.pop(storage_key)
    assert await hass.config_entries.async_setup(entry_id)
    await hass.async_block_till_done()
    assert notification_id not in _notifications(hass)

    stats["Update Version"] = "2.0.6"
    await push_state(hass, mock_api, mock_api.state)
    assert "2.0.6 is available" in _notifications(hass)[notification_id]["message"]

    await hass.config_entries.async_remove(entry_id)
    assert notification_id not in _notifications(hass)
