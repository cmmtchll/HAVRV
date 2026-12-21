# Changelog

## Unreleased

## 0.7.2

- Use an explicitly mapped per-tire reception timestamp for adjusted target,
  deviation and stationary learning, so unchanged but received TPMS values do
  not falsely expire or split training windows. Retain strict stale/invalid
  checks, expose live availability reasons, and batch related source updates.

## 0.7.1

- Add persistent per-tire reference pressure and temperature controls,
  temperature-adjusted target pressure and signed actual-minus-target deviation
  sensors, and a recalibration button on each tire device.
- Begin with an explicit ideal-gas prior and learn an internal temperature
  coefficient from bounded stationary history, separating gradual pressure
  drift from temperature response without redefining the desired inflation.
- Gate learning with parked Operations mode, an optional mapped-GPS movement
  veto and a 60-minute cooldown; keep live targets available while driving.
- Expose calibration readiness, fit quality, rejected observations and reset
  outcomes in diagnostics. Preserve inputs and statistics across restarts,
  honor profile units, and leave existing readings and alarms unchanged.

## 0.7.0

- Add optional Engine, Transmission and Fuel virtual devices with dedicated
  management pages, native options recovery and stable source-independent
  entity identities.
- Expose live profile-unit readings with configurable freshness (60 seconds
  by default) and optional low/high warning and problem limits. Invalid or
  stale readings remain unavailable; no manufacturer limits are assumed.
- Derive engine-running state from fresh RPM and estimated remaining fuel
  volume from a valid level reading and configured capacity.
- Add dense dashboard clusters with an RPM tachometer, Load/Pedal segment
  bars, separate engine temperatures, transmission gears and temperature
  dials, and Fuel level/rate/reported-average economy.
- Preserve source-aware one-hour trends, observation ages and visible
  warnings. Engine, Transmission and Fuel have independent visibility
  controls; engine temperatures share the Engine control.

## 0.6.1

- Add a separate driven-profile dashboard widget using the selected RV's
  HAVRV-exposed GPS, altitude, cumulative distance and fuel sensors, without
  separate source mappings or direct upstream reads.
- Persist private route history and manually started/stopped saved trips,
  with 1h/8h/1d ranges, profile units, source permissions and explicit gaps.
- Show terrain and relative fuel shading, GPS/wheel distance comparisons and
  recorded local-time markers; keep detailed sample/economy charts expandable.
  Distances and fuel/grade relationships remain sampled, observational estimates.

## 0.6.0

- Add optional cumulative distance, fuel-used and engine-hours mappings on a
  Chassis device, with Latest/5m/1h/8h/1d/7d/30d changes, fuel per engine hour
  and economy in profile-selected units.
- Preserve bounded private counter history across ignition-off gaps, reloads
  and restarts. Show real endpoint ages and partial spans without extrapolation;
  reset only affected histories when counters decrease or mappings change.
- Add a compact driving table with lifetime distance/hours and gap-aware
  sparklines. Optional non-driving maintenance/inspection mode adds longer
  windows and per-period engine hours through shared card/strategy options.
- Calm tire pressure sparklines with a 1.25 psi visual deadband and predictable
  3 psi scale steps, equivalent in other display units. Preserve cumulative
  trends, unavailable gaps, exact readings and advisory checks; show actual
  recorded range and display-scale bounds in the tooltip.

## 0.5.7

- Recover RV card and dashboard/view strategy registration when Home Assistant
  replaces its custom-element registry during startup. Recheck after frontend
  readiness and once after five seconds, without redefining known elements.
- Mitigate intermittent "Custom element doesn't exist: havrv-rv-card" errors,
  including in Companion. Failed module downloads or execution remain separate
  issues; no manual resource, configuration changes, or entity migration needed.

## 0.5.6

- Keep all tire data on one line per wheel, with a thin one-hour pressure
  sparkline, optional mapped Last received age, and explicit offline/unknown
  status. Show retained pressure/temperature as muted Last values without
  making unavailable readings current or clearing advisory states.
- Preserve last-valid tire metadata across reloads/restarts, invalidate it on
  source remapping, and respect profile/entity display units. Leave gaps in
  recorded pressure traces instead of extending stale values to the present.

## 0.5.4

- Open the selected dashboard reading's own entity, including tire temperature,
  tank volume/percentage, and tow type/weight. Keep pressure as the default for
  tire clicks outside a specific reading.
- Support keyboard activation of individual readings and single-tire HOT/BAT
  flags in both dashboard orientations.

## 0.5.3

- Interpret battery/problem-class tire binary sensors as alarms: on means a
  problem and off means healthy. Other boolean sources retain on=healthy.
- Recognize valid on/off tire battery mirrors as present dashboard data instead
  of showing misleading missing-data clock badges.
- Existing alarm-class templates inverted to report on for healthy must be
  corrected or replaced with the original alarm source.

## 0.5.2

