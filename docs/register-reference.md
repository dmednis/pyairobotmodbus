# Airobot VU: probed registers and reverse-engineered functionality

This reference records what is specified, observed, inferred, and still unknown. It is
**not a claim that every entry is implemented or safe to write**. Library 1.1.0 retains
the original sensor/settings/control surface and identity, adds mapped immutable reads,
selected raw-first experimental readings and acknowledged named experimental controls.
Implementation and mock/localhost tests do **not** establish hardware validation.

## Sources, scope and evidence labels

- **S — specified:** Airobot's [Modbus specification, 2026-11-12](airobot-vu-modbus-basic-en-2026-11-12.pdf).
  It supersedes the [2026-06-29 edition](airobot-vu-modbus-basic-en-2026-06-29.pdf), which
  specified error bits 0–11 only and had no reason block or temporary-stop setting.
- **O — observed:** read-only discovery and snapshots on one unit, firmware 544 on
  2026-10-02 and firmware 546 on 2026-10-19. Settings changed through the manufacturer's
  app; Modbus snapshots were compared before/after. Individual entries below state
  which meanings were actually corroborated.
- **A — app-derived:** field names, bit numbers and descriptions recovered by static
  analysis of Airobot Android 3.14 (versionCode 63) and 3.18 (versionCode 67). The app
  uses cloud field IDs, **not Modbus addresses**. Its names cannot establish an address
  by themselves. Bit positions in some app enums changed between 3.14 and 3.18; entries
  below say which version a position comes from.
- **H — hypothesis:** plausible interpretation, demo-value match or correlation only.
- **U — unknown/unmapped:** no established meaning or no located Modbus address.

Address readability, semantic interpretation, encoding/units and write behavior are
separate claims. An O address with an H interpretation remains experimental. An
app-derived flag inside an observed word is not a hardware-tested feature.

**No undocumented Modbus write was tested in these sessions.** A readable holding
register or mirrored coil does not prove write support. Nothing here establishes
accepted write ranges, persistence, applicability to every model, or cross-firmware
stability. Hardware that was not installed could not be validated. Mock tests cannot
upgrade these evidence levels.

The tables intentionally omit actual device identifiers, network addresses, private
snapshots and decompiled source. Example raw values are non-identifying observations
or explanatory examples. This is a research synthesis, not manufacturer documentation.

## Wire conventions and observed coverage

Addresses are the literal addresses used by the library, not 1-based display offsets.
A register is a 16-bit word unless stated otherwise.

| Space | Read FC | Write FC | Observed readable addresses, firmware 546 |
|---|---|---|---|
| Input | 0x04 | None | 1000–1066; 3000–3011 |
| Holding | 0x03 | 0x06 for documented single-word controls | 2000–2138; 3100–3120 |
| Coil | 0x01 | 0x05 for documented controls | 4000–4047 |
| Discrete input | 0x02 | None | 5000–5015 |

The 2026-11-12 specification adds input 1100–1106 for unit software 548 or later,
outside the scope of the firmware 544/546 snapshots.

Coverage is a historical observation, **not permission to scan, dump or write all of
these ranges**. Some records repeat identifiers. Other firmware/models may reject
individual addresses. On the tested device, unknown addresses return exception 0x02;
FC03 on the 1000-series and FC04 on the 2000-series are rejected. Device-identification
FC 0x2B and report-server-ID FC 0x11 were unsupported. These are not mandatory discovery
operations.

Known u32 values use the lower-address word as the low word; the 2026-11-12
specification now states this explicitly. Signed temperatures use
16-bit two's complement before scaling by 0.1. Do not apply either convention to an
unidentified multiword record without evidence.

## Input registers: measurements and state

Classification: **stable** = existing 1.0.0 API; **mapped** = observed semantic mapping
for additive typed support; **candidate** = experimental interpretation; **raw** = no
physical-quantity interpretation justified. Mapped entries are implemented in the
status/settings APIs; candidate/raw entries are executable only where explicitly listed in the selected-key table below. Other
readable words remain reference-only; readability is not an API or scan permission.

