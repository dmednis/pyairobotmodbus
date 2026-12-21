"""Tests for the CLI module."""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from conftest import load_sample
from modbus_connection import (
    IllegalDataAddressError,
    ModbusConnectionError,
    ModbusTcpParams,
)
from modbus_connection.mock import MockModbusConnection, WriteEvent

from pyairobotmodbus.cli import (
    SETTERS,
    _cmd_monitor,
    _cmd_read,
    _cmd_set,
    _format_data,
    _parse_bool,
    _read_identity,
    main,
)
from pyairobotmodbus.client import DEFAULT_UNIT_ID
from pyairobotmodbus.exceptions import AirobotConnectionError, AirobotError
from pyairobotmodbus.models import AirobotData, ErrorFlag, OperatingMode


def _close_coro(coro: Any) -> None:
    """Close coroutine to avoid 'coroutine was never awaited' warnings."""
    coro.close()


def _make_data(**overrides: Any) -> AirobotData:
    """Build an AirobotData with sensible defaults, allowing overrides."""
    defaults: dict[str, Any] = dict(
        firmware_version=300,
        extract_air_temp=21.5,
        supply_air_temp=22.0,
        outside_air_temp=5.0,
        exhaust_air_temp=-1.0,
        extra_temp=0.0,
        extract_air_humidity=65.0,
        supply_air_humidity=60.0,
        outside_air_humidity=80.0,
        exhaust_air_humidity=40.0,
        extra_humidity=0.0,
        co2_level=450,
        voc=150,
        pm25=25,
        supply_fan_level=5,
        extract_fan_level=5,
        supply_fan_rpm=1200,
        extract_fan_rpm=1100,
        supply_airflow=120,
        extract_airflow=115,
        working_time_ms=3600000,
        error_flags=ErrorFlag.NONE,
        server_connected=True,
        heat_recovery_efficiency=85,
        operating_mode=OperatingMode.AUTOMATIC,
        humidity_setpoint=60.0,
        co2_setpoint=800,
        voc_setpoint=200,
        pm25_setpoint=50,
        manual_fan_level=5,
        overpressure_fan_level=5,
        boost_timeout=1800,
        overpressure_timeout=1800,
        filter_reminder_interval=4320,
        filter_reminder_elapsed=100,
        power_on=True,
        bypass_on=False,
        boost_on=False,
        overpressure_on=False,
        filter_alert=False,
        humidity_control_enabled=True,
        voc_control_enabled=False,
        pm_control_enabled=False,
    )
    defaults.update(overrides)
    return AirobotData(**defaults)


class TestParseBool:
    def test_true_values(self) -> None:
        for v in ("1", "true", "on", "True", "ON", "TRUE"):
            assert _parse_bool(v) is True

    def test_false_values(self) -> None:
        for v in ("0", "false", "off", "False", "OFF", "FALSE"):
            assert _parse_bool(v) is False

    def test_invalid_value_raises(self) -> None:
        """Invalid boolean strings must raise ValueError, not silently return False."""
        for v in ("wat", "yes", "no", "maybe", "2", ""):
            with pytest.raises(ValueError, match="Invalid boolean"):
                _parse_bool(v)


class TestFormatData:
    def test_basic_output(self) -> None:
        data = _make_data()
        output = _format_data(data)
        assert "=== Device Info ===" in output
        assert "Firmware version:  300" in output
        assert "AUTOMATIC" in output
        assert "ON" in output  # power_on=True
        assert "21.5" in output  # extract_air_temp
        assert "450 ppm" in output  # co2
        assert "120 m3/h" in output  # airflow
        assert "85%" in output  # heat recovery
        assert "Errors:            None" in output

    def test_error_flags_displayed(self) -> None:
        data = _make_data(error_flags=ErrorFlag.FAN1 | ErrorFlag.HEATER)
        output = _format_data(data)
        assert "FAN1" in output
        assert "HEATER" in output

    def test_controls_on_off(self) -> None:
        data = _make_data(
            humidity_control_enabled=True,
            voc_control_enabled=True,
            pm_control_enabled=True,
            boost_on=True,
            overpressure_on=True,
            bypass_on=True,
        )
        output = _format_data(data)
        # humidity/voc/pm control should show ON
        assert "control: ON" in output

    def test_power_off(self) -> None:
        data = _make_data(power_on=False)
        output = _format_data(data)
        assert "Power:             OFF" in output

    def test_filter_alert_yes(self) -> None:
        data = _make_data(filter_alert=True)
        output = _format_data(data)
        assert "Filter alert:      YES" in output


