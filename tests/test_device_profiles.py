"""Tests for JD Smart server device profiles."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.climate import ClimateEntityFeature

from custom_components.jd_smart.api import JdSmartDevice, _parse_devices
from custom_components.jd_smart.climate import JdSmartClimate, _supported_features
from custom_components.jd_smart.config_flow import (
    CONF_SELECTED_DEVICES,
    JdSmartAcConfigFlow,
    _device_type,
    _entry_device,
    _notify_unsupported_devices,
    _split_supported_devices,
)
from custom_components.jd_smart.const import (
    CONF_CATEGORY_ID,
    CONF_CONFIG_TYPE,
    CONF_DEVICE_TYPE,
    CONF_DEVICES,
    DEVICE_TYPE_AIR_CONDITIONER,
    DEVICE_TYPE_GENERIC,
    DEVICE_TYPE_SMART_PLUG,
    PULL_REQUEST_URL,
)


def test_parse_device_profile_from_server_card() -> None:
    """Parse a device's category and card configuration types."""
    devices = _parse_devices(
        {
            "platform_list": [
                {
                    "cards": [
                        {
                            "feed_id": "feed-id",
                            "card_name": "Air conditioner",
                            "category_id": 101001,
                            "category_name": "Air conditioner",
                            "config_type": 1113,
                            "detail_type": 0,
                        }
                    ]
                }
            ]
        }
    )

    assert devices == [
        JdSmartDevice(
            feed_id="feed-id",
            name="Air conditioner",
            category_id="101001",
            category_name="Air conditioner",
            config_type="1113",
            detail_type="0",
        )
    ]


def test_parse_device_profile_from_grouped_server_response() -> None:
    """Inherit category metadata from the platform grouping when needed."""
    devices = _parse_devices(
        {
            "platform_list": [
                {
                    "category_id": 101001,
                    "category_name": "Air conditioner",
                    "cards": [
                        {
                            "feed_id": "feed-id",
                            "card_name": "Air conditioner",
                            "config_type": 1113,
                        }
                    ],
                }
            ]
        }
    )

    assert devices[0].category_id == "101001"
    assert devices[0].category_name == "Air conditioner"


def test_supported_category_accepts_multiple_card_configurations() -> None:
    """Route an air conditioner without depending on its card configuration."""
    device = JdSmartDevice(
        feed_id="feed-id",
        name="Air conditioner",
        category_id="101001",
        config_type="another-card-configuration",
    )

    assert _device_type(device) == DEVICE_TYPE_AIR_CONDITIONER
    assert _entry_device(device) == {
        "feed_id": "feed-id",
        "device_name": "Air conditioner",
        CONF_CATEGORY_ID: "101001",
        "category_name": "",
        CONF_CONFIG_TYPE: "another-card-configuration",
        "detail_type": "",
        CONF_DEVICE_TYPE: DEVICE_TYPE_AIR_CONDITIONER,
    }


def test_unsupported_category_creates_pull_request_notification(hass) -> None:
    """Guide users to contribute support for an unknown device category."""
    device = JdSmartDevice(
        feed_id="feed-id",
        name="Unsupported device",
        category_id="999999",
        category_name="Unsupported category",
        config_type="42",
    )

    supported, unsupported = _split_supported_devices([device])

    assert supported == []
    assert unsupported == [device]
    with patch(
        "custom_components.jd_smart.config_flow.persistent_notification.async_create"
    ) as create_notification:
        _notify_unsupported_devices(hass, unsupported)

    message = create_notification.call_args.args[1]
    assert "category_id=999999" in message
    assert "config_type=42" in message
    assert PULL_REQUEST_URL in message


async def test_selecting_unsupported_device_adds_it_as_generic(hass) -> None:
    """An unknown category is added as a generic device, with a notification."""
    device = JdSmartDevice(
        feed_id="feed-id",
        name="Unsupported device",
        category_id="999999",
        config_type="42",
    )
    flow = JdSmartAcConfigFlow()
    flow.hass = hass
    flow._devices = [device]
    flow._auth_data = {}

    with (
        patch(
            "custom_components.jd_smart.config_flow.persistent_notification.async_create"
        ) as create_notification,
        patch.object(
            flow, "async_create_entry", return_value={"type": "create_entry"}
        ) as create_entry,
    ):
        result = await flow.async_step_select_device(
            {CONF_SELECTED_DEVICES: [device.feed_id]}
        )

    assert result == {"type": "create_entry"}
    create_notification.assert_called_once()
    data = create_entry.call_args.kwargs["data"]
    assert data[CONF_DEVICES] == [
        {
            "feed_id": "feed-id",
            "device_name": "Unsupported device",
            CONF_CATEGORY_ID: "999999",
            "category_name": "",
            CONF_CONFIG_TYPE: "42",
            "detail_type": "",
            CONF_DEVICE_TYPE: DEVICE_TYPE_GENERIC,
        }
    ]


