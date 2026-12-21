"""Synthetic localhost-only wire probes through the optional public tmodbus API."""

from __future__ import annotations

import asyncio
import json
import struct
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from importlib.metadata import version
from time import perf_counter

import pytest
from conftest import SAMPLE_COIL, SAMPLE_HOLDING, SAMPLE_INPUT
from modbus_connection import IllegalDataValueError, ModbusTcpParams
from test_extended_reads import EXTENDED_CALLS, LEGACY_CALLS

from pyairobotmodbus import (
    AirobotConnectionError,
    AirobotExperimentalWriteError,
    AirobotModbusClient,
    AirobotReadError,
    AirobotTimeoutError,
    ExperimentalKey,
    ExperimentalWriteState,
)

pytest.importorskip("modbus_connection.tmodbus")
from modbus_connection.tmodbus import ModbusConnection  # noqa: E402

WireCall = tuple[int, int, int]


@dataclass
class LocalDevice:
    """Minimal test server, never bound to a device address or a public interface."""

    words: dict[tuple[int, int], int] = field(default_factory=dict)
    calls: list[WireCall] = field(default_factory=list)
    faults: dict[WireCall, int | str] = field(default_factory=dict)
    delay: float = 0
    connections: int = 0
    writers: set[asyncio.StreamWriter] = field(default_factory=set)
    handlers: set[asyncio.Task[None]] = field(default_factory=set)

    def __post_init__(self) -> None:
        # Reuse old fixtures without modifying/broadening them. Identity is omitted.
        for fc, blocks in ((4, SAMPLE_INPUT), (3, SAMPLE_HOLDING), (1, SAMPLE_COIL)):
            for start, values in blocks.items():
                if start == 3000:
                    continue
                self.words.update(
                    ((fc, start + offset), int(value))
                    for offset, value in enumerate(values)
                )
        for fc, start, values in (
            (4, 1041, [2, 0, 0, 0, 1]),
            (3, 2021, [3, 4, 8, 0, 2]),
            (3, 2054, [700]),
            (3, 2075, [3, 900]),
        ):
            self.words.update(
                ((fc, start + offset), value) for offset, value in enumerate(values)
            )

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.current_task()
        assert task is not None
        self.handlers.add(task)
        self.writers.add(writer)
        self.connections += 1
        try:
            while True:
                header = await reader.readexactly(7)
                transaction, protocol, length, unit = struct.unpack(">HHHB", header)
                pdu = await reader.readexactly(length - 1)
                fc, address, value = struct.unpack(">BHH", pdu)
                call = (fc, address, value)
                self.calls.append(call)
                fault = self.faults.get(call)
                if fault == "drop":
                    return
                if self.delay:
                    await asyncio.sleep(self.delay)
                if isinstance(fault, int):
                    reply = bytes([fc | 0x80, fault])
                elif fc in (5, 6):
                    if fault != "mismatch":
                        self.words[(1 if fc == 5 else 3, address)] = (
                            int(value == 0xFF00) if fc == 5 else value
                        )
                    if fault == "silent":
                        continue  # Applied, but ACK is deliberately lost.
                    reply = pdu
                elif any(
                    (fc, a) not in self.words for a in range(address, address + value)
                ):
                    reply = bytes([fc | 0x80, 2])
                elif fc == 1:
                    bits = sum(self.words[(fc, address + i)] << i for i in range(value))
                    count = (value + 7) // 8
                    reply = bytes([fc, count]) + bits.to_bytes(count, "little")
                else:
                    words = [
                        self.words[(fc, a)] for a in range(address, address + value)
                    ]
                    reply = bytes([fc, 2 * value]) + struct.pack(f">{value}H", *words)
                writer.write(
                    struct.pack(">HHHB", transaction, protocol, len(reply) + 1, unit)
                    + reply
                )
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()
            self.writers.discard(writer)
            self.handlers.discard(task)