@pytest.fixture
def connection_cls(
    mock_modbus_connection: MockModbusConnection,
) -> Iterator[MagicMock]:
    """Route the CLI's connection to an in-memory unit holding the sample."""
    load_sample(mock_modbus_connection.for_unit(DEFAULT_UNIT_ID))
    with patch(
        "modbus_connection.tmodbus.ModbusConnection",
        return_value=mock_modbus_connection,
    ) as cls:
        yield cls


class TestCmdRead:
    async def test_cmd_read_success(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
    ) -> None:
        args = argparse.Namespace(host="192.168.1.100", port=5020)
        with patch("builtins.print") as mock_print:
            await _cmd_read(args)

        connection_cls.assert_called_once_with(
            ModbusTcpParams(host="192.168.1.100", port=5020)
        )
        mock_print.assert_called_once()
        output = mock_print.call_args.args[0]
        assert "Firmware" in output
        assert "Serial number:     01234567" in output
        assert "MAC address:       02:1a:2b:3c:4d:5e" in output
        assert mock_modbus_connection.connected is False

    async def test_cmd_read_without_identity_block(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
    ) -> None:
        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.fail_read(3000, IllegalDataAddressError(), register_type="input")
        args = argparse.Namespace(host="192.168.1.100", port=502)
        with patch("builtins.print") as mock_print:
            await _cmd_read(args)

        output = mock_print.call_args.args[0]
        assert "Firmware" in output
        assert "Serial number:     n/a" in output
        assert "MAC address:       n/a" in output

    async def test_cmd_read_failure_closes_connection(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
    ) -> None:
        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.fail_requests(ModbusConnectionError("connection reset"))
        args = argparse.Namespace(host="192.168.1.100", port=502)

        with pytest.raises(AirobotConnectionError):
            await _cmd_read(args)

        assert mock_modbus_connection.connected is False


class TestCmdSet:
    @pytest.mark.parametrize(
        ("param", "value", "event"),
        [
            pytest.param(
                "fan_speed",
                "7",
                WriteEvent("holding", 2005, [7], 0x06),
                id="with_converter",
            ),
            pytest.param(
                "reset_filter",
                None,
                WriteEvent("holding", 2018, [0], 0x06),
                id="without_converter",
            ),
        ],
    )
    async def test_set_param(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        param: str,
        value: str | None,
        event: WriteEvent,
    ) -> None:
        writes: list[WriteEvent] = []
        mock_modbus_connection.for_unit(DEFAULT_UNIT_ID).on_write(writes.append)
        args = argparse.Namespace(
            host="192.168.1.100", port=502, param=param, value=value
        )
        with patch("builtins.print"):
            await _cmd_set(args)

        assert writes == [event]
        assert mock_modbus_connection.connected is False

    async def test_set_unknown_param(self) -> None:
        args = argparse.Namespace(
            host="192.168.1.100", port=502, param="nonexistent", value="1"
        )
        with (
            patch("builtins.print") as mock_print,
            pytest.raises(SystemExit, match="1"),
        ):
            await _cmd_set(args)

        # Should have printed the unknown parameter message
        calls = [str(c) for c in mock_print.call_args_list]
        assert any("Unknown parameter" in c for c in calls)
        assert any("Available parameters" in c for c in calls)


