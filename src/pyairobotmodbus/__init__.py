"""pyairobotmodbus — Python library for Airobot ventilation units."""

import logging
from importlib.metadata import version

from .client import DEFAULT_PORT, DEFAULT_UNIT_ID, AirobotModbusClient
from .exceptions import (
    AirobotConnectionError,
    AirobotError,
    AirobotExperimentalWriteError,
    AirobotInvalidDataError,
    AirobotReadError,
    AirobotTimeoutError,
    AirobotWriteError,
)
from .experimental import (
    ExperimentalControls,
    ExperimentalControlSpace,
    ExperimentalWriteOutcome,
    ExperimentalWriteState,
    ExperimentalWriteStep,
    ExperimentalWriteValue,
)
from .experimental_readings import (
    ExperimentalHypothesis,
    ExperimentalKey,
    ExperimentalReading,
)
from .models import (
    AirobotData,
    AirobotIdentity,
    AirobotSettings,
    AirobotSnapshot,
    AirobotStatus,
    AirobotVentilationReason,
    AutoDriver,
    DeviceStatusFlag,
    ErrorFlag,
    In1Function,
    OperatingMode,
    OperationStatus,
    SettingFlag,
    UiFlag,
    UiFlag1,
    VentilationReason,
)
from .registers import RegisterSpace

__version__ = version("pyairobotmodbus")

logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
    "AirobotModbusClient",
    "AirobotData",
    "AirobotIdentity",
    "AirobotConnectionError",
    "AirobotError",
    "AirobotInvalidDataError",
    "AirobotReadError",
    "AirobotTimeoutError",
    "AirobotWriteError",
    "DEFAULT_PORT",
    "DEFAULT_UNIT_ID",
    "AirobotSettings",
    "AirobotSnapshot",
    "AirobotStatus",
    "AirobotVentilationReason",
    "AutoDriver",
    "DeviceStatusFlag",
    "ErrorFlag",
    "AirobotExperimentalWriteError",
    "ExperimentalControls",
    "ExperimentalControlSpace",
    "ExperimentalWriteOutcome",
    "ExperimentalWriteState",
    "ExperimentalWriteStep",
    "ExperimentalWriteValue",
    "ExperimentalHypothesis",
    "ExperimentalKey",
    "ExperimentalReading",
    "In1Function",
    "OperationStatus",
    "RegisterSpace",
    "SettingFlag",
    "UiFlag",
    "UiFlag1",
    "OperatingMode",
    "VentilationReason",
    "__version__",
]
