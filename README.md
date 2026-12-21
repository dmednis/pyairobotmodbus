# pyairobotmodbus

Python library for communicating with Airobot ventilation units via Modbus TCP.

## Installation

```bash
pip install pyairobotmodbus
```

The library itself only needs `modbus-connection`. The CLI and the example
below also need a Modbus backend, which the `cli` extra installs:

```bash
pip install 'pyairobotmodbus[cli]'
```

## Enable Modbus TCP over Bluetooth

1. Connect the ventilation unit to your network by **Ethernet**.
2. Near the unit, connect to it over Bluetooth in the Airobot app (3.18 or later).
   Open **Modbus TCP** in the device settings and turn it on.
3. Confirm an unused fixed IP address on the Ethernet network, then select
   **Save and restart**. To avoid conflicts, reserve that address on the router or
   choose one outside its DHCP pool.
4. After the unit restarts, point your Modbus TCP client at that IP address.
   The default port is **502** and the default unit ID is **1**.

Bluetooth is only for setup; Modbus TCP runs over Ethernet, not Bluetooth or
Wi-Fi. On unit software 548 or later, Wi-Fi can back up the cloud connection
without moving Modbus TCP off Ethernet.

If the app does not show the setting, use the unit's control panel under
**Menu > Settings > Other > Modbus TCP**, or contact Airobot support.

## Usage