def test_generic_device_gets_one_raw_sensor_per_stream() -> None:
    """Every stream of an unmapped device is shown with its raw value."""
    from custom_components.jd_smart.sensor import JdSmartRawStreamSensor

    coordinator = MagicMock()
    coordinator.feed_id = "feed-id"
    coordinator.device_name = "Dehumidifier"
    coordinator.data.streams = {"Power": "1", "SetHumidity": "50", "Empty": ""}

    power = JdSmartRawStreamSensor(coordinator, "Power")
    humidity = JdSmartRawStreamSensor(coordinator, "SetHumidity")
    empty = JdSmartRawStreamSensor(coordinator, "Empty")

    assert power.unique_id == "feed-id_raw_Power"
    assert power.name == "Power"
    assert power.native_value == "1"
    assert humidity.native_value == "50"
    assert empty.native_value is None


async def test_sensor_setup_creates_raw_sensors_only_for_generic_devices(hass) -> None:
    """A generic device gets raw sensors and none of the typed ones."""
    from custom_components.jd_smart.sensor import (
        JdSmartRawStreamSensor,
        async_setup_entry,
    )

    generic = MagicMock()
    generic.feed_id = "generic-feed"
    generic.device_name = "Dehumidifier"
    generic.device_type = DEVICE_TYPE_GENERIC
    generic.data.streams = {"curtemp": "20", "Power": "1"}
    entry = MagicMock()
    entry.runtime_data.coordinators = {"generic-feed": generic}
    added: list = []

    await async_setup_entry(hass, entry, lambda entities: added.extend(entities))

    assert [type(entity) for entity in added] == [JdSmartRawStreamSensor] * 2
    assert [entity.name for entity in added] == ["Power", "curtemp"]


def test_climate_features_follow_available_optional_streams() -> None:
    """Do not expose controls for unavailable climate streams."""
    features = _supported_features({"power": "1", "mode": "0", "settemp": "25"})

    assert features == (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )


async def test_climate_turn_on_uses_mode_from_remote_snapshot() -> None:
    """Power on with the last mode reported by the device, even while off."""
    coordinator = MagicMock()
    coordinator.feed_id = "feed-id"
    coordinator.device_name = "Air conditioner"
    coordinator.data.streams = {"power": "0", "mode": "2", "settemp": "25"}
    coordinator.async_control_streams = AsyncMock()
    climate = JdSmartClimate(coordinator)

    await climate.async_turn_on()

    coordinator.async_control_streams.assert_awaited_once_with({"power": 1, "mode": 2})


async def test_climate_turn_off_sends_only_power() -> None:
    """Power off leaves the selected mode stream alone."""
    coordinator = MagicMock()
    coordinator.feed_id = "feed-id"
    coordinator.device_name = "Air conditioner"
    coordinator.data.streams = {"power": "1", "mode": "2", "settemp": "25"}
    coordinator.async_control_streams = AsyncMock()
    climate = JdSmartClimate(coordinator)

    await climate.async_turn_off()

    coordinator.async_control_streams.assert_awaited_once_with({"power": 0})


async def test_climate_turn_on_uses_auto_without_remote_mode() -> None:
    """Use auto when the device snapshot has no recognized mode."""
    coordinator = MagicMock()
    coordinator.feed_id = "feed-id"
    coordinator.device_name = "Air conditioner"
    coordinator.data.streams = {"power": "0", "mode": "", "settemp": "25"}
    coordinator.async_control_streams = AsyncMock()
    climate = JdSmartClimate(coordinator)

    await climate.async_turn_on()

    coordinator.async_control_streams.assert_awaited_once_with({"power": 1, "mode": 4})


