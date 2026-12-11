"""Test generator alarms in the Home Assistant Notifications panel."""
from __future__ import annotations

from unittest.mock import Mock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.persistent_notification import websocket_get_notifications
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant

from .conftest import FakeGenmonApi, GenmonConnectionError
from .test_sensor import poll, push_state


def _notifications(hass: HomeAssistant) -> dict:
    connection = Mock()
    websocket_get_notifications(
        hass, connection, {"id": 1, "type": "persistent_notification/get"}
    )
    response = connection.send_message.call_args.args[0]
    assert response["success"]
    return {
        item["notification_id"]: item
        for item in response["result"]
        if item["notification_id"].startswith("genmon_")
    }


async def test_generator_alarm_notification(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_api: FakeGenmonApi,
) -> None:
    """Expose alarm details through the frontend API and manage the notification."""
    notification_id = f"genmon_{init_integration.entry_id}_alarm"

    # An alarm already active when Genmon is set up also appears in the bell.
    initial = _notifications(hass)
    assert list(initial) == [notification_id]
    assert initial[notification_id]["message"] == "High Temperature"
    assert init_integration.title in initial[notification_id]["title"]

    engine = mock_api.state["Status"]["Engine"]
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    changed = _notifications(hass)
    assert list(changed) == [notification_id]
    assert changed[notification_id]["message"] == "Low Battery"

    mock_api.error = GenmonConnectionError("down")
    await poll(hass, init_integration)
    assert _notifications(hass) == changed
    mock_api.error = None
    await push_state(hass, mock_api, {"Maintenance": mock_api.state["Maintenance"]})
    assert _notifications(hass) == changed

    await hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": notification_id},
        blocking=True,
    )
    await poll(hass, init_integration)
    assert _notifications(hass) == {}

    engine.pop("System In Alarm")
    await push_state(hass, mock_api, mock_api.state)
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    assert _notifications(hass)[notification_id]["message"] == "Low Battery"

    engine["System In Alarm"] = ""
    await poll(hass, init_integration)
    assert _notifications(hass) == {}

    engine["System In Alarm"] = "High Temperature"
    await push_state(hass, mock_api, mock_api.state)
    assert notification_id in _notifications(hass)
    await hass.config_entries.async_remove(init_integration.entry_id)
    assert _notifications(hass) == {}


async def test_alarm_dismissal_survives_restart(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_api: FakeGenmonApi,
    hass_storage: dict,
) -> None:
    """Reload the dismissal from storage and notify only for a new alarm."""
    entry_id = init_integration.entry_id
    notification_id = f"genmon_{entry_id}_alarm"
    storage_key = "genmon.alarm_dismissals"

    await hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": notification_id},
        blocking=True,
    )
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    assert hass_storage[storage_key]["data"] == {entry_id: "High Temperature"}

    # Start the integration again with a fresh storage reader, as on HA startup.
    assert await hass.config_entries.async_unload(entry_id)
    hass.data.pop(storage_key)
    assert await hass.config_entries.async_setup(entry_id)
    await hass.async_block_till_done()
    assert _notifications(hass) == {}

    engine = mock_api.state["Status"]["Engine"]
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    assert _notifications(hass)[notification_id]["message"] == "Low Battery"

    await hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": notification_id},
        blocking=True,
    )
    engine.pop("System In Alarm")
    await push_state(hass, mock_api, mock_api.state)
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    assert _notifications(hass)[notification_id]["message"] == "Low Battery"
