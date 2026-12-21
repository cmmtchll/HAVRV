# Home Assistant integration quality scale

HAVRV is built toward the Home Assistant **Silver** and **Gold** quality tiers.
It is not currently certified at either tier. The scale applies to the
implemented integration behavior, not just repository configuration.

## Current foundation

- Admin-only, integration-gear management panel for existing profile/mapping
  configuration, with one draft, validated config-entry updates and conflict
  detection. Native setup is short; options/reconfigure recovery paths remain.
- HACS-compatible single-integration repository layout and metadata.
- Short UI config flow for adding uniquely named RV profiles with a measurement
  system. The management page edits optional coach identity, storage zone,
  dimensions, tank capacities, axle/wheel details, and mappings from existing
  Home Assistant entities to RV system groups; native recovery flows remain.
- Config-entry setup and unload lifecycle.
- Typed runtime data for new profiles, with support for existing name-only
  entries.
- RV and mapped-system devices, with mirrored sensors and binary sensors and
  action-forwarding switches, lights, and climate controls. Existing entries
  without mappings remain supported; entity configuration is editable through
  the management page and native options fallback.
- Independent house/chassis battery-bank devices (one each by default) and
  logical Inverter, Generator, and Shore Power devices, with declared
  read-only voltage/current/Enabled mappings, optional Warning/Problem and bank Charging,
  nominal bank specifications, and optional dashboard placement. No charging
  path, active supply, state of charge, or power-flow topology is inferred.
- Shore Power supports one or two AC lines, with optional V/A/Hz/W mappings
  per line and one shared cumulative kWh source. New configurations default
  to two lines; legacy single-line identities remain stable. Energy resets
  are owned by the underlying meter, with no HAVRV reset or trip counter.
  The overview stacks Line 1/Line 2 in separate columns and distinguishes
  combined Enabled/Energy readings below a divider. All electrical sources use
  compact label/value rows with inline missing-data ages.
- Individually placed, collision-aware electrical readout boxes with colors
  from explicit Warning/Problem/Enabled mappings and distinct unavailable status,
  plus high-contrast equipment graphics with separate identity badges on the
  coach and an external shore plug. Vertical readouts use longitudinal space
  before outward columns. Tank and electrical labels show last-observed
  valid-report ages for missing mapped channels, explicitly unknown when the
  current card has not observed a valid timestamp; this is not Recorder history.
- Single-line tire rows with thin one-hour Recorder pressure sparklines,
  a presentation-only 1.25 psi deadband and 3 psi stepped vertical spans
  (equivalent across display units), leaving readings and advisory inputs intact,
  explicit unavailable gaps, optional mapped Last received timestamp ages,
  and explicitly labeled, muted Last pressure/temperature values. Historical
  value/unit/source/time metadata survives reloads/restarts without making
  unavailable readings current or healthy. Invalid reception timestamps remain
  unknown; history errors are surfaced without hiding passthrough values.
- Editable dimensions, tank capacities, and tank/tire limits exposed as number
  entities in Configuration on the main RV device, with other profile values
  exposed as read-only diagnostic sensors. Settings persist in the same
  profile/options as the forms and reload the entry when changed.
- Explicit optional mappings for fresh-, gray-, and black-water tank levels
  create individual tank devices and expose configured capacities on those
  devices, plus percentage, optional direction-aware threshold status, and
  last-filled/last-emptied history sensors. Fuel-level monitoring uses the
  separate Fuel device without water-tank fill/empty tracking.
- Tank lifecycle reconciliation removes obsolete HAVRV tank sensors and empty
  devices when capacity and source are both cleared, including old leftovers
  on setup. Capacity-only/source-only tanks remain supported, and unavailable
  sources do not remove configured tanks.
- Tire battery mappings accept numeric levels or boolean sources in
  the same selector, with read-only on/off mirrors. Battery/problem-class binary
  sensors use on=problem/off=OK; other boolean sources retain on=OK/off=problem.
  The dashboard recognizes both mirror states as valid data.
  Boolean sources bypass percentage thresholds; unavailable sources
  remain unknown and fail data-presence checks.
- An Operations device with a restorable operation-mode selector. The mode
  gates stationary tire learning without changing existing problem detection.
  Optional event-driven GPS tracker, altitude, detected speed and direction
  mappings share Operations, with stable identities, profile units, native
  options recovery, invalid-source handling and redacted travel configuration.
  Direction is source-provided degrees, never calculated motion.
- Per-tire persistent reference pressure/temperature controls, adjusted target
  and signed deviation sensors and a recalibration button. Bounded Recorder
  bootstrap and incremental stationary statistics learn a temperature-only
  coefficient with a separate drift term, explicit physical prior and diagnostic
  fit/motion/rejection outcomes. Parked Operations mode, optional mapped GPS
  movement veto and a 60-minute cooldown gate learning. Freshness uses an
  explicitly mapped per-tire reception timestamp or individual numerical
  reports, with live availability reasons covered by tests/test_tire_calibration.py.
  These checks remain separate from passthrough and existing alarms.
