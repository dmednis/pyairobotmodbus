"""Modbus register definitions for Airobot ventilation units.

Register addresses and metadata based on the Airobot VU Modbus specification.
"""

from enum import StrEnum


class RegisterSpace(StrEnum):
    """Register spaces read as 16-bit words."""

    INPUT = "input"
    HOLDING = "holding"


# ---------------------------------------------------------------------------
# Read-only input registers (FC04) — sensor data and status
# ---------------------------------------------------------------------------

REG_FIRMWARE_VERSION = 1000
REG_EXTRACT_AIR_TEMP = 1001
REG_SUPPLY_AIR_TEMP = 1002
REG_OUTSIDE_AIR_TEMP = 1003
REG_EXHAUST_AIR_TEMP = 1004
REG_EXTRA_TEMP = 1005  # optional, for external humidifier
REG_EXTRACT_AIR_HUMIDITY = 1006
REG_SUPPLY_AIR_HUMIDITY = 1007
REG_OUTSIDE_AIR_HUMIDITY = 1008
REG_EXHAUST_AIR_HUMIDITY = 1009
REG_EXTRA_HUMIDITY = 1010  # optional, for external humidifier
REG_CO2_LEVEL = 1011
REG_SUPPLY_FAN_LEVEL = 1014
REG_EXTRACT_FAN_LEVEL = 1015
REG_SUPPLY_FAN_RPM = 1016
REG_EXTRACT_FAN_RPM = 1017
REG_WORKING_TIME = 1018  # 32-bit, spans 1018-1019, milliseconds
REG_ERROR_FLAGS = 1026  # 32-bit, spans 1026-1027
REG_SERVER_CONNECTED = 1028
REG_VOC = 1029
REG_PM25 = 1031  # 16-bit, μg/m³
REG_HEAT_RECOVERY_EFFICIENCY = 1034
REG_SUPPLY_AIRFLOW = 1051  # m3/h, only with constant flow feature
REG_EXTRACT_AIRFLOW = 1052  # m3/h, only with constant flow feature

# Contiguous read blocks for efficient batch reads
# (start_address, count)
SENSOR_BLOCK_1 = (1000, 12)  # 1000-1011: firmware, temps, humidity, CO2
SENSOR_BLOCK_2 = (1014, 6)  # 1014-1019: fan levels, RPMs, working time
SENSOR_BLOCK_3 = (1026, 4)  # 1026-1029: errors, server connected, VOC
SENSOR_BLOCK_4 = (1031, 4)  # 1031-1034: PM2.5, heat recovery
SENSOR_BLOCK_5 = (1051, 2)  # 1051-1052: airflow
VENTILATION_REASON_BLOCK = (1100, 7)  # One FC04 request, firmware 548+

# ---------------------------------------------------------------------------
# Identity input registers (FC04). The manufacturer specification does not
# document these; see "Undocumented registers" in the README.
# ---------------------------------------------------------------------------

REG_SERIAL_NUMBER = 3000  # 32-bit BCD, low word first
REG_MAC_ADDRESS = 3002  # 3 registers, low byte first in each

IDENTITY_BLOCK = (3000, 5)  # 3000-3004: serial number, MAC address

# Sentinel raw values reported by optional sensors when not installed.
# These are the signed-16 register values; the scaled readings (value / 10)
# are 3276.7 °C and -0.1 % respectively, which the device emits when the
# corresponding extra sensor is absent.
EXTRA_TEMP_ABSENT_RAW = 32767  # 0x7FFF -> 3276.7 °C
EXTRA_HUMIDITY_ABSENT_RAW = -1  # 0xFFFF -> -0.1 %

# ---------------------------------------------------------------------------
# Read/write holding registers (FC03/FC06) — settings and setpoints
# ---------------------------------------------------------------------------

