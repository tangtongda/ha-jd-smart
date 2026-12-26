"""Constants for the JD Smart integration."""

from collections.abc import Iterable, Mapping
from datetime import timedelta
import logging

DOMAIN = "jd_smart"
LOGGER = logging.getLogger(__package__)

DEFAULT_SCAN_INTERVAL = timedelta(seconds=60)
FAST_POLL_INTERVAL = timedelta(seconds=2)
FAST_POLL_DURATION = timedelta(seconds=10)
AUTH_REFRESH_RETRY_DELAYS = (
    timedelta(minutes=5),
    timedelta(minutes=10),
    timedelta(minutes=20),
    timedelta(minutes=40),
    timedelta(minutes=60),
)

CONF_APP_VERSION = "app_version"
CONF_LAST_APP_VERSION = "last_app_version"
CONF_CATEGORY_ID = "category_id"
CONF_CATEGORY_NAME = "category_name"
CONF_CHANNEL = "channel"
CONF_COOKIE = "cookie"
CONF_CURL = "curl"
CONF_CONFIG_TYPE = "config_type"
CONF_DEVICE_ID = "device_id"
CONF_DEVICE_MODEL = "device_model"
CONF_DEVICE_NAME = "device_name"
CONF_DEVICE_TYPE = "device_type"
CONF_DEVICES = "devices"
CONF_DETAIL_TYPE = "detail_type"
CONF_FEED_ID = "feed_id"
CONF_PLATFORM = "platform"
CONF_PLATFORM_VERSION = "platform_version"
CONF_PIN = "pin"
CONF_SGM_CONTEXT = "sgm_context"
CONF_TGT = "tgt"
CONF_USER_AGENT = "user_agent"

DEFAULT_APP_VERSION = "2.5.1"
DEFAULT_CHANNEL = "76161171"
DEFAULT_DEVICE_ID = "1780721316039153856527"
DEFAULT_DEVICE_MODEL = "Pixel 8"
DEFAULT_PLATFORM = "Android"
DEFAULT_PLATFORM_VERSION = "14"
DEFAULT_USER_AGENT = "android"

JD_SMART_BASE_URL = "https://api.smart.jd.com"
SNAPSHOT_PATH = "/c/service/integration/v1/getDeviceSnapshot_v1"
CONTROL_PATH = "/c/service/integration/v1/controlDevice_v1"
DEVICE_LIST_PATH = "/c/service/devmanager/v2/getDevicesAndCategory"

APP_KEY = "a188caaf009839ba200bb55bb8fa38407a595c2a"
HMAC_KEY = "e685c8d1daa7e4dec8821a3df41c0b34a56db779"

ATTR_MANUFACTURER = "JD Smart"
UPDATE_AUTH_FAILURE_THRESHOLD = 3

DEVICE_TYPE_AIR_CONDITIONER = "air_conditioner"
DEVICE_TYPE_SMART_PLUG = "smart_plug"
DEVICE_TYPE_DEHUMIDIFIER = "dehumidifier"
# A category this integration has no entity mapping for yet. Such a device is
# still added: every stream of its snapshot is shown as it is, so the mapping
# can be worked out from real values instead of guessed.
DEVICE_TYPE_GENERIC = "generic"
DEVICE_TYPE_BY_CATEGORY = {
    "101001": DEVICE_TYPE_AIR_CONDITIONER,
    "102006": DEVICE_TYPE_DEHUMIDIFIER,
    "102010": DEVICE_TYPE_SMART_PLUG,
}
AIR_CONDITIONER_REQUIRED_STREAMS = frozenset({"power", "mode", "settemp"})
SMART_PLUG_REQUIRED_STREAMS = frozenset({"Power"})
# A dehumidifier (seen on a Deye DYD-W20A3, JD edition) reports ten streams:
# Power, HumiditySet, CurrentHumidity, CurrentTemperature, Mode, Wind,
# BabyLock, WaterLevel, Defrost and Error. The first two are what the
# humidifier entity cannot do without.
DEHUMIDIFIER_REQUIRED_STREAMS = frozenset({"Power", "HumiditySet"})
REQUIRED_STREAMS_BY_DEVICE_TYPE = {
    DEVICE_TYPE_AIR_CONDITIONER: AIR_CONDITIONER_REQUIRED_STREAMS,
    DEVICE_TYPE_DEHUMIDIFIER: DEHUMIDIFIER_REQUIRED_STREAMS,
    DEVICE_TYPE_SMART_PLUG: SMART_PLUG_REQUIRED_STREAMS,
}
PULL_REQUEST_URL = "https://github.com/orangeboyChen/ha-jd-smart/pulls"


def auth_refresh_notification_ids(
    entry_id: str, feed_ids: tuple[str, ...] = ()
) -> tuple[str, ...]:
    """Return current and legacy notification IDs for an entry."""
    return (
        f"{DOMAIN}_{entry_id}_auth_refresh_failed",
        f"{DOMAIN}_token_refresh_failed",
        *(f"{DOMAIN}_{feed_id}_token_refresh_failed" for feed_id in feed_ids),
    )


def resolve_device_type(device: Mapping[str, object]) -> str:
    """Return the type a configured device is set up as.

    An entry written before device types existed has none and is an air
    conditioner. A device added while its category had no mapping was stored
    as generic; it takes its real type as soon as the category is mapped, so
    nothing has to be removed and added again after an update.
    """
    if CONF_DEVICE_TYPE not in device:
        return DEVICE_TYPE_AIR_CONDITIONER
    stored = str(device[CONF_DEVICE_TYPE] or "")
    if stored and stored != DEVICE_TYPE_GENERIC:
        return stored
    category_id = str(device.get(CONF_CATEGORY_ID) or "")
    return DEVICE_TYPE_BY_CATEGORY.get(category_id, DEVICE_TYPE_GENERIC)


def resolve_stream_id(streams: Mapping[str, object], wanted: str) -> str | None:
    """Return the actual stream id matching ``wanted``, ignoring case.

    The cloud reports the same logical stream under different casings
    (``power`` for air conditioners, ``Power`` for plugs), so entity code
    must resolve the real key instead of assuming one spelling.
    """
    if wanted in streams:
        return wanted
    folded = wanted.casefold()
    for stream_id in streams:
        if str(stream_id).casefold() == folded:
            return str(stream_id)
    return None


def has_required_streams(
    streams: Mapping[str, object], required: Iterable[str]
) -> bool:
    """Return whether every required stream id is present, ignoring case."""
    return all(resolve_stream_id(streams, name) is not None for name in required)