| Address | Raw representation / proposed meaning | Evidence and classification |
|---|---|---|
| 1000 | u16 firmware version | S; stable |
| 1001–1004 | s16 × 0.1 °C: extract, supply, outside, exhaust | S; stable. 1003 is after the preheater on the observed unit (O/A) |
| 1005 | s16 × 0.1 °C extra sensor; 0x7FFF means absent | S/O; stable optional sensor |
| 1006–1009 | humidity × 0.1 %RH: extract, supply, outside, exhaust | S; stable |
| 1010 | extra humidity × 0.1 %RH; 0xFFFF means absent | S/O; stable optional sensor |
| 1011 | u16 CO2, ppm | S; stable |
| 1012–1013 | readable words, observed zero | U; raw |
| 1014–1015 | u16 fan level, supply/extract | S; stable |
| 1016–1017 | u16 fan RPM, supply/extract | S; stable |
| 1018–1019 | u32 low word first, milliseconds since last restart | S/O; stable; rollover about 49.7 days, not lifetime runtime |
| 1020–1025 | readable words, observed zero | U; raw |
| 1026–1027 | u32 low word first, error flags | S bits 0–17 and 27–31; bits 18–26 unknown; stable word, expanded meanings below |
| 1028 | cloud/server connection indicator | S; stable; not cloud freshness or HA connectivity |
| 1029 | u16 VOC index, unitless, 0–500 | S; stable |
| 1030 | candidate PM1 | O readability, H meaning (app demo match); candidate raw u16, units/scaling unvalidated |
| 1031 | u16 PM2.5, µg/m³ | S; stable single word, not a u32 spanning 1032 |
| 1032 | candidate PM10 | O readability, H meaning (demo match); candidate raw u16, units/scaling unvalidated |
| 1033 | word changes between 0 and 1 without an app change | O/U; raw |
| 1034 | device-reported heat recovery efficiency, % | S/O; stable; affected by preheater operation. S: reads 0 while the bypass is open, and before unit software 548 also while automatic fan balancing is off |
| 1035–1036 | readable; no established interpretation | U; raw |
| 1037 | candidate humidifier status (`hmdf_status`), demo-value match | O/H; raw status word; no validated bit layout |
| 1038–1040 | readable; no established interpretation | U; raw |
| 1041 | operation-status bitmask | O/A; mapped; excess-humidity bit corroborated; bit positions from app 3.18, see below |
| 1042 | candidate OTA status, demo-value match | O/H; raw status word; no validated enum |
| 1043–1044 | readable; no established interpretation | U; raw |
| 1045 | device-status bitmask; discrete 5000+bit mirrors it | O/A; mapped; bit positions from app 3.18, see below |
| 1046 | observed 0x7FFF; possible no-value marker | O/H; raw; do not globally treat as absent |
| 1047–1048 | readable; no established interpretation | U; raw |
| 1049 / 1050 | candidates for supply/extract differential pressure; follow fan load | O correlation, H meaning; unsigned raw words, **units and scaling unknown**, not validated Pa |
| 1051 / 1052 | airflow, m³/h, constant-flow models only | S; stable raw values; constant 100 even stopped on observed non-constant-flow unit |
| 1053–1066 | readable; no established interpretation | U; raw |
| 1100–1106 | ventilation reason block, see below | S, unit software 548+; opt-in API, not hardware-verified |
| 3000–3001 | serial digits, BCD u32 low word first, retain leading zeros | O on fw544 and fw546; stable identity; label prefix is not stored |
| 3002–3004 | MAC, low byte first within each word | O on fw544 and fw546; stable identity |
| 3005 | candidate model code (e.g. structured hexadecimal code) | O readability, H meaning from app payload shape; retain raw u16, no model lookup assumed |
| 3006 | candidate hardware-version code | O/U meaning; retain raw u16 |
| 3007–3008 | readable words, observed zero | U; raw |
| 3009–3011 | readable, unchanged during observations | U; raw; meaning unknown |

### Ventilation reason: input 1100–1106

Specified for unit software 548 or later and not yet verified on hardware.
`async_get_ventilation_reason()` reads all seven words in one FC04 request (start
1100, count 7). A request that crosses into another block is refused. On exception
0x02, the method returns `None` without falling back to individual words. Unknown
reason and driver codes are preserved as raw integers.

| Address | Meaning |
|---|---|
| 1100 | reason code 0–19, below; treat unknown codes as “other” |
| 1101–1102 | reason detail, u32 low word first; meaning per reason, 0 when unused |
| 1103 | seconds until the state ends by itself, 0 = no timer. Reason 14: time to the next 5-minute check at the lowest level, 0 during the check |
| 1104 | AUTO driver 0–11, below |
| 1105 | fan level the current mode asks for, 0–10 |
| 1106 | lowest fan-level cap in force; 10 = no cap |

| Code | Reason (S) | App 3.18 key |
|---|---|---|
| 0 | starting, no control step yet | none |
| 1 | fire alarm; stopped until restart | fire_alarm |
| 2 | duct air above 50 °C; stopped until restart | heat_limit |
| 3 | setup not finished (exchanger type, model or duct type) | setup_incomplete |
| 4 | start-up: waiting up to 5 minutes for a sensor | waiting_for_sensors |
| 5 | stopped by an error | blocked_error |
| 6 | fan fault, waiting to retry (detail = retry number) | fan_fault_retry |
| 7 | switched off | switched_off |
| 8 | disabled | disabled |
| 9 | temporary stop (duration from holding 2084) | temporary_stop |
| 10 | fan check at full speed, up to 120 s | fan_check |
| 11 | waiting 25 s for the damper before the fans start | damper_delay |
| 12 | test mode | test_mode |
| 13 | commissioning airflow | commissioning |
| 14 | stopped by frost protection; 5-minute check at lowest level every 30 minutes | antifrost_stop |
| 15 | short stop against condensation in cold weather | condensation_stop |
| 16 | boost (detail 1 = started by IN1) | boost |
| 17 | overpressure (detail 1 = started by IN1) | overpressure |
| 18 | running below the requested level; detail 1 frost protection, 2 zonal cap, 3 supply airflow restricted, 4 extract airflow restricted | limited (antifrost_cap, zonal_cap, supply/exhaust_airflow_restricted) |
| 19 | running at the level the mode asks for | running |

