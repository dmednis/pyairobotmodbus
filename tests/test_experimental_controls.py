"""Synthetic controls: unverified policies, exact writes and honest progress."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from dataclasses import FrozenInstanceError, dataclass, field
from typing import cast

import pytest
from modbus_connection import (
    IllegalDataAddressError,
    IllegalDataValueError,
    ModbusConnectionError,
    ModbusTimeoutError,
)
from modbus_connection.mock import MockModbusUnit, WriteEvent

from pyairobotmodbus import (
    AirobotConnectionError,
    AirobotExperimentalWriteError,
    AirobotInvalidDataError,
    AirobotModbusClient,
    AirobotReadError,
    AirobotTimeoutError,
    AirobotWriteError,
    ExperimentalControls,
    ExperimentalControlSpace,
    ExperimentalWriteOutcome,
    ExperimentalWriteState,
    ExperimentalWriteStep,
    ExperimentalWriteValue,
    In1Function,
)

Call = tuple[str, int, int | bool]


@dataclass
class ControlIO:
    """Only explicit synthetic control addresses, not expanded legacy fixtures."""

    holding: dict[int, int] = field(default_factory=lambda: {2025: 2, 2023: 8})
    coil: dict[int, bool] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)
    faults: dict[tuple[str, int], BaseException] = field(default_factory=dict)
    apply_writes: bool = True

    def record(self, method: str, address: int, value: int | bool) -> None:
        self.calls.append((method, address, value))
        if (method, address) in self.faults:
            raise self.faults[method, address]

    async def read_holding(self, address: int, count: int) -> list[int]:
        self.record("FC03", address, count)
        return [self.holding.get(address, 0)]

    async def read_coils(self, address: int, count: int) -> list[bool]:
        self.record("FC01", address, count)
        return [self.coil.get(address, False)]

    async def write_register(self, address: int, value: int) -> None:
        self.record("FC06", address, value)
        if self.apply_writes:
            self.holding[address] = value

    async def write_coil(self, address: int, value: bool) -> None:
        self.record("FC05", address, value)
        if self.apply_writes:
            self.coil[address] = value


@pytest.fixture
def io(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> ControlIO:
    io = ControlIO()
    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", io.read_holding)
    monkeypatch.setattr(mock_modbus_unit, "read_coils", io.read_coils)
    monkeypatch.setattr(mock_modbus_unit, "write_register", io.write_register)
    monkeypatch.setattr(mock_modbus_unit, "write_coil", io.write_coil)
    return io


@pytest.fixture
def controls(client: AirobotModbusClient) -> ExperimentalControls:
    return client.experimental_controls(acknowledge_unvalidated=True)


async def set_control(
    controls: ExperimentalControls, method: str, value: object
) -> ExperimentalWriteOutcome:
    return await cast(
        Awaitable[ExperimentalWriteOutcome], getattr(controls, method)(value)
    )


@pytest.mark.parametrize("acknowledgement", [False, None, 1, "yes"])
def test_gate_is_strict_and_io_free(
    client: AirobotModbusClient, io: ControlIO, acknowledgement: object
) -> None:
    with pytest.raises(ValueError, match="Explicit"):
        client.experimental_controls(
            acknowledge_unvalidated=cast(bool, acknowledgement)
        )
    with pytest.raises(ValueError, match="Explicit"):
        ExperimentalControls(
            client, acknowledge_unvalidated=cast(bool, acknowledgement)
        )
    with pytest.raises(ValueError):
        client.experimental_controls()
    with pytest.raises(ValueError):
        ExperimentalControls(client)
    assert io.calls == []


def test_facade_construction_no_io(client: AirobotModbusClient, io: ControlIO) -> None:
    first = client.experimental_controls(acknowledge_unvalidated=True)
    second = client.experimental_controls(acknowledge_unvalidated=True)
    assert first is not second
    assert io.calls == []


@pytest.mark.parametrize(
    ("method", "value", "address", "write_fc", "read_fc"),
    [
        ("async_set_bypass_min_fan_level", 1, 2021, "FC06", "FC03"),
        ("async_set_bypass_min_fan_level", 10, 2021, "FC06", "FC03"),
        ("async_set_excess_humidity_min_fan_level", 10, 2022, "FC06", "FC03"),
        ("async_set_excess_humidity_min_fan_level", 1, 2022, "FC06", "FC03"),
        ("async_set_presence_co2_threshold", 450, 2054, "FC06", "FC03"),
        ("async_set_presence_co2_threshold", 2000, 2054, "FC06", "FC03"),
        ("async_set_in1_function", 0, 2075, "FC06", "FC03"),
        ("async_set_in1_function", 1, 2075, "FC06", "FC03"),
        ("async_set_in1_function", 2, 2075, "FC06", "FC03"),
        (
            "async_set_in1_function",
            In1Function.SHORT_BOOST_LONG_OVERPRESSURE,
            2075,
            "FC06",
            "FC03",
        ),
        ("async_set_in1_timeout", 900, 2076, "FC06", "FC03"),
        ("async_set_in1_timeout", 1800, 2076, "FC06", "FC03"),
        ("async_set_in1_timeout", 2700, 2076, "FC06", "FC03"),
        ("async_set_presence_enabled", True, 4034, "FC05", "FC01"),
        ("async_set_presence_enabled", False, 4034, "FC05", "FC01"),
        ("async_set_adaptive_preheater_enabled", True, 4025, "FC05", "FC01"),
        ("async_set_adaptive_preheater_enabled", False, 4025, "FC05", "FC01"),
    ],
)
async def test_named_exact_write_same_address_readback(
    controls: ExperimentalControls,
    io: ControlIO,
    method: str,
    value: int | bool,
    address: int,
    write_fc: str,
    read_fc: str,
) -> None:
    outcome = await set_control(controls, method, value)
    assert io.calls == [(write_fc, address, value), (read_fc, address, 1)]
    assert outcome.state is ExperimentalWriteState.READBACK_MATCHED
    assert outcome.evidence == "UNVALIDATED"
    assert outcome.requested == (
        ExperimentalWriteValue(
            space=ExperimentalControlSpace.COIL
            if read_fc == "FC01"
            else ExperimentalControlSpace.HOLDING,
            address=address,
            value=value,
        ),
    )
    assert outcome.steps == (
        ExperimentalWriteStep(
            requested=outcome.requested[0],
            attempted=True,
            acknowledged=True,
            observed=value,
            state=ExperimentalWriteState.READBACK_MATCHED,
        ),
    )
    for obj, name, replacement in (
        (outcome, "evidence", "VERIFIED"),
        (outcome.steps[0], "observed", None),
        (outcome.requested[0], "value", None),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, name, replacement)


@pytest.mark.parametrize(
    ("method", "bad_values"),
    [
        (
            "async_set_bypass_min_fan_level",
            [True, False, 0, 11, -1, 65536, 2.0, "2", None],
        ),
        (
            "async_set_excess_humidity_min_fan_level",
            [True, False, 0, 11, -1, 65536, 2.0, "2", None],
        ),
        (
            "async_set_presence_co2_threshold",
            [True, False, 449, 2001, -1, 65536, 900.0, "900", None],
        ),
        ("async_set_in1_function", [True, False, -1, 4, 65536, 1.0, "1", None]),
        (
            "async_set_in1_timeout",
            [True, False, 0, 899, 901, 1799, 2701, 65536, 900.0, "900", None],
        ),
        ("async_set_presence_enabled", [0, 1, 1.0, "true", None]),
        ("async_set_adaptive_preheater_enabled", [0, 1, 1.0, "true", None]),
    ],
)
async def test_strict_policies_reject_before_any_io(
    controls: ExperimentalControls, io: ControlIO, method: str, bad_values: list[object]
) -> None:
    for value in bad_values:
        with pytest.raises(ValueError):
            await set_control(controls, method, value)
    assert io.calls == []


@pytest.mark.parametrize("side", ["minimum", "maximum"])
@pytest.mark.parametrize("value", [True, False, 0, 11, -1, 65536, 3.0, "3"])
async def test_auto_invalid_side_no_io(
    controls: ExperimentalControls, io: ControlIO, side: str, value: object
) -> None:
    with pytest.raises(ValueError):
        await controls.async_set_auto_fan_limits(**{side: cast(int, value)})
    assert io.calls == []


async def test_auto_missing_and_invalid_pair_no_io(
    controls: ExperimentalControls, io: ControlIO
) -> None:
    with pytest.raises(ValueError):
        await controls.async_set_auto_fan_limits()
    with pytest.raises(ValueError):
        await controls.async_set_auto_fan_limits(minimum=9, maximum=3)
    assert io.calls == []


@pytest.mark.parametrize(
    ("minimum", "maximum", "expected_writes", "expected_pair"),
    [
        (9, 10, [("FC06", 2023, 10), ("FC06", 2025, 9)], (9, 10)),
        (1, 1, [("FC06", 2025, 1), ("FC06", 2023, 1)], (1, 1)),
        (4, 6, [("FC06", 2025, 4), ("FC06", 2023, 6)], (4, 6)),
        (3, None, [("FC06", 2025, 3)], (3, 8)),
        (None, 7, [("FC06", 2023, 7)], (2, 7)),
        (2, 8, [], (2, 8)),
        (None, 8, [], (2, 8)),
    ],
)
async def test_auto_order_preserve_fresh_other_and_only_write_changes(
    controls: ExperimentalControls,
    io: ControlIO,
    minimum: int | None,
    maximum: int | None,
    expected_writes: list[Call],
    expected_pair: tuple[int, int],
) -> None:
    outcome = await controls.async_set_auto_fan_limits(minimum=minimum, maximum=maximum)
    assert io.calls == [
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        *expected_writes,
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
    ]
    assert tuple(t.value for t in outcome.requested) == expected_pair
    assert outcome.state is ExperimentalWriteState.READBACK_MATCHED
    assert len(outcome.steps) == 2
    assert all(
        s.state is ExperimentalWriteState.READBACK_MATCHED for s in outcome.steps
    )
    assert sum(s.attempted for s in outcome.steps) == len(expected_writes)
    assert sum(s.acknowledged for s in outcome.steps) == len(expected_writes)


@pytest.mark.parametrize("current", [(0, 8), (2, 11), (9, 8), (True, 8)])
async def test_invalid_current_pair_no_writes(
    controls: ExperimentalControls, io: ControlIO, current: tuple[int, int]
) -> None:
    io.holding.update({2025: current[0], 2023: current[1]})
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=3, maximum=7)
    assert caught.value.outcome.state is ExperimentalWriteState.REJECTED
    assert caught.value.outcome.steps == ()
    assert isinstance(caught.value.__cause__, ValueError)
    assert io.calls == [("FC03", 2025, 1), ("FC03", 2023, 1)]


@pytest.mark.parametrize("minimum,maximum", [(9, None), (None, 1)])
async def test_invalid_target_with_preserved_side_no_writes(
    controls: ExperimentalControls,
    io: ControlIO,
    minimum: int | None,
    maximum: int | None,
) -> None:
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=minimum, maximum=maximum)
    assert caught.value.outcome.state is ExperimentalWriteState.REJECTED
    assert caught.value.outcome.steps == ()
    assert len(caught.value.outcome.requested) == 1
    assert isinstance(caught.value.__cause__, ValueError)
    assert io.calls == [("FC03", 2025, 1), ("FC03", 2023, 1)]


@pytest.mark.parametrize("coil", [False, True])
@pytest.mark.parametrize("cause", [IllegalDataAddressError(), IllegalDataValueError()])
async def test_device_rejection_no_readback_no_retry(
    controls: ExperimentalControls, io: ControlIO, cause: Exception, coil: bool
) -> None:
    method, address, value, fc = (
        ("async_set_presence_enabled", 4034, True, "FC05")
        if coil
        else ("async_set_bypass_min_fan_level", 2021, 3, "FC06")
    )
    io.faults[fc, address] = cause
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await set_control(controls, method, value)
    error = caught.value
    assert error.outcome.state is ExperimentalWriteState.REJECTED
    assert not error.outcome.steps[0].acknowledged
    assert error.outcome.steps[0].attempted
    assert isinstance(error.__cause__, AirobotWriteError)
    assert error.__cause__.__cause__ is cause
    assert io.calls == [(fc, address, value)]


@pytest.mark.parametrize("coil", [False, True])
@pytest.mark.parametrize(
    "cause", [ModbusTimeoutError("ambiguous"), ModbusConnectionError("drop")]
)
async def test_ambiguous_write_no_readback_or_retry(
    controls: ExperimentalControls, io: ControlIO, coil: bool, cause: Exception
) -> None:
    fc, address = ("FC05", 4034) if coil else ("FC06", 2021)
    io.faults[fc, address] = cause
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        if coil:
            await controls.async_set_presence_enabled(True)
        else:
            await controls.async_set_bypass_min_fan_level(3)
    assert caught.value.outcome.state is ExperimentalWriteState.OUTCOME_UNKNOWN
    assert caught.value.outcome.steps[0].observed is None
    assert isinstance(
        caught.value.__cause__, (AirobotTimeoutError, AirobotConnectionError)
    )
    assert caught.value.__cause__.__cause__ is cause
    assert io.calls == [(fc, address, True if coil else 3)]


@pytest.mark.parametrize("coil", [False, True])
async def test_mismatch_is_observation_not_cause(
    controls: ExperimentalControls, io: ControlIO, coil: bool
) -> None:
    io.apply_writes = False
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        if coil:
            await controls.async_set_presence_enabled(True)
        else:
            await controls.async_set_bypass_min_fan_level(3)
    outcome = caught.value.outcome
    assert outcome.state is ExperimentalWriteState.MISMATCH
    assert outcome.steps[0].acknowledged
    assert outcome.steps[0].observed == (False if coil else 0)
    assert isinstance(caught.value.__cause__, AirobotInvalidDataError)
    assert "cannot be distinguished" in str(caught.value.__cause__)
    assert len(io.calls) == 2


@pytest.mark.parametrize("coil", [False, True])
@pytest.mark.parametrize(
    "cause",
    [
        IllegalDataAddressError(),
        ModbusTimeoutError("readback timeout"),
    ],
)
async def test_ack_then_readback_failure_is_unknown(
    controls: ExperimentalControls, io: ControlIO, coil: bool, cause: Exception
) -> None:
    io.faults[("FC01", 4034) if coil else ("FC03", 2021)] = cause
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        if coil:
            await controls.async_set_presence_enabled(True)
        else:
            await controls.async_set_bypass_min_fan_level(3)
    assert caught.value.outcome.state is ExperimentalWriteState.OUTCOME_UNKNOWN
    assert caught.value.outcome.steps[0].acknowledged
    assert caught.value.outcome.steps[0].observed is None
    assert isinstance(caught.value.__cause__, (AirobotReadError, AirobotTimeoutError))
    assert caught.value.__cause__.__cause__ is cause
    assert len(io.calls) == 2


async def test_malformed_readback_is_unknown(
    controls: ExperimentalControls,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def malformed(address: int, count: int) -> list[int]:
        return []

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", malformed)
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_bypass_min_fan_level(3)
    assert isinstance(caught.value.__cause__, AirobotInvalidDataError)
    assert caught.value.outcome.steps[0].acknowledged
    assert caught.value.outcome.state is ExperimentalWriteState.OUTCOME_UNKNOWN
    assert io.calls == [("FC06", 2021, 3)]


@pytest.mark.parametrize("address", [2025, 2023])
async def test_auto_preread_failure_structured_no_writes(
    controls: ExperimentalControls, io: ControlIO, address: int
) -> None:
    cause = IllegalDataAddressError()
    io.faults["FC03", address] = cause
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=3)
    outcome = caught.value.outcome
    assert outcome.state is ExperimentalWriteState.OUTCOME_UNKNOWN
    assert outcome.steps == ()
    assert len(outcome.requested) == 1
    assert outcome.requested[0].value == 3
    assert caught.value.__cause__ is not None
    assert caught.value.__cause__.__cause__ is cause
    assert all(fc == "FC03" for fc, _, _ in io.calls)


@pytest.mark.parametrize(
    "cause",
    [IllegalDataValueError(), ModbusTimeoutError("second unknown")],
)
async def test_auto_partial_second_write_no_rollback_or_readback(
    controls: ExperimentalControls, io: ControlIO, cause: Exception
) -> None:
    io.faults["FC06", 2023] = cause
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=3, maximum=7)
    outcome = caught.value.outcome
    assert outcome.state is ExperimentalWriteState.PARTIAL
    assert [
        (s.requested.address, s.acknowledged, s.observed) for s in outcome.steps
    ] == [
        (2025, True, None),
        (2023, False, None),
    ]
    assert outcome.steps[1].state is (
        ExperimentalWriteState.REJECTED
        if isinstance(cause, IllegalDataValueError)
        else ExperimentalWriteState.OUTCOME_UNKNOWN
    )
    assert caught.value.__cause__ is not None
    assert caught.value.__cause__.__cause__ is cause
    assert io.holding == {2025: 3, 2023: 8}
    assert io.calls == [
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        ("FC06", 2025, 3),
        ("FC06", 2023, 7),
    ]


async def test_auto_first_write_rejection_not_partial(
    controls: ExperimentalControls, io: ControlIO
) -> None:
    io.faults["FC06", 2025] = IllegalDataAddressError()
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=3, maximum=7)
    assert caught.value.outcome.state is ExperimentalWriteState.REJECTED
    assert len(caught.value.outcome.steps) == 1
    assert len(io.calls) == 3


@pytest.mark.parametrize("side", ["minimum", "maximum"])
@pytest.mark.parametrize("failure", ["mismatch", "error"])
async def test_auto_one_sided_readback_failure_not_partial(
    controls: ExperimentalControls,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    side: str,
    failure: str,
) -> None:
    address, value, original = (2025, 3, 2) if side == "minimum" else (2023, 7, 8)
    cause = ModbusConnectionError("readback drop")

    async def read(address_to_read: int, count: int) -> list[int]:
        if address_to_read == address and any(fc == "FC06" for fc, _, _ in io.calls):
            io.record("FC03", address_to_read, count)
            if failure == "error":
                raise cause
            return [original]
        return await io.read_holding(address_to_read, count)

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(**{side: value})
    outcome = caught.value.outcome
    state = (
        ExperimentalWriteState.MISMATCH
        if failure == "mismatch"
        else ExperimentalWriteState.OUTCOME_UNKNOWN
    )
    assert outcome.state is state
    assert outcome.evidence == "UNVALIDATED"
    assert tuple((t.address, t.value) for t in outcome.requested) == (
        (2025, value if side == "minimum" else 2),
        (2023, value if side == "maximum" else 8),
    )
    changed_target = outcome.requested[0 if side == "minimum" else 1]
    expected_steps = [
        ExperimentalWriteStep(
            requested=changed_target,
            attempted=True,
            acknowledged=True,
            observed=original if failure == "mismatch" else None,
            state=state,
        )
    ]
    if side == "maximum":
        # The unchanged minimum was observed first but appended after the write.
        expected_steps.append(
            ExperimentalWriteStep(
                requested=outcome.requested[0],
                observed=2,
                state=ExperimentalWriteState.READBACK_MATCHED,
            )
        )
    # A minimum failure stops before reading or recording the unchanged maximum.
    assert outcome.steps == tuple(expected_steps)
    if failure == "mismatch":
        assert isinstance(caught.value.__cause__, AirobotInvalidDataError)
        assert "cannot be distinguished" in str(caught.value.__cause__)
        assert caught.value.__cause__.__cause__ is None
    else:
        assert isinstance(caught.value.__cause__, AirobotConnectionError)
        assert caught.value.__cause__.__cause__ is cause
    assert io.calls == [
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        ("FC06", address, value),
        ("FC03", 2025, 1),
        *([("FC03", 2023, 1)] if side == "maximum" else []),
    ]


@pytest.mark.parametrize("failure", ["mismatch", "error"])
async def test_auto_readback_failure_partial_with_exact_progress(
    controls: ExperimentalControls,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    async def read(address: int, count: int) -> list[int]:
        if address == 2023 and any(fc == "FC06" for fc, _, _ in io.calls):
            io.record("FC03", address, count)
            if failure == "error":
                raise ModbusConnectionError("readback drop")
            return [8]
        return await io.read_holding(address, count)

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_auto_fan_limits(minimum=3, maximum=7)
    outcome = caught.value.outcome
    assert outcome.state is ExperimentalWriteState.PARTIAL
    assert outcome.steps[0].state is ExperimentalWriteState.READBACK_MATCHED
    assert outcome.steps[0].observed == 3
    assert outcome.steps[1].state is (
        ExperimentalWriteState.MISMATCH
        if failure == "mismatch"
        else ExperimentalWriteState.OUTCOME_UNKNOWN
    )
    assert all(s.acknowledged for s in outcome.steps)
    assert len(io.calls) == 6


@pytest.mark.parametrize(
    "phase", ["preread", "first_write", "second_write", "readback"]
)
async def test_cancellation_propagates_without_cleanup(
    controls: ExperimentalControls,
    client: AirobotModbusClient,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    if phase == "readback":

        async def read(address: int, count: int) -> list[int]:
            if any(fc == "FC06" for fc, _, _ in io.calls):
                io.record("FC03", address, count)
                raise asyncio.CancelledError
            return await io.read_holding(address, count)

        monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    else:
        key = {
            "preread": ("FC03", 2025),
            "first_write": ("FC06", 2025),
            "second_write": ("FC06", 2023),
        }[phase]
        io.faults[key] = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await controls.async_set_auto_fan_limits(minimum=3, maximum=7)
    expected = {"preread": 1, "first_write": 3, "second_write": 4, "readback": 5}[phase]
    assert len(io.calls) == expected
    # A cancellation releases the shared lock, without restoring device state.
    assert not client._experimental_control_lock.locked()
    io.faults.clear()
    await controls.async_set_presence_enabled(True)
    assert io.calls[-2:] == [("FC05", 4034, True), ("FC01", 4034, 1)]


@pytest.mark.parametrize("readback", [False, True])
async def test_single_cancellation_no_cleanup(
    controls: ExperimentalControls, io: ControlIO, readback: bool
) -> None:
    io.faults[("FC01", 4034) if readback else ("FC05", 4034)] = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await controls.async_set_presence_enabled(True)
    assert len(io.calls) == (2 if readback else 1)


async def test_two_facades_serialize_whole_sequences_and_preserve_fresh_bound(
    client: AirobotModbusClient,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = client.experimental_controls(acknowledge_unvalidated=True)
    second = client.experimental_controls(acknowledge_unvalidated=True)
    entered = asyncio.Event()
    release = asyncio.Event()
    first_call = True

    async def read(address: int, count: int) -> list[int]:
        nonlocal first_call
        result = await io.read_holding(address, count)
        if first_call:
            first_call = False
            entered.set()
            await release.wait()
        return result

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    task1 = asyncio.create_task(first.async_set_auto_fan_limits(maximum=9))
    await entered.wait()
    task2 = asyncio.create_task(second.async_set_auto_fan_limits(minimum=9))
    await asyncio.sleep(0)
    assert io.calls == [("FC03", 2025, 1)]
    release.set()
    one, two = await asyncio.gather(task1, task2)
    assert one.state is two.state is ExperimentalWriteState.READBACK_MATCHED
    assert io.calls == [
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        ("FC06", 2023, 9),
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
        ("FC06", 2025, 9),
        ("FC03", 2025, 1),
        ("FC03", 2023, 1),
    ]
    assert tuple(t.value for t in two.requested) == (9, 9)


async def test_mock_public_backend_exact_writes(
    client: AirobotModbusClient,
    mock_modbus_unit: MockModbusUnit,
    writes: list[WriteEvent],
) -> None:
    mock_modbus_unit.holding[2021] = [2]
    mock_modbus_unit.coil[4034] = [False]
    controls = client.experimental_controls(acknowledge_unvalidated=True)
    assert (
        await controls.async_set_bypass_min_fan_level(3)
    ).state is ExperimentalWriteState.READBACK_MATCHED
    assert (
        await controls.async_set_presence_enabled(True)
    ).state is ExperimentalWriteState.READBACK_MATCHED
    assert len(writes) == 2
    assert writes[0].address == 2021
    assert writes[1].address == 4034


async def test_timeout_after_device_applied_write_still_unknown_no_readback(
    controls: ExperimentalControls,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def applied_then_timeout(address: int, value: int) -> None:
        await io.write_register(address, value)
        raise ModbusTimeoutError("ACK lost")

    monkeypatch.setattr(mock_modbus_unit, "write_register", applied_then_timeout)
    with pytest.raises(AirobotExperimentalWriteError) as caught:
        await controls.async_set_bypass_min_fan_level(3)
    assert io.holding[2021] == 3
    assert caught.value.outcome.state is ExperimentalWriteState.OUTCOME_UNKNOWN
    assert caught.value.outcome.steps[0].acknowledged is False
    assert caught.value.outcome.steps[0].observed is None
    assert io.calls == [("FC06", 2021, 3)]


async def test_single_control_holds_lock_until_readback_across_facades(
    client: AirobotModbusClient,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = client.experimental_controls(acknowledge_unvalidated=True)
    second = client.experimental_controls(acknowledge_unvalidated=True)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def read(address: int, count: int) -> list[int]:
        result = await io.read_holding(address, count)
        entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    task1 = asyncio.create_task(first.async_set_bypass_min_fan_level(4))
    await entered.wait()
    task2 = asyncio.create_task(second.async_set_presence_enabled(True))
    await asyncio.sleep(0)
    assert io.calls == [("FC06", 2021, 4), ("FC03", 2021, 1)]
    release.set()
    await asyncio.gather(task1, task2)
    assert io.calls == [
        ("FC06", 2021, 4),
        ("FC03", 2021, 1),
        ("FC05", 4034, True),
        ("FC01", 4034, 1),
    ]


async def test_waiting_cancellation_does_not_interrupt_other_facade(
    client: AirobotModbusClient,
    io: ControlIO,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = client.experimental_controls(acknowledge_unvalidated=True)
    second = client.experimental_controls(acknowledge_unvalidated=True)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def read(address: int, count: int) -> list[int]:
        result = await io.read_holding(address, count)
        entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(mock_modbus_unit, "read_holding_registers", read)
    task1 = asyncio.create_task(first.async_set_bypass_min_fan_level(4))
    await entered.wait()
    task2 = asyncio.create_task(second.async_set_auto_fan_limits(minimum=3))
    await asyncio.sleep(0)
    task2.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task2
    assert io.calls == [("FC06", 2021, 4), ("FC03", 2021, 1)]
    assert client._experimental_control_lock.locked()
    release.set()
    assert (await task1).state is ExperimentalWriteState.READBACK_MATCHED
    assert not client._experimental_control_lock.locked()
