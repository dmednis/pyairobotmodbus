"""Allowlisted raw-first readings; hypotheses are not validated measurements.

These public shapes follow full SemVer. Candidate names are stable handles, not
claims of physical meaning, installed hardware, units or write support.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .registers import RegisterSpace


class ExperimentalKey(StrEnum):
    """Selected non-identifying candidates; no arbitrary address selection."""

    PM1_CANDIDATE = "pm1_candidate"
    PM10_CANDIDATE = "pm10_candidate"
    UNKNOWN_INPUT_1033 = "unknown_input_1033"
    HUMIDIFIER_STATUS_CANDIDATE = "humidifier_status_candidate"
    OTA_STATUS_CANDIDATE = "ota_status_candidate"
    POSSIBLE_MARKER_1046 = "possible_marker_1046"
    SUPPLY_PRESSURE_CANDIDATE = "supply_pressure_candidate"
    EXTRACT_PRESSURE_CANDIDATE = "extract_pressure_candidate"
    MODEL_CODE_CANDIDATE = "model_code_candidate"
    HARDWARE_CODE_CANDIDATE = "hardware_code_candidate"
    TARGET_TEMPERATURE_CANDIDATE = "target_temperature_candidate"
    AWAY_TEMPERATURE_CANDIDATE = "away_temperature_candidate"
    STATUS_INTERVAL_CANDIDATE = "status_interval_candidate"
    HARDWARE_MIN_SPEED_CANDIDATE = "hardware_min_speed_candidate"
    SPEED_COEFFICIENT_2033 = "speed_coefficient_2033"
    PREHEATER_SETPOINT_CANDIDATE = "preheater_setpoint_candidate"
    PACKED_RANGE_CANDIDATE = "packed_range_candidate"
    SPEED_COEFFICIENT_2041 = "speed_coefficient_2041"
    SUPPLY_COEFFICIENT_CANDIDATE = "supply_coefficient_candidate"
    EXTRACT_COEFFICIENT_CANDIDATE = "extract_coefficient_candidate"


@dataclass(frozen=True, kw_only=True)
class ExperimentalHypothesis:
    """Explicitly hypothetical interpretation; units are not established."""

    name: str
    value: int | float
    unit: str


@dataclass(frozen=True, kw_only=True)
class ExperimentalReading:
    """Raw words, or None for illegal address; zero/0x7FFF are not absence."""

    key: ExperimentalKey
    space: RegisterSpace
    address: int
    raw: tuple[int, ...] | None
    evidence: str
    hypothesis: ExperimentalHypothesis | None = None


# Fixed metadata only: no identity/network/text/serial-bearing record reads.
_INPUT_KEYS = (
    (ExperimentalKey.PM1_CANDIDATE, 1030),
    (ExperimentalKey.PM10_CANDIDATE, 1032),
    (ExperimentalKey.UNKNOWN_INPUT_1033, 1033),
    (ExperimentalKey.HUMIDIFIER_STATUS_CANDIDATE, 1037),
    (ExperimentalKey.OTA_STATUS_CANDIDATE, 1042),
    (ExperimentalKey.POSSIBLE_MARKER_1046, 1046),
    (ExperimentalKey.SUPPLY_PRESSURE_CANDIDATE, 1049),
    (ExperimentalKey.EXTRACT_PRESSURE_CANDIDATE, 1050),
    (ExperimentalKey.MODEL_CODE_CANDIDATE, 3005),
    (ExperimentalKey.HARDWARE_CODE_CANDIDATE, 3006),
)
_HOLDING_KEYS = (
    (ExperimentalKey.TARGET_TEMPERATURE_CANDIDATE, 2001),
    (ExperimentalKey.AWAY_TEMPERATURE_CANDIDATE, 2002),
    (ExperimentalKey.STATUS_INTERVAL_CANDIDATE, 2008),
    (ExperimentalKey.HARDWARE_MIN_SPEED_CANDIDATE, 2027),
    (ExperimentalKey.SPEED_COEFFICIENT_2033, 2033),
    (ExperimentalKey.PREHEATER_SETPOINT_CANDIDATE, 2039),
    (ExperimentalKey.PACKED_RANGE_CANDIDATE, 2040),
    (ExperimentalKey.SPEED_COEFFICIENT_2041, 2041),
    (ExperimentalKey.SUPPLY_COEFFICIENT_CANDIDATE, 2055),
    (ExperimentalKey.EXTRACT_COEFFICIENT_CANDIDATE, 2056),
)


def _location(key: ExperimentalKey) -> tuple[RegisterSpace, int]:
    for candidate, address in _INPUT_KEYS:
        if candidate is key:
            return RegisterSpace.INPUT, address
    for candidate, address in _HOLDING_KEYS:
        if candidate is key:
            return RegisterSpace.HOLDING, address
    raise ValueError(f"Unknown experimental key: {key!r}")


def _reading(key: ExperimentalKey, raw: int | None) -> ExperimentalReading:
    space, address = _location(key)
    hypothesis = None
    if raw is not None:
        if key in (
            ExperimentalKey.TARGET_TEMPERATURE_CANDIDATE,
            ExperimentalKey.AWAY_TEMPERATURE_CANDIDATE,
            ExperimentalKey.PREHEATER_SETPOINT_CANDIDATE,
        ):
            signed = raw - 0x10000 if raw >= 0x8000 else raw
            hypothesis = ExperimentalHypothesis(
                name="signed_tenths_celsius", value=signed / 10.0, unit="°C"
            )
        elif key is ExperimentalKey.STATUS_INTERVAL_CANDIDATE:
            hypothesis = ExperimentalHypothesis(name="seconds", value=raw, unit="s")
        elif key is ExperimentalKey.HARDWARE_MIN_SPEED_CANDIDATE:
            hypothesis = ExperimentalHypothesis(name="rpm", value=raw, unit="RPM")
    return ExperimentalReading(
        key=key,
        space=space,
        address=address,
        raw=None if raw is None else (raw,),
        evidence=(
            "Observed address; unknown meaning"
            if key
            in (
                ExperimentalKey.UNKNOWN_INPUT_1033,
                ExperimentalKey.HARDWARE_CODE_CANDIDATE,
            )
            else "Observed address; hypothetical meaning/encoding/units"
        ),
        hypothesis=hypothesis,
    )