AUTO drivers (S): 0 not in AUTO or not at the mode's level, 1 minimum level, 2 unit CO2,
3 room-sensor CO2, 4 humidity, 5 VOC, 6 PM2.5, 7 excess humidity, 8 bypass cooling,
9 humidifier minimum level, 10 energy saving, 11 maximum level holds the fan below demand.
App 3.18 names drivers 2–11 by string and has no name for 1.

App 3.18 receives a cloud explanation object (`reason`, `detail`, `remaining_s`,
`auto_driver`, `in1`) whose meanings match those in the spec. The app does not
establish addresses or how the cloud gets the data. Its older operation-status
logic is still present. Whether Modbus 1041 is populated on software 548 is unverified.

### Operation-status word: input 1041

The app displays operation reasons in automatic mode (holding 2000 = 1). A bit can
remain set in manual mode; do not present it as the current controlling cause without
that context. Multiple bits can coexist.

| Bit | Name | Interpretation / evidence |
|---|---|---|
| 0 | ENERGY_SAVE | Smart-presence energy-saving state; A |
| 1 | EXCESS_HUMIDITY | Sudden humidity increase; O/A: value 2, app message and fan minimum agreed in auto mode |
| 2 | ANTIFROST_LIMITED | Frost-protection limitation; A |
| 3 | CO2_OVER_LIMIT | CO2 above target; A |
| 4 | HUM_OVER_LIMIT | Humidity above target; A |
| 5 | VOC_OVER_LIMIT | VOC above target; A |
| 6 | PM_OVER_LIMIT | PM above target; A |
| 7 | HUM_OUT_HIGH_BYPASS_CLOSED | App name only; exact control semantics unvalidated; A |
| 8 | ANTIFROST_STOPPED | Temporarily stopped for frost protection; A |
| 9 | Unknown | Unnamed in app 3.18; app 3.14 named it COMMISSION_MODE. Retain raw; U |
| 10 | COMMISSION_MODE | Commissioning state; A, app 3.18 position, not hardware-verified |
| 11–15 | Unknown | Retain raw bits; U |

### Device-status word: input 1045 / discrete 5000–5015

| Bit | Name | Interpretation / evidence |
|---|---|---|
| 0 | BYPASS_GPIO_ON | Bypass electrical output; O/A during app test, not independent damper-position feedback |
| 1 | EXT_GPIO_ON | A |
| 2 | HUMIDIFIER_ON | A |
| 3 | EXT_CONNECTED | A |
| 4 | EXT_RELAY_ON | A |
| 5 | EXT_GPI_ON | A |
| 6 | HUMIDIFIER_CONNECTED | A |
| 7 | WIFI_MODULE_CONNECTED | Bit present at rest, app-derived name; O/A; not proof that Modbus works over Wi-Fi |
| 8 | FAN_MODE_AIRFLOW | A; possible airflow mode, **not verified constant-flow hardware detection** |
| 9 | Unknown | Unnamed in app 3.18; app 3.14 named it FAN_ON_FIX_VOLTAGE. Retain raw; U |
| 10 | FAN_ON_FIX_VOLTAGE | A, app 3.18 position; app 3.14 put LCD_CONNECTED here |
| 11 | LCD_CONNECTED | O: set at rest on fw546, consistent with a connected display; A, app 3.18 position, not hardware-verified |
| 12–15 | Unknown | U |

### Error flags: input 1026–1027

| Bit | Existing/app name | Meaning and evidence |
|---|---|---|
| 0 | FIRE_ALARM | Fire alarm; S/A |
| 1 / 2 | FAN1 / FAN2 | Supply/extract fan; S/A |
| 3–7 | SENSOR_1…5 | Extract/supply/outside/exhaust/extra sensor; S/A |
| 8 | SENSOR_CO2 | Extract CO2 sensor; S/A |
| 9 | HEATER | Heater; S/A |
| 10 | LOW_SUPPLY | Low supply temperature; S/A |
| 11 | FILTER | Filter overdue; S/A |
| 12 / 13 | EXCH_EMPTY / MODEL_EMPTY | Exchanger/model not configured; S/A, not hardware-triggered |
| 14 / 15 | PRESSURE_SEN_SUP / PRESSURE_SEN_EXH | Pressure sensors; S/A, not hardware-triggered |
| 16 | ERROR_ZONAL_VENT_NO_EXT_CONNECTED | Zonal mode without extension board; S/A |
| 17 | CONFIG_TYPE_NOT_SELECT | Configuration type not selected; S/A |
| 18–26 | Unknown | Preserve raw bits; U |
| 27 / 28 | EXT_SENSOR1 / EXT_SENSOR2 | External SHT temperature/humidity sensors; S/A |
| 29 / 30 | EXT_NTC1 / EXT_NTC2 | External NTC sensors; S/A |
| 31 | EXT_WD_RESET | Extension watchdog reset; S/A |

