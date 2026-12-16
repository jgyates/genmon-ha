"""Report Genmon software updates through Home Assistant's update platform."""
from __future__ import annotations

from awesomeversion import AwesomeVersionCompareException

from homeassistant.components.update import ATTR_SKIPPED_VERSION, UpdateEntity
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import GenmonConfigEntry
from .const import DOMAIN
from .coordinator import GenmonCoordinator
from .entity import GenmonEntity
from .notifications import (
    CLEARED,
    GenmonNotification,
    async_dismiss_notification,
    async_track_notification,
)

MONITOR_STATS = "Monitor/Generator Monitor Stats"
CHANGELOG_URL = "https://github.com/jgyates/genmon/blob/master/changelog.md"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GenmonConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add a software update entity for this Genmon instance."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([GenmonUpdateEntity(coordinator)])


class GenmonUpdateEntity(GenmonEntity, UpdateEntity):
    """Expose the update status reported by Genmon."""

    _attr_title = "Genmon"
    _attr_release_url = CHANGELOG_URL

    def __init__(self, coordinator: GenmonCoordinator) -> None:
        super().__init__(coordinator, "genmon_software", "Genmon Software")

    async def async_added_to_hass(self) -> None:
        """Track notifications while the update entity is enabled."""
        await super().async_added_to_hass()
        refresh, stop_tracking = await async_track_notification(
            self.coordinator, "update", "Genmon Software Update", self._update_notification
        )

        @callback
        def _async_skip_changed(event: Event[EventStateChangedData]) -> None:
            old_state = event.data["old_state"]
            new_state = event.data["new_state"]
            old_skipped = old_state.attributes.get(ATTR_SKIPPED_VERSION) if old_state else None
            if new_state is None:
                return
            new_skipped = new_state.attributes.get(ATTR_SKIPPED_VERSION)
            if new_skipped != old_skipped:
                refresh(old_skipped if new_skipped is None else None)

        unsubscribe_skip = async_track_state_change_event(
            self.hass, [self.entity_id], _async_skip_changed
        )

        @callback
        def _async_stop_notifications() -> None:
            unsubscribe_skip()
            stop_tracking()
            async_dismiss_notification(self.hass, self.coordinator.config_entry, "update")

        self.async_on_remove(_async_stop_notifications)

    @property
    def installed_version(self) -> str | None:
        """Return the running Genmon version from the current state."""
        for version in (
            self._get_raw_value("gui_status/version"),
            self._get_raw_value(f"{MONITOR_STATS}/Generator Monitor Version"),
            self.coordinator.info.get("version"),
        ):
            if isinstance(version, str) and version.strip():
                return version.strip()
        return None

    @property
    def latest_version(self) -> str | None:
        """Return the available version or the installed version if up to date."""
        version = self._get_raw_value(f"{MONITOR_STATS}/Update Version")
        if isinstance(version, str) and version.strip():
            return version.strip()

        # HA's update entity needs a version even if Genmon signals an update.
        if self._update_available is False:
            return self.installed_version
        return None

    @property
    def _update_available(self) -> bool | None:
        """Return the update flag even if genhalink filters the version."""
        available = self._get_raw_value("gui_status/UpdateAvailable")
        if isinstance(available, bool):
            return available
        monitor_flag = self._get_raw_value(f"{MONITOR_STATS}/Update Available")
        if monitor_flag in ("Yes", "No"):
            return monitor_flag == "Yes"
        return None

    def _update_notification(self) -> GenmonNotification | None:
        """Describe the currently offered update for the Notifications bell."""
        installed = self.installed_version
        latest = self.latest_version
        skipped = (self.state_attributes or {}).get(ATTR_SKIPPED_VERSION)
        if skipped and (latest == skipped or (latest is None and self._update_available is True)):
            return GenmonNotification(skipped, "", skipped=True)

        web_url = self.device_info["configuration_url"]
        if latest is None or installed is None:
            if self._update_available is True:
                return GenmonNotification(
                    f"pending:{installed or ''}",
                    "A Genmon software update is available. See the available version and "
                    f"install it in the [Genmon web interface]({web_url}). "
                    f"[Changelog]({CHANGELOG_URL})",
                )
            if self._update_available is False:
                return CLEARED
            return None

        if latest == installed:
            return CLEARED
        try:
            if not self.version_is_newer(latest, installed):
                return CLEARED
        except AwesomeVersionCompareException:
            # Match the update entity when Genmon's versions cannot be ordered.
            pass

        return GenmonNotification(
            latest,
            f"Genmon {latest} is available. Installed version is {installed}. "
            f"Install the update in the [Genmon web interface]({web_url}). "
            f"[Changelog]({CHANGELOG_URL})",
        )
