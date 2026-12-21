# HAVRV features and behavior

Use this page as a reference for the entities HAVRV creates and how they
behave. For installation and configuration steps, see the [setup
guide](SETUP.md).

## Management page

The integration entry's gear opens a dedicated, admin-only page with Overview,
RV profile, Chassis, Operations, Power, Tanks, Tires and System mappings. It
edits the same config entry as native forms and configuration-number entities.
All sections share one
in-memory draft and one **Apply changes** operation, with validation, removal
review and stale-draft detection. Existing IDs and source ownership are retained.
The monitoring dashboard is a separate view. Native options/reconfigure
flows remain available as recovery paths.

Inputs place their clear action alongside the control. Source names appear
beside field titles, with live values that open Home Assistant's entity details
and history dialog without leaving or saving the draft. Multiple mappings have
an individual value/details action for each selected source. Missing entities
remain visible; history availability depends on Home Assistant's recorder.
Live values use Home Assistant's localized entity-state formatting and plain
theme-colored text, not action-button badges.
Power and Tires use icon-based selection lists instead of dropdowns, showing
each bank, supply or tire's draft mapping count and live unavailable-source count.
Selecting another item never saves or discards the profile-wide draft.
On small screens the selection rows scroll horizontally rather than becoming a
dropdown.
Overview groups links under **Configure your systems**, includes a draft RV
profile summary, and links to the profile-filtered device/entity registries.
Its unavailable-source links open the corresponding editor; these describe source
availability, not an inferred safety or power-supply status.
The Tires tab includes a clickable RV position diagram generated from the
draft axle layout, alongside its selection list. Filled wheels indicate the
selected position; dashed wheels indicate a missing or unavailable mapped source,
not a vehicle safety assessment.

## System entity mappings

HAVRV organizes selected entities beneath the RV device and child devices for
system groups. It mirrors state changes reported by Home Assistant; it does
not poll source entities.

| Source domain | HAVRV behavior |
| --- | --- |
| `sensor` | Mirrors the current state and metadata, converting compatible numeric units to the profile system. Other available states are exposed as text. |
| `number`, `input_number` | Read-only numeric sensor mirrors; no number-setting actions are forwarded. Template numbers and sensors use their actual entity domains. |
| `binary_sensor` | Mirrors on/off state, device class, and icon. |
| `switch` | Mirrors state and forwards turn-on, turn-off, and toggle actions to the selected source. |
| `light` | Mirrors state and color modes and forwards supported Home Assistant light service arguments. |
| `climate` | Mirrors the source climate state and supported attributes and forwards climate control actions. |

If a source is missing, `unknown`, or `unavailable`, its HAVRV mirror is
unavailable until a usable source state returns. Source integrations remain
responsible for communicating with and controlling the actual devices.

Generic numeric mirrors convert recognized length, volume, pressure, temperature,
mass, area and speed units to the profile's metric or US customary units,
including helpers without a device class. Other units remain passthrough.
Home Assistant's global unit preference does not replace these profile defaults;
explicit per-entity display-unit overrides still work. Original source states
are never modified.

## Powertrain readings and limits

Optional **Engine**, **Transmission**, and **Fuel** devices organize explicitly
mapped live readings. Their management pages share the profile-wide draft and
native options recovery fields. No protocol, controller number, manufacturer,
or physical connection is inferred from entity names.

Engine sources cover RPM, load, accelerator position, oil/manifold/barometric
pressure, coolant/oil/intake/ambient temperatures, coolant level and supply
voltage. Transmission sources cover selected/current gear strings and
transmission/retarder oil temperatures. Fuel sources cover instantaneous fuel
rate, source-reported economy and level. Lifetime counters remain on Chassis;
reported average economy does not become trip economy.

Mapping RPM also creates an **Engine running** sensor: positive fresh RPM
means running, zero means stopped, and missing or stale RPM remains unknown.
Mapping a valid fuel percentage and entering the profile's fuel capacity
creates **Fuel remaining volume** (percentage times capacity), in profile
volume units. This is an estimate from the selected level source, not usable
fuel or range. Remaining-volume advisories mirror the configured level limits;
they have no independent threshold settings. Calculated live economy, run
durations and range estimates are not implemented.

Numeric mappings accept sensors, numbers, input-number helpers and template
entities in those domains. They require finite values and compatible declared
units. Readings and configurable limits use profile units; compatible explicit
per-entity display overrides change presentation, not threshold evaluation.
Fuel level must be in [0, 100]; an out-of-range value is unavailable, never
clamped or averaged with another controller's reading.

