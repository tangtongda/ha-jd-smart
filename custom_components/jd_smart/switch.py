"""Switch platform for JD Smart."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import JdSmartConfigEntry
from .const import (
    DEVICE_TYPE_AIR_CONDITIONER,
    DEVICE_TYPE_DEHUMIDIFIER,
    DEVICE_TYPE_SMART_PLUG,
    resolve_stream_id,
)
from .entity import JdSmartEntity


@dataclass(frozen=True, kw_only=True)
class JdSmartSwitchDescription(SwitchEntityDescription):
    """JD Smart switch description.

    Most streams are a plain 0/1. A switch can also stand for one value of a
    stream that has two: on writes ``on_value`` and off writes ``off_value``.
    """

    stream_id: str
    on_value: int = 1
    off_value: int = 0


SWITCHES: tuple[JdSmartSwitchDescription, ...] = (
    JdSmartSwitchDescription(
        key="bglight", stream_id="bglight", translation_key="backlight"
    ),
    JdSmartSwitchDescription(
        key="scrdispaly", stream_id="scrdispaly", translation_key="display"
    ),
    JdSmartSwitchDescription(
        key="ecomode", stream_id="ecomode", translation_key="powerful"
    ),
)

# Smart plugs expose a single binary mains switch. The appliance reports it as
# ``Power`` (title case) while air conditioners use lowercase ``power``, so the
# plug description carries the exact stream id seen in its snapshot.
PLUG_SWITCHES: tuple[JdSmartSwitchDescription, ...] = (
    JdSmartSwitchDescription(
        key="power", stream_id="Power", translation_key="power"
    ),
)


# A dehumidifier's power belongs to its humidifier entity. What is left for
# switches is the child lock, and its mode once more: the humidifier entity
# already offers both modes, but Apple Home shows a dehumidifier without any,
# so clothes drying (Mode 2, against 4 for dehumidifying) is also a switch
# that a HomeKit bridge can carry.
DEHUMIDIFIER_SWITCHES: tuple[JdSmartSwitchDescription, ...] = (
    JdSmartSwitchDescription(
        key="child_lock", stream_id="BabyLock", translation_key="child_lock"
    ),
    JdSmartSwitchDescription(
        key="clothes_drying",
        stream_id="Mode",
        translation_key="clothes_drying",
        on_value=2,
        off_value=4,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JdSmartConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up JD Smart switches."""
    entities: list[JdSmartSwitch] = []
    for coordinator in entry.runtime_data.coordinators.values():
        if coordinator.device_type == DEVICE_TYPE_AIR_CONDITIONER:
            descriptions = SWITCHES
        elif coordinator.device_type == DEVICE_TYPE_SMART_PLUG:
            descriptions = PLUG_SWITCHES
        elif coordinator.device_type == DEVICE_TYPE_DEHUMIDIFIER:
            descriptions = DEHUMIDIFIER_SWITCHES
        else:
            continue
        streams = coordinator.data.streams if coordinator.data else None
        entities.extend(
            JdSmartSwitch(coordinator, description)
            for description in descriptions
            if streams is None
            or resolve_stream_id(streams, description.stream_id) is not None
        )
    async_add_entities(entities)


class JdSmartSwitch(JdSmartEntity, SwitchEntity):
    """JD Smart stream switch."""

    entity_description: JdSmartSwitchDescription

    def __init__(
        self,
        coordinator,
        description: JdSmartSwitchDescription,
    ) -> None:
        """Initialize switch."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.translation_key

    @property
    def _stream_id(self) -> str:
        """Return the snapshot stream id, matching case-insensitively."""
        return (
            resolve_stream_id(self.streams, self.entity_description.stream_id)
            or self.entity_description.stream_id
        )

    @property
    def is_on(self) -> bool | None:
        """Return switch state."""
        value = self.streams.get(self._stream_id)
        if value in (None, ""):
            return None
        description = self.entity_description
        if value == str(description.on_value):
            return True
        if (description.on_value, description.off_value) == (1, 0):
            # A plain 0/1 stream: anything but 1 is off, as it always was.
            return False
        # One value of a two-valued stream: a third value is neither.
        return False if value == str(description.off_value) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn switch on."""
        await self._control(self.entity_description.on_value)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn switch off."""
        await self._control(self.entity_description.off_value)

    async def _control(self, value: int) -> None:
        """Control helper."""
        try:
            await self.coordinator.async_control_streams({self._stream_id: value})
        except Exception as err:
            raise HomeAssistantError("Unable to control JD Smart") from err

