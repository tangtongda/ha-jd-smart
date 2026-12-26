"""Humidifier platform for JD Smart: dehumidifiers."""

from __future__ import annotations

from typing import Any

from homeassistant.components.humidifier import (
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    DEHUMIDIFIER_REQUIRED_STREAMS,
    DEVICE_TYPE_DEHUMIDIFIER,
    has_required_streams,
    resolve_stream_id,
)
from .coordinator import JdSmartConfigEntry
from .entity import JdSmartEntity

# What the Deye panel accepts as a target; the cloud does not report a range.
MIN_HUMIDITY = 25
MAX_HUMIDITY = 80

POWER_STREAM = "Power"
TARGET_STREAM = "HumiditySet"
CURRENT_STREAM = "CurrentHumidity"
MODE_STREAM = "Mode"

MODE_DEHUMIDIFY = "dehumidify"
MODE_CLOTHES_DRYING = "clothes_drying"
# Read off a Deye DYD-W20A3 while its two modes were switched in the JD app.
# In clothes drying the appliance sets its own target (25 %) and fan speed.
VALUE_TO_MODE = {
    "4": MODE_DEHUMIDIFY,
    "2": MODE_CLOTHES_DRYING,
}
MODE_TO_VALUE = {mode: value for value, mode in VALUE_TO_MODE.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JdSmartConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up JD Smart dehumidifiers."""
    async_add_entities(
        JdSmartDehumidifier(coordinator)
        for coordinator in entry.runtime_data.coordinators.values()
        if coordinator.device_type == DEVICE_TYPE_DEHUMIDIFIER
        if (
            coordinator.data is None
            or has_required_streams(
                coordinator.data.streams, DEHUMIDIFIER_REQUIRED_STREAMS
            )
        )
    )


class JdSmartDehumidifier(JdSmartEntity, HumidifierEntity):
    """A dehumidifier: power, the humidity it works towards, and its mode.

    Fan speed is left out on purpose. The cloud reports it as a bare number
    (``Wind``) whose meaning is not known yet; it is shown as a sensor until
    it is.
    """

    _attr_name = None
    _attr_translation_key = "dehumidifier"
    _attr_device_class = HumidifierDeviceClass.DEHUMIDIFIER
    _attr_supported_features = HumidifierEntityFeature(0)
    _attr_min_humidity = MIN_HUMIDITY
    _attr_max_humidity = MAX_HUMIDITY

    def __init__(self, coordinator) -> None:
        """Initialize the dehumidifier."""
        super().__init__(coordinator, "dehumidifier")
        # Only a device that reports a mode gets a mode to choose.
        if resolve_stream_id(self.streams, MODE_STREAM) is not None:
            self._attr_supported_features = HumidifierEntityFeature.MODES
            self._attr_available_modes = list(MODE_TO_VALUE)

    def _stream(self, wanted: str) -> str | None:
        """Return a stream's value, matching its id case-insensitively."""
        stream_id = resolve_stream_id(self.streams, wanted)
        if stream_id is None:
            return None
        value = self.streams.get(stream_id)
        return None if value == "" else value

    @property
    def is_on(self) -> bool | None:
        """Return whether the dehumidifier is switched on."""
        value = self._stream(POWER_STREAM)
        if value is None:
            return None
        return value == "1"

    @property
    def target_humidity(self) -> float | None:
        """Return the humidity the dehumidifier works towards."""
        return _number(self._stream(TARGET_STREAM))

    @property
    def current_humidity(self) -> float | None:
        """Return the humidity the dehumidifier measures."""
        return _number(self._stream(CURRENT_STREAM))

    @property
    def mode(self) -> str | None:
        """Return the mode, or None for a value this integration cannot name."""
        value = self._stream(MODE_STREAM)
        if value is None:
            return None
        return VALUE_TO_MODE.get(value)

    async def async_set_mode(self, mode: str) -> None:
        """Switch between dehumidifying and clothes drying."""
        if mode not in MODE_TO_VALUE:
            raise HomeAssistantError(f"Unknown JD Smart dehumidifier mode: {mode}")
        await self._control(MODE_STREAM, int(MODE_TO_VALUE[mode]))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the dehumidifier on."""
        await self._control(POWER_STREAM, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the dehumidifier off."""
        await self._control(POWER_STREAM, 0)

    async def async_set_humidity(self, humidity: int) -> None:
        """Set the humidity to work towards."""
        await self._control(TARGET_STREAM, int(humidity))

    async def _control(self, wanted: str, value: int) -> None:
        """Send one stream to the device under the id it reports it with."""
        stream_id = resolve_stream_id(self.streams, wanted) or wanted
        try:
            await self.coordinator.async_control_streams({stream_id: value})
        except Exception as err:
            raise HomeAssistantError("Unable to control JD Smart") from err


def _number(value: str | None) -> float | None:
    """Return a stream value as a number, or None when it is not one."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
