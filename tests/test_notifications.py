"""Test generator alarms in the Home Assistant Notifications panel."""
from __future__ import annotations

from unittest.mock import Mock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.persistent_notification import websocket_get_notifications
from homeassistant.core import HomeAssistant

from .conftest import FakeGenmonApi, GenmonConnectionError
from .test_sensor import poll, push_state


async def test_generator_alarm_notification(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_api: FakeGenmonApi,
) -> None:
    """Expose alarm details through the frontend API and manage the notification."""
    notification_id = f"genmon_{init_integration.entry_id}_alarm"

    def notifications() -> dict:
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

    # An alarm already active when Genmon is set up also appears in the bell.
    initial = notifications()
    assert list(initial) == [notification_id]
    assert initial[notification_id]["message"] == "High Temperature"
    assert init_integration.title in initial[notification_id]["title"]

    engine = mock_api.state["Status"]["Engine"]
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    changed = notifications()
    assert list(changed) == [notification_id]
    assert changed[notification_id]["message"] == "Low Battery"

    mock_api.error = GenmonConnectionError("down")
    await poll(hass, init_integration)
    assert notifications() == changed
    mock_api.error = None
    await push_state(hass, mock_api, {"Maintenance": mock_api.state["Maintenance"]})
    assert notifications() == changed

    await hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": notification_id},
        blocking=True,
    )
    await poll(hass, init_integration)
    assert notifications() == {}

    engine.pop("System In Alarm")
    await push_state(hass, mock_api, mock_api.state)
    engine["System In Alarm"] = "Low Battery"
    await push_state(hass, mock_api, mock_api.state)
    assert notifications()[notification_id]["message"] == "Low Battery"

    engine["System In Alarm"] = ""
    await poll(hass, init_integration)
    assert notifications() == {}

    engine["System In Alarm"] = "High Temperature"
    await push_state(hass, mock_api, mock_api.state)
    assert notification_id in notifications()
    await hass.config_entries.async_remove(init_integration.entry_id)
    assert notifications() == {}
