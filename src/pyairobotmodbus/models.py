"""Data models for Airobot ventilation unit state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, IntFlag


class OperatingMode(IntEnum):
    """Device working mode (register 2000)."""

    AUTOMATIC = 1
    MANUAL = 2


class ErrorFlag(IntFlag):
    """Error flags bitmask (register 1026, 32-bit)."""

    NONE = 0
    FIRE_ALARM = 1
    FAN1 = 2
    FAN2 = 4
    SENSOR_1 = 8
    SENSOR_2 = 16
    SENSOR_3 = 32
    SENSOR_4 = 64
    SENSOR_5 = 128
    SENSOR_CO2 = 256
    HEATER = 512
    LOW_SUPPLY = 1024
    FILTER = 2048
    # Specified from the 2026-11-12 specification; not hardware-triggered.
    EXCH_EMPTY = 1 << 12
    MODEL_EMPTY = 1 << 13
    PRESSURE_SEN_SUP = 1 << 14
    PRESSURE_SEN_EXH = 1 << 15
    ERROR_ZONAL_VENT_NO_EXT_CONNECTED = 1 << 16
    CONFIG_TYPE_NOT_SELECT = 1 << 17
    EXT_SENSOR1 = 1 << 27
    EXT_SENSOR2 = 1 << 28
    EXT_NTC1 = 1 << 29
    EXT_NTC2 = 1 << 30
    EXT_WD_RESET = 1 << 31


@dataclass(frozen=True)
class AirobotIdentity:
    """Values that identify a unit, from registers the specification omits."""

    serial_number: str
    """The label's serial without its letter prefix: V01234567 is "01234567"."""

    mac_address: str
    """Lowercase and colon-separated, like ``02:1a:2b:3c:4d:5e``."""


@dataclass(frozen=True)
class AirobotData:
    """Snapshot of all device data.

    Temperatures are in °C, humidity in RH%.
    """

    # Device info
    firmware_version: int

    # Temperatures (°C)
    extract_air_temp: float
    supply_air_temp: float
    outside_air_temp: float
    exhaust_air_temp: float
    extra_temp: float | None  # optional sensor; None when not installed

    # Humidity (RH%)
    extract_air_humidity: float
    supply_air_humidity: float
    outside_air_humidity: float
    exhaust_air_humidity: float
    extra_humidity: float | None  # optional sensor; None when not installed

    # Air quality
    co2_level: int  # ppm
    voc: int  # index 0-500
    pm25: int  # μg/m³

    # Fan status
    supply_fan_level: int
    extract_fan_level: int
    supply_fan_rpm: int
    extract_fan_rpm: int

    # Airflow (m³/h) — only with constant flow feature
    supply_airflow: int
    extract_airflow: int

    # Device status
    working_time_ms: int  # milliseconds since last reset
    error_flags: ErrorFlag
    server_connected: bool
    heat_recovery_efficiency: int  # 0-100%

    # Settings
    operating_mode: OperatingMode
    humidity_setpoint: float  # RH%
    co2_setpoint: int  # ppm
    voc_setpoint: int  # index
    pm25_setpoint: int  # μg/m³
    manual_fan_level: int
    overpressure_fan_level: int
    boost_timeout: int  # seconds
    overpressure_timeout: int  # seconds
    filter_reminder_interval: int  # hours
    filter_reminder_elapsed: int

    # Coil states
    power_on: bool
    bypass_on: bool
    boost_on: bool
    overpressure_on: bool
    filter_alert: bool
    humidity_control_enabled: bool
    voc_control_enabled: bool
    pm_control_enabled: bool


class OperationStatus(IntFlag):
    """App-derived operation reasons (1041); controlling reasons only in auto mode."""

    NONE = 0
    ENERGY_SAVE = 1 << 0
    EXCESS_HUMIDITY = 1 << 1
    ANTIFROST_LIMITED = 1 << 2
    CO2_OVER_LIMIT = 1 << 3
    HUM_OVER_LIMIT = 1 << 4
    VOC_OVER_LIMIT = 1 << 5
    PM_OVER_LIMIT = 1 << 6
    HUM_OUT_HIGH_BYPASS_CLOSED = 1 << 7
    ANTIFROST_STOPPED = 1 << 8
    # Bit positions follow app 3.18; 3.14 put COMMISSION_MODE at bit 9.
    COMMISSION_MODE = 1 << 10