def test_smart_plug_category_is_recognized() -> None:
    """Route server category 102010 to the smart-plug device type."""
    device = JdSmartDevice(
        feed_id="plug-feed-id",
        name="Living room plug",
        category_id="102010",
        category_name="Socket",
        config_type="1115",
    )

    assert _device_type(device) == DEVICE_TYPE_SMART_PLUG
    assert _entry_device(device)[CONF_DEVICE_TYPE] == DEVICE_TYPE_SMART_PLUG


def test_plug_and_air_conditioner_are_both_supported() -> None:
    """A plug and an air conditioner can be added in one selection."""
    plug = JdSmartDevice(
        feed_id="plug-feed-id", name="Plug", category_id="102010"
    )
    air_conditioner = JdSmartDevice(
        feed_id="ac-feed-id", name="AC", category_id="101001"
    )

    supported, unsupported = _split_supported_devices([plug, air_conditioner])

    assert [device.feed_id for device in supported] == ["plug-feed-id", "ac-feed-id"]
    assert unsupported == []


def test_required_streams_match_case_insensitively() -> None:
    """Match the plug's title-case stream ids against lowercase requirements."""
    from custom_components.jd_smart.const import (
        AIR_CONDITIONER_REQUIRED_STREAMS,
        SMART_PLUG_REQUIRED_STREAMS,
        has_required_streams,
    )

    plug_streams = {
        "Power": "1",
        "Mode": "0",
        "ScreenDisplay": "1",
        "CurrentPowerSum": "0",
    }
    assert has_required_streams(plug_streams, SMART_PLUG_REQUIRED_STREAMS)
    assert not has_required_streams(plug_streams, AIR_CONDITIONER_REQUIRED_STREAMS)
    assert has_required_streams(
        {"POWER": "1", "power": "1"}, SMART_PLUG_REQUIRED_STREAMS
    )


async def test_plug_switch_controls_title_case_power_stream() -> None:
    """The plug switch reads and writes the exact ``Power`` stream id."""
    from custom_components.jd_smart.switch import PLUG_SWITCHES, JdSmartSwitch

    coordinator = MagicMock()
    coordinator.feed_id = "plug-feed-id"
    coordinator.device_name = "Plug"
    coordinator.data.streams = {"Power": "1", "Mode": "0"}
    coordinator.async_control_streams = AsyncMock()
    switch = JdSmartSwitch(coordinator, PLUG_SWITCHES[0])

    assert switch.is_on is True

    coordinator.data.streams = {"Power": "0", "Mode": "0"}
    assert switch.is_on is False

    await switch.async_turn_on()
    coordinator.async_control_streams.assert_awaited_once_with({"Power": 1})

    coordinator.async_control_streams.reset_mock()
    await switch.async_turn_off()
    coordinator.async_control_streams.assert_awaited_once_with({"Power": 0})


async def test_plug_switch_tolerates_lowercase_snapshot() -> None:
    """Fall back to a lower-case snapshot key if the cloud changes casing."""
    from custom_components.jd_smart.switch import PLUG_SWITCHES, JdSmartSwitch

    coordinator = MagicMock()
    coordinator.feed_id = "plug-feed-id"
    coordinator.device_name = "Plug"
    coordinator.data.streams = {"power": "1"}
    coordinator.async_control_streams = AsyncMock()
    switch = JdSmartSwitch(coordinator, PLUG_SWITCHES[0])

    assert switch.is_on is True
    await switch.async_turn_off()
    coordinator.async_control_streams.assert_awaited_once_with({"power": 0})


def test_translations_define_plug_power_switch() -> None:
    """Every translation exposes `power` as a sibling of `powerful`."""
    import json
    from pathlib import Path

    base = Path("custom_components/jd_smart")
    files = [
        base / "strings.json",
        base / "translations" / "en.json",
        base / "translations" / "zh-Hans.json",
    ]
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        switches = data["entity"]["switch"]
        assert "power" in switches, f"{path} missing switch.power"
        assert switches["power"]["name"], f"{path} has an empty switch.power name"
        # `power` must not be nested inside `powerful`
        assert "power" not in switches["powerful"], f"{path} nested power in powerful"
        assert switches["powerful"]["name"], f"{path} broke the powerful label"


