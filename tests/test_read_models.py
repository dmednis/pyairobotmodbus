"""New immutable read shapes, bit names and root exports."""

from dataclasses import FrozenInstanceError, fields
from enum import IntFlag

import pytest

import pyairobotmodbus as api
from pyairobotmodbus import (
    AirobotSettings,
    AirobotStatus,
    DeviceStatusFlag,
    ErrorFlag,
    In1Function,
    OperationStatus,
    SettingFlag,
    UiFlag,
    UiFlag1,
)


@pytest.mark.parametrize(
    ("enum", "names"),
    [
        (
            OperationStatus,
            (
                "ENERGY_SAVE EXCESS_HUMIDITY ANTIFROST_LIMITED CO2_OVER_LIMIT "
                "HUM_OVER_LIMIT VOC_OVER_LIMIT PM_OVER_LIMIT "
                "HUM_OUT_HIGH_BYPASS_CLOSED "
                "ANTIFROST_STOPPED - COMMISSION_MODE"
            ),
        ),
        (
            DeviceStatusFlag,
            (
                "BYPASS_GPIO_ON EXT_GPIO_ON HUMIDIFIER_ON EXT_CONNECTED EXT_RELAY_ON "
                "EXT_GPI_ON HUMIDIFIER_CONNECTED WIFI_MODULE_CONNECTED "
                "FAN_MODE_AIRFLOW "
                "- FAN_ON_FIX_VOLTAGE LCD_CONNECTED"
            ),
        ),
        (
            SettingFlag,
            (
                "POWER_ON EXT1_ON EXT2_ON BYPASS_ON BOOST_ON OVERPRESSURE_ON REBOOT "
                "FACTORY_RESET BETA_RELEASE_SUPPORT DEVICE_DISABLED "
                "PAIR_EXT_CLOUD_SENSORS "
                "OTA_UPDATE_DONE PAIR_LCD_SENSOR REMOVE_HW_LIMITER "
                "EXT_ACTIVATE_RELAY_010V "
                "TEST_FAN_VOLTAGE_CONTROL"
            ),
        ),
        (
            UiFlag,
            (
                "NETICON_ENABLED FIREPLACE_ENABLED POSTHEATER_ON PREHEATER_ON "
                "FILTER_ALERT "
                "EXT_1_HEATING_ON EXT_1_COOLING_ON EXT2_ON BYPASS_OPEN "
                "HEATER_CTRL_MODE "
                "AUTOBALANCE_DISABLE HUMIDITY_CONTROL_ENABLE WIFI_START_AP "
                "RESET_WIFI_SETTINGS "
                "VOC_CONTROL_ENABLE PM_CONTROL_ENABLE"
            ),
        ),
        (
            UiFlag1,
            (
                "POSTHEATER_ENABLED EXT1_ENABLED ENGSAVE_ENABLED DO_NOT_USE_RESERVE "
                "MODBUS_ON "
                "PREHEATER_TEST HUMIDIFIER_ON MANUAL_DRAIN ALARM_FLAG_RST "
                "CYL_HOURS_RST "
                "CO2_ZERO_CALIBRATION CO2_AUTO_CALIBRATION_DISABLED TEST_EXT_RELAY "
                "TEST_EXT_10V_OPEN HUMIDIFIER_TEST BYPASS_TEST"
            ),
        ),
        (
            ErrorFlag,
            (
                "FIRE_ALARM FAN1 FAN2 SENSOR_1 SENSOR_2 SENSOR_3 SENSOR_4 SENSOR_5 "
                "SENSOR_CO2 "
                "HEATER LOW_SUPPLY FILTER EXCH_EMPTY MODEL_EMPTY PRESSURE_SEN_SUP "
                "PRESSURE_SEN_EXH ERROR_ZONAL_VENT_NO_EXT_CONNECTED "
                "CONFIG_TYPE_NOT_SELECT "
                "- - - - - - - - - "
                "EXT_SENSOR1 EXT_SENSOR2 EXT_NTC1 EXT_NTC2 EXT_WD_RESET"
            ),
        ),
    ],
)
def test_flag_bit_contract(enum: type[IntFlag], names: str) -> None:
    """Names list bits from 0 upwards; ``-`` marks an unnamed bit."""
    words = names.split()
    assert enum(0).name == "NONE"
    assert {flag.name: flag.value for flag in enum} == {
        name: 1 << bit for bit, name in enumerate(words) if name != "-"
    }
    unknown = 1 << (words.index("-") if "-" in words else 31)
    assert int(enum(unknown | 1)) == unknown | 1


def test_in1_codes() -> None:
    assert list(In1Function) == [
        In1Function.OVERPRESSURE_AFTER_HOLD,
        In1Function.IMMEDIATE_BOOST,
        In1Function.IMMEDIATE_OVERPRESSURE,
        In1Function.SHORT_BOOST_LONG_OVERPRESSURE,
    ]
    assert [int(mode) for mode in In1Function] == [0, 1, 2, 3]


def make_settings(ui: UiFlag | None, ui1: UiFlag1 | None) -> AirobotSettings:
    return AirobotSettings(
        setting_flags=None,
        ui_flags=ui,
        ui_flags1=ui1,
        bypass_min_fan_level=None,
        excess_humidity_min_fan_level=None,
        auto_max_fan_level=None,
        auto_min_fan_level=None,
        presence_co2_threshold=None,
        in1_function_code=None,
        in1_timeout=None,
    )


@pytest.mark.parametrize("state", [None, False, True])
def test_nullable_new_properties(state: bool | None) -> None:
    ui = None if state is None else UiFlag(0x308 if state else 0)
    ui1 = None if state is None else UiFlag1(4 if state else 0)
    settings = make_settings(ui, ui1)
    device = None if state is None else DeviceStatusFlag(1 if state else 0)
    status = AirobotStatus(operation_status=None, device_status=device)
    assert settings.bypass_reported_open is state
    assert settings.adaptive_preheater_enabled is state
    assert settings.frost_protection_enabled is state
    assert settings.presence_enabled is state
    assert status.bypass_output is state
    for name in (
        "bypass_auto_enabled",
        "power_on",
        "bypass_on",
        "humidity_control_enabled",
        "voc_control_enabled",
        "pm_control_enabled",
    ):
        assert not hasattr(settings, name)


def test_models_are_frozen_and_payloads_immutable() -> None:
    settings = make_settings(None, None)
    status = AirobotStatus(operation_status=None, device_status=None)
    for group in (settings, status):
        assert isinstance(group.unsupported, frozenset)
        with pytest.raises(FrozenInstanceError):
            field_name = "unsupported"
            setattr(group, field_name, frozenset({1}))
    assert all(f.kw_only for f in fields(AirobotSettings))
    assert all(f.kw_only for f in fields(AirobotStatus))
    assert all(f.kw_only for f in fields(api.AirobotSnapshot))


@pytest.mark.parametrize(
    "name",
    [
        "AirobotSettings",
        "AirobotSnapshot",
        "AirobotStatus",
        "DeviceStatusFlag",
        "ErrorFlag",
        "In1Function",
        "OperationStatus",
        "SettingFlag",
        "UiFlag",
        "UiFlag1",
        "ExperimentalKey",
        "ExperimentalReading",
        "ExperimentalHypothesis",
        "RegisterSpace",
    ],
)
def test_root_exports(name: str) -> None:
    assert name in api.__all__
    assert getattr(api, name).__name__ == name
