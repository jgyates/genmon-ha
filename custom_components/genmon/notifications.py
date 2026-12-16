"""Show Genmon alarms and updates in Home Assistant's Notifications panel."""
from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .coordinator import GenmonCoordinator


class GenmonNotification(NamedTuple):
    """Notification content and the key used to remember a dismissal."""

    key: str
    message: str


CLEARED = GenmonNotification("", "")


class _DismissalStorage:
    """Share persisted dismissals across Genmon entries and reloads."""

    def __init__(self, hass: HomeAssistant, storage_key: str) -> None:
        self._store = Store[dict[str, str]](hass, 1, storage_key)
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


def _dismissal_storage(hass: HomeAssistant, kind: str) -> _DismissalStorage:
    storage_key = f"{DOMAIN}.{kind}_dismissals"
    if storage_key not in hass.data:
        hass.data[storage_key] = _DismissalStorage(hass, storage_key)
    return hass.data[storage_key]


async def async_remove_notifications(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove notifications and saved dismissals for a deleted generator."""
    for kind in ("alarm", "update"):
        persistent_notification.async_dismiss(hass, f"{DOMAIN}_{entry.entry_id}_{kind}")
        storage = _dismissal_storage(hass, kind)
        dismissed = await storage.async_load()
        if dismissed.pop(entry.entry_id, None) is not None:
            storage.async_save(dismissed)


async def async_track_notification(
    coordinator: GenmonCoordinator,
    kind: str,
    title: str,
    get_notification: Callable[[], GenmonNotification | None],
) -> None:
    """Refresh the notification on coordinator updates. None means unknown."""
    hass = coordinator.hass
    entry = coordinator.config_entry
    storage = _dismissal_storage(hass, kind)
    dismissed = await storage.async_load()
    notification_id = f"{DOMAIN}_{entry.entry_id}_{kind}"
    last_notification: GenmonNotification | None = None

    @callback
    def _async_notification_updated(
        update: persistent_notification.UpdateType,
        notifications: dict[str, persistent_notification.Notification],
    ) -> None:
        if (
            update == persistent_notification.UpdateType.REMOVED
            and last_notification
            and last_notification.key
            and (removed := notifications.get(notification_id)) is not None
            and removed["message"] == last_notification.message
        ):
            dismissed[entry.entry_id] = last_notification.key
            storage.async_save(dismissed)

    @callback
    def _async_update_notification() -> None:
        nonlocal last_notification
        if not coordinator.last_update_success or not coordinator.data:
            return

        current = get_notification()
        if current is None or current == last_notification:
            return

        last_notification = current
        if current.key and current.key == dismissed.get(entry.entry_id):
            return
        if dismissed.pop(entry.entry_id, None) is not None:
            storage.async_save(dismissed)

        if current == CLEARED:
            persistent_notification.async_dismiss(hass, notification_id)
        else:
            persistent_notification.async_create(
                hass,
                current.message,
                title=f"{entry.title} — {title}",
                notification_id=notification_id,
            )

    entry.async_on_unload(
        persistent_notification.async_register_callback(hass, _async_notification_updated)
    )
    entry.async_on_unload(coordinator.async_add_listener(_async_update_notification))
    _async_update_notification()


async def async_track_alarm_notifications(coordinator: GenmonCoordinator) -> None:
    """Post current and future controller alarms for this entry."""

    def _notification() -> GenmonNotification | None:
        status = coordinator.data.get("Status")
        engine = status.get("Engine") if isinstance(status, dict) else None
        if not isinstance(engine, dict) or not engine:
            return None

        # Genmon omits the alarm field or sends an empty string when clear.
        message = engine.get("System In Alarm", "")
        if not isinstance(message, str):
            return None
        alarm = message.strip()
        return GenmonNotification(alarm, alarm) if alarm else CLEARED

    await async_track_notification(coordinator, "alarm", "Generator Alarm", _notification)