App 3.14 placed bits 27–31 at 18–22; app 3.18 and the 2026-11-12 specification agree on
27–31. Library 1.1.0 follows the specification.

## Holding registers: configuration and unidentified data

A holding address is not automatically writable. The documented setters validate
against the specification. Observed mappings without a specified write have
**unvalidated FC06 write behavior**; experimental ranges are client policies, not
manufacturer limits.

| Address | Representation / interpretation | Evidence / access classification |
|---|---|---|
| 2000 | u16 operating mode: 1 auto, 2 manual | S/O; existing API |
| 2001 | candidate target temperature, proposed s16 × 0.1 °C | O/H demo match; extension heater/cooler association from A; experimental read only |
| 2002 | candidate away temperature, proposed s16 × 0.1 °C | H; experimental read only, retain raw |
| 2003 | humidity boost setpoint, 0.1 %RH | S/O; existing API; S range 50–950, default 500 (was 600 in 2026-06-29) |
| 2004 | CO2 setpoint, ppm | S; existing API |
| 2005 | manual fan level | S/O; existing API |
| 2006 | unknown; exchanger type or away fan level conjectured | U; raw, no writable interpretation |
| 2007 | overpressure fan level | S/O; existing API |
| 2008 | candidate cloud status interval, proposed seconds | H demo match; experimental read only |
| 2009 | setting flags, coil base 4000 | S/O/A; bit table below |
| 2010–2011 | boost timeout, u32 low word first, seconds | S; existing API |
| 2012–2013 | overpressure timeout, u32 low word first, seconds | S; existing API |
| 2014 | UI flags, coil base 4016 | S/O/A; bit table below |
| 2015 | UI flags 1, coil base 4032 | S/O/A; bit table below |
| 2016 | no established interpretation | U; raw |
| 2017 / 2018 | filter interval / elapsed, hours | S; existing API |
| 2019–2020 | device IPv4 address, low word first | O fw544; sensitive network metadata, excluded from experimental reads; no new write API |
| 2021 | bypass-open minimum fan level, u16 | O/A; mapped read, implemented UNVALIDATED experimental control |
| 2022 | excess-humidity minimum fan level, u16 | O/A; mapped read, implemented UNVALIDATED experimental control |
| 2023 | auto maximum fan level, u16 | O/A; mapped read, implemented UNVALIDATED experimental control |
| 2024 | no established interpretation | U; raw |
| 2025 | auto minimum fan level, u16 | O/A; mapped read, implemented UNVALIDATED experimental control |
| 2027 | candidate minimum hardware fan speed, proposed RPM | H demo match; experimental read only |
| 2030 / 2031 | unknown; 2031 may be part of a calibration encoding | U; raw, no guessed signed/float interpretation |
| 2033 / 2041 | candidates for speed coefficients | H; raw units/scaling unknown |
| 2034 | VOC boost setpoint, unitless index | S/O; existing API. Range 150–500 (was 0–500) |
| 2038 | no established interpretation | U; raw |
| 2039 | candidate preheater/frost-protection setpoint, proposed s16 × 0.1 °C | H demo match; raw + explicitly hypothetical decoding; no supported write API |
| 2040 | candidate packed setpoint-range value | H; raw, layout unknown |
| 2047 / 2048 | unidentified, not the app auto min/max pair | O/U; raw |
| 2050–2053 | unidentified words | U; raw |
| 2054 | smart-presence CO2 threshold, u16 ppm | O/A; mapped read, implemented UNVALIDATED experimental control |
| 2055 / 2056 | possible supply/extract airflow-pressure coefficients | H; raw units/scaling unknown |
| 2064 | PM2.5 boost setpoint, µg/m³ | S/O; existing API. Range 10–500, default 100 (was 0–999, default 50) |
| 2065 / 2066 | observed 0xFFFF; possible unset markers | O/H; raw, do not assume sensor-absent semantics |
| 2070–2093 | unidentified records, including repeated serial-number words | O/U; **excluded from experimental reads**; allow only specifically approved fields below. 2084 is now specified |
| 2075 | IN1 function, codes 0–3 below | O/A; all four modes observed; implemented UNVALIDATED experimental control |
| 2076 | IN1 timeout, u16 seconds | O: 900/1800/2700 observed, not complete limits; implemented UNVALIDATED experimental control |
| 2077 / 2078 | duration-like candidates | H; no validated units/meaning; reference-only; excluded from experimental reads because of enclosing record |
| 2079 / 2087–2092 | unidentified record fields | U; reference-only; excluded from experimental reads |
| 2084 | duration of a support-started temporary stop, seconds | S, unit software 546+; range 60–65535, default 1800; opt-in getter and setter, not hardware-verified. Writing the duration does not start a stop |
| 2094–2138 and other unlisted readable holding addresses | no established interpretation | U; readability does not imply safe capture or use |
| 3100–3103 | ASCII-like words, meaning unknown | O/U; do not publish contents or assume a model name |
| 3104–3120 | readable, interpretation unknown | U; reference-only; excluded from experimental reads |

