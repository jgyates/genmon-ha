"""Report Genmon software updates through Home Assistant's update platform."""
from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GenmonConfigEntry
from .const import DOMAIN
from .coordinator import GenmonCoordinator
from .entity import GenmonEntity

MONITOR_STATS = "Monitor/Generator Monitor Stats"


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
    _attr_release_url = "https://github.com/jgyates/genmon/blob/master/changelog.md"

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

        # Genmon's GUI status retains the flag even if monitor stats are
        # excluded. A pending update without a version stays unknown in HA.
        available = self._get_raw_value("gui_status/UpdateAvailable")
        if available is False or (
            available is None
            and self._get_raw_value(f"{MONITOR_STATS}/Update Available") == "No"
        ):
            return self.installed_version
        return None