class DeviceStatusFlag(IntFlag):
    """App-derived device status (1045); unnamed bits remain intact."""

    NONE = 0
    BYPASS_GPIO_ON = 1 << 0
    EXT_GPIO_ON = 1 << 1
    HUMIDIFIER_ON = 1 << 2
    EXT_CONNECTED = 1 << 3
    EXT_RELAY_ON = 1 << 4
    EXT_GPI_ON = 1 << 5
    HUMIDIFIER_CONNECTED = 1 << 6
    WIFI_MODULE_CONNECTED = 1 << 7
    FAN_MODE_AIRFLOW = 1 << 8
    # Bit positions follow app 3.18; 3.14 put these at bits 9 and 10.
    FAN_ON_FIX_VOLTAGE = 1 << 10
    LCD_CONNECTED = 1 << 11


class SettingFlag(IntFlag):
    """Raw setting word (2009); AirobotData owns overlapping coil semantics."""

    NONE = 0
    POWER_ON = 1 << 0
    EXT1_ON = 1 << 1
    EXT2_ON = 1 << 2
    BYPASS_ON = 1 << 3
    BOOST_ON = 1 << 4
    OVERPRESSURE_ON = 1 << 5
    REBOOT = 1 << 6
    FACTORY_RESET = 1 << 7
    BETA_RELEASE_SUPPORT = 1 << 8
    DEVICE_DISABLED = 1 << 9
    PAIR_EXT_CLOUD_SENSORS = 1 << 10
    OTA_UPDATE_DONE = 1 << 11
    PAIR_LCD_SENSOR = 1 << 12
    REMOVE_HW_LIMITER = 1 << 13
    EXT_ACTIVATE_RELAY_010V = 1 << 14
    TEST_FAN_VOLTAGE_CONTROL = 1 << 15


class UiFlag(IntFlag):
    """Raw UI word (2014); new meanings are app-derived, not service controls."""

    NONE = 0
    NETICON_ENABLED = 1 << 0
    FIREPLACE_ENABLED = 1 << 1
    POSTHEATER_ON = 1 << 2
    PREHEATER_ON = 1 << 3
    FILTER_ALERT = 1 << 4
    EXT_1_HEATING_ON = 1 << 5
    EXT_1_COOLING_ON = 1 << 6
    EXT2_ON = 1 << 7
    BYPASS_OPEN = 1 << 8
    HEATER_CTRL_MODE = 1 << 9
    AUTOBALANCE_DISABLE = 1 << 10
    HUMIDITY_CONTROL_ENABLE = 1 << 11
    WIFI_START_AP = 1 << 12
    RESET_WIFI_SETTINGS = 1 << 13
    VOC_CONTROL_ENABLE = 1 << 14
    PM_CONTROL_ENABLE = 1 << 15


class UiFlag1(IntFlag):
    """Raw UI word 1 (2015); includes protected service-state bits."""

    NONE = 0
    POSTHEATER_ENABLED = 1 << 0
    EXT1_ENABLED = 1 << 1
    ENGSAVE_ENABLED = 1 << 2
    DO_NOT_USE_RESERVE = 1 << 3
    MODBUS_ON = 1 << 4
    PREHEATER_TEST = 1 << 5
    HUMIDIFIER_ON = 1 << 6
    MANUAL_DRAIN = 1 << 7
    ALARM_FLAG_RST = 1 << 8
    CYL_HOURS_RST = 1 << 9
    CO2_ZERO_CALIBRATION = 1 << 10
    CO2_AUTO_CALIBRATION_DISABLED = 1 << 11
    TEST_EXT_RELAY = 1 << 12
    TEST_EXT_10V_OPEN = 1 << 13
    HUMIDIFIER_TEST = 1 << 14
    BYPASS_TEST = 1 << 15


class In1Function(IntEnum):
    """Observed physical IN1 input modes; unknown future codes stay raw."""

    OVERPRESSURE_AFTER_HOLD = 0
    IMMEDIATE_BOOST = 1
    IMMEDIATE_OVERPRESSURE = 2
    SHORT_BOOST_LONG_OVERPRESSURE = 3


class VentilationReason(IntEnum):
    """Reason codes from input register 1100 (firmware 548 and later)."""

    STARTING = 0
    FIRE_ALARM = 1
    DUCT_OVERHEAT = 2
    SETUP_INCOMPLETE = 3
    WAITING_FOR_SENSORS = 4
    STOPPED_BY_ERROR = 5
    FAN_FAULT_RETRY = 6
    SWITCHED_OFF = 7
    DISABLED = 8
    TEMPORARY_STOP = 9
    FAN_CHECK = 10
    DAMPER_DELAY = 11
    TEST_MODE = 12
    COMMISSIONING = 13
    FROST_PROTECTION_STOP = 14
    CONDENSATION_STOP = 15
    BOOST = 16
    OVERPRESSURE = 17
    LIMITED = 18
    RUNNING = 19