Each numeric mapping offers independent **warning low/high** and **problem
low/high** limits. Omitted limits disable that check; there are no invented
manufacturer defaults. Strictly crossing a configured bound triggers its
severity, with problem taking precedence. A reading remains available when it
violates an advisory limit. Gear strings pass through verbatim; selected/current
differences do not automatically trigger a problem.

Live-data maximum age defaults to 60 seconds per object and is configurable.
Missing, invalid, unavailable or expired sources leave their readings
unavailable and their advisory result unknown, never zero or healthy. Object
status distinguishes a known problem/warning from missing channels, so one
missing sensor does not hide a known violation on another. Last-observed
metadata remains separately identifiable for dashboard ages.

Virtual identities do not depend on source entity IDs. Remapping preserves
the HAVRV entity identity but separates dashboard history from the old source.
Clearing mappings removes only HAVRV readings and empty objects. Existing
profiles without powertrain mappings gain no fabricated readings.

The overview uses familiar instruments with large current values, thin trends
and observation ages rather than a table or a tile per measurement. Load and
pedal segments flank RPM, Engine temperatures form a separate compact cluster,
Transmission shows each reported gear once, and Fuel includes reported average
economy. Remaining readings expand on demand, but their warnings/problems stay
visible in the overview. Dial scales are presentation only, not operating specifications;
colored bands come only from configured limits. One-hour numeric traces use
Recorder and show gaps, not interpolated missing readings; see
[dashboard details](DASHBOARD.md#compact-powertrain-readouts).
These readings and configured limits are advisory, not a diagnosis, notification
system, or vehicle safety certification.

## Chassis counters

The **Chassis** device exposes optional source-owned cumulative distance,
fuel consumed and engine operating hours, separate from advisory or historical
results. It can share the existing Chassis system device with generic mappings.
Sources accept numeric sensors, numbers and input numbers, including templates.
Finite nonnegative values and declared compatible units are required.

Distance uses profile km/mi, fuel uses L/US gal, and operating time uses hours.
Fuel burn is consumed fuel divided by **engine hours**, in L/h or US gal/h,
not fuel per elapsed wall-clock hour. Economy is L/100km for metric profiles
and mpg (US gallons) for customary profiles. Both use matched counter
endpoints; ratios with a zero denominator are unavailable, never infinity or
invented zeroes. Source/global HA units do not override the profile's defaults;
compatible explicit HA per-entity overrides are respected. Economy has no
HA device-class unit converter and remains in its profile unit.

For every configured counter and supported derivation, HAVRV creates **Latest
update**, **5m**, **1h**, **8h**, **1d**, **7d** and **30d** sensors. Latest uses
consecutive observed reports; ratios advance only after all required inputs
have reported again. It is not an instantaneous measurement. Source cadence
and rounding limit precision, especially for slowly updated engine hours.
Rolling sensors subtract real endpoints inside their requested time frame.
They show partial results immediately when two endpoints exist, with
`interval_start`, `interval_end`, `covered_seconds` and `requested_seconds`.
The span is the elapsed interval between endpoints, not a claim of continuous
reports. Rolling fuel amounts are not cumulative meters and do not expose
meter-style long-term statistics.

Ignition-off, invalid and unavailable intervals **do not erase history**.
Current totals become unavailable and expose separately labeled last-valid
value/unit/time metadata. Historical changes remain available where an
endpoint pair exists in the requested window, with their real endpoint age.
No interpolation, missing-data zero-fill or extension to the present occurs.
With six hours offline, 5m/1h may have no samples while 8h still has historical
results. New cumulative reports can measure an increase across a gap, but
cannot place activity at an exact time inside it. An undetected reset during a
gap cannot be reconstructed.

A detected decrease restarts only that counter's history and dependent ratios;
the source total still passes through. Clearing/replacing a mapping likewise
starts a new history era. Reloads, restarts and profile-unit edits preserve
unchanged source histories. Local private storage retains up to 30 days of
rolling observations, first/last reports per minute plus availability
transitions, capped at 100,000 snapshots per RV. Latest intervals and retained
totals survive separately. Removing the RV or clearing all chassis mappings
deletes this history. Existing profiles without sources gain no invented
readings. Diagnostics redact the mappings and do not export travel history.

The [driver panel](DASHBOARD.md#compact-chassis-driver-panel) intentionally
omits lifetime fuel and per-window engine time. All sensors remain organized
on the Chassis device for other uses. The dashboard's optional
`chassis_mode: inspection` presentation adds 1d/7d/30d columns and engine hours
per period for non-driving maintenance/inspection review, without inferring
service schedules or safety findings.

## Driven profile history

The separate [driven-profile widget](DASHBOARD.md#driven-profile-widget)
combines the existing Operations GPS/altitude mappings with Chassis cumulative
distance and consumed-fuel mappings. It collects local observations even when
the dashboard is closed, and offers rolling 1h/8h/1d ranges plus manually
started/stopped saved trips. Collection resolves only that profile's registered
HAVRV GPS tracker, altitude sensor and Chassis total-distance/total-fuel sensors,
using stable unique identities rather than display names or upstream entity IDs.
There are no separate source selectors, direct upstream reads or fallbacks to
unexposed entities. Disabled/removed outputs leave missing channels. Operations
outputs expose actual source-report timestamps so unchanged reports are not
mistaken for outages or newly invented readings.
It does not import older Recorder history, create
new source readings, reset vehicle meters, or require a mapping migration.

Horizontal GPS distance is the sampled coordinate polyline; altitude provides
optional ascent/descent, grade and a 3D segment-distance estimate. Cumulative
counter differences represent observed odometer distance and fuel used.
Economy is derived only from matched valid endpoints. Missing altitude or
counters does not remove the GPS profile; missing GPS prevents placing the
other channels along a route. Sparse fixes, noise, rounded counters, outages,
resets and changing sources limit the comparison. Unknown values and unmatched
intervals are gaps, never fabricated zeroes or interpolated road sections.

History and trip names are private per-RV data stored locally in Home Assistant,
not sent to a mapping service or exported through diagnostics. WebSocket reads
require appropriate access to the configured sources; start/stop requires an
administrator. Removing the integration removes its private driven history.
The widget uses profile units rather than copying source or global HA units;
this is a distinct analysis display, not an override of existing entity units.

Normal valid observations are sampled at most once per minute, with separate
availability/reset transitions. Reports older than three minutes are considered
stale for route placement. Grade/economy require reports at both endpoints
within one minute of their observation and within five seconds of one another;
slow or asynchronous counters can therefore retain totals while having no
matched route economy. Rolling storage retains at most one day / 4,000 samples.
Each trip and response retains at most 2,000 points; longer captures lose their
leading portion and are explicitly partial, with distances rebased to retained
observations. Up to 20 saved trips are supported; reaching that limit refuses
new starts rather than silently deleting a trip. Trip deletion is not yet
provided. Removing the RV deletes this history. Reload/restart inserts a gap
instead of connecting observations through downtime.

## RV profile specifications

The main RV device's **Configuration** section exposes editable number inputs
for overall height, length, and width and fuel/fresh/gray/black-water tank
capacities. These are saved specifications, not live measurements. Unknown
specifications remain `unknown` until entered; HAVRV never guesses them.
Dimensions and capacities must be greater than zero and use the profile's
selected units (m/L or ft/US gal), not Home Assistant's global defaults.
Explicit per-entity unit overrides remain supported and are converted when
writing values back to the profile's units.

Coach year, chassis manufacturer/make, builder/model, coach identifier, storage
zone, measurement system, rear axle count, wheel configuration, and tag-axle
presence are read-only sensors in **Diagnostics**. Edit those values with
**RV profile** on the management page or **Reconfigure**; axle count and coach year are structural/reference fields,
not quantity inputs.

Configuration also exposes warning/problem percentages for all three water
tanks and, when tire positions exist, low/high pressure limits for the
applicable front/rear/tag groups, a shared high-temperature limit, and a
low-battery limit. Tank defaults are 50% warning / 25% problem for fresh
water and 50% warning / 75% problem for waste water; battery defaults to 20%.
Pressure and temperature controls show the actual saved limit. An unset limit
remains `unknown` and inactive, preserving existing optional-limit behavior.
Its `suggested_default` attribute matches the form's advisory defaults:
100/150 psi (689.5/1034.2 kPa) and 150 F (65.6 C). Setting one pressure limit
also saves its companion's suggested default if that companion was unset.
These suggestions are not manufacturer-specific safety limits.

Fresh-water problem must stay below warning; waste-water problem must stay
above warning. Pressure high must exceed low. Percent limits must be between
0 and 100; pressure and high-temperature limits must be non-negative and all
values finite. To move a pair beyond its current range, adjust the bounding
limit first. Invalid changes report an error and leave configuration unchanged.

Device edits persist in the same profile data/options as the configuration
forms and trigger a normal integration reload so readings and detection use
the new values. Unrelated settings and source mappings are retained. Reloading
resets in-memory tire analysis history, as other configuration changes do.
The controls also support the standard `number.set_value` action.

On upgrade, main-device dimension and fuel-capacity sensors are replaced by
`number` entities; update dashboards or automations that used those old
`sensor` entity IDs. Water-tank capacity sensors remain on the tank devices,
with editable capacity numbers on the main RV device. Read-only diagnostic
profile sensor IDs are unchanged. Source selections are editable on the
management page or through the native options fallback.

## Tow device

Every RV profile, including existing name-only profiles, automatically has a
**Tow** child device. No setup field, source mapping or helper is required.
Open the device in **Settings → Devices & services → HAVRV** to edit:

| Entity | Behavior |
| --- | --- |
| Towing | Runtime on/off switch; defaults to off |
| Type | Runtime dropdown: Car or Trailer; defaults to Car |
| Weight | Runtime number, initially unknown; finite non-negative values in kg for metric profiles or lb for US customary |

These are user-reported operational values, not hardware controls or measured
loads. Standard `switch.turn_on`/`turn_off`/`toggle`, `select.select_option` and
`number.set_value` actions work without saving configuration or reloading the
integration. Type and weight remain editable and retained while towing is off.
All three values restore after reloads and normal Home Assistant restarts.
Changing profile units converts the restored weight; it does not reinterpret
the old number. Explicit per-entity display-unit overrides are supported.

The dashboard draws a car outline or trailer behind the RV only while Towing
is on and Type is available. Off, unknown or unavailable towing status reserves
no space. An unknown weight shows **No data**, not a guessed load. The
`show_tow` dashboard option can hide the graphic without changing runtime state.
The device controls remain available even when the graphic is hidden.

Weight is the user-entered total towed weight, not tongue weight, a towing
rating or a safe-load calculation. No manufacturer-specific limits, towing
procedures, braking checks or compatibility claims are inferred.

## Power-source devices

Each RV has independently numbered **House Batteries** and **Chassis Batteries**
bank devices, plus a logical **Inverter**, **Generator**, and **Shore Power**.
Bank counts default to one each and can be changed in **RV profile** on the
management page or through native **Reconfigure**. Each
bank is a complete independent unit; HAVRV does not assume its internal wiring.

| Entity | Meaning |
| --- | --- |
| Voltage | A declared DC-bank or AC-output/supply reading, converted to V |
| Current | A declared current reading, converted to A; source sign is preserved |
| Shore line voltage/amps | Optional readings per AC line, converted to V/A |
| Shore line frequency/watts | Optional readings per AC line, converted to Hz/W |
| Shore energy | One shared cumulative source in kWh; resets follow the underlying meter |
| Enabled | Read-only on/off status from its explicitly mapped source |
| Charging (banks only) | Read-only status reporting whether that particular bank is charging |
| Warning | Optional read-only mapped advisory status; on gives the source box an amber dot/tint |
| Problem | Optional read-only mapped problem status; on gives a red dot/tint, taking precedence over Warning |
| Nominal voltage (banks only) | Configured specification: 12, 24 (default), or 48 V DC |
| Nominal capacity (banks only) | Optional configured total capacity in Ah; no default |
| Dashboard placement | Diagnostic metadata for optional overview placement |

Live entities are created only for explicitly selected mappings. Missing,
unavailable, nonfinite or nonnumeric electrical readings are unavailable.
Recognized compatible electrical units are converted; incompatible units are
unavailable. Unitless helpers are interpreted as V or A according to the
declared mapping. Both profile measurement systems use V/A/Ah. Explicit
per-entity display-unit overrides remain respected.

Shore Power supports one or two lines, defaulting to two for a new
configuration. Existing mappings without a line count remain single-line;
their entity identities are preserved as Line 1 when expanded. Each reading
is optional and independent. Frequency, watts, and shared energy support the
same numeric source domains and compatible-unit conversion; unitless sources
use Hz, W, and kWh respectively. Negative energy is invalid. No missing reading
is calculated, and there is no HAVRV reset control or trip-energy accumulator.
Hughes Watchdog may supply readings through its existing Home Assistant
entities; HAVRV does not communicate with that hardware directly.

House banks typically supply domestic DC loads and the inverter; chassis banks
serve engine starting and vehicle systems. An inverter converts battery DC
to AC for its supported circuits, while generator and shore supply AC.
Chargers/converters and alternator interfaces may charge batteries when power
is available, subject to installed equipment, control logic, and loads.
The [EcoFlow electrical-system overview](https://www.ecoflow.com/us/blog/rv-power-systems-setup-guide)
provides general background; actual vehicle documentation and component labels
take precedence.

**Enabled is not proof of supplying power, and source availability is not proof
of charging.** HAVRV does not infer Charging from current sign, nominal voltage,
engine operation, shore connection, or generator state. It does not assume a
transfer-switch topology, decide which source is active, calculate state of
charge, or draw inferred power-flow arrows. The logical inverter mapping
does not automatically aggregate multiple physical units or circuits.
These states are informational, not generator start/stop controls or safety
interlocks.

Placement is optional, with six interior regions and an external left/right
shore connection. Each source has its own readout box beside the selected
region, with matching equipment tags instead of crossing callout lines. Colocated sources use separate
collision-free slots rather than a shared marker or bottom tiles.
No physical location is guessed. Green/gray dots and subtle box tints indicate Enabled on/off;
explicit Warning/Problem override that color, and unavailable mapped statuses
show a dashed no-data box with a hollow dot unless a known alert is active.
Box transparency and typography match the tire labels; hover or focus the
status dot for its label, or select it for the mapped entity's details.
Each source also has a battery, generator, inverter or shore-plug graphic,
associated with its box by matching tags. Banks and AC equipment are on
the coach; the shore plug is outside. Like tire shapes, equipment graphics
are green when Enabled is on, gray when off, amber/red for Warning/Problem,
and dashed/unfilled for unknown. They do not infer wiring or supply priority.
Graphics normally have a tire-comparable 44-unit footprint. Bank, inverter and
generator boxes show Enabled through color and a status dot instead of a
Yes/No row. One common legend covers electrical, tires and tanks.
Electrical boxes use consistent compact label/value rows, with any missing-data
clock and age inline after **No data**, not on a separate line.
Shore Power additionally separates its readings into Line 1 (left) and Line 2
(right) columns, with mapped Enabled and shared Energy in a divided Combined
section below. Enabled reports its own source, not the Warning/Problem color.
HAVRV applies no electrical alert thresholds; [dashboard colors](DASHBOARD.md#electrical-box-colors)
come only from the declared binary sources.

## Water-tank entities

Fresh-, gray-, and black-water level mappings are optional and selected
explicitly. A saved capacity or selected source defines a tank device with
**Level**, **Percentage**, **Status**, and a history sensor; a capacity adds
**Capacity**. Without a usable source, readings stay unavailable. Percentage
sources work without a capacity; volume sources need a compatible capacity to
derive percentage. HAVRV does not infer a tank's type from its source entity ID
or name.

The **Status** sensor (`ok`, `warning`, or `problem`) uses the configured
warning/problem pair, or the advisory defaults (fresh: 50%/25%; gray/black:
50%/75%). Fresh-water thresholds are
direction-aware for falling levels; gray- and black-water thresholds are
direction-aware for rising levels. **Last filled** (fresh water) or **Last
emptied** (gray/black water) records a crossing of fixed 95% / 5% boundaries.
That timestamp is restored after restart, and the first reading after startup
does not create an event. Fuel level is configured separately under **Fuel**;
water-tank fill/empty tracking does not apply to it.

Clearing both capacity and source removes that tank's HAVRV sensors and empty
device on reload. Existing orphaned tanks are cleaned on setup too. Thresholds
alone do not define tanks, while temporary source outages never remove a defined
tank. Original sources and unrelated entities are preserved; a device with
unrelated entities or another config entry is retained.

## Operations device

The management panel's **Operations** source page optionally maps:

- **RV location**: a `device_tracker` with finite latitude/longitude coordinates
  in [-90, 90] and [-180, 180]. HAVRV exposes a GPS `device_tracker`, using Home
  Assistant's map/zone handling rather than copying the source's home/away text.
  Valid GPS accuracy passes through in metres; absent/invalid accuracy uses Home
  Assistant's default zero (unknown precision), not a measured accuracy.
- **Detected altitude** and **Detected speed**: `sensor`, `number`, or
  `input_number`, including templates in their actual entity domains. Sources
  must declare compatible distance/speed units. Altitude may be negative; speed
  must be non-negative. Values convert to the profile's m/ft and km/h/mph,
  independently of HA's global units; explicit HA per-entity unit overrides
  remain respected.
- **Detected direction of travel**: a numeric source in the same domains, with
  unit `°` and value **0 ≤ degrees < 360**, clockwise from north (0 north,
  90 east). Select a source that actually reports travel bearing/course, not
  a compass heading unless that is the reading you intend to expose. HAVRV
  neither calculates a course from GPS fixes nor normalizes headings, converts
  compass labels or changes the operation mode. Tire calibration separately
  uses GPS displacement as a veto against learning while moving.

All four mappings are independent and optional, with no assumed sources or
default readings. Missing, unavailable, non-finite, invalid or incompatible
sources make only their mapped entity unavailable; updates are event-driven.
Changing a source preserves the HAVRV entity identity. Clearing a mapping
removes its HAVRV entity on reload, never its original source. Diagnostics
redact travel source configuration and do not export travel readings/history.
Like any HA tracker, valid location data is visible to HA maps, history and
authorized users; HAVRV does not independently purge Recorder history.

Each RV profile has an **Operations** device with an **Operation mode**
selector: Storage, Driving, Campsite full service, Campsite minimal, or
Maintenance. HAVRV does not detect the mode; choose it manually or from an
automation with the `select.select_option` action. The mode is unset until
first selected, and the last selection is restored after a restart or reload.
Tank and existing tire problem detection do not change with the mode.
Temperature-response learning requires an explicitly parked mode as described
below; automations and dashboards can also use it.

## Tire entities

When the rear axle count is configured, HAVRV creates tire devices for the
front and configured rear axle assemblies. Single wheels are named by side;
dual wheels have separate inner and outer devices. A tag axle is inferred
when the rear axle count is greater than one; other rear assemblies use the
main rear wheel configuration.

Each tire can map pressure, temperature, and battery sources. Tire sources
may be `sensor`, `number`, or `input_number` entities. HAVRV exposes readings,
pressure/temperature/battery problem states, data-present state, and an
overall tire problem state. The same battery selector also accepts
`binary_sensor`, `input_boolean`, and `switch` entities, including template
binary sensors. Binary sensors with device class `battery` or `problem` use
Home Assistant alarm semantics: on means a battery problem and off means OK.
Other boolean sources use on=OK and off=problem. The read-only battery mirror
preserves on/off without inventing a percentage or forwarding toggle actions.
Numeric battery sources use a default low-battery limit of
20%, configurable under **Tires** or in the native options fallback; this limit
does not apply to boolean sources.
Existing numeric mappings need no migration. Existing `battery`/`problem`-class
binary mappings now follow their declared alarm semantics; remove any previous
inversion that made those alarm-class sources report on for healthy.
The dashboard accepts both on and off battery mirrors as present data.
The overall state turns on for
missing readings or when a configured limit is exceeded or cannot be evaluated.
Unavailable or invalid boolean states stay unknown, not OK, and do not count
as data present.
Pressure and temperature limits are optional and use the RV profile's units;
recognized source units are converted before comparison.

Each tire can also map an optional **Last received** timestamp `sensor`.
Its actual timestamp value supplies reception age; ordinary pressure updates
are not treated as physical TPMS transmissions. Invalid, future, unavailable
and timezone-less timestamps remain unknown. This mapping is informational,
not part of pressure/temperature/battery advisory evaluation.

Pressure and temperature mirrors preserve last-valid value, native unit,
source and sample-time attributes across reloads/restarts. They remain
unavailable when their sources are unavailable; neither data-present nor
problem checks use retained numbers. Source remapping invalidates unrelated
retained readings. The overview labels retained values **Last**, keeps
currently available channels visible, and shows age/availability on the same
line. A thin pressure-only sparkline covers the preceding hour of Recorder
data, with explicit breaks at unavailable states and no extrapolation to now.
Its visual deadband is 1.25 psi and its vertical span expands in 3 psi steps,
converted consistently for other display units; numeric readings and advisory
checks remain unfiltered.
See [tire trends and reception age](DASHBOARD.md#tire-trends-and-reception-age).

Tire readings are read-only mirrors. HAVRV does not discover or control TPMS
hardware. Tire problem entities do not send notifications and do not replace
manufacturer-recommended cold inflation pressures or professional inspection.

### Temperature-adjusted tire targets

Each tire device has **Reference pressure** and **Reference temperature** number
controls, **Temperature-adjusted target pressure** and **Temperature-adjusted
pressure deviation** sensors, and a **Recalibrate temperature response** button.
The controls describe a desired gauge pressure *at* a temperature, not readings
to capture automatically. Both start unset: HAVRV cannot infer the correct
inflation for a tire or load. Set them in the tire device's Configuration
section, independently of the axle alarm limits. They persist without a profile
reload and retain their physical values when profile units change.

Deviation is **actual pressure minus adjusted target**: negative is below the
temperature-adjusted target. Both sensors use the profile's pressure unit and
respect explicit HA per-entity unit overrides. The target needs a fresh mapped
temperature; deviation additionally needs a fresh, time-matched pressure.
Numeric sensors, numbers, input-number helpers and templates in those domains
are accepted, just as for tire passthrough. Unitless helpers follow the profile.
When **Last received** is mapped for that tire, its timestamp supplies the
observation time for both valid numerical channels, including unchanged values.
Map a reception sensor only if it confirms a packet containing both pressure
and temperature for that tire, not unrelated receiver activity. A missing,
invalid, future or more-than-15-minute-old mapped timestamp makes the derived
readings unavailable; it never revives invalid numerical sources. Without
this mapping, individual source reports must be at most 15 minutes old and
pressure/temperature report times at most 2 minutes apart. Invalid/missing
sources never become zero readings.

The initial model is an ideal-gas prior using **absolute Kelvin and absolute
pressure**: `target_gauge = (reference_gauge + atmosphere) *
(current_K / reference_K)^coefficient - atmosphere`. Atmosphere is an explicit
approximation of 101.325 kPa; altitude/weather and tire-volume changes are not
measured. The coefficient starts at 1. For example, 100 psi at 70 F predicts
about 102.17 psi at 80 F under this prior, not a hardcoded 104 psi. A learned
response can differ. The coefficient is internal; the sensor attributes
distinguish `ideal_gas_prior` from `learned`.

Learning is separate from live calculation. Live targets continue while
driving, but training requires **Storage**, **Campsite full service**, or
**Campsite minimal**, continuously observed for **60 minutes**. Driving,
Maintenance and an unset mode block training. When GPS is mapped in Operations,
missing/stale/invalid fixes pause learning; movement beyond the greater of
50 metres and the sum of the fixes' accuracy estimates restarts cooldown.
Accuracy above 100 metres is rejected, and an omitted accuracy uses a
conservative 50-metre estimate. Without a GPS mapping, the explicit parked mode
is the stationary evidence: keep it accurate or automate it. GPS jitter, small
movements inside its uncertainty, and unreported travel cannot reliably be
distinguished. Cooldown restarts after reload/restart.

On first use or source remapping, one Recorder query retrieves only the required
source, mapped per-tire reception timestamp, operation-mode and optional GPS
histories for the preceding **7 days**.
It runs on Recorder's executor, not the event loop. Calibration then maintains
bounded local sufficient statistics, at most one coherent pair per **5 minutes**
and **64 stationary/day segments** per tire; no history query runs on sensor
updates. Adding or changing a reception mapping rebuilds that tire's timing-
dependent fit while preserving its reference inputs. Recorder excludes/retention
and unchanged reports without a reception mapping can leave historical
gaps; missing evidence is never treated as stationary. Without Recorder or
usable history, live stationary learning still works with the prior meanwhile.
Replay is capped at 100,000 selected history states; exceeding it is an explicit
diagnostic failure and leaves live learning available rather than processing
an unbounded backlog.

Each segment fits log absolute pressure against log temperature while removing
its intercept and a separate linear-in-time pressure drift. Thus the learned
coefficient never changes the reference pressure or normalizes a sustained loss
back to zero. A usable segment needs at least 12 samples, 2 hours and a 5 K
temperature spread. Temperature must vary independently of time (at least
0.5 K-equivalent residual variation); monotonically confounded cooling/loss may
remain unlearnable. A fit additionally needs partial R² of at least 0.8 and a
coefficient between 0.25 and 2. Pressure steps beyond a 2% absolute-pressure
residual split segments to reject refills and outliers. These are conservative
learning gates, not tire safety limits or a guarantee of leak discrimination.
Expired, insufficient or poor fits use the physical prior explicitly.

**Recalibrate temperature response** resets only that tire's fit, replays eligible
Recorder history, and retains both desired inputs. It does not inflate a tire,
change alarms, or automatically declare the current pressure correct. Old
eligible history may produce the same coefficient again. If history is absent
or the query fails, the reset leaves the prior and live learning; diagnostics
show that outcome and query failures are logged. Fits and inputs persist across
restart; source changes discard affected fit statistics, not desired inputs.
Removing the profile deletes its private calibration data, not Recorder history.

Integration diagnostics expose the model/prior, coefficient and its units,
sample/window counts, temperature spread, fit/rejection reasons, partial R²,
stationary/cooldown state, history status and latest recalibration outcome.
They do not export GPS coordinates, source IDs, raw observation history or
desired inflation values. This is advisory compensation based on the TPMS
temperature reading, which may lag or differ from air temperature; it does not
replace manufacturer inflation procedures, existing alarms or inspections.

### Pressure-trend predictors

Each tire also has **Sudden pressure drop** and **Slow pressure loss**
predictors with fixed built-in thresholds:

- Sudden drop turns on when pressure falls about 8% below its recent peak
  within 5 minutes, with at least 2 minutes of history.
- Slow loss turns on when pressure falls about 3% over up to 12 hours, with
  at least 4 hours of history and 3 readings.

Pressure is compensated for temperature. Slow loss requires a temperature
source; sudden drop falls back to raw pressure when any reading in its window
lacks temperature. Pressure increases do not trigger either predictor. They
report unknown when history is insufficient or the source is unavailable.
History is in memory and restarts after Home Assistant restart or integration
reload. These heuristics do not feed the overall tire problem state and are
not a substitute for checking tires.

## All Tire Monitor

When tire positions are configured, HAVRV creates an **All Tire Monitor**
child device. It exposes pressure and temperature spreads for comparable tires
on each axle, plus pressure and temperature outlier-identity sensors. It also
provides a separate **All tires** group with pressure and temperature spreads
and outlier identities across every configured tire, regardless of axle or
wheel position.

Pressure readings are compared across positions on the same axle. Dual-wheel
temperatures are compared separately for inner and outer tires. A spread is
maximum minus minimum; source values with convertible units are normalized to
the profile's units, and unitless values are interpreted in those units.
Unavailable, nonnumeric, or unrecognized-unit readings are omitted. Fewer than
two usable peers makes a spread unavailable. Outlier analysis requires at
least two currently usable tires with three prior readings each.

Outliers use the standard modified z-score rule (absolute score greater than
3.5, based on each tire's own median absolute deviation over the preceding
12 hours). This history lets small groups identify a tire that departs from
its own baseline without assuming that the tires normally have identical
readings. At least three prior readings are required for at least two currently
usable tires in the group. If a tire's baseline has no variation, any
current value different from its baseline median is considered a deviation.
When no unique tire is identified, the sensor reports **No outlier**.

This is relative analysis, not an alert: there is no fixed comparison
threshold, no alert binary sensor, and no effect on individual tire problem
or pressure-trend entities. The rolling history is held in memory and resets
after a Home Assistant restart or integration reload; outlier sensors remain
unavailable until enough new readings arrive. Pressure spreads and temperature
spreads are displayed in the RV profile's selected unit, independent of Home
Assistant's unit preference. Differences can reflect sun, shade, or tire
heating; investigate readings in context and follow the tire manufacturer's
guidance.

## RV dashboard

HAVRV serves an RV overview card (`custom:havrv-rv-card`) and dashboard and
view strategies (`custom:havrv`) from the integration. The card draws the RV
from above, using the configured axle count, single or dual wheels, tag axle,
and water tanks. It shows tire pressure and temperature and tank fill levels,
colored by the HAVRV problem, trend, and tank status entities. The
card keeps pressure and temperature on one line for each single or dual tire,
including independent missing-data indicators. Crowded electrical placements
use extra nonoverlapping interior slots and outward readout lanes; see the
[R-Rear stress examples](DASHBOARD.md#placement-stress-example). The generated
dashboard adds sections for coach details, tanks, tire analysis, and each
system and power-source device. Optional electrical graphics and readout boxes
use selected regions and mapped statuses. See the [dashboard guide](DASHBOARD.md).

## Automations

Replace example entity IDs with the HAVRV entity IDs shown in your
installation. Home Assistant entity IDs can be customized.

Notify when a mapped water-level binary sensor turns on:

```yaml
alias: RV water level warning
triggers:
  - trigger: state
    entity_id: binary_sensor.rv_fresh_water_low
    to: "on"
actions:
  - action: notify.notify
    data:
      message: "The RV fresh-water level sensor is on."
```

Turn off a mapped water-pump switch when an entity indicates that the RV is in
storage. Configure the trigger entity and zone state to match your
installation:

```yaml
alias: Turn off RV water pump in storage
triggers:
  - trigger: state
    entity_id: binary_sensor.rv_in_storage
    to: "on"
conditions:
  - condition: state
    entity_id: switch.rv_water_pump
    state: "on"
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.rv_water_pump
```

## Not implemented

HAVRV does not communicate with or discover physical RV devices. It does not
provide notifications, integration-specific triggers or conditions, fuel
level monitoring, or safety calculations. Operation modes do not yet adjust
tank, tire, or climate limits, and pre-departure checklists or check buttons are not
implemented. Tire predictors and comparisons
are advisory and should not be treated as safety guarantees.