class TestCmdMonitor:
    @pytest.mark.parametrize(
        "stop",
        [
            pytest.param(KeyboardInterrupt, id="keyboard_interrupt"),
            pytest.param(asyncio.CancelledError, id="cancelled"),
        ],
    )
    async def test_monitor_stops(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        stop: type[BaseException],
    ) -> None:
        args = argparse.Namespace(host="192.168.1.100", port=502, interval=1)

        with (
            patch("builtins.print") as mock_print,
            patch("pyairobotmodbus.cli.asyncio.sleep", side_effect=stop),
        ):
            await _cmd_monitor(args)

        assert any("01234567" in str(c) for c in mock_print.call_args_list)
        assert mock_modbus_connection.connected is False


class TestMain:
    def test_main_read_command(self) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus", "read", "192.168.1.100"]),
            patch(
                "pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro
            ) as mock_run,
        ):
            main()
            mock_run.assert_called_once()

    def test_main_set_command(self) -> None:
        with (
            patch(
                "sys.argv",
                ["pyairobotmodbus", "set", "192.168.1.100", "fan_speed", "7"],
            ),
            patch(
                "pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro
            ) as mock_run,
        ):
            main()
            mock_run.assert_called_once()

    def test_main_monitor_command(self) -> None:
        with (
            patch(
                "sys.argv",
                [
                    "pyairobotmodbus",
                    "monitor",
                    "192.168.1.100",
                    "--interval",
                    "2",
                ],
            ),
            patch(
                "pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro
            ) as mock_run,
        ):
            main()
            mock_run.assert_called_once()

    def test_main_custom_port(self) -> None:
        with (
            patch(
                "sys.argv",
                ["pyairobotmodbus", "--port", "5020", "read", "10.0.0.1"],
            ),
            patch(
                "pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro
            ) as mock_run,
        ):
            main()
            mock_run.assert_called_once()

    def test_main_keyboard_interrupt(self) -> None:
        def _close_and_raise(coro: Any) -> None:
            coro.close()
            raise KeyboardInterrupt

        with (
            patch("sys.argv", ["pyairobotmodbus", "read", "192.168.1.100"]),
            patch(
                "pyairobotmodbus.cli.asyncio.run",
                side_effect=_close_and_raise,
            ),
        ):
            # Should not raise, just pass silently
            main()

    def test_main_airobot_error(self) -> None:
        def _close_and_raise(coro: Any) -> None:
            coro.close()
            raise AirobotError("test error")

        with (
            patch("sys.argv", ["pyairobotmodbus", "read", "192.168.1.100"]),
            patch(
                "pyairobotmodbus.cli.asyncio.run",
                side_effect=_close_and_raise,
            ),
            patch("builtins.print"),
            pytest.raises(SystemExit, match="1"),
        ):
            main()

    def test_main_set_bad_value_exits_cleanly(self) -> None:
        """Bad converter values must produce clean exit, not traceback."""

        def _run_and_raise(coro: Any) -> None:
            coro.close()
            raise ValueError("invalid literal for int()")

        with (
            patch(
                "sys.argv",
                ["pyairobotmodbus", "set", "192.168.1.100", "fan_speed", "abc"],
            ),
            patch(
                "pyairobotmodbus.cli.asyncio.run",
                side_effect=_run_and_raise,
            ),
            patch("builtins.print"),
            pytest.raises(SystemExit, match="1"),
        ):
            main()

    def test_main_no_command(self) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus"]),
            pytest.raises(SystemExit, match="2"),
        ):
            main()


class TestSettersDict:
    def test_all_setters_have_valid_structure(self) -> None:
        for _name, (method_name, converter, desc) in SETTERS.items():
            assert isinstance(method_name, str)
            assert converter is None or callable(converter)
            assert isinstance(desc, str)

    def test_mode_converter(self) -> None:
        _, converter, _ = SETTERS["mode"]
        assert converter is not None
        assert converter("automatic") == OperatingMode.AUTOMATIC
        assert converter("MANUAL") == OperatingMode.MANUAL

    def test_mode_converter_accepts_short_names(self) -> None:
        """Help text says auto|manual, so those must work."""
        _, converter, _ = SETTERS["mode"]
        assert converter is not None
        assert converter("auto") == OperatingMode.AUTOMATIC
        assert converter("manual") == OperatingMode.MANUAL

    def test_mode_converter_invalid_raises_airobot_error(self) -> None:
        """Invalid mode values must raise a clean error, not raw KeyError."""
        _, converter, _ = SETTERS["mode"]
        assert converter is not None
        with pytest.raises((ValueError, AirobotError)):
            converter("turbo")