### IN1 modes: holding 2075

| Code | Function | Evidence |
|---|---|---|
| 0 | Overpressure after a 10-second hold (default) | O/A |
| 1 | Boost immediately | O/A |
| 2 | Overpressure immediately | O/A |
| 3 | Short press = boost; 10-second hold = overpressure | O/A |

The mode describes the physical IN1 input; setting this value is not itself a request
to activate boost/overpressure. Preserve unknown future codes. Timeout write range and
persistence remain unvalidated.

## Flag words and their coil views

Observed relationship: coil = word base + bit. Bases are 4000 for holding 2009, 4016
for 2014, and 4032 for 2015. O/A means the bit's app meaning was corroborated by a
hardware change; S indicates an existing specified coil. Other names are app-derived
within the mapped word. None of the new coil writes was validated.

**Policy:** existing specified controls remain supported. New ordinary reversible
settings may be offered through an explicitly acknowledged experimental interface.
Service/safety bits are state/descriptions only, not a generic flag-write surface.

| Bit | 2009 setting flags (4000+bit) | 2014 UI flags (4016+bit) | 2015 UI flags 1 (4032+bit) |
|---|---|---|---|
| 0 | POWER_ON — S/O/A | NETICON_ENABLED — A | POSTHEATER_ENABLED — A |
| 1 | EXT1_ON — A | FirePlace_Enabled — A | EXT1_ENABLED — A |
| 2 | EXT2_ON — A | POSTHEATER_ON — A | ENGSAVE_ENABLED — O/A, smart presence |
| 3 | BYPASS_ON — S/O/A, auto mode | PREHEATER_ON — A, frost protection; on at rest | DO_NOT_USE_RESERVE — A, reserved |
| 4 | BOOST_ON — S | FILTER_ALERT — S, read-only status | MODBUS_ON — S, do not disable through normal controls |
| 5 | OVERPRESSURE_ON — S | EXT_1_HEATING_ON — A | PREHEATER_TEST — O/A, hazardous service output |
| 6 | REBOOT — S | EXT_1_COOLING_ON — A | HUMIDIFIER_ON — A |
| 7 | FACTORY_RESET — A, destructive | EXT2_ON — A | MANUAL_DRAIN — A, service |
| 8 | BETA_RELEASE_SUPPORT — O/A | BYPASS_OPEN — O/A, reported state | ALARM_FLAG_RST — A, service |
| 9 | DEVICE_DISABLED — A | HEATER_CTRL_MODE — O/A, adaptive preheater | CYL_HOURS_RST — A, service |
| 10 | PAIR_EXT_CLOUD_SENSORS — A, service | AUTOBALANCE_DISABLE — A, safety/commissioning | CO2_ZERO_CALIBRATION — A, calibration |
| 11 | OTA_UPDATE_DONE — A, service/status | HUMIDITY_CONTROL_ENABLE — S/O/A | CO2_AUTO_CALIBRATION_DISABLED — A, calibration |
| 12 | PAIR_LCD_SENSOR — A | WIFI_START_AP — A, networking | TEST_EXT_RELAY — A, forced output |
| 13 | REMOVE_HW_LIMITER — A, safety | RESET_WIFI_SETTINGS — A, destructive/networking | TEST_EXT_10V_OPEN — A, forced output |
| 14 | EXT_ACTIVATE_RELAY_010V — A, output control | VOC_CONTROL_ENABLE — S/O/A | HUMIDIFIER_TEST — A, forced output |
| 15 | TEST_FAN_VOLTAGE_CONTROL — A, forced output | PM_CONTROL_ENABLE — S/O/A | BYPASS_TEST — O/A, forced output |

In particular these are different things:

- 2009 bit 3 / coil 4003: automatic summer bypass enabled; existing `bypass_on` field
  and `async_set_bypass()` use this meaning.
- 2014 bit 8 / coil 4024: reported bypass-open state.
- 1045 bit 0 / discrete 5000: bypass electrical output state.
- 2015 bit 15 / coil 4047: installer bypass test request/state.

Do not infer independently measured actuator position from these observations or turn
a readable status bit into a writable control.

## Control validation and safety matrix

This matrix describes 1.1.0 access policy. Implemented experimental APIs remain
**unvalidated on hardware**; reference-only inventory is not executable functionality.

