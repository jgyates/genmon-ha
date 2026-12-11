"""Show controller alarms in Home Assistant's Notifications panel."""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .coordinator import GenmonCoordinator


def _notification_id(entry: ConfigEntry) -> str:
    return f"{DOMAIN}_{entry.entry_id}_alarm"


@callback
def async_dismiss_alarm_notification(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Dismiss this generator's alarm notification."""
    persistent_notification.async_dismiss(hass, _notification_id(entry))


@callback
def async_track_alarm_notifications(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: GenmonCoordinator
) -> Callable[[], None]:
    """Post current and future controller alarms for this entry."""
    last_alarm: str | None = None

    @callback
    def _async_update_notification() -> None:
        nonlocal last_alarm
        if not coordinator.last_update_success or not coordinator.data:
            return

        status = coordinator.data.get("Status")
        engine = status.get("Engine") if isinstance(status, dict) else None
        if not isinstance(engine, dict) or not engine:
            return

        # Genmon omits the alarm field or sends an empty string when clear.
        message = engine.get("System In Alarm", "")
        if not isinstance(message, str):
            return
        alarm = message.strip()
        if alarm == last_alarm:
            return

        last_alarm = alarm
        if alarm:
            persistent_notification.async_create(
                hass,
                alarm,
                title=f"{entry.title} — Generator Alarm",
                notification_id=_notification_id(entry),
            )
        else:
            async_dismiss_alarm_notification(hass, entry)

    _async_update_notification()
    return coordinator.async_add_listener(_async_update_notification)
