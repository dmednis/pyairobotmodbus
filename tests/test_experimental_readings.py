"""Explicit bounded raw-first candidate reads; no device identities or writes."""

from __future__ import annotations

import asyncio
from dataclasses import FrozenInstanceError
from typing import cast

import pytest
from modbus_connection import (
    IllegalDataAddressError,
    IllegalDataValueError,
    ModbusTimeoutError,
)
from modbus_connection.mock import MockModbusUnit, WriteEvent

from pyairobotmodbus import (
    AirobotInvalidDataError,
    AirobotModbusClient,
    AirobotReadError,
    AirobotTimeoutError,
    RegisterSpace,
)
from pyairobotmodbus import (
    ExperimentalKey as Key,
)
from pyairobotmodbus.experimental_readings import _location

INPUT_ADDRESSES = [1030, 1032, 1033, 1037, 1042, 1046, 1049, 1050, 3005, 3006]
HOLDING_ADDRESSES = [2001, 2002, 2008, 2027, 2033, 2039, 2040, 2041, 2055, 2056]


async def test_all_candidates_and_exact_coalescing(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    writes: list[WriteEvent],
) -> None:
    calls: list[tuple[str, int, int]] = []

    async def read_input(address: int, count: int) -> list[int]:
        calls.append(("input", address, count))
        assert set(range(address, address + count)) <= set(INPUT_ADDRESSES)
        return [0x7FFF if a == 1046 else 0 for a in range(address, address + count)]

    async def read_holding(address: int, count: int) -> list[int]:
        calls.append(("holding", address, count))
        assert set(range(address, address + count)) <= set(HOLDING_ADDRESSES)
        return [
            65526 if a in (2001, 2002, 2039) else 10
            for a in range(address, address + count)
        ]

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read_input)
    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read_holding)
    keys = tuple(reversed(Key))
    readings = await client.async_get_experimental_readings(keys=keys)
    assert isinstance(readings, tuple)
    assert tuple(r.key for r in readings) == keys
    assert calls == [
        ("input", 1030, 1),
        ("input", 1032, 2),
        ("input", 1037, 1),
        ("input", 1042, 1),
        ("input", 1046, 1),
        ("input", 1049, 2),
        ("input", 3005, 2),
        ("holding", 2001, 2),
        ("holding", 2008, 1),
        ("holding", 2027, 1),
        ("holding", 2033, 1),
        ("holding", 2039, 3),
        ("holding", 2055, 2),
    ]
    assert len(readings) == 20
    by_address = {r.address: r for r in readings}
    assert set(by_address) == set(INPUT_ADDRESSES + HOLDING_ADDRESSES)
    for reading in readings:
        assert isinstance(reading.raw, tuple)
        assert reading.evidence.startswith("Observed address;")
        assert reading.space == (
            RegisterSpace.INPUT
            if reading.address in INPUT_ADDRESSES
            else RegisterSpace.HOLDING
        )
        if reading.address in (2001, 2002, 2039):
            assert reading.raw == (65526,)
            assert reading.hypothesis is not None
            assert reading.hypothesis.name == "signed_tenths_celsius"
            assert reading.hypothesis.value == -1.0
            assert reading.hypothesis.unit == "°C"
        elif reading.address in (2008, 2027):
            assert reading.hypothesis is not None
            assert reading.hypothesis.value == 10
            assert reading.hypothesis.name == (
                "seconds" if reading.address == 2008 else "rpm"
            )
        else:
            assert reading.hypothesis is None
        with pytest.raises(FrozenInstanceError):
            field_name = "raw"
            setattr(reading, field_name, (1,))
    assert by_address[1046].raw == (0x7FFF,)
    assert by_address[1033].evidence == "Observed address; unknown meaning"
    assert writes == []


async def test_only_adjacent_selected_candidates_are_read(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []

    async def read(address: int, count: int) -> list[int]:
        calls.append((address, count))
        return [1] * count

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    await client.async_get_experimental_readings(
        keys=(
            Key.SPEED_COEFFICIENT_2041,
            Key.PREHEATER_SETPOINT_CANDIDATE,
        )
    )
    assert calls == [(2039, 1), (2041, 1)]


async def test_empty_and_invalid_selections_make_no_io(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unexpected(address: int, count: int) -> list[int]:
        pytest.fail("Invalid/empty selection must not read")

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", unexpected)
    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", unexpected)
    assert await client.async_get_experimental_readings(keys=()) == ()
    for invalid in ("pm1_candidate", 3000, "serial_number", "unknown_input_3100"):
        with pytest.raises(ValueError, match="ExperimentalKey"):
            await client.async_get_experimental_readings(keys=(cast(Key, invalid),))
    with pytest.raises(ValueError, match="Duplicate"):
        await client.async_get_experimental_readings(keys=(Key.PM1_CANDIDATE,) * 2)
    with pytest.raises(ValueError, match="Unknown experimental key"):
        _location(cast(Key, 3000))


@pytest.mark.parametrize("unsupported", [False, True])
async def test_fallback_preserves_partial_support_and_no_negative_cache(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    unsupported: bool,
) -> None:
    calls: list[tuple[int, int]] = []

    async def read(address: int, count: int) -> list[int]:
        calls.append((address, count))
        if count > 1 or (address == 2001 and unsupported):
            raise IllegalDataAddressError()
        return [200]

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    for _ in range(2):
        readings = await client.async_get_experimental_readings(
            keys=(
                Key.AWAY_TEMPERATURE_CANDIDATE,
                Key.TARGET_TEMPERATURE_CANDIDATE,
            )
        )
        assert readings[0].raw == (200,)
        assert readings[1].raw == (None if unsupported else (200,))
        assert (readings[1].hypothesis is None) is unsupported
    assert calls == [(2001, 2), (2001, 1), (2002, 1)] * 2


@pytest.mark.parametrize("kind", ["value", "timeout", "short", "cancel"])
@pytest.mark.parametrize("fallback", [False, True])
async def test_candidate_errors_never_silently_unsupported(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    fallback: bool,
) -> None:
    calls: list[tuple[int, int]] = []
    error = (
        IllegalDataValueError() if kind == "value" else ModbusTimeoutError("timeout")
    )

    async def read(address: int, count: int) -> list[int]:
        calls.append((address, count))
        if fallback and count > 1:
            raise IllegalDataAddressError()
        if kind == "short":
            return [0] * (count - 1)
        if kind == "cancel":
            raise asyncio.CancelledError()
        raise error

    monkeypatch.setattr(mock_modbus_unit, "read_input_registers", read)
    expected = {
        "value": AirobotReadError,
        "timeout": AirobotTimeoutError,
        "short": AirobotInvalidDataError,
        "cancel": asyncio.CancelledError,
    }[kind]
    with pytest.raises(expected) as exc:
        await client.async_get_experimental_readings(
            keys=(
                Key.SUPPLY_PRESSURE_CANDIDATE,
                Key.EXTRACT_PRESSURE_CANDIDATE,
            )
        )
    if kind in ("value", "timeout"):
        assert exc.value.__cause__ is error
    assert calls == ([(1049, 2), (1049, 1)] if fallback else [(1049, 2)])