| Feature | Read evidence | Write evidence | Library treatment |
|---|---|---|---|
| Existing mode, manual/overpressure fan level, setpoints, timers, power/boost/overpressure/bypass-auto and humidity/VOC/PM toggles | S; some O | Manufacturer-specified controls | Retain 1.0 interfaces; enforce updated VOC/PM2.5 limits |
| Temporary-stop duration (2084) | S, firmware 546+ | S; not hardware-tested | `async_get_temporary_stop_time()` (None on 0x02) and `async_set_temporary_stop_time()` (60–65535 s); no stop command |
| Auto min/max, bypass/excess-humidity fan minimums | O/A | Not tested | Experimental mapped configuration; paired auto-limit handling |
| Presence CO2 threshold and IN1 mode/timeout | O/A | Not tested | Experimental mapped configuration |
| Smart-presence enable (coil 4034) | O/A bit mapping | Not tested | Explicitly gated experimental control |
| Adaptive preheater (coil 4025) | O/A bit mapping | Not tested; app warns about light flicker | Explicitly gated experimental control, preserve warning |
| Beta-update flag and other app-derived ordinary settings | Mixed O/A | Not tested | Describe/read state; no arbitrary bit writer; further policy review before a named setter |
| Target/away temperature, preheater setpoint and calibration coefficients | H/U | Not tested; physical semantics uncertain | Experimental readings, no supported write control |
| Frost-protection disable, limiter override, calibration, Modbus disable, reset/network actions | Mostly A | Not validated | Raw state/reference only; prohibited through new experimental configuration interface |
| Installer forced outputs | Some O/A | App operation observed, **not Modbus write validation** | Raw state/reference only; no executable service-test API |

Do not equate a successful read with installed hardware or accepted writes. New write
policies must state provisional bounds separately from manufacturer limits, require
readback, and report mismatches/unknown outcomes. A timeout does not prove that a
write did not take effect; blind retries and automatic stale rollback are unsafe.

### Experimental client bounds

These are implemented conservative client policies, **not manufacturer limits or
hardware-validated ranges**. Narrow client policies may reject values the
device accepts; widening them requires an explicit evidence/policy update.

| Setting | Client policy | Basis / uncertainty |
|---|---|---|
| Bypass/excess-humidity minimum fan level | Integers 1–10 | Conservative fan-level policy; zero excluded, actual accepted range unvalidated |
| Auto minimum/maximum fan level | Integers 1–10, minimum <= maximum | Conservative policy; paired writes are not atomic |
| Smart-presence CO2 threshold | Integer 450–2000 ppm | Borrowed conservative CO2 policy, not proof of this register's accepted range |
| IN1 function | Codes 0–3 | Observed read mappings; write behavior unvalidated |
| IN1 timeout | 900/1800/2700 seconds | Observed choices only, not exhaustive limits |
| Presence/adaptive-preheater enable | Strict booleans | Candidate individual coils; FC05 unvalidated; adaptive mode may cause light flicker |

### Installer tests and commissioning

Installer mode is an app-side gate, not an observed Modbus mode switch. App-triggered
tests did not time out: outputs remain forced until explicitly turned off.

- Preheater test: 2015 bit 5 / coil 4037; temperature at 1003 rose during the app test.
- Bypass test: 2015 bit 15 / coil 4047, accompanied by reported-open and output bits.
- Supply/extract fan tests: app writes a separate `flags1` field (cloud ID 76);
  **no Modbus address was located**, no fan effect or matching changed bit was seen.
  App 3.18 extends that field with TEMPORARY_STOP (bit 8), test-mode status and other
  service bits, and moves the zone-damper tests from bits 3/4 to 9/10.
- Humidifier, extension-relay, 0–10 V and zone-damper tests need hardware absent from
  the tested unit; names alone do not establish device support or write semantics.

A client-side timeout, context manager or `finally` block cannot guarantee output
shutdown after process/connection failure. An executable service interface needs a
separate interlock/shutdown safety design and authorization, not only a warning.

## App functionality without a located Modbus mapping

Inventory these as **UNMAPPED** rather than guessing an address or pretending the
library can read/control them.

| Function | Evidence / boundary |
|---|---|
| Summer bypass target temperature (`bypass_wish_temp`) | A; no address located; distinct from bypass auto enable/minimum fan level |
| Airflow flags / constant-flow operating commands and calibrated fan-speed fields | A; no address located; 1045 bit 8 alone is insufficient |
| Exchanger type (HRV/ERV), away/boost fan levels | A; candidate words not confirmed; no stable mapping |
| Detailed restriction/condensation/zonal alerts | A; not the same as verified mappings for error word 1026. Specified via input 1100 reasons 15 and 18 on unit software 548+; not observed |
| Reset reason, device variant, fan power, separate airflow field variants | A; no address located |
| Network type, SSID, RSSI | A cloud fields; no Modbus mapping found; never infer from WIFI_MODULE_CONNECTED |
| Supply/extract fan service test `flags1` | A cloud field; no address/effect observed over Modbus |
| Cloud online/offline freshness | A: app compares status timestamp against 240 seconds; not register 1028 and not an offline threshold for HA |
| Model display names and some hardware identities | A cloud fields; 3005/3006 are unvalidated candidates, not a reliable model lookup |

The ventilation app uses cloud HTTP APIs and Bluetooth for local setup, including
Modbus TCP provisioning in app 3.18. The switch is `ui_flags1.MODBUS_ON` (2015 bit 4);
the app's `ipadrs` field corresponds to the observed IPv4 word pair at 2019–2020.
Use the app to change these settings, not the Modbus connection they can disconnect.
No app Modbus client was found.

## Operational findings for consumers