@asynccontextmanager
async def local_client(
    device: LocalDevice,
) -> AsyncIterator[AirobotModbusClient]:
    server = await asyncio.start_server(device.serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    connection = ModbusConnection(ModbusTcpParams(host="127.0.0.1", port=port))
    try:
        yield AirobotModbusClient(connection.for_unit(1))
    finally:
        await connection.close()
        server.close()
        await server.wait_closed()
        for writer in tuple(device.writers):
            writer.close()
            await writer.wait_closed()
        if device.handlers:
            await asyncio.gather(*tuple(device.handlers))


def wire_calls(calls: list[tuple[str, int, int]]) -> list[WireCall]:
    return [({"input": 4, "holding": 3, "coil": 1}[s], a, n) for s, a, n in calls]


@pytest.mark.parametrize("delay", [0, 0.005])
async def test_localhost_base_combined_requests_and_timing(delay: float) -> None:
    device = LocalDevice(delay=delay)
    measurements: dict[str, object] = {
        "backend": version("modbus-connection"),
        "delay": delay,
    }
    async with local_client(device) as client:
        for name, expected in (
            ("base", LEGACY_CALLS),
            ("combined", LEGACY_CALLS + EXTENDED_CALLS),
        ):
            device.calls.clear()
            start = perf_counter()
            if name == "base":
                await client.async_get_data()
            else:
                await client.async_get_snapshot()
            measurements[name] = {
                "requests": len(device.calls),
                "seconds": perf_counter() - start,
            }
            assert device.calls == wire_calls(expected)
        assert device.connections == 1
    print(json.dumps(measurements))


async def test_localhost_partial_support_reprobes_and_selected_candidates() -> None:
    device = LocalDevice()
    del device.words[4, 1045]
    del device.words[3, 2022]
    del device.words[3, 2024]  # Gap rejection falls back only to approved fields.
    device.words[4, 1049] = 17
    async with local_client(device) as client:
        for _ in range(2):
            snapshot = await client.async_get_snapshot()
            assert snapshot.status is not None
            assert snapshot.status.unsupported == frozenset({1045})
            assert snapshot.status.operation_status == 2
            assert snapshot.settings is not None
            assert snapshot.settings.unsupported == frozenset({2022})
            assert snapshot.settings.auto_min_fan_level == 2
        assert device.calls.count((4, 1041, 5)) == 2
        assert device.calls.count((3, 2021, 5)) == 2
        assert (3, 2024, 1) not in device.calls
        readings = await client.async_get_experimental_readings(
            keys=(
                ExperimentalKey.EXTRACT_PRESSURE_CANDIDATE,
                ExperimentalKey.SUPPLY_PRESSURE_CANDIDATE,
            )
        )
        assert readings[0].raw is None
        assert readings[1].raw == (17,)
        assert device.calls[-3:] == [(4, 1049, 2), (4, 1049, 1), (4, 1050, 1)]


async def test_localhost_device_error_propagates_without_fallback() -> None:
    device = LocalDevice(faults={(4, 1041, 5): 3})
    async with local_client(device) as client:
        with pytest.raises(AirobotReadError) as caught:
            await client.async_get_status()
        assert isinstance(caught.value.__cause__, IllegalDataValueError)
        assert device.calls == [(4, 1041, 5)]


async def test_localhost_connection_drop_then_explicit_refresh_reconnects() -> None:
    device = LocalDevice(faults={(4, 1041, 5): "drop"})
    async with local_client(device) as client:
        with pytest.raises((AirobotConnectionError, AirobotTimeoutError)) as caught:
            await client.async_get_status()
        print(
            json.dumps(
                {
                    "drop_error": type(caught.value).__name__,
                    "calls_before_refresh": device.calls,
                }
            )
        )
        device.faults.clear()
        status = await client.async_get_status()
        assert status.operation_status == 2
        assert device.connections >= 2


@pytest.mark.parametrize("coil", [False, True])
@pytest.mark.parametrize(
    "mode", ["matched", "mismatch", "silent", "readback_failure", "drop"]
)
async def test_localhost_experimental_readback_and_ambiguous_writes(
    coil: bool, mode: str
) -> None:
    device = LocalDevice()
    write_fc, read_fc, address, value = (
        (5, 1, 4034, 0xFF00) if coil else (6, 3, 2021, 5)
    )
    if mode in ("silent", "mismatch", "drop"):
        device.faults[write_fc, address, value] = mode
    elif mode == "readback_failure":
        device.faults[read_fc, address, 1] = 2
    async with local_client(device) as client:
        controls = client.experimental_controls(acknowledge_unvalidated=True)
        start = perf_counter()
        try:
            outcome = (
                await controls.async_set_presence_enabled(True)
                if coil
                else await controls.async_set_bypass_min_fan_level(5)
            )
        except AirobotExperimentalWriteError as exc:
            outcome = exc.outcome
        expected = {
            "matched": ExperimentalWriteState.READBACK_MATCHED,
            "mismatch": ExperimentalWriteState.MISMATCH,
            "silent": ExperimentalWriteState.OUTCOME_UNKNOWN,
            "readback_failure": ExperimentalWriteState.OUTCOME_UNKNOWN,
            "drop": ExperimentalWriteState.OUTCOME_UNKNOWN,
        }[mode]
        assert outcome.state is expected
        assert device.calls == (
            [(write_fc, address, value)]
            if mode in ("silent", "drop")
            else [(write_fc, address, value), (read_fc, address, 1)]
        )
        if mode == "silent":
            assert device.words[read_fc, address] == (1 if coil else 5)
            assert not outcome.steps[0].acknowledged
            assert outcome.steps[0].observed is None
        print(
            json.dumps(
                {
                    "mode": mode,
                    "coil": coil,
                    "state": outcome.state.value,
                    "calls": device.calls,
                    "seconds": perf_counter() - start,
                }
            )
        )
