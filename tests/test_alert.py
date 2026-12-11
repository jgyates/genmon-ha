"""Exercise the documented generator alarm with Home Assistant's Alert integration."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)
import yaml

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .conftest import FakeGenmonApi, GenmonConnectionError
from .test_sensor import entity_id, poll, push_state


async def test_generator_alarm_alert(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_api: FakeGenmonApi
) -> None:
    """Notify, repeat with the current message, acknowledge, and recover."""
    alarm_sensor = entity_id(hass, init_integration, "binary_sensor", "alarm_active")
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
    example = readme.split("### Generator Alarms", 1)[1].split("```yaml", 1)[1]
    config = yaml.safe_load(example.split("```", 1)[0].replace(
        "binary_sensor.generator_alarm_active", alarm_sensor
    ))
    alert_id = "alert.generator_alarm"
    engine = mock_api.state["Status"]["Engine"]
    engine.pop("System In Alarm")
    await push_state(hass, mock_api, mock_api.state)
    assert await async_setup_component(hass, "notify", config)
    assert hass.services.has_service("notify", "persistent_notification")
    calls = async_mock_service(hass, "notify", "persistent_notification")
    assert await async_setup_component(hass, "alert", config)
    assert hass.states.get(alert_id).state == "idle"

    engine["System In Alarm"] = "  Low Battery  "
    await push_state(hass, mock_api, mock_api.state)
    assert hass.states.get(alert_id).state == STATE_ON
    assert len(calls) == 1
    assert calls[0].data["message"] == "Low Battery"
    assert calls[0].data["data"]["notification_id"] == "generator_alarm"

    engine["System In Alarm"] = "High Temperature"
    await push_state(hass, mock_api, mock_api.state)
    assert hass.states.get(alarm_sensor).attributes["alarm_message"] == "High Temperature"
    assert len(calls) == 1

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=30))
    await hass.async_block_till_done()
    assert len(calls) == 2
    assert calls[1].data["message"] == "High Temperature"

    await hass.services.async_call("alert", "turn_off", {"entity_id": alert_id}, blocking=True)
    assert hass.states.get(alert_id).state == STATE_OFF
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=30))
    await hass.async_block_till_done()
    assert len(calls) == 2

    mock_api.error = GenmonConnectionError("down")
    await poll(hass, init_integration)
    assert hass.states.get(alarm_sensor).state == STATE_UNAVAILABLE
    assert "alarm_message" not in hass.states.get(alarm_sensor).attributes
    assert len(calls) == 2

    mock_api.error = None
    await poll(hass, init_integration)
    assert hass.states.get(alert_id).state == STATE_ON
    assert len(calls) == 3
    assert calls[2].data["message"] == "High Temperature"

    engine.pop("System In Alarm")
    await push_state(hass, mock_api, mock_api.state)
    assert hass.states.get(alarm_sensor).state == STATE_OFF
    assert "alarm_message" not in hass.states.get(alarm_sensor).attributes
    assert hass.states.get(alert_id).state == "idle"
    assert len(calls) == 3