class TestMainModule:
    def test_main_module(self) -> None:
        called = False

        def fake_main() -> None:
            nonlocal called
            called = True

        with patch("pyairobotmodbus.cli.main", fake_main):
            import importlib

            import pyairobotmodbus.__main__

            importlib.reload(pyairobotmodbus.__main__)

        assert called


class TestCliIfNameMain:
    @pytest.mark.filterwarnings("ignore:.*found in sys.modules.*:RuntimeWarning")
    def test_cli_module_name_main(self) -> None:
        """Cover the `if __name__ == '__main__': main()` guard in cli.py."""
        import runpy

        with (
            patch("sys.argv", ["pyairobotmodbus", "read", "192.168.1.100"]),
            patch(
                "pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro
            ) as mock_run,
        ):
            runpy.run_module(
                "pyairobotmodbus.cli", run_name="__main__", alter_sys=False
            )
            mock_run.assert_called_once()


class TestMissingBackend:
    """The core install has no Modbus backend; only the cli extra brings one."""

    def test_command_prints_install_hint(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus", "read", "192.168.1.100"]),
            patch.dict(sys.modules, {"modbus_connection.tmodbus": None}),
            patch("pyairobotmodbus.cli.asyncio.run") as mock_run,
            pytest.raises(SystemExit, match="1"),
        ):
            main()

        mock_run.assert_not_called()
        assert "pip install 'pyairobotmodbus[cli]'" in capsys.readouterr().err

    def test_cli_imports_without_backend(self) -> None:
        # A fresh interpreter, so a top-level backend import in the CLI module
        # would crash the console script with a traceback instead.
        script = (
            "import sys\n"
            "sys.modules['tmodbus'] = None\n"
            "sys.argv = ['pyairobotmodbus', 'read', '192.168.1.100']\n"
            "from pyairobotmodbus.cli import main\n"
            "main()\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, check=False
        )

        assert result.returncode == 1
        assert "Traceback" not in result.stderr
        assert "pip install 'pyairobotmodbus[cli]'" in result.stderr


