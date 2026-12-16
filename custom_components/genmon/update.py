"""Report Genmon software updates through Home Assistant's update platform."""
from __future__ import annotations

from awesomeversion import AwesomeVersionCompareException

from homeassistant.components.update import UpdateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GenmonConfigEntry
from .const import DOMAIN
from .coordinator import GenmonCoordinator
from .entity import GenmonEntity
from .notifications import CLEARED, GenmonNotification, async_track_notification

MONITOR_STATS = "Monitor/Generator Monitor Stats"
CHANGELOG_URL = "https://github.com/jgyates/genmon/blob/master/changelog.md"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GenmonConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add a software update entity for this Genmon instance."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entity = GenmonUpdateEntity(coordinator)
    async_add_entities([entity])
    await async_track_notification(
        coordinator, "update", "Genmon Software Update", entity.update_notification
    )


class GenmonUpdateEntity(GenmonEntity, UpdateEntity):
    """Expose the update status reported by Genmon."""

    _attr_title = "Genmon"
    _attr_release_url = CHANGELOG_URL

    def __init__(self, coordinator: GenmonCoordinator) -> None:
        super().__init__(coordinator, "genmon_software", "Genmon Software")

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

    def update_notification(self) -> GenmonNotification | None:
        """Describe the currently offered update for the Notifications bell."""
        installed = self.installed_version
        latest = self.latest_version
        web_url = self.device_info["configuration_url"]
        if latest is None or installed is None:
            if self._update_available is True:
                return GenmonNotification(
                    f"pending:{installed or ''}",
                    "A Genmon software update is available. See the available version and "
                    f"install it in the [GenMon web interface]({web_url}). "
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
            f"Install the update in the [GenMon web interface]({web_url}). "
            f"[Changelog]({CHANGELOG_URL})",
        )
