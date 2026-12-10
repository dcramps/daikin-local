"""Constants."""

from datetime import timedelta

DOMAIN = "daikin_local"
MANUFACTURER = "Daikin"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_PORT = 8081
FALLBACK_PORTS = (8081, 80)
DEFAULT_SCAN_INTERVAL = 5
MIN_SCAN_INTERVAL = 1

MODE_OFF = 0
MODE_HEAT = 1
MODE_COOL = 2
MODE_AUTO = 3
MODE_EMERGENCY_HEAT = 4
MODE_FAN = 5
MODE_DRY = 6

FAN_OFF = 0
FAN_ON = 1
FAN_SCHEDULE = 2

FAN_MODES = {FAN_OFF: "off", FAN_ON: "on", FAN_SCHEDULE: "schedule"}
FAN_MODES_INV = {v: k for k, v in FAN_MODES.items()}

# /query/info equipment state
EQUIPMENT_STATES = {
    1: "Cooling",
    2: "Overcooling to dehumidify",
    3: "Heating",
    4: "Fan",
    5: "Idle",
    6: "Waiting to cool",
    7: "Waiting to heat",
    8: "Auxiliary heat",
}

FAN_CIRCULATE = {0: "Off", 1: "On", 2: "Scheduled"}
FAN_CIRCULATE_INV: dict[str, int] = {v: k for k, v in FAN_CIRCULATE.items()}

UPDATE_INTERVAL = timedelta(seconds=DEFAULT_SCAN_INTERVAL)
