"""Simple CLI for testing Airobot ventilation unit Modbus communication."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from enum import IntFlag
from typing import Any

from modbus_connection import ModbusTcpParams

from .client import DEFAULT_PORT, DEFAULT_UNIT_ID, AirobotModbusClient
from .exceptions import AirobotError, AirobotExperimentalWriteError, AirobotReadError
from .experimental import ExperimentalWriteOutcome
from .experimental_readings import ExperimentalKey, ExperimentalReading
from .models import (
    AirobotData,
    AirobotIdentity,
    AirobotSnapshot,
    ErrorFlag,
    OperatingMode,
)
from .registers import (
    LIMITS,
    REG_BOOST_TIMEOUT,
    REG_CO2_SETPOINT,
    REG_FILTER_REMINDER_INTERVAL,
    REG_MANUAL_FAN_LEVEL,
    REG_OVERPRESSURE_FAN_LEVEL,
    REG_OVERPRESSURE_TIMEOUT,
    REG_PM25_SETPOINT,
    REG_VOC_SETPOINT,
)


def _range_hint(reg: int) -> str:
    """Build a CLI range hint (e.g. ``"450-2000"``) from the write LIMITS.

    Keeps the validated range and the displayed range as a single source of
    truth — the values come straight from :data:`LIMITS`.
    """
    low, high = LIMITS[reg]
    return f"{low}-{high}"


def _parse_bool(v: str) -> bool:
    """Parse a string to bool for CLI boolean arguments."""
    low = v.lower()
    if low in ("1", "true", "on"):
        return True
    if low in ("0", "false", "off"):
        return False
    raise ValueError(f"Invalid boolean value: {v!r} (expected on/off, true/false, 1/0)")


def _format_data(data: AirobotData, identity: AirobotIdentity | None = None) -> str:
    """Format device data for display."""
    errors: list[str] = []
    for flag in ErrorFlag:
        if flag != ErrorFlag.NONE and flag in data.error_flags:
            name = flag.name
            if name is not None:
                errors.append(name)

    known_mask = sum(int(flag) for flag in ErrorFlag)
    unknown = int(data.error_flags) & ~known_mask
    if unknown:
        errors.append(f"UNKNOWN(0x{unknown:X})")

    extra_temp = (
        f"{data.extra_temp}\u00b0C" if data.extra_temp is not None else "absent sensor"
    )
    extra_hum = (
        f"{data.extra_humidity}%"
        if data.extra_humidity is not None
        else "absent sensor"
    )
    hum_ctrl = "ON" if data.humidity_control_enabled else "OFF"
    voc_ctrl = "ON" if data.voc_control_enabled else "OFF"
    pm_ctrl = "ON" if data.pm_control_enabled else "OFF"
    boost_status = "ON" if data.boost_on else "OFF"
    op_status = "ON" if data.overpressure_on else "OFF"
    op_fan = data.overpressure_fan_level
    op_timeout = data.overpressure_timeout
    filt_int = data.filter_reminder_interval
    filt_el = data.filter_reminder_elapsed

    lines = [
        "=== Device Info ===",
        f"  Firmware version:  {data.firmware_version}",
        f"  Serial number:     {identity.serial_number if identity else 'n/a'}",
        f"  MAC address:       {identity.mac_address if identity else 'n/a'}",
        f"  Operating mode:    {data.operating_mode.name}",
        f"  Power:             {'ON' if data.power_on else 'OFF'}",
        (f"  Server connected:  {'Yes' if data.server_connected else 'No'}"),
        f"  Resettable uptime: {data.working_time_ms / 1000 / 3600:.1f} hours",
        "",
        "=== Temperatures ===",
        f"  Extract air:       {data.extract_air_temp}\u00b0C",
        f"  Supply air:        {data.supply_air_temp}\u00b0C",
        f"  Outside (after preheat on observed unit): {data.outside_air_temp}\u00b0C",
        f"  Exhaust air:       {data.exhaust_air_temp}\u00b0C",
        f"  Extra sensor:      {extra_temp}",
        "",
        "=== Humidity ===",
        f"  Extract air:       {data.extract_air_humidity}%",
        f"  Supply air:        {data.supply_air_humidity}%",
        f"  Outside air:       {data.outside_air_humidity}%",
        f"  Exhaust air:       {data.exhaust_air_humidity}%",
        f"  Extra sensor:      {extra_hum}",
        "",
        "=== Air Quality ===",
        f"  CO2:               {data.co2_level} ppm",
        f"  VOC:               {data.voc} index",
        f"  PM2.5:             {data.pm25} ug/m3",
        "",
        "=== Fans ===",
        f"  Supply level:      {data.supply_fan_level}/10",
        f"  Extract level:     {data.extract_fan_level}/10",
        f"  Supply RPM:        {data.supply_fan_rpm}",
        f"  Extract RPM:       {data.extract_fan_rpm}",
        f"  Supply airflow:    {data.supply_airflow} m3/h",
        f"  Extract airflow:   {data.extract_airflow} m3/h",
        "",
        "=== Heat Recovery ===",
        f"  Device-reported efficiency: {data.heat_recovery_efficiency}%",
        "",
        "=== Setpoints ===",
        f"  Humidity:          {data.humidity_setpoint}% (control: {hum_ctrl})",
        f"  CO2:               {data.co2_setpoint} ppm",
        f"  VOC:               {data.voc_setpoint} index (control: {voc_ctrl})",
        f"  PM2.5:             {data.pm25_setpoint} ug/m3 (control: {pm_ctrl})",
        "",
        "=== Modes ===",
        f"  Manual fan level:  {data.manual_fan_level}",
        f"  Boost:             {boost_status} (timeout: {data.boost_timeout}s)",
        f"  Overpressure:      {op_status} (fan: {op_fan}, timeout: {op_timeout}s)",
        f"  Bypass automatic:  {'ON' if data.bypass_on else 'OFF'}",
        "",
        "=== Alerts ===",
        f"  Filter alert:      {'YES' if data.filter_alert else 'No'}",
        f"  Filter reminder:   {filt_int}h interval, {filt_el}h elapsed",
        f"  Errors:            {', '.join(errors) if errors else 'None'}",
    ]
    return "\n".join(lines)


def _format_optional(value: int | bool | IntFlag | None) -> str:
    """Keep unsupported words, raw masks and unknown bits visible."""
    if value is None:
        return "unsupported address"
    if isinstance(value, bool):
        return "ON" if value else "OFF"
    if isinstance(value, IntFlag):
        known_mask = sum(int(flag) for flag in type(value))
        names = [flag.name or str(int(flag)) for flag in type(value) if flag in value]
        unknown = int(value) & ~known_mask
        if unknown:
            names.append(f"UNKNOWN(0x{unknown:X})")
        return f"raw=0x{int(value):04X} ({', '.join(names) or 'NONE'})"
    return str(value)


def _format_snapshot(snapshot: AirobotSnapshot) -> str:
    """Render mapped groups separately from legacy coil-derived states."""
    lines = ["=== Extended (sequential, not atomic) ==="]
    status = snapshot.status
    if status is None:
        lines.append("Status: not requested")
    else:
        lines.extend(
            [
                f"Operation status: {_format_optional(status.operation_status)}",
                "  Reason interpretation requires automatic mode; "
                f"mode={snapshot.data.operating_mode.name}",
                f"Device status: {_format_optional(status.device_status)}",
                "Bypass electrical output (not position): "
                f"{_format_optional(status.bypass_output)}",
            ]
        )
    settings = snapshot.settings
    if settings is None:
        lines.append("Settings: not requested")
    else:
        for name in (
            "setting_flags",
            "ui_flags",
            "ui_flags1",
            "bypass_min_fan_level",
            "excess_humidity_min_fan_level",
            "auto_min_fan_level",
            "auto_max_fan_level",
            "presence_co2_threshold",
            "in1_function_code",
            "in1_timeout",
            "bypass_reported_open",
            "presence_enabled",
            "adaptive_preheater_enabled",
            "frost_protection_enabled",
        ):
            lines.append(f"{name}: {_format_optional(getattr(settings, name))}")
        function = settings.in1_function
        interpretation = (
            function.name if function is not None else "unknown/unsupported"
        )
        lines.append(f"IN1 interpretation: {interpretation}")
        lines.append("Presence threshold: ppm; IN1 timeout: seconds")
        lines.append(
            "Frost protection: app-derived enablement, NOT heater-running feedback"
        )
    lines.append(
        "Mapped evidence: observed words; flag meanings partly app-derived, "
        "not all hardware-validated"
    )
    return "\n".join(lines)


def _format_readings(readings: tuple[ExperimentalReading, ...]) -> str:
    lines = ["=== Experimental readings (unvalidated) ==="]
    for reading in readings:
        raw = (
            "unsupported address"
            if reading.raw is None
            else " ".join(f"0x{word:04X}" for word in reading.raw)
        )
        lines.append(
            f"{reading.key.value}: {reading.space.value} {reading.address}; raw={raw}"
        )
        lines.append(f"  Evidence: {reading.evidence}")
        hypothesis = reading.hypothesis
        if hypothesis is None:
            lines.append("  Meaning/units unvalidated or unknown; no interpretation")
        else:
            lines.append(
                f"  HYPOTHESIS {hypothesis.name}: "
                f"{hypothesis.value} {hypothesis.unit} (unvalidated)"
            )
    return "\n".join(lines)


def _format_outcome(outcome: ExperimentalWriteOutcome) -> str:
    lines = [f"{outcome.control}: {outcome.state.value}; evidence={outcome.evidence}"]
    for requested in outcome.requested:
        lines.append(
            f"Requested {requested.space.value} {requested.address}={requested.value}"
        )
    for step in outcome.steps:
        lines.append(
            f"Step {step.requested.space.value} {step.requested.address}: "
            f"attempted={step.attempted}, ACK={step.acknowledged}, "
            f"observed={step.observed}, state={step.state.value}"
        )
    lines.append(
        "Readback is not physical/persistence validation. "
        "Mismatch may reflect delayed apply, clamping or concurrent changes."
    )
    lines.append(
        "Timeout/cancellation may leave applied or partial state; "
        "no library retry or rollback."
    )
    return "\n".join(lines)


async def _read_display(
    client: AirobotModbusClient,
    *,
    extended: bool,
    identity: AirobotIdentity | None = None,
) -> str:
    if extended:
        snapshot = await client.async_get_snapshot()
        return _format_data(snapshot.data, identity) + "\n" + _format_snapshot(snapshot)
    return _format_data(await client.async_get_data(), identity)


# Each entry: (method_name, converter | None, description)
# converter transforms a CLI string into the argument for the method.
_Converter = Callable[[str], Any]

_MODE_ALIASES: dict[str, str] = {
    "auto": "AUTOMATIC",
    "manual": "MANUAL",
}


def _parse_mode(v: str) -> OperatingMode:
    """Parse a mode string, accepting both full enum names and short aliases."""
    key = _MODE_ALIASES.get(v.lower(), v.upper())
    try:
        return OperatingMode[key]
    except KeyError:
        valid = ", ".join(
            sorted({*_MODE_ALIASES, *(m.name.lower() for m in OperatingMode)})
        )
        raise ValueError(f"Invalid mode: {v!r} (expected {valid})") from None


SETTERS: dict[str, tuple[str, _Converter | None, str]] = {
    "mode": (
        "async_set_mode",
        _parse_mode,
        "auto|manual",
    ),
    "fan_speed": ("async_set_fan_speed", int, _range_hint(REG_MANUAL_FAN_LEVEL)),
    "power": ("async_set_power", _parse_bool, "on|off"),
    "boost": ("async_set_boost", _parse_bool, "on|off"),
    "overpressure": (
        "async_set_overpressure",
        _parse_bool,
        "on|off",
    ),
    "bypass": ("async_set_bypass", _parse_bool, "on|off"),
    "co2_setpoint": ("async_set_co2_setpoint", int, _range_hint(REG_CO2_SETPOINT)),
    "humidity_setpoint": (
        "async_set_humidity_setpoint",
        float,
        "5.0-95.0",  # RH%, scaled x10 on the device — not a raw LIMITS range
    ),
    "voc_setpoint": ("async_set_voc_setpoint", int, _range_hint(REG_VOC_SETPOINT)),
    "pm25_setpoint": ("async_set_pm25_setpoint", int, _range_hint(REG_PM25_SETPOINT)),
    "boost_timeout": ("async_set_boost_timeout", int, _range_hint(REG_BOOST_TIMEOUT)),
    "overpressure_timeout": (
        "async_set_overpressure_timeout",
        int,
        _range_hint(REG_OVERPRESSURE_TIMEOUT),
    ),
    "overpressure_fan_level": (
        "async_set_overpressure_fan_level",
        int,
        _range_hint(REG_OVERPRESSURE_FAN_LEVEL),
    ),
    "filter_reminder_interval": (
        "async_set_filter_reminder_interval",
        int,
        _range_hint(REG_FILTER_REMINDER_INTERVAL),
    ),
    "humidity_control": (
        "async_set_humidity_control",
        _parse_bool,
        "on|off",
    ),
    "voc_control": (
        "async_set_voc_control",
        _parse_bool,
        "on|off",
    ),
    "pm_control": (
        "async_set_pm_control",
        _parse_bool,
        "on|off",
    ),
    "reset_filter": ("async_reset_filter_timer", None, ""),
    "reboot": ("async_reboot", None, ""),
}


_MISSING_BACKEND = """\
Error: the CLI needs a Modbus backend, which is not installed.
Install it with: pip install 'pyairobotmodbus[cli]'"""


def _backend_installed() -> bool:
    """Return whether the tmodbus backend, from the cli extra, can be imported."""
    try:
        import modbus_connection.tmodbus  # noqa: F401
    except ImportError:
        return False
    return True


@asynccontextmanager
async def _open_client(args: argparse.Namespace) -> AsyncIterator[AirobotModbusClient]:
    """Yield a client on its own connection, closed on exit."""
    # Imported here so the CLI module loads without the cli extra installed.
    from modbus_connection.tmodbus import ModbusConnection

    connection = ModbusConnection(ModbusTcpParams(host=args.host, port=args.port))
    try:
        yield AirobotModbusClient(connection.for_unit(DEFAULT_UNIT_ID))
    finally:
        await connection.close()


async def _read_identity(client: AirobotModbusClient) -> AirobotIdentity | None:
    """Return the unit's identity, or None if its firmware lacks the registers."""
    try:
        return await client.async_get_identity()
    except AirobotReadError:
        return None


