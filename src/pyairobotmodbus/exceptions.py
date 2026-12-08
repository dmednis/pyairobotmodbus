"""Exceptions for the Airobot Modbus library."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .experimental import ExperimentalWriteOutcome


class AirobotError(Exception):
    """Base exception for Airobot Modbus communication."""


class AirobotConnectionError(AirobotError):
    """Connection or transport-level failure."""


class AirobotTimeoutError(AirobotError, TimeoutError):
    """Timeout during Modbus communication."""


class AirobotReadError(AirobotError):
    """Modbus protocol error when reading registers."""


class AirobotWriteError(AirobotError):
    """Modbus protocol error when writing registers."""


class AirobotExperimentalWriteError(AirobotWriteError):
    """Experimental failure with structured progress and a chained cause."""

    def __init__(self, message: str, outcome: ExperimentalWriteOutcome) -> None:
        super().__init__(message)
        self.outcome = outcome


class AirobotInvalidDataError(AirobotError):
    """Unexpected or malformed data from the device."""