- Bump the integration version to 0.5.2; no runtime behavior changes.
- Refresh the README and user guides for the management-page workflow, current
  tow controls, tank defaults, and shore-power status presentation.
- Replace all four dashboard illustrations with current-card renders using
  synthetic readings, including towing, two-line shore power, crowded placement,
  and independent missing-data indicators.

## 0.5.0

- Add an always-present Tow device with restorable runtime Towing, Car/Trailer
  and Weight controls, without profile configuration or source mappings.
- Use profile-selected kg/lb units for tow weight, preserving entity unit
  overrides and converting restored values when profile units change.
- Draw the selected car or trailer outline behind the RV only while towing
  is on, with a shared Show tow vehicle dashboard toggle and no reserved
  space when hidden. No towing ratings or safety limits are inferred.

## 0.4.4

- Bump the integration patch version; no runtime behavior changes.

## 0.4.3

- Support one or two shore-power AC lines with optional voltage, amps,
  frequency and watts per line, plus one shared cumulative energy source.
  Preserve existing Line 1 entity identities; energy resets remain owned by
  the underlying meter.
- Group shore dashboard readings into Line 1 and Line 2 columns, with shared
  Enabled and Energy readings in a separate Combined section.

## 0.4.2

- Remove HAVRV tank sensors and empty tank devices when both capacity and level
  source are cleared. Repair leftovers from older versions on setup/reload.
- Keep capacity-only and source-only tanks, including unavailable sources;
  thresholds alone do not define a tank. Remove stale capacity sensors when
  the capacity is cleared but a source remains.
- Exclude empty leftover tank devices from the dashboard and generated views.
  Include tank removal in the management page's impact confirmation.
- Preserve source entities, other RV profiles, and unrelated device entities.
  Re-adding a removed tank may require restoring device customizations and
  updating automations referencing the removed HAVRV device or entities.

## 0.3.2

- Keep tire pressure and temperature on the same line for both single and dual
  wheels, with independent no-data handling and compact unit fitting.
- Stress-test colocated R-Rear equipment in both orientations, improve interior
  slot/readout packing, and add rendered crowded-placement examples.
- Move electrical readouts into individual location-based boxes beside the RV,
  avoiding tire labels and other sources, including colocated battery banks.
- Add optional read-only Warning and Problem source mappings for every power
  device. Tire-style status dots and translucent tints are green/gray for
  Enabled on/off, amber/red for explicit warning/problem, and dashed with a
  hollow dot for unknown status; no thresholds are inferred. Match tire-label
  fonts, font sizes, and reduced-motion-aware alert outlines.
- Add distinct battery, generator, inverter and external shore-plug graphics
  linked to their readouts. Apply tire-style status colors and avoid overlapping
  graphics, including dense colocated banks.
- Enlarge equipment graphics to a tire-comparable footprint, replace crossing
  callout lines with matching equipment tags, remove Enabled Yes/No rows, and
  consolidate electrical/tire/tank status keys into one common legend.
- Include placed electrical alerts in the header summary and add an electrical
  legend. Refresh setup/dashboard guides and both rendered dashboard images.

## 0.3.1

- Invalidate cached dashboard JavaScript using its content revision, including
  frontend-only updates at the same integration version.
- Replace the stale repository-root card with a compatibility loader for the
  integration's canonical module. Old manually copied frontend resources
  should be removed from dashboard Resources.
- Document electrical placement, the Show placed power sources toggle,
  dashboard/view/card YAML, and upgrade troubleshooting. Refresh the horizontal
  and vertical dashboard images with independent banks and electrical readings.

## 0.3.0

- Add independent house/chassis battery banks and logical Inverter, Generator,
  and Shore Power devices. Bank counts default to one each, nominal voltage
  defaults to 24 V DC (12/24/48 selectable), and capacity is optional in Ah.
- Add declared read-only voltage/current/Enabled mappings and independent
  bank Charging mappings, with optional dashboard placement and source sections.
  Do not infer charging, active supply, or electrical wiring.

- Add editable dimensions, capacities, and tank/tire limits to Configuration on
  the main RV device, sharing saved values and validation with the forms.
  Move other profile details to read-only Diagnostics. Main-device dimension
  and fuel-capacity sensor entities are replaced by number entities.
- Link tank devices to the RV device with `via_device_id`, removing the
  deprecated `via_device` usage that stops working in Home Assistant 2027.8.0.

- Add an RV overview card and generated RV dashboard and view strategies,
  served by the integration. They draw the configured axles, single or dual
  wheels, and water tanks with live tire and tank status.
- Add an Operations device with a restorable operation-mode selector.
- Add consistent, field-specific icons to RV profile sensors.
- Expose saved RV profile specifications as sensors on the RV device.
- Add RV and system devices, configurable source-entity mappings, mirrored
  sensor entities, and action-forwarding switch, light, and climate entities.
- Add the initial HACS custom integration foundation and named RV config flow.