- The spec limits Modbus TCP to **Ethernet**. On the observed unit, Wi-Fi worked
  with the cable unplugged, but TCP 502 was refused. On firmware 548+ the spec
  allows Wi-Fi backup for the cloud connection; Modbus TCP stays on Ethernet.
- A second TCP client caused dropped connections. Stop HA before standalone probing;
  use the injected shared connection rather than opening parallel sockets. Sharing a
  connection object is not permission for multiple hardware TCP clients.
- After cable disconnect/reconnect while connected, the device accepted TCP but did
  not answer until a manual power cycle. This is an observed device symptom, not an
  instruction for automatic library reboot/network changes.
- Sensor 1003 is after preheat. Device-reported efficiency can be skewed while preheat
  runs; neither should be silently corrected by the library.
- Airflow on the tested non-constant-flow unit was constant even with fans stopped.
  Preserve raw readings; do not infer a valid flow measurement from readability.
- Working time resets on reboot and wraps; it is not lifetime runtime.
- Fans took roughly 20 seconds to start after unpausing in the observed session.

The manufacturer requires at least a 3-second master timeout; the library declares
that requirement on its injected unit. HA owns polling, refresh scheduling and user
presentation; the library owns decoding, access policy and precise error reporting.
Do not expose candidate physical quantities as ordinary HA entities by default.

## Diagnostics and promotion rules

The implemented `async_get_experimental_readings(keys=(... ,))` accepts only typed
`ExperimentalKey` members below, never arbitrary start/count ranges. It excludes
identity/network values, unknown text and serial-containing 2070–2093 records. Mapped
IN1 fields 2075/2076 are available only through settings/control APIs. There is no
separate diagnostics API, dump/diff/discover or public export framework. Unknown and
protected functions remain documented inventory, not a code metadata registry.

### Implemented experimental read keys

Enum members below are exported as `ExperimentalKey`; CLI key strings are the lowercase
member names. Each returns a frozen `ExperimentalReading` with `key`, `space`,
`address`, `raw: tuple[int, ...] | None`, `evidence` and optional `hypothesis`.
`raw=None` is unsupported; no hypothesis means unknown/unvalidated interpretation,
not absent hardware. Ordering follows selection; duplicate/non-enum keys are rejected
before I/O. Only adjacent selected addresses coalesce. Only 0x02 allows fallback.

| Key | Space/address | Interpretation policy |
|---|---|---|
| PM1_CANDIDATE | Input 1030 | Raw; particulate meaning H, units/scaling unvalidated |
| PM10_CANDIDATE | Input 1032 | Raw; particulate meaning H, units/scaling unvalidated |
| UNKNOWN_INPUT_1033 | Input 1033 | Raw only, meaning U |
| HUMIDIFIER_STATUS_CANDIDATE | Input 1037 | Raw status, no bit layout |
| OTA_STATUS_CANDIDATE | Input 1042 | Raw status, no enum |
| POSSIBLE_MARKER_1046 | Input 1046 | Raw, 0x7FFF is not an absence sentinel |
| SUPPLY_PRESSURE_CANDIDATE | Input 1049 | Raw unsigned, units/scaling U, not Pa |
| EXTRACT_PRESSURE_CANDIDATE | Input 1050 | Raw unsigned, units/scaling U, not Pa |
| MODEL_CODE_CANDIDATE | Input 3005 | Raw code, no model lookup |
| HARDWARE_CODE_CANDIDATE | Input 3006 | Raw code, meaning U |
| TARGET_TEMPERATURE_CANDIDATE | Holding 2001 | Raw + H `signed_tenths_celsius` (°C) |
| AWAY_TEMPERATURE_CANDIDATE | Holding 2002 | Raw + H `signed_tenths_celsius` (°C) |
| STATUS_INTERVAL_CANDIDATE | Holding 2008 | Raw + H `seconds` (s) |
| HARDWARE_MIN_SPEED_CANDIDATE | Holding 2027 | Raw + H `rpm` (RPM) |
| SPEED_COEFFICIENT_2033 | Holding 2033 | Raw, no physical units |
| PREHEATER_SETPOINT_CANDIDATE | Holding 2039 | Raw + H `signed_tenths_celsius` (°C), no writer |
| PACKED_RANGE_CANDIDATE | Holding 2040 | Raw, unknown layout |
| SPEED_COEFFICIENT_2041 | Holding 2041 | Raw, no physical units |
| SUPPLY_COEFFICIENT_CANDIDATE | Holding 2055 | Raw, no physical units |
| EXTRACT_COEFFICIENT_CANDIDATE | Holding 2056 | Raw, no physical units |

Code evidence labels deliberately stay compact: observed address with hypothetical
meaning/encoding/units, or observed address with unknown meaning (1033/3006). Detailed
S/O/A/H/U dimensions and their model/firmware/date limits remain in the tables above.
No hypothesis is silently promoted to a validated engineering quantity.

### Implemented mapped read and control contracts

`async_get_snapshot(*, status=True, settings=True)` returns `AirobotSnapshot(data,
status, settings)` (keyword-only construction). Status/settings are frozen typed
groups; omitted group = not requested, optional value `None` plus `unsupported` immutable
address set = unsupported in this observation. Base extra-sensor absence remains
separate. Unknown flag bits/IN1 codes remain raw. Standalone `async_get_status()` needs
caller-supplied operating-mode context; it makes no implicit mode read.

