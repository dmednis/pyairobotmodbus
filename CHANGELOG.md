# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [1.1.0] - Unreleased

### Added
- Frozen status/settings/combined snapshots with partial optional-address support,
  raw unknown flags/codes, and a 19-request supported combined polling path.
- Twenty explicitly selected raw-first experimental readings with evidence and
  named unvalidated hypotheses, excluding identity/network/unknown text records.
- Eight acknowledged named experimental configuration controls with conservative
  client policies (not manufacturer limits), a shared client lock, fresh optional-sided
  auto limits, same-address readback and structured success/error/partial outcomes.
- CLI `read`/`monitor --extended`, `experimental-read` selected keys and acknowledged
  `experimental-set` named controls, including raw/evidence/unsupported/outcome display.
- Sanitized register/functionality reference, protected/unmapped inventory, scoped
  evidence, consumer scheduling example and error meanings for bits 12–17 and 27–31
  (EXT_SENSOR1/2, EXT_NTC1/2, EXT_WD_RESET), per the 2026-11-12 specification.
- Opt-in read of the ventilation reason block (1100–1106, firmware 548+) and
  read/write access to the support-started temporary-stop duration (2084). The 2084
  methods check for firmware 546+ first, because older firmware answers that address
  with an unrelated word. Neither changes existing polling.
- Operation-status (1041) and device-status (1045) bit names follow Airobot app 3.18:
  `COMMISSION_MODE` is bit 10, `FAN_ON_FIX_VOLTAGE` bit 10 and `LCD_CONNECTED` bit 11.
  Bit 9 of both is unnamed. These positions are app-derived, not hardware-verified.

### Changed
- **Breaking:** `async_set_voc_setpoint()` and `async_set_pm25_setpoint()` enforce
  the 2026-11-12 specification's ranges and raise `AirobotWriteError` outside them:
  VOC 150–500 (1.0 accepted 0–500) and PM2.5 10–500 µg/m³ (1.0 accepted 0–999).
  Reads are unchanged.

### Fixed
- Unknown nonzero fault masks no longer display as no errors in the CLI.
- Unexpected operating-mode decoding raises `AirobotInvalidDataError` chained from
  `ValueError` rather than leaking a bare `ValueError`.
- Presentation distinguishes bypass automatic enable, reported-open state and
  electrical output; labels resettable uptime, after-preheat temperature and
  device-reported efficiency accurately. Removed unexplained observed README constants.

### Compatibility and validation
- Legacy `AirobotData`, exact 15-request `async_get_data()` path, existing setter
  signatures, CLI defaults and optional-backend install hints are retained.
- Full SemVer covers experimental public shapes. Experimental denotes uncertain
  semantics/hardware support, not permission for silent breaking changes.
- Undocumented writes remain **unvalidated on hardware**. Mock/localhost tests do not
  establish device ranges, physical behavior, persistence or cross-firmware support.
  There is no library retry/rollback or device-atomicity guarantee. Backend retry
  observations at 4.12.3 are limited to documented localhost scenarios.
- No arbitrary address writer, dump/diff/discover, new service/reset/calibration
  command, HA entities or HA platform changes. No publication performed.

## [1.0.0] - 2026-10-02

### Changed
- **Breaking:** `AirobotModbusClient` now takes a `modbus_connection.ModbusUnit`
  instead of a host, so it can share one connection with other devices on the
  same link. The unit opens the link on the first request and reconnects after
  a drop.
- Depends on `modbus-connection` instead of `pymodbus`. The CLI's tmodbus
  backend moved to a `cli` extra: `pip install 'pyairobotmodbus[cli]'`. Without
  it, the CLI prints an install hint.
- Modbus failures map from the `modbus_connection.ModbusError` hierarchy:
  timeouts to `AirobotTimeoutError`, device exception responses to
  `AirobotReadError`/`AirobotWriteError`, and other link failures to
  `AirobotConnectionError`

### Added
- `async_get_identity()` returns the unit's serial number and MAC address as an
  `AirobotIdentity`. They come from registers the manufacturer does not
  document; the README's "Undocumented registers" section lists them.
- The CLI's `read` and `monitor` show the serial number and MAC address
- `DEFAULT_PORT` and `DEFAULT_UNIT_ID` exported from the package

### Removed
- `connect()`, `disconnect()`, `create()`, the async context manager, and the
  `host`/`port` properties. Build a `ModbusConnection` and close it instead
  (see the README).

## [0.3.1] - 2026-08-09

### Changed
- Dropped the `pymodbus` upper version bound — the requirement is now
  `pymodbus>=3.10`, allowing installation alongside future pymodbus 4.x

## [0.3.0] - 2026-08-09

### Added
- Python 3.14 support (added to the CI test matrix)
- Automated PyPI publishing on GitHub release, with PEP 740 attestations

### Changed
- `AirobotData` sensor fields that are always present (core temperatures,
  humidity, CO2, VOC, PM2.5, airflow) are no longer typed as `Optional` — they
  always carry a value. `extra_temp` and `extra_humidity` remain `Optional`.
- `set` with an unknown/blank parameter now lists every parameter with its
  accepted values; numeric ranges are sourced from the same limits used for
  write validation, so they can't drift.

### Internal
- Collapsed the duplicated Modbus error-handling into a single `_execute`
  helper across all reads and writes
- Register parsing in `async_get_data` is now keyed by named register constants
  instead of bare block offsets, and unused/duplicate register constants were
  removed (error-flag values live solely in the `ErrorFlag` enum)

### Fixed
- Extra temperature/humidity sensors now decode to `None` when the optional
  sensor is not installed, instead of leaking the device sentinel readings
  (3276.7 °C / -0.1 %). The CLI shows `n/a` for these cases.
- Decode 32-bit registers (working time, boost/overpressure timeouts) using
  little-endian word order, matching the device and the write path
- Read PM2.5 as a single 16-bit register (1031) rather than folding the
  following register into a 32-bit value

## [0.2.0] - 2026-03-15

### Added
- Async context manager support (`async with AirobotModbusClient(...)`)
- Factory method `AirobotModbusClient.create()` for connected client instances
- Connection guards on all read/write operations
- Register count validation on read operations
- `AirobotTimeoutError` exception with dual `TimeoutError` inheritance
- `AirobotInvalidDataError` exception for malformed device data
- `__version__` attribute from package metadata
- PEP 561 `py.typed` marker for type checker support
- `NullHandler` logging setup
- Pre-commit hooks (ruff, mypy, codespell)
- GitHub Actions CI (lint, test, build)
- 100% test coverage enforcement

### Changed
- Enhanced error handling: `TimeoutError` and `OSError` now raise specific exceptions
- Dev dependencies expanded: ruff, mypy, pytest-cov, pytest-timeout

## [0.1.0] - 2026-03-15

### Added
- Initial release
- Async Modbus TCP client for Airobot ventilation units
- Full sensor data reading (temperatures, humidity, CO2, VOC, PM2.5, fans)
- Device control (mode, fan speed, setpoints, boost, overpressure, bypass)
- CLI with `read`, `set`, and `monitor` commands
- Register definitions based on Airobot VU Modbus specification