- Optional Engine, Transmission and Fuel virtual devices with independent
  management sections, numeric/helper/template and textual gear sources,
  profile-unit readings, configurable freshness and optional low/high
  warning/problem limits. Overview-first instruments keep live values,
  display-only dials, thin one-hour Recorder trends and last-observed ages
  together; Load/Pedal segments flank RPM, engine temperatures form a separate
  compact cluster, each transmission gear appears once, and Fuel includes its
  mapped reported average. Secondary readings expand on demand without hiding
  their warnings.
  Missing readings stay
  unavailable and separate from known violations; no manufacturer safety
  limits, source identity or drive readiness is inferred.
  Fresh RPM supplies an engine-running enum; valid fuel percentage and a
  configured fuel capacity supply estimated remaining volume. Calculated live
  economy, run durations and range estimates remain deferred.
- Optional cumulative distance/fuel/engine-hour sources on Chassis, with
  stable profile-unit totals and Latest/5m/1h/8h/1d/7d/30d changes, fuel per
  engine hour and economy. Bounded private history survives sparse
  ignition-off reports, reloads and restarts; reset/remapping affects only
  dependent history. The compact tablet driver panel exposes totals for
  distance/hours and four metric rows with gap-aware eight-hour trends,
  explicitly historical ages and partial spans, without inferring
  instantaneous rates, missing-data zeroes or safety assessments.
  A shared card/strategy inspection-mode option adds 1d/7d/30d columns and
  engine hours per period while preserving the compact driving default.
- An always-present Tow device with restorable runtime towing, car/trailer and
  weight controls. The dashboard draws the selected outline only while towing
  is on; profile-unit weight conversion is independent of configuration writes.
  No towing ratings, readiness checks or load safety calculations are inferred.
- A separate driven-profile dashboard card with rolling 1h/8h/1d ranges and
  manually started/stopped saved trips. Local measured history supplies
  elevation, fuel, economy/grade and sampled-GPS/odometer comparisons with
  profile units and explicit gaps. GPS polylines and altitude-adjusted distances
  are estimates, not exact road reconstruction or causal fuel assessments.
  Existing compact chassis presentation remains independent.
- Python 3.14.2 / Home Assistant Core 2026.10.0 target.
- Ruff, pytest, a 96% integration coverage threshold, and CI validation.
- End-user setup and project-status documentation.
- Dashboard card/strategy registration recovery after frontend registry
  replacement, with a bounded startup fallback and Node regression tests.

These foundations do not mean all Bronze rules are complete. Mapping is
currently user-selected and limited to sensors, numbers, input-number helpers, binary sensors, switches,
lights, climate entities, and optional GPS device trackers; automatic discovery,
alerts, and triggers are not implemented.

Profile setup currently excludes vehicle weight ratings, tire size/load-range
and inflation details, wheelbase/tow rating, and powertrain, generator ratings,
electrical-service ratings, and propane data. These remain potential future profile
fields and are not used in calculations or alerts.

## Quality-scale audit and CI

The current Home Assistant [checklist](https://developers.home-assistant.io/docs/core/integration-quality-scale/checklist/)
contains 54 rules across Bronze, Silver, Gold, and Platinum. Each rule is
tracked in `custom_components/havrv/quality_scale.yaml` as `done`, `exempt`,
or `todo`, with a rationale and, for completed rules, repository evidence.
`scripts/quality_scale_audit.py` verifies that every official rule is present,
rejects unknown rules and invalid statuses, checks evidence paths, and writes
the status of every rule and cumulative tier readiness to the GitHub Actions
step summary. Rules requiring product, runtime, or documentation judgment are
explicitly assessed in the checklist; they are not inferred from a generic
static-analysis result. A `todo` means the criterion is not met. `exempt` must
include the reason it does not apply.

CI also independently runs the complete pytest suite, enforces at least 96%
coverage across the integration and 100% config-flow coverage, and runs Ruff
lint and formatting, HACS validation, and Home Assistant integration
validation. The latter is hassfest-based, but Home Assistant's own
`quality_scale.yaml` tier validator only runs for integrations in Home
Assistant Core, so it does not audit a standalone custom integration like
HAVRV. The local auditor fills that checklist-tracking gap; it does not award a
tier. A successful audit job means all rules are assessed and the other
automated checks passed, while the summary clearly shows which criteria remain
unmet and whether each cumulative tier's checklist is ready.

## Implementation gates

### Bronze

Complete and test the full config flow, uniqueness, runtime data, setup and
unload behavior, entity identity/naming conventions, dependency transparency,
and any applicable service/entity lifecycle rules. Document installation,
configuration, removal, actions, conditions, and triggers as those features
are introduced.

### Silver

Add appropriate offline/unavailable handling, rate-limited state-change
logging, reauthentication if credentials or external services are introduced,
complete configuration documentation, active ownership, and more than 95%
automated coverage across the integration.

### Gold

For this virtual integration, assess device discovery/update rules for
applicability rather than inventing a physical-device discovery mechanism.
Provide diagnostics, reconfiguration, repairs when user intervention is
needed, translated entity names/icons/exceptions, appropriate entity
categories and device classes, and detailed end-user docs with use cases and
automation examples. Add all applicable supported-function and dynamic-entity
behavior and test it.

The official rule names and current requirements are in the
[Home Assistant quality-scale checklist](https://developers.home-assistant.io/docs/core/integration-quality-scale/checklist/).
Update this document as rules become implemented or are formally determined
not applicable. Keep the rule catalog in `scripts/quality_scale_audit.py` in
sync with the linked official checklist when Home Assistant changes it.