class TestExtendedCli:
    @pytest.mark.parametrize("extended", [False, True])
    async def test_read_uses_selected_path(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        extended: bool,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from pyairobotmodbus import AirobotModbusClient

        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.input.update({1041: [2, 0, 0, 0, 0x8801]})
        unit.holding.update({2021: [3, 4, 9, 0, 2], 2054: [700], 2075: [0, 900]})
        with (
            patch.object(
                AirobotModbusClient, "async_get_snapshot", autospec=True, wraps=None
            ) as snapshot_call,
        ):
            # Only intercept the additive API; legacy remains the real sparse path.
            if extended:
                from pyairobotmodbus import (
                    AirobotSnapshot,
                    AirobotStatus,
                    OperationStatus,
                )

                snapshot_call.return_value = AirobotSnapshot(
                    data=_make_data(),
                    status=AirobotStatus(
                        operation_status=OperationStatus(0x8002), device_status=None
                    ),
                )
            await _cmd_read(
                argparse.Namespace(host="localhost", port=502, extended=extended)
            )
        output = capsys.readouterr().out
        assert snapshot_call.await_count == int(extended)
        assert ("=== Extended" in output) is extended
        if extended:
            assert "raw=0x8002" in output
            assert "UNKNOWN(0x8000)" in output
            assert "unsupported address" in output
            assert "Settings: not requested" in output
            assert "Reason interpretation requires automatic mode" in output
        assert mock_modbus_connection.connected is False

    async def test_monitor_extended_one_client_identity_once(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from pyairobotmodbus import AirobotModbusClient

        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.input.update({1041: [0, 0, 0, 0, 1]})
        unit.holding.update({2014: [0]})
        unit.holding.update({2021: [3, 4, 9, 0, 2], 2054: [700], 2075: [0, 900]})
        with (
            patch(
                "pyairobotmodbus.cli.asyncio.sleep",
                side_effect=[None, asyncio.CancelledError],
            ),
            patch.object(
                AirobotModbusClient,
                "async_get_data",
                side_effect=AssertionError("legacy must not be separately called"),
            ),
            patch(
                "pyairobotmodbus.cli._read_identity",
                wraps=_read_identity,
            ) as identity,
        ):
            await _cmd_monitor(
                argparse.Namespace(
                    host="localhost", port=502, interval=1, extended=True
                )
            )
        output = capsys.readouterr().out
        connection_cls.assert_called_once()
        identity.assert_awaited_once()
        assert output.count("=== Extended") == 2
        assert "IN1 interpretation: OVERPRESSURE_AFTER_HOLD" in output
        assert "Bypass electrical output (not position): ON" in output
        assert "frost_protection_enabled: OFF" in output
        assert "NOT heater-running feedback" in output
        assert mock_modbus_connection.connected is False

    def test_optional_and_not_requested(self) -> None:
        from pyairobotmodbus import AirobotSnapshot, OperationStatus
        from pyairobotmodbus.cli import _format_optional, _format_snapshot

        assert _format_optional(None) == "unsupported address"
        assert _format_optional(False) == "OFF"
        assert _format_optional(OperationStatus.NONE) == "raw=0x0000 (NONE)"
        output = _format_snapshot(AirobotSnapshot(data=_make_data()))
        assert "Status: not requested" in output
        assert "Settings: not requested" in output

    @pytest.mark.parametrize("mask", [1 << 26, (1 << 26) | int(ErrorFlag.FAN1)])
    def test_unknown_faults_not_none(self, mask: int) -> None:
        output = _format_data(_make_data(error_flags=ErrorFlag(mask)))
        assert "UNKNOWN(0x4000000)" in output
        assert "Errors:            None" not in output
        assert "Bypass automatic:" in output
        assert "Resettable uptime:" in output
        assert "after preheat" in output
        assert "Device-reported efficiency" in output

    @pytest.mark.parametrize("command", ["read", "monitor"])
    def test_main_extended(self, command: str) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus", command, "localhost", "--extended"]),
            patch("pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro) as run,
        ):
            main()
        run.assert_called_once()


class TestExperimentalCli:
    async def test_selected_read_raw_hypothesis_unsupported(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from pyairobotmodbus.cli import _cmd_experimental_read

        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.input.update({1033: [0], 1046: [0x7FFF]})
        unit.fail_read(1049, IllegalDataAddressError(), register_type="input")
        unit.holding.update({2001: [0xFFF6]})
        args = argparse.Namespace(
            host="localhost",
            port=502,
            keys=[
                "unknown_input_1033",
                "possible_marker_1046",
                "supply_pressure_candidate",
                "target_temperature_candidate",
            ],
        )
        await _cmd_experimental_read(args)
        output = capsys.readouterr().out
        assert "input 1033; raw=0x0000" in output
        assert "raw=0x7FFF" in output
        assert "input 1049; raw=unsupported address" in output
        assert "Evidence: Observed address; unknown meaning" in output
        assert "Meaning/units unvalidated or unknown" in output
        assert "HYPOTHESIS signed_tenths_celsius: -1.0 °C (unvalidated)" in output
        assert "Pa" not in output

    async def test_duplicate_keys_no_connection(self) -> None:
        from pyairobotmodbus.cli import _cmd_experimental_read

        with patch("pyairobotmodbus.cli._open_client") as opened:
            with pytest.raises(ValueError, match="Duplicate"):
                await _cmd_experimental_read(
                    argparse.Namespace(keys=["unknown_input_1033"] * 2)
                )
        opened.assert_not_called()

    @pytest.mark.parametrize(
        ("control", "value", "address", "expected"),
        [
            ("bypass_min_fan_level", "4", 2021, 4),
            ("excess_humidity_min_fan_level", "5", 2022, 5),
            ("presence_co2_threshold", "800", 2054, 800),
            ("in1_function", "3", 2075, 3),
            ("in1_timeout", "900", 2076, 900),
            ("presence_enabled", "on", 4034, True),
            ("adaptive_preheater_enabled", "off", 4025, False),
            ("auto_fan_limits", None, 2025, 4),
        ],
    )
    async def test_all_named_setters(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
        capsys: pytest.CaptureFixture[str],
        control: str,
        value: str | None,
        address: int,
        expected: int | bool,
    ) -> None:
        from pyairobotmodbus.cli import _cmd_experimental_set

        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        unit.holding.update({2021: [2, 2, 8, 0, 2], 2054: [700], 2075: [0, 1800]})
        args = argparse.Namespace(
            host="localhost",
            port=502,
            control=control,
            value=value,
            minimum=4 if control == "auto_fan_limits" else None,
            maximum=None,
            acknowledge_unvalidated=True,
        )
        writes: list[WriteEvent] = []
        unit.on_write(writes.append)
        await _cmd_experimental_set(args)
        assert len(writes) == 1
        assert writes[0].address == address
        assert writes[0].values == [expected]
        output = capsys.readouterr().out
        assert "readback_matched; evidence=UNVALIDATED" in output
        assert "ACK=True" in output
        assert f"observed={expected}" in output
        assert "NOT manufacturer limits" in output
        assert "light flicker" in output
        assert "not physical/persistence validation" in output
        if control == "auto_fan_limits":
            assert "Requested holding 2023=8" in output
            assert "attempted=False, ACK=False, observed=8" in output

    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"acknowledge_unvalidated": False}, "acknowledge-unvalidated"),
            ({"control": "auto_fan_limits", "value": "4"}, "positional value"),
            ({"control": "auto_fan_limits", "value": None}, "minimum and/or"),
            ({"minimum": 4}, "only to auto_fan_limits"),
            ({"value": None}, "Provide a value"),
        ],
    )
    async def test_invalid_syntax_no_connection(
        self, overrides: dict[str, Any], message: str
    ) -> None:
        from pyairobotmodbus.cli import _cmd_experimental_set

        args = dict(
            control="in1_function",
            value="2",
            minimum=None,
            maximum=None,
            acknowledge_unvalidated=True,
        )
        args.update(overrides)
        with patch("pyairobotmodbus.cli._open_client") as opened:
            with pytest.raises(ValueError, match=message):
                await _cmd_experimental_set(argparse.Namespace(**args))
        opened.assert_not_called()

    @pytest.mark.parametrize(
        "argv",
        [
            ["experimental-read", "localhost", "unknown_input_1033"],
            [
                "experimental-set",
                "localhost",
                "presence_enabled",
                "on",
                "--acknowledge-unvalidated",
            ],
        ],
    )
    def test_main_dispatch(self, argv: list[str]) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus", *argv]),
            patch("pyairobotmodbus.cli.asyncio.run", side_effect=_close_coro) as run,
        ):
            main()
        run.assert_called_once()

    @pytest.mark.parametrize(
        "argv",
        [
            ["experimental-read", "localhost", "1033"],
            ["experimental-set", "localhost", "presence_enabled", "on"],
            [
                "experimental-set",
                "localhost",
                "factory_reset",
                "on",
                "--acknowledge-unvalidated",
            ],
        ],
    )
    def test_parser_rejects_unselected_or_ungated(self, argv: list[str]) -> None:
        with (
            patch("sys.argv", ["pyairobotmodbus", *argv]),
            patch("pyairobotmodbus.cli._open_client") as opened,
            pytest.raises(SystemExit, match="2"),
        ):
            main()
        opened.assert_not_called()

    def test_structured_failure_display(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from pyairobotmodbus import (
            AirobotExperimentalWriteError,
            ExperimentalControlSpace,
            ExperimentalWriteOutcome,
            ExperimentalWriteState,
            ExperimentalWriteStep,
            ExperimentalWriteValue,
        )

        requested = ExperimentalWriteValue(
            space=ExperimentalControlSpace.HOLDING, address=2021, value=5
        )
        outcome = ExperimentalWriteOutcome(
            control="bypass_min_fan_level",
            requested=(requested,),
            steps=(
                ExperimentalWriteStep(
                    requested=requested,
                    attempted=True,
                    acknowledged=True,
                    observed=4,
                    state=ExperimentalWriteState.MISMATCH,
                ),
            ),
            state=ExperimentalWriteState.MISMATCH,
        )

        def fail(coro: Any) -> None:
            coro.close()
            raise AirobotExperimentalWriteError("readback differed", outcome=outcome)

        with (
            patch(
                "sys.argv",
                [
                    "pyairobotmodbus",
                    "experimental-set",
                    "localhost",
                    "bypass_min_fan_level",
                    "5",
                    "--acknowledge-unvalidated",
                ],
            ),
            patch("pyairobotmodbus.cli.asyncio.run", side_effect=fail),
            pytest.raises(SystemExit, match="1"),
        ):
            main()
        output = capsys.readouterr().err
        assert "mismatch; evidence=UNVALIDATED" in output
        assert "ACK=True, observed=4" in output
        assert "delayed apply, clamping or concurrent changes" in output
        assert "Error: readback differed" in output

    @pytest.mark.parametrize("state", ["rejected", "outcome_unknown", "partial"])
    def test_unsuccessful_states_never_claim_verified(self, state: str) -> None:
        from pyairobotmodbus import (
            ExperimentalControlSpace,
            ExperimentalWriteOutcome,
            ExperimentalWriteState,
            ExperimentalWriteStep,
            ExperimentalWriteValue,
        )
        from pyairobotmodbus.cli import _format_outcome

        requested = ExperimentalWriteValue(
            space=ExperimentalControlSpace.COIL, address=4034, value=True
        )
        outcome = ExperimentalWriteOutcome(
            control="presence_enabled",
            requested=(requested,),
            steps=(
                ExperimentalWriteStep(
                    requested=requested,
                    attempted=True,
                    state=ExperimentalWriteState(state),
                ),
            ),
            state=ExperimentalWriteState(state),
        )
        output = _format_outcome(outcome)
        assert f"presence_enabled: {state}; evidence=UNVALIDATED" in output
        assert "ACK=False, observed=None" in output
        assert "readback_matched" not in output
        assert "may leave applied or partial state" in output

    async def test_invalid_policy_no_wire_requests(
        self,
        connection_cls: MagicMock,
        mock_modbus_connection: MockModbusConnection,
    ) -> None:
        from pyairobotmodbus.cli import _cmd_experimental_set

        unit = mock_modbus_connection.for_unit(DEFAULT_UNIT_ID)
        with (
            patch.object(unit, "write_register") as write,
            patch.object(unit, "read_holding_registers") as read,
            pytest.raises(ValueError),
        ):
            await _cmd_experimental_set(
                argparse.Namespace(
                    host="localhost",
                    port=502,
                    control="bypass_min_fan_level",
                    value="0",
                    minimum=None,
                    maximum=None,
                    acknowledge_unvalidated=True,
                )
            )
        write.assert_not_called()
        read.assert_not_called()

    def test_unknown_in1_code_preserved(self) -> None:
        from pyairobotmodbus import AirobotSettings, AirobotSnapshot
        from pyairobotmodbus.cli import _format_snapshot

        settings = AirobotSettings(
            setting_flags=None,
            ui_flags=None,
            ui_flags1=None,
            bypass_min_fan_level=None,
            excess_humidity_min_fan_level=None,
            auto_min_fan_level=None,
            auto_max_fan_level=None,
            presence_co2_threshold=None,
            in1_function_code=99,
            in1_timeout=None,
        )
        output = _format_snapshot(AirobotSnapshot(data=_make_data(), settings=settings))
        assert "in1_function_code: 99" in output
        assert "IN1 interpretation: unknown/unsupported" in output
        assert "bypass_reported_open: unsupported address" in output

    def test_absent_sensors_distinct_from_unsupported(self) -> None:
        output = _format_data(_make_data(extra_temp=None, extra_humidity=None))
        assert output.count("absent sensor") == 2
        assert "unsupported address" not in output