Supported combined path: unchanged 15 base requests plus input1041/count5,
holding2021/count5, holding2054/count1 and holding2075/count2 = **19 requests**.
Already-read holding2009/2014/2015 are reused. Only illegal-address 0x02 on optional
blocks triggers requested-word fallback; other errors/count failures/cancellation
propagate. No negative cache or background I/O. Snapshots are sequential, not atomic.
`AirobotData` remains authoritative for overlapping coil-derived states; settings add
only reported bypass-open, presence/adaptive-preheater/frost-protection enablement.
Frost-protection enablement is A, never evidence that a heater is running.

Construct `client.experimental_controls(acknowledge_unvalidated=True)` without I/O.
Named methods: `async_set_bypass_min_fan_level`,
`async_set_excess_humidity_min_fan_level`, `async_set_auto_fan_limits(minimum=None,
maximum=None)` (keyword-only pair), `async_set_presence_co2_threshold`,
`async_set_in1_function`, `async_set_in1_timeout`, `async_set_presence_enabled` and
`async_set_adaptive_preheater_enabled`. All numeric policies above exclude bool;
coil toggles require strict bool. The pair rejects both omitted, reads current bounds,
preserves omitted sides freshly, rejects invalid current/target pairs before writing,
and orders only changed writes to avoid invalid intermediate bounds. It cannot repair
an invalid current pair. One client-owned lock covers each whole experimental sequence,
even across facades, but not other clients/apps or legacy setters.

Single-word FC06 and single-coil FC05 writes are verified at the **same address and
space**, via FC03 or FC01 respectively. Success returns `ExperimentalWriteOutcome`
with `requested`, ordered `steps`, `state` and `evidence='UNVALIDATED'`; each step records
attempted, acknowledged, observed and state. Failure raises
`AirobotExperimentalWriteError` with `.outcome` and the chained cause. States are
`readback_matched`, `rejected`, `mismatch`, `outcome_unknown` and `partial`.
ACK without usable readback is not verification; readback is not physical behavior or
persistence proof. Delayed apply, clamping and concurrent writes cannot be distinguished.
No library retry, rollback or readback after write timeout. Cancellation propagates
without cleanup writes; the device may already have applied part/all of a request.

Public localhost-only tmodbus tests at modbus-connection 4.12.3 exercised FC05/FC06 ACK,
0x02 rejection, mismatch, failed readback and silent response. Silent writes were observed
once, timed out around 3 seconds, with no readback/retransmission. This limited observation
does not promise retry safety across versions/backends/disconnects; 4.12.0 and hardware
were not measured by that probe. The library does not reconfigure the shared connection.

Promote an H interpretation only after a controlled discriminating observation or
manufacturer confirmation establishes address, encoding and units. Promote an
experimental control only after separately authorized read/write/readback/restoration
checks establish accepted behavior, bounds and persistence for a named scope. Record
the date, model/firmware and remaining limits.

Full SemVer covers experimental public shapes too. Semantic uncertainty is not
permission for silent signature, raw-representation or unit changes in minor/patch
releases; corrections require explicit metadata/docs/release notes and compatibility care.

### Remaining questions

- Pressure-like 1049/1050: actual quantity, units, signedness and conversion to airflow?
- PM1/PM10, humidifier/OTA candidates: identity and encodings?
- Model/hardware codes: meanings across models and firmware?
- Target/preheater settings and unidentified words: physical semantics, widths/units?
- Fan-test `flags1`: mapped anywhere, or cloud-only/unsupported on this unit?
- On unit software 548+: does 1100–1106 read as specified, is 1041 still populated, and
  do 1041 bit 10 and 1045 bits 10/11 follow the app 3.18 positions?
- New coils/settings: do FC05/FC06 writes work, what ranges persist, and what happens
  under reconnect, rejection, timeout or concurrent app changes?
- Are any service outputs protected by device-side shutdown/interlocks?

## History

- 2026-10-02: firmware-544 read-only scan established identity and basic readable ranges.
- 2026-10-19: firmware-546 read-only snapshots plus Airobot 3.14 static analysis expanded
  the map and functionality inventory; undocumented Modbus writes remained untested.
- 2026-10-22: consolidated sanitized public reference and prepared library 1.1.0
  mapped/experimental APIs. Mock/localhost checks do not change the scoped historical
  evidence; undocumented hardware writes remain untested. No release/publication implied.
- 2026-11-30: reconciled with the 2026-11-12 specification and Airobot 3.18 static
  analysis. Error bits 12–17 and 27–31 became specified; the extension bits moved from
  18–22 to 27–31. Added the 1100–1106 reason block and 2084 as specified, unobserved
  entries, and recorded app-only bit moves in 1041 and 1045.
- 2026-12-08: library 1.1.0 adopted the app 3.18 positions for 1041/1045 and limited
  the 2084 API to firmware 546+.