def test_plug_sensor_uses_distinct_key_from_power_switch() -> None:
    """The power sensor must not reuse the switch's `power` entity key."""
    from custom_components.jd_smart.sensor import PLUG_SENSORS
    from custom_components.jd_smart.switch import PLUG_SWITCHES

    sensor_keys = {description.key for description in PLUG_SENSORS}
    switch_keys = {description.key for description in PLUG_SWITCHES}

    assert "current_power" in sensor_keys
    assert sensor_keys.isdisjoint(switch_keys), (
        f"plug sensor keys {sensor_keys} collide with switch keys {switch_keys}"
    )


def test_plug_power_sensor_describes_watts() -> None:
    """CurrentPowerSum is instantaneous power in watts, not energy."""
    from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
    from homeassistant.const import UnitOfPower

    from custom_components.jd_smart.sensor import PLUG_SENSORS

    description = next(d for d in PLUG_SENSORS if d.key == "current_power")
    assert description.stream_id == "CurrentPowerSum"
    assert description.device_class is SensorDeviceClass.POWER
    assert description.state_class is SensorStateClass.MEASUREMENT
    assert description.native_unit_of_measurement == UnitOfPower.WATT


async def test_plug_power_sensor_reads_live_watts() -> None:
    """The power sensor converts the raw stream into a float and keeps the raw value."""
    from custom_components.jd_smart.sensor import PLUG_SENSORS, JdSmartSensor

    coordinator = MagicMock()
    coordinator.feed_id = "plug-feed"
    coordinator.device_name = "Plug"
    coordinator.data.streams = {"Power": "1", "CurrentPowerSum": "3"}

    description = next(d for d in PLUG_SENSORS if d.key == "current_power")
    sensor = JdSmartSensor(coordinator, description)

    assert sensor.unique_id == "plug-feed_current_power"
    assert sensor.native_value == 3.0
    assert sensor.extra_state_attributes == {
        "raw_value": "3",
        "stream_id": "CurrentPowerSum",
    }

    coordinator.data.streams = {"Power": "1", "CurrentPowerSum": "17"}
    assert sensor.native_value == 17.0


async def test_plug_power_sensor_handles_missing_and_bad_values() -> None:
    """A missing or non-numeric stream reports unknown instead of raising."""
    from custom_components.jd_smart.sensor import PLUG_SENSORS, JdSmartSensor

    coordinator = MagicMock()
    coordinator.feed_id = "plug-feed"
    coordinator.device_name = "Plug"
    description = next(d for d in PLUG_SENSORS if d.key == "current_power")

    coordinator.data.streams = {"Power": "1"}
    sensor = JdSmartSensor(coordinator, description)
    assert sensor.native_value is None
    assert sensor.extra_state_attributes is None

    coordinator.data.streams = {"Power": "1", "CurrentPowerSum": ""}
    assert sensor.native_value is None

    coordinator.data.streams = {"Power": "1", "CurrentPowerSum": "n/a"}
    assert sensor.native_value is None


async def test_plug_sensor_tolerates_lowercase_stream() -> None:
    """Fall back to a differently cased stream id if the cloud changes it."""
    from custom_components.jd_smart.sensor import PLUG_SENSORS, JdSmartSensor

    coordinator = MagicMock()
    coordinator.feed_id = "plug-feed"
    coordinator.device_name = "Plug"
    coordinator.data.streams = {"power": "1", "currentpowersum": "5"}

    description = next(d for d in PLUG_SENSORS if d.key == "current_power")
    sensor = JdSmartSensor(coordinator, description)

    assert sensor.native_value == 5.0
    assert sensor.extra_state_attributes["stream_id"] == "currentpowersum"


def test_dehumidifier_category_maps_to_its_own_type() -> None:
    """The dehumidifier category is recognized and no longer generic."""
    from custom_components.jd_smart.const import DEVICE_TYPE_DEHUMIDIFIER

    device = JdSmartDevice(
        feed_id="feed-id", name="Dehumidifier", category_id="102006"
    )

    assert _device_type(device) == DEVICE_TYPE_DEHUMIDIFIER
    assert _entry_device(device)[CONF_DEVICE_TYPE] == DEVICE_TYPE_DEHUMIDIFIER