async def _cmd_read(args: argparse.Namespace) -> None:
    async with _open_client(args) as client:
        # Keep the legacy data-before-identity request order.
        if getattr(args, "extended", False):
            snapshot = await client.async_get_snapshot()
            display = _format_data(snapshot.data, await _read_identity(client))
            display += "\n" + _format_snapshot(snapshot)
        else:
            data = await client.async_get_data()
            display = _format_data(data, await _read_identity(client))
        print(display)


async def _cmd_set(args: argparse.Namespace) -> None:
    param: str = args.param
    if param not in SETTERS:
        print(f"Unknown parameter: {param}")
        print("Available parameters:")
        for name in sorted(SETTERS):
            hint = SETTERS[name][2]
            print(f"  {name} {hint}".rstrip())
        sys.exit(1)

    method_name, converter, _ = SETTERS[param]
    async with _open_client(args) as client:
        method = getattr(client, method_name)
        if converter is None:
            await method()
        else:
            await method(converter(args.value))
        print(f"Set {param} successfully.")


async def _cmd_monitor(args: argparse.Namespace) -> None:
    async with _open_client(args) as client:
        identity = await _read_identity(client)
        try:
            while True:
                display = await _read_display(
                    client, extended=getattr(args, "extended", False), identity=identity
                )
                # Clear screen
                print("\033[2J\033[H", end="")
                print(display)
                print(f"\nRefreshing every {args.interval}s... (Ctrl+C to stop)")
                await asyncio.sleep(args.interval)
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\nStopped.")


