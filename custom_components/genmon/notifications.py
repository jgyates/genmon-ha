"""Show controller alarms in Home Assistant's Notifications panel."""
from __future__ import annotations

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.singleton import singleton
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .coordinator import GenmonCoordinator

_STORAGE_KEY = f"{DOMAIN}.alarm_dismissals"


class _AlarmDismissalStorage:
    """Share persisted dismissals across Genmon entries and reloads."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store = Store[dict[str, str]](hass, 1, _STORAGE_KEY)
        self._dismissed: dict[str, str] | None = None

    async def async_load(self) -> dict[str, str]:
        if self._dismissed is None:
            saved = await self._store.async_load()
            if self._dismissed is None:
                self._dismissed = saved or {}
        return self._dismissed

    @callback
    def async_save(self, dismissed: dict[str, str]) -> None:
        # Home Assistant flushes pending Store writes on shutdown.
        self._store.async_delay_save(dismissed.copy)


@singleton(_STORAGE_KEY)
def _dismissal_storage(hass: HomeAssistant) -> _AlarmDismissalStorage:
    return _AlarmDismissalStorage(hass)


def _notification_id(entry: ConfigEntry) -> str:
    return f"{DOMAIN}_{entry.entry_id}_alarm"


async def async_remove_alarm_notification(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Remove the notification and saved dismissal for a deleted generator."""
    persistent_notification.async_dismiss(hass, _notification_id(entry))
    storage = _dismissal_storage(hass)
    dismissed = await storage.async_load()
    if dismissed.pop(entry.entry_id, None) is not None:
        storage.async_save(dismissed)


async def async_track_alarm_notifications(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: GenmonCoordinator
) -> None:
    """Post current and future controller alarms for this entry."""
    storage = _dismissal_storage(hass)
    dismissed = await storage.async_load()
    notification_id = _notification_id(entry)
    last_alarm: str | None = None

    @callback
    def _async_notification_updated(
        update: persistent_notification.UpdateType,
        notifications: dict[str, persistent_notification.Notification],
    ) -> None:
        if (
            update == persistent_notification.UpdateType.REMOVED
            and last_alarm
            and (removed := notifications.get(notification_id)) is not None
            and removed["message"] == last_alarm
        ):
            dismissed[entry.entry_id] = last_alarm
            storage.async_save(dismissed)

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
        if alarm and alarm == dismissed.get(entry.entry_id):
            return
        if dismissed.pop(entry.entry_id, None) is not None:
            storage.async_save(dismissed)

        if alarm:
            persistent_notification.async_create(
                hass,
                alarm,
                title=f"{entry.title} — Generator Alarm",
                notification_id=notification_id,
            )
        else:
            persistent_notification.async_dismiss(hass, notification_id)

    entry.async_on_unload(
        persistent_notification.async_register_callback(hass, _async_notification_updated)
    )
    entry.async_on_unload(coordinator.async_add_listener(_async_update_notification))
    _async_update_notification()
