"""Opt-in, unvalidated absolute-value configuration controls.

Bounds are conservative client policies, not manufacturer limits. Matching immediate
readback proves only observed register state, not physical effect or persistence.
The client lock covers these sequences across facades, not legacy APIs, other clients
or the manufacturer's app. There are no library retries, rollback or cleanup writes;
the injected backend may retry independently and is not reconfigured here.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, NoReturn

from .exceptions import (
    AirobotError,
    AirobotExperimentalWriteError,
    AirobotInvalidDataError,
    AirobotWriteError,
)
from .models import In1Function
from .registers import (
    REG_AUTO_MAX_FAN_LEVEL,
    REG_AUTO_MIN_FAN_LEVEL,
    REG_BYPASS_MIN_FAN_LEVEL,
    REG_EXCESS_HUMIDITY_MIN_FAN_LEVEL,
    REG_IN1_FUNCTION,
    REG_IN1_TIMEOUT,
    REG_PRESENCE_CO2_THRESHOLD,
)

if TYPE_CHECKING:
    from .client import AirobotModbusClient

# Candidate coil mappings; write support has not been hardware validated.
_COIL_PRESENCE_ENABLE = 4034
_COIL_ADAPTIVE_PREHEATER_ENABLE = 4025


class ExperimentalControlSpace(StrEnum):
    """Spaces written and read back by named experimental controls."""

    HOLDING = "holding"
    COIL = "coil"


class ExperimentalWriteState(StrEnum):
    """Observed result, never a claim of physical behavior or atomicity."""

    READBACK_MATCHED = "readback_matched"
    REJECTED = "rejected"
    MISMATCH = "mismatch"
    OUTCOME_UNKNOWN = "outcome_unknown"
    PARTIAL = "partial"


@dataclass(frozen=True, kw_only=True)
class ExperimentalWriteValue:
    """One absolute target; immutable, with no arbitrary-address write API."""

    space: ExperimentalControlSpace
    address: int
    value: int | bool


@dataclass(frozen=True, kw_only=True)
class ExperimentalWriteStep:
    """Per-target progress; no ACK does not prove the write had no effect.

    An unchanged auto bound has attempted=False, acknowledged=False. A write with
    ACK but no usable readback has observed=None and OUTCOME_UNKNOWN. For a later
    failure the earlier steps retain their individual progress, even when the whole
    operation is PARTIAL.
    """

    requested: ExperimentalWriteValue
    attempted: bool = False
    acknowledged: bool = False
    observed: int | bool | None = None
    state: ExperimentalWriteState = ExperimentalWriteState.OUTCOME_UNKNOWN


@dataclass(frozen=True, kw_only=True)
class ExperimentalWriteOutcome:
    """Immutable requested targets and progress, always UNVALIDATED.

    A mismatch cannot distinguish delayed application, clamping or concurrent app
    writes. Paired limits are sequential, not device-atomic. On pre-read or pair
    validation failure, requested contains only supplied sides and steps is empty.
    """

    control: str
    requested: tuple[ExperimentalWriteValue, ...]
    steps: tuple[ExperimentalWriteStep, ...]
    state: ExperimentalWriteState
    evidence: str = "UNVALIDATED"


def _integer(value: int, minimum: int, maximum: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} requires an integer, excluding bool")
    if not minimum <= value <= maximum:
        raise ValueError(
            f"{name} must be {minimum}–{maximum} (unverified client policy)"
        )


def _target(
    address: int, value: int | bool, *, coil: bool = False
) -> ExperimentalWriteValue:
    return ExperimentalWriteValue(
        space=ExperimentalControlSpace.COIL
        if coil
        else ExperimentalControlSpace.HOLDING,
        address=address,
        value=value,
    )


class ExperimentalControls:
    """Named controls gated by an explicit ``acknowledge_unvalidated=True``.

    Construction is I/O-free. Acknowledgement is not device authorization or proof
    of support. Invalid arguments raise ValueError before I/O. Failures after
    current-pair reads carry a structured outcome, including invalid current or
    preserved-side target pairs rejected before writes. Cancellation propagates
    without cleanup, and can leave a write applied or a pair partially changed.
    """

    def __init__(
        self, client: AirobotModbusClient, *, acknowledge_unvalidated: bool = False
    ) -> None:
        if acknowledge_unvalidated is not True:
            raise ValueError("Explicit acknowledge_unvalidated=True is required")
        self._client = client

    async def async_set_bypass_min_fan_level(
        self, level: int
    ) -> ExperimentalWriteOutcome:
        """Set holding2021; policy 1–10, deliberately excluding zero."""
        _integer(level, 1, 10, "bypass minimum fan level")
        return await self._single(
            "bypass_min_fan_level", _target(REG_BYPASS_MIN_FAN_LEVEL, level)
        )

    async def async_set_excess_humidity_min_fan_level(
        self, level: int
    ) -> ExperimentalWriteOutcome:
        """Set holding2022; policy 1–10, deliberately excluding zero."""
        _integer(level, 1, 10, "excess-humidity minimum fan level")
        return await self._single(
            "excess_humidity_min_fan_level",
            _target(REG_EXCESS_HUMIDITY_MIN_FAN_LEVEL, level),
        )

    async def async_set_presence_co2_threshold(
        self, ppm: int
    ) -> ExperimentalWriteOutcome:
        """Set holding2054; policy 450–2000 ppm, not established device bounds."""
        _integer(ppm, 450, 2000, "presence CO2 threshold")
        return await self._single(
            "presence_co2_threshold", _target(REG_PRESENCE_CO2_THRESHOLD, ppm)
        )

    async def async_set_in1_function(
        self, function: In1Function | int
    ) -> ExperimentalWriteOutcome:
        """Set holding2075 to an observed code 0–3; does not activate IN1."""
        _integer(function, 0, 3, "IN1 function")
        return await self._single(
            "in1_function", _target(REG_IN1_FUNCTION, int(function))
        )

    async def async_set_in1_timeout(self, seconds: int) -> ExperimentalWriteOutcome:
        """Set holding2076; policy allows observed 900/1800/2700 s only."""
        _integer(seconds, 900, 2700, "IN1 timeout")
        if seconds not in (900, 1800, 2700):
            raise ValueError(
                "IN1 timeout must be 900/1800/2700 (unverified client policy)"
            )
        return await self._single("in1_timeout", _target(REG_IN1_TIMEOUT, seconds))

    async def async_set_presence_enabled(
        self, enabled: bool
    ) -> ExperimentalWriteOutcome:
        """Set candidate coil4034 using a strict boolean."""
        if type(enabled) is not bool:
            raise ValueError("presence enabled requires a strict boolean")
        return await self._single(
            "presence_enabled", _target(_COIL_PRESENCE_ENABLE, enabled, coil=True)
        )

    async def async_set_adaptive_preheater_enabled(
        self, enabled: bool
    ) -> ExperimentalWriteOutcome:
        """Set coil4025; app warns adaptive mode may cause light flicker."""
        if type(enabled) is not bool:
            raise ValueError("adaptive preheater enabled requires a strict boolean")
        return await self._single(
            "adaptive_preheater_enabled",
            _target(_COIL_ADAPTIVE_PREHEATER_ENABLE, enabled, coil=True),
        )

    async def _single(
        self, control: str, target: ExperimentalWriteValue
    ) -> ExperimentalWriteOutcome:
        async with self._client._experimental_control_lock:
            return await self._apply(control, (target,), (target,))

    async def async_set_auto_fan_limits(
        self, *, minimum: int | None = None, maximum: int | None = None
    ) -> ExperimentalWriteOutcome:
        """Set holding2025/2023, preserving a freshly read omitted side.

        Policy: each 1–10, minimum <= maximum. Cannot repair an invalid current
        pair. Write only changed sides in a safe intermediate order, then read
        back both addresses. External changes remain possible despite the lock.
        """
        if minimum is None and maximum is None:
            raise ValueError("Specify minimum and/or maximum")
        for name, value in (("minimum", minimum), ("maximum", maximum)):
            if value is not None:
                _integer(value, 1, 10, name)
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("minimum must not exceed maximum")
        control = "auto_fan_limits"
        supplied = tuple(
            _target(address, value)
            for address, value in (
                (REG_AUTO_MIN_FAN_LEVEL, minimum),
                (REG_AUTO_MAX_FAN_LEVEL, maximum),
            )
            if value is not None
        )
        async with self._client._experimental_control_lock:
            try:
                current_min = (
                    await self._client._read_holding(REG_AUTO_MIN_FAN_LEVEL, 1)
                )[0]
                current_max = (
                    await self._client._read_holding(REG_AUTO_MAX_FAN_LEVEL, 1)
                )[0]
            except AirobotError as exc:
                raise AirobotExperimentalWriteError(
                    "Cannot read current auto fan limits; no writes attempted",
                    ExperimentalWriteOutcome(
                        control=control,
                        requested=supplied,
                        steps=(),
                        state=ExperimentalWriteState.OUTCOME_UNKNOWN,
                    ),
                ) from exc
            new_min = current_min if minimum is None else minimum
            new_max = current_max if maximum is None else maximum
            try:
                _integer(current_min, 1, 10, "current minimum")
                _integer(current_max, 1, 10, "current maximum")
                if current_min > current_max:
                    raise ValueError("Invalid current auto fan pair")
                if new_min > new_max:
                    raise ValueError("Target minimum must not exceed maximum")
            except ValueError as exc:
                raise AirobotExperimentalWriteError(
                    f"{control}: {exc}; no writes attempted",
                    ExperimentalWriteOutcome(
                        control=control,
                        requested=supplied,
                        steps=(),
                        state=ExperimentalWriteState.REJECTED,
                    ),
                ) from exc
            targets = (
                _target(REG_AUTO_MIN_FAN_LEVEL, new_min),
                _target(REG_AUTO_MAX_FAN_LEVEL, new_max),
            )
            # Increase the maximum first only when the new minimum requires it.
            ordered = targets[::-1] if new_min > current_max else targets
            current = {
                REG_AUTO_MIN_FAN_LEVEL: current_min,
                REG_AUTO_MAX_FAN_LEVEL: current_max,
            }
            changes = tuple(t for t in ordered if t.value != current[t.address])
            return await self._apply(control, targets, changes)

    async def _apply(
        self,
        control: str,
        targets: tuple[ExperimentalWriteValue, ...],
        changes: tuple[ExperimentalWriteValue, ...],
    ) -> ExperimentalWriteOutcome:
        steps: list[ExperimentalWriteStep] = []

        def fail(exc: AirobotError, state: ExperimentalWriteState) -> NoReturn:
            # Preserve the failing step state and the exact prior ACK progress.
            overall = (
                ExperimentalWriteState.PARTIAL
                if len(targets) > 1 and any(s.acknowledged for s in steps[:-1])
                else state
            )
            raise AirobotExperimentalWriteError(
                f"{control}: {overall.value}",
                ExperimentalWriteOutcome(
                    control=control,
                    requested=targets,
                    steps=tuple(steps),
                    state=overall,
                ),
            ) from exc

        for target in changes:
            steps.append(ExperimentalWriteStep(requested=target, attempted=True))
            try:
                if target.space is ExperimentalControlSpace.COIL:
                    await self._client._write_coil(target.address, bool(target.value))
                else:
                    await self._client._write_register(
                        target.address, int(target.value)
                    )
            except AirobotError as exc:
                state = (
                    ExperimentalWriteState.REJECTED
                    if isinstance(exc, AirobotWriteError)
                    else ExperimentalWriteState.OUTCOME_UNKNOWN
                )
                steps[-1] = replace(steps[-1], state=state)
                fail(exc, state)
            steps[-1] = replace(steps[-1], acknowledged=True)

        # Read back both auto bounds, including unchanged sides. Never read back
        # after a failed write/timeout, and never retry or compensate a failure.
        for target in targets:
            index = next(
                (i for i, s in enumerate(steps) if s.requested == target), None
            )
            if index is None:
                index = len(steps)
                steps.append(ExperimentalWriteStep(requested=target))
            try:
                if target.space is ExperimentalControlSpace.COIL:
                    observed: int | bool = (
                        await self._client._read_coils(target.address, 1)
                    )[0]
                else:
                    observed = (await self._client._read_holding(target.address, 1))[0]
            except AirobotError as exc:
                # All preceding ACKs remain visible, but failed verification is
                # never READBACK_MATCHED, even when the device accepted writes.
                state = ExperimentalWriteState.OUTCOME_UNKNOWN
                steps[index] = replace(steps[index], state=state)
                self._readback_failure(control, targets, steps, index, exc, state)
            state = (
                ExperimentalWriteState.READBACK_MATCHED
                if observed == target.value
                else ExperimentalWriteState.MISMATCH
            )
            steps[index] = replace(steps[index], observed=observed, state=state)
            if state is ExperimentalWriteState.MISMATCH:
                self._readback_failure(
                    control,
                    targets,
                    steps,
                    index,
                    AirobotInvalidDataError(
                        f"{target.space}@{target.address}: requested {target.value}, "
                        f"observed {observed}; delayed apply, clamping and concurrent "
                        "changes cannot be distinguished"
                    ),
                    state,
                )
        return ExperimentalWriteOutcome(
            control=control,
            requested=targets,
            steps=tuple(steps),
            state=ExperimentalWriteState.READBACK_MATCHED,
        )

    @staticmethod
    def _readback_failure(
        control: str,
        targets: tuple[ExperimentalWriteValue, ...],
        steps: list[ExperimentalWriteStep],
        index: int,
        exc: AirobotError,
        state: ExperimentalWriteState,
    ) -> NoReturn:
        overall = (
            ExperimentalWriteState.PARTIAL
            if len(targets) > 1
            and any(s.acknowledged for i, s in enumerate(steps) if i != index)
            else state
        )
        raise AirobotExperimentalWriteError(
            f"{control}: {overall.value}",
            ExperimentalWriteOutcome(
                control=control, requested=targets, steps=tuple(steps), state=overall
            ),
        ) from exc