REG_WORKING_MODE = 2000
REG_HUMIDITY_SETPOINT = 2003
REG_CO2_SETPOINT = 2004
REG_MANUAL_FAN_LEVEL = 2005
REG_OVERPRESSURE_FAN_LEVEL = 2007
REG_SETTING_FLAGS = 2009
REG_UI_FLAGS = 2014
REG_UI_FLAGS1 = 2015
# Existing coil-derived states remain authoritative over these raw words.
REG_BOOST_TIMEOUT = 2010  # 32-bit, spans 2010-2011, seconds
REG_OVERPRESSURE_TIMEOUT = 2012  # 32-bit, spans 2012-2013, seconds
REG_FILTER_REMINDER_INTERVAL = 2017  # hours
REG_FILTER_REMINDER_ELAPSED = 2018
REG_VOC_SETPOINT = 2034
REG_PM25_SETPOINT = 2064
REG_TEMPORARY_STOP_TIME = 2084  # seconds
# 2084 holds an unrelated word on older firmware, so its API checks this first.
TEMPORARY_STOP_TIME_MIN_FIRMWARE = 546

# Observed optional mappings; readability does not establish write support.
REG_OPERATION_STATUS = 1041
REG_DEVICE_STATUS = 1045
REG_BYPASS_MIN_FAN_LEVEL = 2021
REG_EXCESS_HUMIDITY_MIN_FAN_LEVEL = 2022
REG_AUTO_MAX_FAN_LEVEL = 2023
REG_AUTO_MIN_FAN_LEVEL = 2025
REG_PRESENCE_CO2_THRESHOLD = 2054
REG_IN1_FUNCTION = 2075
REG_IN1_TIMEOUT = 2076

STATUS_BLOCK = (1041, 5)
FAN_SETTINGS_BLOCK = (2021, 5)
PRESENCE_SETTINGS_BLOCK = (2054, 1)
IN1_SETTINGS_BLOCK = (2075, 2)

# Settings read block
SETTINGS_BLOCK_1 = (2000, 1)  # 2000: working mode
SETTINGS_BLOCK_2 = (2003, 6)  # 2003-2008: setpoints, fan levels
SETTINGS_BLOCK_3 = (2009, 6)  # 2009-2014: flags, timeouts, UI flags
SETTINGS_BLOCK_4 = (2015, 4)  # 2015-2018: UI flags1, filter reminder
SETTINGS_BLOCK_5 = (2034, 1)  # 2034: VOC setpoint
SETTINGS_BLOCK_6 = (2064, 1)  # 2064: PM2.5 setpoint

# ---------------------------------------------------------------------------
# Coil registers (FC01/FC05) — boolean controls
# ---------------------------------------------------------------------------

COIL_POWER_ON = 4000
COIL_BYPASS_ON = 4003
COIL_BOOST_ON = 4004
COIL_OVERPRESSURE_ON = 4005
COIL_REBOOT = 4006
COIL_FILTER_ALERT = 4020  # read-only
COIL_HUMIDITY_CONTROL_ENABLE = 4027
COIL_VOC_CONTROL_ENABLE = 4030
COIL_PM_CONTROL_ENABLE = 4031

# Coil read blocks
COIL_BLOCK_1 = (4000, 7)  # 4000-4006: power, bypass, boost, overpressure, reboot
COIL_BLOCK_2 = (4020, 1)  # 4020: filter alert
COIL_BLOCK_3 = (4027, 1)  # 4027: humidity control
COIL_BLOCK_4 = (4030, 7)  # 4030-4036: VOC, PM, modbus

# Error-flag bit values for register 1026 are modelled by the ErrorFlag enum
# in models.py — see that single source of truth rather than redefining them.

# ---------------------------------------------------------------------------
# Write validation limits (min, max) from spec
# ---------------------------------------------------------------------------

LIMITS: dict[int, tuple[int, int]] = {
    REG_WORKING_MODE: (1, 8),
    REG_HUMIDITY_SETPOINT: (50, 950),
    REG_CO2_SETPOINT: (450, 2000),
    REG_MANUAL_FAN_LEVEL: (0, 10),
    REG_OVERPRESSURE_FAN_LEVEL: (0, 10),
    REG_BOOST_TIMEOUT: (180, 3600),
    REG_OVERPRESSURE_TIMEOUT: (180, 3600),
    REG_FILTER_REMINDER_INTERVAL: (720, 8760),
    REG_FILTER_REMINDER_ELAPSED: (0, 65535),
    REG_VOC_SETPOINT: (150, 500),
    REG_PM25_SETPOINT: (10, 500),
    REG_TEMPORARY_STOP_TIME: (60, 65535),
}