def test_generic_device_takes_its_type_once_the_category_is_mapped() -> None:
    """A device stored as generic is set up by what its category means now."""
    from custom_components.jd_smart.const import (
        DEVICE_TYPE_DEHUMIDIFIER,
        resolve_device_type,
    )

    stored_generic = {CONF_DEVICE_TYPE: DEVICE_TYPE_GENERIC, CONF_CATEGORY_ID: "102006"}
    still_unknown = {CONF_DEVICE_TYPE: DEVICE_TYPE_GENERIC, CONF_CATEGORY_ID: "999999"}
    plug = {CONF_DEVICE_TYPE: DEVICE_TYPE_SMART_PLUG, CONF_CATEGORY_ID: "102006"}

    assert resolve_device_type(stored_generic) == DEVICE_TYPE_DEHUMIDIFIER
    assert resolve_device_type(still_unknown) == DEVICE_TYPE_GENERIC
    # A type that was stored on purpose is never second-guessed.
    assert resolve_device_type(plug) == DEVICE_TYPE_SMART_PLUG
    # An entry older than device types is an air conditioner.
    assert resolve_device_type({"feed_id": "legacy"}) == DEVICE_TYPE_AIR_CONDITIONER


DEHUMIDIFIER_STREAMS = {
    "BabyLock": "0",
    "CurrentHumidity": "30",
    "CurrentTemperature": "7",
    "Defrost": "0",
    "Error": "0",
    "HumiditySet": "50",
    "Mode": "4",
    "Power": "0",
    "WaterLevel": "0",
    "Wind": "4",
}


def _dehumidifier_coordinator(streams: dict[str, str]) -> MagicMock:
    coordinator = MagicMock()
    coordinator.feed_id = "feed-id"
    coordinator.device_name = "Dehumidifier"
    coordinator.data.streams = streams
    coordinator.async_control_streams = AsyncMock()
    return coordinator


def test_dehumidifier_reads_power_and_humidity() -> None:
    """The entity reports power, target and measured humidity from the streams."""
    from homeassistant.components.humidifier import HumidifierDeviceClass

    from custom_components.jd_smart.humidifier import JdSmartDehumidifier

    off = JdSmartDehumidifier(_dehumidifier_coordinator(DEHUMIDIFIER_STREAMS))
    on = JdSmartDehumidifier(
        _dehumidifier_coordinator({**DEHUMIDIFIER_STREAMS, "Power": "1"})
    )
    blank = JdSmartDehumidifier(_dehumidifier_coordinator({"Power": "", "HumiditySet": "x"}))

    assert off.device_class is HumidifierDeviceClass.DEHUMIDIFIER
    assert off.unique_id == "feed-id_dehumidifier"
    assert off.is_on is False
    assert on.is_on is True
    assert off.target_humidity == 50
    assert off.current_humidity == 30
    assert (off.min_humidity, off.max_humidity) == (25, 80)
    assert blank.is_on is None
    assert blank.target_humidity is None
    assert blank.current_humidity is None


def test_dehumidifier_names_its_two_modes() -> None:
    """Mode 4 is dehumidifying and mode 2 is clothes drying."""
    from homeassistant.components.humidifier import HumidifierEntityFeature

    from custom_components.jd_smart.humidifier import JdSmartDehumidifier

    dehumidify = JdSmartDehumidifier(_dehumidifier_coordinator(DEHUMIDIFIER_STREAMS))
    drying = JdSmartDehumidifier(
        _dehumidifier_coordinator(
            {**DEHUMIDIFIER_STREAMS, "Mode": "2", "HumiditySet": "25", "Wind": "2"}
        )
    )
    unknown = JdSmartDehumidifier(
        _dehumidifier_coordinator({**DEHUMIDIFIER_STREAMS, "Mode": "9"})
    )
    no_mode = JdSmartDehumidifier(
        _dehumidifier_coordinator({"Power": "1", "HumiditySet": "50"})
    )

    assert dehumidify.supported_features == HumidifierEntityFeature.MODES
    assert dehumidify.available_modes == ["dehumidify", "clothes_drying"]
    assert dehumidify.mode == "dehumidify"
    assert drying.mode == "clothes_drying"
    assert drying.target_humidity == 25
    # A value nobody has identified is not passed off as a known mode.
    assert unknown.mode is None
    assert no_mode.supported_features == HumidifierEntityFeature(0)
    assert no_mode.mode is None