The client talks through a [`modbus-connection`](https://home-assistant-libs.github.io/modbus-connection/)
`ModbusUnit`, so it can share one link with other devices on the same bus.
The unit opens the link on the first request and reconnects after a drop.

```python
import asyncio

from modbus_connection import ModbusTcpParams
from modbus_connection.tmodbus import ModbusConnection

from pyairobotmodbus import (
    DEFAULT_PORT,
    DEFAULT_UNIT_ID,
    AirobotModbusClient,
    OperatingMode,
)


async def main():
    connection = ModbusConnection(
        ModbusTcpParams(host="192.168.1.100", port=DEFAULT_PORT)
    )
    client = AirobotModbusClient(connection.for_unit(DEFAULT_UNIT_ID))
    try:
        data = await client.async_get_data()
        print(f"Supply air: {data.supply_air_temp}°C")
        print(f"CO2: {data.co2_level} ppm")

        await client.async_set_mode(OperatingMode.MANUAL)
        await client.async_set_fan_speed(7)
    finally:
        await connection.close()

asyncio.run(main())
```

### Error handling

All exceptions inherit from `AirobotError`:

```python
from pyairobotmodbus import AirobotError, AirobotConnectionError, AirobotTimeoutError

try:
    data = await client.async_get_data()
except AirobotTimeoutError:
    print("Device did not respond in time")
except AirobotConnectionError:
    print("Could not reach the device")
except AirobotError as e:
    print(f"Communication error: {e}")
```

### Sensor data

`async_get_data()` returns an `AirobotData` snapshot with:

- **Temperatures** — supply, extract, outside, exhaust, extra (°C)
- **Humidity** — supply, extract, outside, exhaust, extra (RH%)
- **Air quality** — CO2 (ppm), VOC (index), PM2.5 (μg/m³)
- **Fans** — supply/extract level, RPM, and airflow (m³/h)
- **Status** — error flags, device-reported heat recovery efficiency, resettable uptime

Outside temperature is after preheat on the observed unit; efficiency is affected by
preheater operation. Working time is a wrapping u32 millisecond uptime, not lifetime
hours. Airflow is meaningful on constant-flow models; the observed non-constant-flow
unit reported constant values even while stopped. Do not infer flow capability from
status bit 8 alone. `bypass_on` and `async_set_bypass()` mean **automatic bypass
enabled**, not measured damper position.

### Ventilation reason and temporary-stop duration (1.1.0)

```python
report = await client.async_get_ventilation_reason()
if report is not None:
    label = report.reason.name if report.reason is not None else "OTHER"
    print(f"{label} ({report.reason_code}): requested {report.requested_fan_level}")

print(await client.async_get_temporary_stop_time())  # seconds, or None
```

The reason report reads input **1100–1106** (firmware 548+) in one request. It also
includes a reason-specific `detail`, `remaining_seconds`, and `auto_driver` with its
raw `auto_driver_code`. Unknown codes keep their raw values and decode to `None`.
The [register reference](docs/register-reference.md#ventilation-reason-input-11001106)
explains the detail and timer fields.

The temporary-stop duration reads holding register **2084** in seconds.
`async_set_temporary_stop_time(seconds)` accepts **60–65535** seconds and sets the
duration for a support-initiated stop; it does not start one. Older firmware answers
at 2084 with an unrelated word, so both methods first read the firmware version.
Below 546 the getter returns `None` and the setter raises `AirobotWriteError`
without writing.

Both getters return `None` on Modbus exception 0x02 (unsupported address) and
propagate other errors. Neither adds requests to the existing polling methods.

### Optional mapped snapshots (1.1.0)

```python
snapshot = await client.async_get_snapshot(status=True, settings=True)
print(snapshot.data.co2_level)
if snapshot.status is not None:
    print(snapshot.status.operation_status)  # raw flags; interpret with operating mode
    print(snapshot.status.bypass_output)     # electrical output, not position
if snapshot.settings is not None:
    print(snapshot.settings.bypass_reported_open)  # reported state, not position feedback
    print(snapshot.settings.auto_min_fan_level)
```

`async_get_data()` retains its exact 15-request path and `AirobotData` constructor.
Combined polling reuses base words and takes 19 requests when all optional blocks are
supported. These are sequential observations, not an atomic device snapshot.
`async_get_status()` and `async_get_settings()` also work independently; standalone
status does not read operating mode. Operation-reason bits may remain set in manual
mode, so they are not necessarily current controlling causes.

New groups are frozen. A group of `None` means **not requested**; a field of `None`
inside a requested group means **unsupported address**, listed in that group's
`unsupported: frozenset[int]`. Only device exception 0x02 on optional words receives
that treatment, with individual fallback after rejected blocks. Other errors propagate;
there is no permanent negative cache. Unknown flags/codes retain their raw values.
Legacy extra sensors still use `None` for their specified absence sentinels.

`AirobotData` is authoritative for existing overlapping coil-derived states (power,
bypass-auto and existing control toggles). Settings expose raw flag words without
competing convenience properties. Frost-protection enablement is app-derived, **not
heater-running feedback**. New fault meanings (bits 12–17 and 27–31) come from the
2026-11-12 specification but were not hardware-triggered in the evidence sessions. Unexpected operating-mode words now raise
`AirobotInvalidDataError` chained from `ValueError`, rather than a bare `ValueError`.

### Experimental reads and configuration (1.1.0)

```python
from pyairobotmodbus import ExperimentalKey

readings = await client.async_get_experimental_readings(
    keys=(ExperimentalKey.SUPPLY_PRESSURE_CANDIDATE,
          ExperimentalKey.TARGET_TEMPERATURE_CANDIDATE),
)
for reading in readings:
    print(reading.key, reading.raw, reading.evidence, reading.hypothesis)
```

Only explicitly selected, allowlisted keys are read. The immutable tuple contains
raw word tuples (`None` = unsupported), address/space, evidence, and an optional named
**hypothesis**, never a validated quantity. Pressure words have no established units
(not Pa); PM1/PM10 units/scaling are unvalidated. Raw zero and 0x7FFF in unidentified
words do not imply absent sensors. See the [full reference](docs/register-reference.md)
for all 20 keys, hypotheses and evidence scope. No arbitrary range reader or discovery
command is provided.

Named configuration is opt-in and **UNVALIDATED on hardware**:

```python
from pyairobotmodbus import AirobotExperimentalWriteError

controls = client.experimental_controls(acknowledge_unvalidated=True)  # no I/O
try:
    # Omitted maximum is preserved from a fresh read, not a coordinator cache.
    outcome = await controls.async_set_auto_fan_limits(minimum=3)
    print(outcome.state, outcome.steps)
    fresh_settings = await client.async_get_settings()  # post-write refresh
except AirobotExperimentalWriteError as exc:
    print(exc.outcome.state, exc.outcome.steps)  # rejection/mismatch/unknown/partial
    raise
```

Other methods are `async_set_bypass_min_fan_level`,
`async_set_excess_humidity_min_fan_level`, `async_set_presence_co2_threshold`,
`async_set_in1_function`, `async_set_in1_timeout`, `async_set_presence_enabled` and
`async_set_adaptive_preheater_enabled`. Adaptive preheater may cause light flicker.
See [client policies and safety boundaries](docs/register-reference.md#experimental-client-bounds)
for exact provisional bounds. These are conservative client policies, **not proven
manufacturer limits**. Integers exclude booleans; toggles require actual booleans.
Acknowledgement is a software gate, not device-operation authorization or proof of safety.

All experimental sequences on one client share a lock, including separate facades.
It does not lock legacy setters, other clients or external apps. Auto limits reject
invalid current/target pairs before writes and cannot repair an invalid current pair.
The ordered pair is not device-atomic. Successful writes are read back from the same
holding address/coil; a matching observation proves neither physical effect nor
persistence. Mismatch cannot distinguish delayed apply, clamping or concurrent changes.
Errors carry requested values, per-step ACK/observations and structured
`rejected`, `mismatch`, `outcome_unknown` or `partial` state; success is
`readback_matched`. Cancellation propagates and may leave applied/partial state.

There is no library-level retry, rollback or readback after a write timeout. The injected
backend's behavior is separate: localhost tests with tmodbus/modbus-connection 4.12.3
observed a single write and no retransmission after a silent response for FC05/FC06
(about 3 seconds). This is not an unconditional retry-safety guarantee for other
versions, backends or reconnect scenarios; 4.12.0 was not measured in that probe.
No hardware writes or validation were performed for this release preparation.

**Full SemVer applies to all public shapes, including experimental APIs.** Experimental
means uncertain semantics/hardware behavior, not permission for silent signature, raw
representation or unit changes. Corrections need explicit metadata/docs/release notes
and compatibility care.

### Consumer scheduling

HA owns scheduling, settings age and post-write refresh; these APIs create **no HA
entities**. A generic coordinator-style sketch (no HA imports):

```python
# Inside an async consumer callback; client is the existing shared client.
from time import monotonic

snapshot = await client.async_get_snapshot(status=True, settings=settings_due)
if snapshot.settings is not None:
    cached_settings = snapshot.settings
    settings_sampled_at = monotonic()  # retain age when reusing cached_settings
# On a separate, explicitly opted-in diagnostic cadence:
if diagnostics_due:
    candidates = await client.async_get_experimental_readings(
        keys=(ExperimentalKey.UNKNOWN_INPUT_1033,),
    )
# After an acknowledged configuration change, schedule a fresh settings read;
# after unknown/partial failure, reconcile explicitly rather than assuming success.
```

`settings_due`/`diagnostics_due` are consumer decisions, not library timers. Choose
cadences from measured latency; no device timing guarantee is implied by request
counts. Do not expose speculative physical quantities as ordinary HA entities by default.
Use one injected connection; standalone probing alongside HA may drop device connections.

### Identity

```python
identity = await client.async_get_identity()
print(identity.serial_number)  # "01234567" for a label reading V01234567
print(identity.mac_address)    # "02:1a:2b:3c:4d:5e"
```

These come from registers the manufacturer does not document (see
[Undocumented registers](#undocumented-registers)). A unit whose firmware lacks
them raises `AirobotReadError`.

### Device control

```python
# Operating mode
await client.async_set_mode(OperatingMode.AUTOMATIC)

# Fan speed (1-10)
await client.async_set_fan_speed(7)

# Toggles
await client.async_set_boost(True)
await client.async_set_overpressure(True)
await client.async_set_bypass(True)
await client.async_set_power(True)

# Setpoints
await client.async_set_co2_setpoint(800)         # ppm
await client.async_set_humidity_setpoint(50.0)    # RH%
await client.async_set_voc_setpoint(200)          # index (150–500)
await client.async_set_pm25_setpoint(25)          # μg/m³ (10–500)

# Timeouts
await client.async_set_boost_timeout(1200)        # seconds
await client.async_set_overpressure_timeout(600)  # seconds

# Filter reminder
await client.async_set_filter_reminder_interval(4380)  # hours

# Sensor control toggles
await client.async_set_humidity_control(True)
await client.async_set_voc_control(True)
await client.async_set_pm_control(True)
```

## Undocumented registers

See the [probed and reverse-engineered register reference](docs/register-reference.md)
for the firmware-546 findings, flag definitions, experimental interpretations,
unmapped functionality, and write-validation status. Inclusion in that reference
does not mean an API is implemented or a register is safe to write.

The historical summary below covers a read-only scan of firmware 544 on
2026-10-02. Airobot's [Modbus specification](docs/airobot-vu-modbus-basic-en-2026-11-12.pdf)
does not cover these registers; other firmware may move or drop them. The
examples use made-up values.

### Decoded

All are input registers, read with function code 0x04.

| Register | Value | Encoding |
|---|---|---|
| 3000–3001 | Serial number, digits only (a label reading `V01234567` gives `01234567`) | BCD, low word first: `0x4567 0x0123` |
| 3002–3004 | MAC address | Low byte first in each register: `0x1A02 0x3C2B 0x5E4D` is `02:1a:2b:3c:4d:5e` |

`async_get_identity()` reads these.

### Historical readable but not decoded findings

- **Input 3005–3011:** readable codes/unknown words. The reference records candidate
  interpretations for 3005/3006 without publishing unexplained observed constants.
- **Holding 2019–2020:** the unit's IPv4 address, low word first
  (`0x0132 0xC0A8` is `192.168.1.50`). The library doesn't read it.
- **Gaps in the documented ranges:** input 1012–1066 and holding 2001–2089
  answer at addresses the specification skips. Their meanings were not decoded
  in that scan.

Every other address scanned returned exception 0x02 (illegal data address).
The scan covered input and holding 0–199 and the first 100 addresses of each
thousand block up to 9000. Input reads of the 2000s and holding reads of the
1000s are also rejected.

## CLI

Needs the `cli` extra (`pip install 'pyairobotmodbus[cli]'`).

```bash
# Read all data from the device
pyairobotmodbus read 192.168.1.100

# Set a parameter
pyairobotmodbus set 192.168.1.100 fan_speed 7

# Monitor continuously (default wire reads unchanged)
pyairobotmodbus monitor 192.168.1.100

# Opt-in combined status/settings, for either read or monitor
pyairobotmodbus read 192.168.1.100 --extended
pyairobotmodbus monitor 192.168.1.100 --extended --interval 30

# Explicit candidate/raw selection only
pyairobotmodbus experimental-read 192.168.1.100 unknown_input_1033 supply_pressure_candidate

# Named configuration only; unvalidated client policies apply
pyairobotmodbus experimental-set 192.168.1.100 auto_fan_limits --minimum 3 --acknowledge-unvalidated
pyairobotmodbus experimental-set 192.168.1.100 presence_enabled on --acknowledge-unvalidated
```

CLI output separates bypass automatic enable, reported open state and electrical
output; it does not claim physical-position feedback. It shows unknown fault masks,
raw flags/candidate words, unsupported addresses, evidence/hypotheses and write-step
outcomes. `experimental-set --help` lists provisional policies. No dump/diff/discover,
generic address writer, or new service/reset/calibration command is provided. Existing
`set` commands remain unchanged.

## Testing

`modbus-connection` ships a pytest plugin whose `mock_modbus_unit` fixture is
an in-memory unit, so tests can load registers and assert writes without a
device:

```python
async def test_power(mock_modbus_unit):
    client = AirobotModbusClient(mock_modbus_unit)
    await client.async_set_power(False)
    assert mock_modbus_unit.coil[4000] is False
```