class AutoDriver(IntEnum):
    """What sets fan demand in AUTO mode, from input register 1104."""

    NOT_AT_AUTO_LEVEL = 0
    MINIMUM_LEVEL = 1
    UNIT_CO2 = 2
    ROOM_SENSOR_CO2 = 3
    HUMIDITY = 4
    VOC = 5
    PM25 = 6
    EXCESS_HUMIDITY = 7
    BYPASS_COOLING = 8
    HUMIDIFIER = 9
    ENERGY_SAVING = 10
    MAXIMUM_LEVEL = 11


@dataclass(frozen=True, kw_only=True)
class AirobotVentilationReason:
    """One read of inputs 1100–1106; unknown codes are preserved as integers."""

    reason_code: int
    detail: int
    remaining_seconds: int
    auto_driver_code: int
    requested_fan_level: int
    fan_level_cap: int

    @property
    def reason(self) -> VentilationReason | None:
        """Known interpretation, or None for an unknown reason code."""
        try:
            return VentilationReason(self.reason_code)
        except ValueError:
            return None

    @property
    def auto_driver(self) -> AutoDriver | None:
        """Known interpretation, or None for an unknown AUTO driver code."""
        try:
            return AutoDriver(self.auto_driver_code)
        except ValueError:
            return None


@dataclass(frozen=True, kw_only=True)
class AirobotStatus:
    """Optional status words; None means unsupported, not a zero/absent sensor.

    Interpret operation reasons with caller-supplied operating-mode context: bits
    may remain set in manual mode. No implicit working-mode read is performed.
    """

    operation_status: OperationStatus | None
    device_status: DeviceStatusFlag | None
    unsupported: frozenset[int] = frozenset()

    @property
    def bypass_output(self) -> bool | None:
        """Electrical bypass output, not independently measured damper position."""
        if self.device_status is None:
            return None
        return bool(self.device_status & DeviceStatusFlag.BYPASS_GPIO_ON)


@dataclass(frozen=True, kw_only=True)
class AirobotSettings:
    """Optional mapped settings; raw flag words may differ from coil observations.

    AirobotData remains authoritative for power, bypass-auto and existing control
    states. None fields and unsupported addresses describe this read only.
    """

    setting_flags: SettingFlag | None
    ui_flags: UiFlag | None
    ui_flags1: UiFlag1 | None
    bypass_min_fan_level: int | None
    excess_humidity_min_fan_level: int | None
    auto_max_fan_level: int | None
    auto_min_fan_level: int | None
    presence_co2_threshold: int | None  # ppm
    in1_function_code: int | None
    in1_timeout: int | None  # seconds
    unsupported: frozenset[int] = frozenset()

    @property
    def in1_function(self) -> In1Function | None:
        """Known interpretation, or None for unsupported/unknown raw codes."""
        if self.in1_function_code is None:
            return None
        try:
            return In1Function(self.in1_function_code)
        except ValueError:
            return None

    @property
    def bypass_reported_open(self) -> bool | None:
        """Reported open state, not independent physical-position feedback."""
        if self.ui_flags is None:
            return None
        return bool(self.ui_flags & UiFlag.BYPASS_OPEN)

    @property
    def presence_enabled(self) -> bool | None:
        if self.ui_flags1 is None:
            return None
        return bool(self.ui_flags1 & UiFlag1.ENGSAVE_ENABLED)

    @property
    def adaptive_preheater_enabled(self) -> bool | None:
        if self.ui_flags is None:
            return None
        return bool(self.ui_flags & UiFlag.HEATER_CTRL_MODE)

    @property
    def frost_protection_enabled(self) -> bool | None:
        """App-derived enablement, never actual heater-running feedback."""
        if self.ui_flags is None:
            return None
        return bool(self.ui_flags & UiFlag.PREHEATER_ON)


@dataclass(frozen=True, kw_only=True)
class AirobotSnapshot:
    """Sequential multi-request observation, not a device-atomic transaction."""

    data: AirobotData
    status: AirobotStatus | None = None  # None means not requested
    settings: AirobotSettings | None = None  # None means not requested