async def test_dehumidifier_controls_the_streams_it_reads() -> None:
    """Power and target humidity are written under the reported stream ids."""
    from custom_components.jd_smart.humidifier import JdSmartDehumidifier

    coordinator = _dehumidifier_coordinator(DEHUMIDIFIER_STREAMS)
    entity = JdSmartDehumidifier(coordinator)

    await entity.async_turn_on()
    await entity.async_set_humidity(45)
    await entity.async_set_mode("clothes_drying")
    await entity.async_set_mode("dehumidify")
    await entity.async_turn_off()

    assert [call.args[0] for call in coordinator.async_control_streams.await_args_list] == [
        {"Power": 1},
        {"HumiditySet": 45},
        {"Mode": 2},
        {"Mode": 4},
        {"Power": 0},
    ]


async def test_dehumidifier_refuses_a_mode_it_does_not_know() -> None:
    """Nothing is sent for a mode that has no known value."""
    import pytest
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.jd_smart.humidifier import JdSmartDehumidifier

    coordinator = _dehumidifier_coordinator(DEHUMIDIFIER_STREAMS)
    entity = JdSmartDehumidifier(coordinator)

    with pytest.raises(HomeAssistantError):
        await entity.async_set_mode("sleep")

    coordinator.async_control_streams.assert_not_awaited()


async def test_dehumidifier_gets_sensors_and_child_lock(hass) -> None:
    """A dehumidifier gets its readings and a child lock, not raw sensors."""
    from custom_components.jd_smart.const import DEVICE_TYPE_DEHUMIDIFIER
    from custom_components.jd_smart.sensor import JdSmartRawStreamSensor
    from custom_components.jd_smart.sensor import async_setup_entry as setup_sensors
    from custom_components.jd_smart.switch import async_setup_entry as setup_switches

    coordinator = _dehumidifier_coordinator(DEHUMIDIFIER_STREAMS)
    coordinator.device_type = DEVICE_TYPE_DEHUMIDIFIER
    entry = MagicMock()
    entry.runtime_data.coordinators = {"feed-id": coordinator}
    sensors: list = []
    switches: list = []

    await setup_sensors(hass, entry, lambda entities: sensors.extend(entities))
    await setup_switches(hass, entry, lambda entities: switches.extend(entities))

    assert not any(isinstance(sensor, JdSmartRawStreamSensor) for sensor in sensors)
    values = {sensor.entity_description.key: sensor.native_value for sensor in sensors}
    assert values == {
        "current_humidity": 30.0,
        "current_temperature": 7.0,
        "mode_raw": "4",
        "fan_speed_raw": "4",
        "water_level": "0",
        "defrost": "0",
        "error_code": "0",
    }
    assert [switch.entity_description.key for switch in switches] == [
        "child_lock",
        "clothes_drying",
    ]
    assert switches[0].is_on is False
    await switches[0].async_turn_on()
    coordinator.async_control_streams.assert_awaited_once_with({"BabyLock": 1})


async def test_clothes_drying_switch_stands_for_one_of_the_two_modes() -> None:
    """On is clothes drying (Mode 2), off is dehumidifying (Mode 4)."""
    from custom_components.jd_smart.switch import DEHUMIDIFIER_SWITCHES, JdSmartSwitch

    description = next(d for d in DEHUMIDIFIER_SWITCHES if d.key == "clothes_drying")
    coordinator = _dehumidifier_coordinator(DEHUMIDIFIER_STREAMS)
    switch = JdSmartSwitch(coordinator, description)
    drying = JdSmartSwitch(
        _dehumidifier_coordinator({**DEHUMIDIFIER_STREAMS, "Mode": "2"}), description
    )
    unknown = JdSmartSwitch(
        _dehumidifier_coordinator({**DEHUMIDIFIER_STREAMS, "Mode": "9"}), description
    )

    assert switch.unique_id == "feed-id_clothes_drying"
    assert switch.is_on is False
    assert drying.is_on is True
    # A mode nobody has identified is neither of the two.
    assert unknown.is_on is None

    await switch.async_turn_on()
    await switch.async_turn_off()

    assert [call.args[0] for call in coordinator.async_control_streams.await_args_list] == [
        {"Mode": 2},
        {"Mode": 4},
    ]