EXPERIMENTAL_SETTERS: dict[str, tuple[str, _Converter, str]] = {
    "bypass_min_fan_level": ("async_set_bypass_min_fan_level", int, "1-10"),
    "excess_humidity_min_fan_level": (
        "async_set_excess_humidity_min_fan_level",
        int,
        "1-10",
    ),
    "presence_co2_threshold": ("async_set_presence_co2_threshold", int, "450-2000 ppm"),
    "in1_function": ("async_set_in1_function", int, "0-3"),
    "in1_timeout": ("async_set_in1_timeout", int, "900|1800|2700 seconds"),
    "presence_enabled": ("async_set_presence_enabled", _parse_bool, "on|off"),
    "adaptive_preheater_enabled": (
        "async_set_adaptive_preheater_enabled",
        _parse_bool,
        "on|off; may cause light flicker",
    ),
}


async def _cmd_experimental_read(args: argparse.Namespace) -> None:
    keys = tuple(ExperimentalKey(key) for key in args.keys)
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate experimental keys")
    async with _open_client(args) as client:
        print(_format_readings(await client.async_get_experimental_readings(keys=keys)))


async def _cmd_experimental_set(args: argparse.Namespace) -> None:
    if args.acknowledge_unvalidated is not True:
        raise ValueError("--acknowledge-unvalidated is required")
    if args.control == "auto_fan_limits":
        if args.value is not None:
            raise ValueError(
                "auto_fan_limits takes --minimum and/or --maximum, "
                "not a positional value"
            )
        if args.minimum is None and args.maximum is None:
            raise ValueError("Provide --minimum and/or --maximum")
    elif args.minimum is not None or args.maximum is not None:
        raise ValueError("--minimum/--maximum apply only to auto_fan_limits")
    elif args.value is None:
        raise ValueError("Provide a value")
    print(
        "UNVALIDATED writes; bounds are conservative client policies, "
        "NOT manufacturer limits."
    )
    print(
        "Adaptive preheater may cause light flicker. "
        "No physical behavior or persistence guarantee."
    )
    async with _open_client(args) as client:
        controls = client.experimental_controls(acknowledge_unvalidated=True)
        if args.control == "auto_fan_limits":
            outcome = await controls.async_set_auto_fan_limits(
                minimum=args.minimum, maximum=args.maximum
            )
        else:
            method_name, converter, _ = EXPERIMENTAL_SETTERS[args.control]
            assert args.value is not None  # Required above before opening the client.
            outcome = await getattr(controls, method_name)(converter(args.value))
        print(_format_outcome(outcome))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="pyairobotmodbus",
        description="CLI tool for Airobot ventilation unit Modbus communication",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Modbus TCP port (default: {DEFAULT_PORT})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # read
    p_read = sub.add_parser("read", help="Read and display all device data")
    p_read.add_argument("host", help="Device IP address")
    p_read.add_argument(
        "--extended", action="store_true", help="Include mapped status/settings"
    )

    # set
    p_set = sub.add_parser("set", help="Set a device parameter")
    p_set.add_argument("host", help="Device IP address")
    p_set.add_argument("param", help="Parameter name")
    p_set.add_argument("value", nargs="?", default=None, help="Value to set")

    # monitor
    p_monitor = sub.add_parser("monitor", help="Continuously monitor device data")
    p_monitor.add_argument("host", help="Device IP address")
    p_monitor.add_argument(
        "--extended", action="store_true", help="Include mapped status/settings"
    )
    p_monitor.add_argument(
        "--interval",
        type=int,
        default=5,
        help="Polling interval in seconds (default: 5)",
    )

    p_exp_read = sub.add_parser(
        "experimental-read", help="Read explicitly selected unvalidated keys"
    )
    p_exp_read.add_argument("host", help="Device IP address")
    p_exp_read.add_argument(
        "keys", nargs="+", choices=[key.value for key in ExperimentalKey]
    )

    policies = "; ".join(
        f"{name}: {entry[2]}" for name, entry in EXPERIMENTAL_SETTERS.items()
    )
    p_exp_set = sub.add_parser(
        "experimental-set",
        help="Named unvalidated configuration only",
        description="Conservative client policies, NOT manufacturer limits. "
        + policies
        + "; auto_fan_limits: 1-10, minimum <= maximum; "
        "omitted side is freshly read/preserved",
    )
    p_exp_set.add_argument("host", help="Device IP address")
    p_exp_set.add_argument(
        "control", choices=[*EXPERIMENTAL_SETTERS, "auto_fan_limits"]
    )
    p_exp_set.add_argument("value", nargs="?")
    p_exp_set.add_argument("--minimum", type=int)
    p_exp_set.add_argument("--maximum", type=int)
    p_exp_set.add_argument(
        "--acknowledge-unvalidated", action="store_true", required=True
    )

    args = parser.parse_args()

    if not _backend_installed():
        print(_MISSING_BACKEND, file=sys.stderr)
        sys.exit(1)

    try:
        if args.command == "read":
            asyncio.run(_cmd_read(args))
        elif args.command == "set":
            asyncio.run(_cmd_set(args))
        elif args.command == "monitor":
            asyncio.run(_cmd_monitor(args))
        elif args.command == "experimental-read":
            asyncio.run(_cmd_experimental_read(args))
        elif args.command == "experimental-set":
            asyncio.run(_cmd_experimental_set(args))
    except KeyboardInterrupt:
        pass
    except AirobotExperimentalWriteError as exc:
        print(_format_outcome(exc.outcome), file=sys.stderr)
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except AirobotError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except (ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
