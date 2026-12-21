"""Optional mapped reads and unchanged legacy acquisition contracts."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from modbus_connection import (
    IllegalDataAddressError,
    IllegalDataValueError,
    ModbusConnectionError,
    ModbusError,
    ModbusProtocolError,
    ModbusTimeoutError,
)
from modbus_connection.mock import MockModbusUnit, WriteEvent

from pyairobotmodbus import (
    AirobotConnectionError,
    AirobotError,
    AirobotInvalidDataError,
    AirobotModbusClient,
    AirobotReadError,
    AirobotTimeoutError,
    AirobotWriteError,
    AutoDriver,
    DeviceStatusFlag,
    In1Function,
    OperatingMode,
    OperationStatus,
    SettingFlag,
    UiFlag,
    UiFlag1,
    VentilationReason,
)

ReadCall = tuple[str, int, int]
LEGACY_CALLS: list[ReadCall] = [
    ("input", 1000, 12),
    ("input", 1014, 6),
    ("input", 1026, 4),
    ("input", 1031, 4),
    ("input", 1051, 2),
    ("holding", 2000, 1),
    ("holding", 2003, 6),
    ("holding", 2009, 6),
    ("holding", 2015, 4),
    ("holding", 2034, 1),
    ("holding", 2064, 1),
    ("coil", 4000, 7),
    ("coil", 4020, 1),
    ("coil", 4027, 1),
    ("coil", 4030, 7),
]
EXTENDED_CALLS: list[ReadCall] = [
    ("input", 1041, 5),
    ("holding", 2021, 5),
    ("holding", 2054, 1),
    ("holding", 2075, 2),
]


@pytest.fixture
def read_calls(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> list[ReadCall]:
    calls: list[ReadCall] = []

    def spy[T](
        space: str, read: Callable[[int, int], Awaitable[list[T]]]
    ) -> Callable[[int, int], Awaitable[list[T]]]:
        async def wrapped(address: int, count: int) -> list[T]:
            calls.append((space, address, count))
            return await read(address, count)

        return wrapped

    for space, method in (
        ("input", "read_input_registers"),
        ("holding", "read_holding_registers"),
        ("coil", "read_coils"),
    ):
        monkeypatch.setattr(
            mock_modbus_unit, method, spy(space, getattr(mock_modbus_unit, method))
        )
    return calls


@pytest.fixture
def extended_client(
    client: AirobotModbusClient, mock_modbus_unit: MockModbusUnit
) -> AirobotModbusClient:
    # Explicit synthetic optional map. Do not broaden legacy sparse fixtures.
    mock_modbus_unit.input.update({1041: [2, 0, 0, 0, 0x8801]})
    mock_modbus_unit.holding.update(
        {
            2021: [3, 4, 9, 0, 2],
            2054: [700],
            2075: [3, 1800],
            2009: [9, 1800, 0, 1800, 0, 0x309],
            2015: [4, 0, 4320, 100],
        }
    )
    return client


async def test_legacy_exact_requests(
    client: AirobotModbusClient, read_calls: list[ReadCall], writes: list[WriteEvent]
) -> None:
    await client.async_get_data()
    assert read_calls == LEGACY_CALLS
    assert writes == []


@pytest.mark.parametrize("status", [False, True])
@pytest.mark.parametrize("settings", [False, True])
async def test_snapshot_groups_and_reuse(
    extended_client: AirobotModbusClient,
    read_calls: list[ReadCall],
    writes: list[WriteEvent],
    status: bool,
    settings: bool,
) -> None:
    snapshot = await extended_client.async_get_snapshot(
        status=status, settings=settings
    )
    assert read_calls == (
        LEGACY_CALLS
        + (EXTENDED_CALLS[:1] if status else [])
        + (EXTENDED_CALLS[1:] if settings else [])
    )
    assert (snapshot.status is not None) is status
    assert (snapshot.settings is not None) is settings
    assert snapshot.data.operating_mode is OperatingMode.AUTOMATIC
    # The coil is canonical even when a separately sampled raw word disagrees.
    assert snapshot.data.bypass_on is False
    if snapshot.settings is not None:
        assert snapshot.settings.setting_flags == SettingFlag(9)
        assert snapshot.settings.ui_flags == UiFlag(0x309)
        assert snapshot.settings.ui_flags1 == UiFlag1.ENGSAVE_ENABLED
        assert snapshot.settings.bypass_min_fan_level == 3
        assert snapshot.settings.excess_humidity_min_fan_level == 4
        assert snapshot.settings.auto_min_fan_level == 2
        assert snapshot.settings.auto_max_fan_level == 9
        assert snapshot.settings.presence_co2_threshold == 700
        assert snapshot.settings.in1_function_code == 3
        assert (
            snapshot.settings.in1_function is In1Function.SHORT_BOOST_LONG_OVERPRESSURE
        )
        assert snapshot.settings.in1_timeout == 1800
        assert snapshot.settings.unsupported == frozenset()
    if snapshot.status is not None:
        assert snapshot.status.operation_status == OperationStatus.EXCESS_HUMIDITY
        assert snapshot.status.device_status == DeviceStatusFlag(0x8801)
        assert snapshot.status.unsupported == frozenset()
    assert writes == []


async def test_default_snapshot_is_nineteen_requests(
    extended_client: AirobotModbusClient, read_calls: list[ReadCall]
) -> None:
    await extended_client.async_get_snapshot()
    assert read_calls == LEGACY_CALLS + EXTENDED_CALLS
    assert len(read_calls) == 19


async def test_standalone_settings_no_legacy_reads(
    extended_client: AirobotModbusClient, read_calls: list[ReadCall]
) -> None:
    await extended_client.async_get_settings()
    assert (
        read_calls
        == [
            ("holding", 2009, 1),
            ("holding", 2014, 1),
            ("holding", 2015, 1),
        ]
        + EXTENDED_CALLS[1:]
    )


async def test_status_has_no_implicit_mode_read(
    extended_client: AirobotModbusClient, read_calls: list[ReadCall]
) -> None:
    await extended_client.async_get_status()
    assert read_calls == EXTENDED_CALLS[:1]


@pytest.mark.parametrize(
    ("reason_code", "driver_code", "reason", "driver"),
    [
        (18, 3, VentilationReason.LIMITED, AutoDriver.ROOM_SENSOR_CO2),
        (42, 99, None, None),
    ],
)
async def test_ventilation_reason_read(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    read_calls: list[ReadCall],
    reason_code: int,
    driver_code: int,
    reason: VentilationReason | None,
    driver: AutoDriver | None,
) -> None:
    mock_modbus_unit.input.update(
        {1100: [reason_code, 0x5678, 0x1234, 17, driver_code, 8, 4]}
    )

    report = await client.async_get_ventilation_reason()

    assert read_calls == [("input", 1100, 7)]
    assert report is not None
    assert report.reason is reason
    assert report.auto_driver is driver
    assert report.reason_code == reason_code
    assert report.auto_driver_code == driver_code
    assert report.detail == 0x12345678
    assert report.remaining_seconds == 17
    assert report.requested_fan_level == 8
    assert report.fan_level_cap == 4


async def test_ventilation_reason_unsupported_has_no_fallback_or_cache(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    read_calls: list[ReadCall],
) -> None:
    mock_modbus_unit.fail_read(1100, IllegalDataAddressError(), register_type="input")
    assert await client.async_get_ventilation_reason() is None
    assert read_calls == [("input", 1100, 7)]

    mock_modbus_unit.fail_read(1100, None, register_type="input")
    mock_modbus_unit.input.update({1100: [0] * 7})
    report = await client.async_get_ventilation_reason()
    assert report is not None
    assert report.reason is VentilationReason.STARTING
    assert read_calls == [("input", 1100, 7)] * 2


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (IllegalDataValueError(), AirobotReadError),
        (ModbusTimeoutError(), AirobotTimeoutError),
        ([0] * 6, AirobotInvalidDataError),
    ],
)
async def test_ventilation_reason_propagates_failures(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    reply: ModbusError | list[int],
    expected: type[AirobotError],
) -> None:
    async def read(address: int, count: int) -> list[int]:
        if isinstance(reply, ModbusError):
            raise reply
        return reply

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    with pytest.raises(expected):
        await client.async_get_ventilation_reason()


FIRMWARE_READ: ReadCall = ("input", 1000, 1)


async def test_temporary_stop_time_read(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    read_calls: list[ReadCall],
    writes: list[WriteEvent],
) -> None:
    mock_modbus_unit.input.update({1000: [546]})
    mock_modbus_unit.fail_read(2084, IllegalDataAddressError())
    assert await client.async_get_temporary_stop_time() is None

    mock_modbus_unit.fail_read(2084, None)
    mock_modbus_unit.holding.update({2084: [1800]})
    assert await client.async_get_temporary_stop_time() == 1800
    assert read_calls == [FIRMWARE_READ, ("holding", 2084, 1)] * 2
    assert writes == []


async def test_temporary_stop_time_ignored_before_firmware_546(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    read_calls: list[ReadCall],
    writes: list[WriteEvent],
) -> None:
    # Older firmware answers 2084 with an unrelated word.
    mock_modbus_unit.input.update({1000: [545]})
    mock_modbus_unit.holding.update({2084: [1337]})

    assert await client.async_get_temporary_stop_time() is None
    with pytest.raises(AirobotWriteError, match="firmware 546 or later"):
        await client.async_set_temporary_stop_time(1800)

    assert read_calls == [FIRMWARE_READ] * 2
    assert writes == []


async def test_temporary_stop_time_write_limits(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    read_calls: list[ReadCall],
    writes: list[WriteEvent],
) -> None:
    mock_modbus_unit.input.update({1000: [546]})

    for value in (59, 65536):
        with pytest.raises(AirobotWriteError, match="out of range"):
            await client.async_set_temporary_stop_time(value)
    assert read_calls == []

    await client.async_set_temporary_stop_time(60)
    await client.async_set_temporary_stop_time(65535)
    assert read_calls == [FIRMWARE_READ] * 2
    assert writes == [
        WriteEvent("holding", 2084, [60], 0x06),
        WriteEvent("holding", 2084, [65535], 0x06),
    ]


async def test_status_partial_fallback_and_no_cache(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []

    async def read(address: int, count: int) -> list[int]:
        calls.append((address, count))
        if count != 1 or address == 1045:
            raise IllegalDataAddressError()
        return [0]

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    for _ in range(2):
        result = await client.async_get_status()
        assert result.operation_status == OperationStatus.NONE
        assert result.device_status is None
        assert result.unsupported == frozenset({1045})
    assert calls == [(1041, 5), (1041, 1), (1045, 1)] * 2


async def test_settings_partial_fallback_only_requested_addresses(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []

    async def read(address: int, count: int) -> list[int]:
        calls.append((address, count))
        if count > 1 or address in (2009, 2022, 2054, 2076):
            raise IllegalDataAddressError()
        return [99 if address == 2075 else 0]

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    result = await client.async_get_settings()
    assert result.unsupported == frozenset({2009, 2022, 2054, 2076})
    assert result.setting_flags is None
    assert result.ui_flags == UiFlag.NONE
    assert result.ui_flags1 == UiFlag1.NONE
    assert result.auto_min_fan_level == 0
    assert result.in1_function_code == 99
    assert result.in1_function is None
    assert calls == [
        (2009, 1),
        (2014, 1),
        (2015, 1),
        (2021, 5),
        (2021, 1),
        (2022, 1),
        (2023, 1),
        (2025, 1),
        (2054, 1),
        (2075, 2),
        (2075, 1),
        (2076, 1),
    ]


async def test_all_optional_unsupported(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def read(address: int, count: int) -> list[int]:
        raise IllegalDataAddressError()

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    status = await client.async_get_status()
    settings = await client.async_get_settings()
    assert status.operation_status is None
    assert status.unsupported == frozenset({1041, 1045})
    assert settings.unsupported == frozenset(
        {
            2009,
            2014,
            2015,
            2021,
            2022,
            2023,
            2025,
            2054,
            2075,
            2076,
        }
    )
    assert settings.in1_function is None


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (IllegalDataValueError(), AirobotReadError),
        (ModbusTimeoutError("timeout"), AirobotTimeoutError),
        (ModbusConnectionError("connection"), AirobotConnectionError),
        (ModbusProtocolError("bad frame"), AirobotConnectionError),
    ],
)
async def test_optional_real_errors_propagate(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    fallback: bool,
    error: ModbusError,
    expected: type[AirobotError],
) -> None:
    async def read(address: int, count: int) -> list[int]:
        if fallback and count > 1:
            raise IllegalDataAddressError()
        raise error

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    with pytest.raises(expected) as exc_info:
        await client.async_get_status()
    assert exc_info.value.__cause__ is error


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize("delta", [-1, 1])
async def test_optional_malformed_count_propagates(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    fallback: bool,
    delta: int,
) -> None:
    async def read(address: int, count: int) -> list[int]:
        if fallback and count > 1:
            raise IllegalDataAddressError()
        return [0] * (count + delta)

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    with pytest.raises(AirobotInvalidDataError):
        await client.async_get_status()


async def test_optional_cancellation_has_no_fallback(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def read(address: int, count: int) -> list[int]:
        nonlocal calls
        calls += 1
        raise asyncio.CancelledError()

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    with pytest.raises(asyncio.CancelledError):
        await client.async_get_status()
    assert calls == 1


async def test_required_failure_is_not_optional(
    client: AirobotModbusClient, mock_modbus_unit: MockModbusUnit
) -> None:
    mock_modbus_unit.fail_read(2009, IllegalDataAddressError(), register_type="holding")
    with pytest.raises(AirobotReadError):
        await client.async_get_snapshot()


@pytest.mark.parametrize("combined", [False, True])
async def test_invalid_operating_mode_is_chained(
    client: AirobotModbusClient, mock_modbus_unit: MockModbusUnit, combined: bool
) -> None:
    mock_modbus_unit.holding[2000] = 8
    with pytest.raises(
        AirobotInvalidDataError, match="Unknown operating mode: 8"
    ) as exc:
        if combined:
            await client.async_get_snapshot()
        else:
            await client.async_get_data()
    assert isinstance(exc.value.__cause__, ValueError)


async def test_snapshot_all_new_words_unsupported_keeps_legacy_data(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    read_calls: list[ReadCall],
) -> None:
    expected = await client.async_get_data()
    read_calls.clear()
    read_input = mock_modbus_unit.read_input_registers
    read_holding = mock_modbus_unit.read_holding_registers

    async def input_read(address: int, count: int) -> list[int]:
        if 1041 <= address <= 1045:
            read_calls.append(("input", address, count))
            raise IllegalDataAddressError()
        return await read_input(address, count)

    async def holding_read(address: int, count: int) -> list[int]:
        if address in (2021, 2022, 2023, 2025, 2054, 2075, 2076):
            read_calls.append(("holding", address, count))
            raise IllegalDataAddressError()
        return await read_holding(address, count)

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", input_read)
    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", holding_read)
    snapshot = await client.async_get_snapshot()
    assert snapshot.data == expected
    assert snapshot.status is not None
    assert snapshot.status.unsupported == frozenset({1041, 1045})
    assert snapshot.settings is not None
    assert snapshot.settings.setting_flags == SettingFlag.POWER_ON
    assert snapshot.settings.ui_flags == UiFlag(9)
    assert snapshot.settings.ui_flags1 == UiFlag1.DO_NOT_USE_RESERVE
    assert snapshot.settings.unsupported == frozenset(
        {
            2021,
            2022,
            2023,
            2025,
            2054,
            2075,
            2076,
        }
    )
    assert read_calls == LEGACY_CALLS + [
        ("input", 1041, 5),
        ("input", 1041, 1),
        ("input", 1045, 1),
        ("holding", 2021, 5),
        ("holding", 2021, 1),
        ("holding", 2022, 1),
        ("holding", 2023, 1),
        ("holding", 2025, 1),
        ("holding", 2054, 1),
        ("holding", 2075, 2),
        ("holding", 2075, 1),
        ("holding", 2076, 1),
    ]
