# Troubleshooting

HAVRV mirrors selected Home Assistant entities; start by checking each source
entity in Home Assistant. If the source itself is missing, unavailable, or
incorrect, resolve that with the integration that provides it.

## The management gear page is missing or cannot save

Restart Home Assistant after updating HAVRV and refresh the browser. The page
requires an administrator account and a normally loaded HAVRV entry; it is not
a sidebar panel. Open it from the intended profile's gear so the entry ID is
selected correctly. Disabled/error entries retain Home Assistant's native
recovery actions.

Changes in all sections remain drafts until **Apply changes** and confirmation.
Validation failures keep the draft and link to the affected section. If saved
configuration changed elsewhere, an older draft is rejected; inspect the edits,
then explicitly reload the saved configuration before trying again.

If the connection drops during Apply, re-read the saved profile before retrying:
the write may have completed. If configuration is saved but reload fails, retry
the integration reload rather than blindly applying again. The native
**Reconfigure** action and options flow are recovery alternatives. Do not run
them expecting to share an unsaved panel draft.
If the page reports that Home Assistant must restart, restart Home Assistant;
an acknowledged retry alone does not mean the entry loaded successfully.

## The tow vehicle is missing from the dashboard

Open the always-present **Tow** device in **Settings → Devices & services →
HAVRV** and turn **Towing** on. Choose Car or Trailer under **Type**, and ensure
the card/strategy's **Show tow vehicle** (`show_tow`) option is not false.
Off, unknown or unavailable towing status draws nothing; an unavailable Type
also cannot select an outline. Weight can remain unknown without hiding the
outline. Refresh the browser after updating HAVRV if the new toggle is absent.

Tow values are runtime entity controls, not fields on the management page.
They restore after normal restarts/reloads without applying profile changes.
Turning Towing off retains the selected type and weight. The switch only
records towing status; it does not operate a hitch or certify readiness.

## A mapped entity is missing

Open HAVRV's gear page, choose **System mappings** and check that the intended entity is selected in the
correct system group. System mappings accept sensors, numbers, input-number helpers, binary sensors,
switches, lights, and climate entities. HAVRV does not discover hardware or
infer mappings from entity names.

## A HAVRV entity is unavailable

Check the original entity in Home Assistant. A missing, `unknown`, or
`unavailable` source makes its HAVRV mirror unavailable until the source
returns a usable state.

## Engine, Transmission or Fuel readings, limits or trends are missing

Check that the intended source is selected on its management page and the
profile-wide draft was applied. No mappings means no corresponding virtual
object. Numeric sources require finite values and compatible declared units;
gear strings require sensor sources. An implausible fuel percentage, such as
118%, is invalid rather than silently clipped to 100%.

Check the object's configured maximum age (default 60 seconds). Source
observation timestamps, when provided, take precedence over HA report receipt:
replayed or old readings are not automatically fresh. Correct the source
integration's timestamp/reporting issue rather than substituting a current
timestamp for a stale reading. An unavailable reading is not proof that the
vehicle is stopped, nor a threshold violation.

Engine running requires usable fresh RPM. Remaining fuel volume requires both
a valid fuel percentage and a configured fuel capacity. Last-valid observation
retention is runtime-only, not restored by HAVRV. Recorder retains recorded
history independently.

Blank limits mean disabled checks. Low/high comparisons use profile units,
not a source's original units or an entity-specific display override. Check
the ordering of warning and problem limits; equality is within the limit.
Limits are advisory and need appropriate specifications, not minima/maxima
copied from a captured run.

For missing readout boxes, check **show_engine**, **show_transmission**, and
**show_fuel** and ensure the HAVRV entities are not hidden. For absent trends,
include those HAVRV sensors in Recorder and allow at least two connected samples
within the last hour. Gaps, remapping and history request errors are not
zero-valued readings. The last-observed age is independent of Recorder history.

## Chassis counters or fuel derivations are missing

Check **Chassis** on the management page (or the native options recovery form).
Select cumulative readings with declared distance, volume or duration units.
Sensors, numbers, input numbers and template-backed numeric sources are
supported; unitless, negative, nonfinite, missing and unavailable values do not
become zeroes. Remaining fuel or tank percentage is not consumed fuel.
Selecting HAVRV's own chassis output as an input is rejected at runtime to
avoid recursive readings.

A change needs two observed endpoints. Fuel per engine hour also needs a
positive engine-hours increment; coarse or infrequent engine-time readings may
temporarily make that ratio unavailable. Metric economy needs positive
distance; customary mpg needs positive consumed fuel. Latest ratios wait for
all required inputs to report again. This is sampled history, not inferred
instantaneous engine data.

Ignition-off gaps are expected: source totals go unavailable, while historical
results and separately labeled last totals can remain visible with their age.
Short windows eventually have no endpoint pair; longer windows may still
work. Reconnect the original source rather than clearing the mapping to
preserve history. Detected decreases, clearing/remapping, or a warning about
corrupt saved chassis history restart the affected baseline. History predating
HAVRV configuration or a hidden reset cannot be recovered.

For a missing compact panel, ensure `show_chassis` is not false, refresh the
frontend after updating, and confirm at least one mapped counter's HAVRV
entities are not hidden. The longer-window sensors remain on the Chassis
device rather than filling the driver dashboard with analysis sections.

## A control has no effect

Confirm that the selected source entity is available and can be controlled
directly in Home Assistant. HAVRV forwards the corresponding standard domain
service call; it does not override source permissions or capabilities.

## A power reading or Charging status is missing

Open **Power** on the management page and confirm the mapping for the correct
independent bank/device. The same settings remain in the native options fallback.
Only declared live mappings create entities. Numeric sources must have a
finite value and a compatible voltage/current unit; unitless helpers are
interpreted as V/A. Enabled, Charging, Warning, and Problem must report `on` or `off`.
Charging is not inferred from a negative/positive current, an enabled inverter,
shore power, a running generator, or a running engine.

Power statuses are read-only even if their source is a switch. Use the source
integration's controls directly when needed; HAVRV does not start/stop a
generator or operate battery disconnects through these entities.

For missing shore-line readings, check **Shore power line count** and select
two lines before mapping Line 2. Existing voltage/current mappings are Line 1;
new shore configurations default to two lines, but older configurations retain
one until expanded. Frequency, watts and shared energy require their own
numeric sources with compatible Hz, W and kWh units, respectively (or unitless
helpers interpreted in those units). Negative energy is unavailable. HAVRV
does not calculate missing watts/energy or connect directly to Hughes Watchdog.
Reset energy through the underlying meter/integration; its next energy reading
will be mirrored by HAVRV. There is no HAVRV energy-reset button or trip counter.

If a source section exists but its overview box is missing, choose a
placement instead of **Not shown**, and ensure `show_power` is not `false`.
Shore Power supports only left/right outside the RV. Colocated devices have
separate boxes beside the selected region, packed to avoid overlap. Reducing bank counts
removes the highest-numbered banks and their saved mappings; increasing
the count again does not restore removed configurations.

For yellow/red electrical boxes, check the explicit **Warning**/**Problem**
sources in **Power** on the management page (or the native options fallback).
Problem takes precedence over Warning, then Enabled.
If a box is dashed with a hollow dot and **No status data** tooltip, check Enabled and any mapped
alert sources for missing/unknown/unavailable states. An unavailable mapped
alert is not assumed off. Unmapped optional alerts do not require data.
Charging and current sign do not set electrical warning/problem colors.
Electrical boxes use the same subtle tints and font scale as tire labels,
not solid status-colored tiles. Hover/focus the dot for its status label.
Equipment graphics additionally use green for Enabled on, like tire shapes;
the normal-on box indicator is green too. Each placed source has its own
graphic and box; neither charging nor current direction changes its color.
Enabled is shown by color and the status dot on bank, inverter and generator
boxes. Shore Power also shows its own Enabled reading in **Combined**,
independently of the box's warning/problem color. Matching equipment tags
replace callout lines, and the single legend covers all devices.

## A tank reading, percentage, or status is missing

Check the tank's source selection in **Tanks** and verify that the source
reports a usable level. Volume sources require a compatible capacity to derive
**Percentage**; percentage sources do not. **Status** uses the configured
warning/problem pair or advisory defaults. Tank types are
selected explicitly; HAVRV does not identify them from entity names.

## A cleared tank still appears

Clear both the tank's capacity and its level source in **Tanks**, then apply
changes. Either field keeps a tank defined; warning/problem thresholds do not.
In 0.4.2 and later, setup/reload removes obsolete HAVRV tank sensors and empty
devices, including leftovers from older versions. After upgrading, restart Home
Assistant and refresh the browser. An unavailable source is not a removed tank.

Source entities are never deleted. A tank device with unrelated entities or
another config entry is retained, but does not appear as a tank when it has no
HAVRV tank sensors. Removal may require updating automations referencing the
removed HAVRV entities/device; re-adding may require restoring customizations.
Manually authored dashboard cards with explicit entity IDs must be edited
manually. Recorder history is not explicitly purged.

## Driven profile analysis is empty or incomplete

Configure a valid GPS location under **Operations**. Altitude and Chassis
distance/fuel channels are optional, but their corresponding charts need
valid mappings and compatible units. Fuel must be a cumulative consumed-fuel
counter, not remaining fuel, a percentage, or an instantaneous burn rate.
The new widget is separate from the compact driver panel; hiding
`show_chassis` does not hide it, while `show_driven_profile: false` removes
its section from generated dashboards.

History starts with HAVRV's collection, not old Recorder observations.
A newly configured source or very short trip may not have enough measured
endpoints for ratios or grade. Missing GPS, stale/missing sources, resets,
remapping and collection limits can produce gaps or partial coverage. Do not
interpret missing values as no fuel use or an exact flat/straight road.
GPS/odometer differences are expected with sparse fixes and measurement error;
altitude change alone does not explain the difference.

Start/stop needs an administrator; reading history requires access to all
configured travel sources. A failed WebSocket read is displayed as an error,
not an empty successful trip. After a failed start/stop, select **Refresh** to
check whether the operation persisted before trying again. Reload the browser
after upgrading if the separate card is not registered.

## An Operations travel reading is missing or unavailable

Open **Operations** in the management panel (or native Configure/options)
and verify the channel is mapped. Unmapped channels intentionally have no
HAVRV entity. A location source must be a `device_tracker` with a complete
finite latitude/longitude pair within valid coordinate ranges; a home/away
state alone is insufficient. HAVRV uses HA's GPS/zone handling, so its zone
text need not match a source's custom state.

Altitude and speed need finite numeric values and declared compatible units,
not just an entity name or device class. Direction requires unit `°` and
0 ≤ value < 360; textual north/east, radians and 360 are not accepted.
Negative altitude is valid; negative speed is not. Correct the original source
or a template in `sensor`/`number`/`input_number`; do not enter a fake default.
Do not map a HAVRV output back to itself: self-mapped travel channels remain
unavailable rather than subscribing to their own state changes.
Updates recover automatically when the source becomes valid.
If units differ, check the RV profile and then any explicit per-entity unit
override in HA. Remap or clear the source and apply/reload if necessary.
Clearing removes the HAVRV entity, not its source or existing Recorder history.
Diagnostics intentionally omit travel readings and redact source selections.

## The operation mode is unknown

HAVRV does not detect or default the operation mode. Choose a mode on the
**Operations** device or with the `select.select_option` action. The last
selection is restored after a restart; it is lost if the RV profile is removed.

## A tire reading or problem state is missing

Check the per-tire pressure, temperature, and battery source selections and
confirm those sources are available. Pressure and temperature comparisons
require recognized units when a source supplies a unit. Check that configured
limits are appropriate for the vehicle and the profile's selected measurement
system.

Boolean tire batteries with domain `binary_sensor` and device class `battery`
or `problem` report on for a problem and off for OK, matching Home Assistant's
low-battery alarm convention. Other binary sensors, input booleans and switches
report on for OK and off for a problem. Check the source's actual device class,
not its name or MQTT topic. Existing alarm-class templates previously inverted
to report on for healthy must be corrected or replaced by the original alarm
source. The raw battery mirror preserves on/off; use **Battery problem** for
the interpreted health state. Both valid boolean states count as present data
on the dashboard and do not produce a missing-data clock badge.
The percentage threshold applies only to
numeric sources. Unknown, unavailable, missing, or invalid boolean readings
do not count as data present and keep the overall tire problem on.

Pressure-trend predictors can report unknown when the source is unavailable or
they do not yet have enough history. Their history is held in memory, so it
starts over after a Home Assistant restart or integration reload. Slow-loss
prediction also requires a temperature source.

## A temperature-adjusted target is unavailable or still using the prior

Set both **Reference pressure** and **Reference temperature** on that tire's
device. They are desired inflation inputs, not automatically captured values
or axle alarm limits. The adjusted target needs valid mapped temperature;
deviation also needs valid pressure. If **Last received** is mapped for that
tire, it must be a valid timezone-aware timestamp no older than 15 minutes,
not in the future, and confirm a packet carrying both channels. Unchanged
numerical values remain usable while this per-tire clock advances. Do not map
a receiver-wide heartbeat. Without a reception mapping, each numerical report
must be at most 15 minutes old, and pressure/temperature report times must be
within 2 minutes. Check source units, the profile units and any HA entity unit
overrides. Source passthrough may remain available when a derived reading is too
stale or unpaired.

Download HAVRV integration diagnostics and inspect `tire_calibration`.
Each tire's `freshness_basis` identifies `last_received` versus `source_report`;
`availability.target` and `availability.deviation` explain the live result.
The sensor's `availability_reason` attribute remains visible while unavailable:
`reference_inputs_missing`, `pressure_source_unavailable_or_nonnumeric`,
`temperature_reception_timestamp_missing_or_invalid`,
`pressure_observation_stale_or_future`, and `source_timestamp_skew` identify
different failures, not learning readiness. A stopped clock must be fixed at
the source, not bypassed by repeatedly recalibrating.
`stationary_reason` explains mode/GPS/cooldown exclusions. Choose Storage or
a Campsite mode and allow 60 minutes after movement/startup; Driving, Maintenance
and unknown mode never train. A mapped GPS must remain valid, fresh and accurate
to within 100 metres; no GPS mapping uses the explicit parked mode instead.
GPS movement always vetoes parked mode. Do not select parked mode during travel.

`fit_reason`, sample counts, spread and partial R² explain why the prior is
still used. Several natural warming/cooling observations may be needed:
temperature tracking time almost linearly cannot reliably be separated from
slow pressure loss. The prior is intentional, not a learned-zero coefficient.
Recorder must contain the selected numerical sources, any mapped per-tire
reception timestamp, Operations mode and mapped GPS
to seed a fit; exclusions, short retention or sparse unchanged reports can
prevent historical training. The system can learn from future live reports
without Recorder. `recorder_query_failed` is logged and is not empty success.
Low temperature spread can legitimately retain the physical prior even after
freshness is corrected. Small numerical steps can reflect quantized upstream
pressure or temperature: deviation is always actual minus adjusted target,
not a smoothed pressure estimate.

The tire's recalibrate button preserves desired inputs and rebuilds only its
fit from eligible history. It can legitimately obtain the same coefficient.
Inspect `last_recalibration` for the outcome; absent/failed history leaves the
prior plus future live learning. A storage restore error makes these new
entities unavailable and prevents overwriting the damaged private calibration
store; restore a valid Home Assistant backup or remove/recreate the profile
after recording its configuration. Original TPMS sources are untouched.

## An All Tire Monitor comparison is unavailable

Spreads need at least two usable comparable readings; outlier analysis needs
at least two usable readings with three prior readings per tire in the
preceding 12 hours. Outlier history is held in memory and resets after a Home
Assistant restart or integration reload. Check source availability, numeric
values, and units. Axle pressure is compared by axle; dual-wheel temperature
is split into inner and outer comparisons. Separate all-tire groups compare
every configured tire.

## A profile value is incorrect

Edit dimensions and capacities in **Configuration** on the main RV device.
Other saved profile values appear read-only in **Diagnostics**; use the config
entry's gear page, **RV profile**, or native **Reconfigure** to update those
vehicle details.
The profile name cannot be changed there; remove and recreate the profile if
it needs a new name. Existing mappings are not changed by reconfiguration.

Profile dimensions and capacities are specifications entered by the user.
Confirm their values and selected unit system against a reliable source, such
as coach documentation or vehicle labels. Home Assistant may display
measurements using explicit per-entity unit overrides; HAVRV's default for
these configuration inputs is the profile's selected unit system.

## A configuration limit cannot be saved

Configuration edits use the same validation as the options form. Tank
warning/problem levels must have the correct ordering for their tank type;
pressure high must exceed low. Move the bounding limit first when changing
both. Percentages must be from 0 to 100, dimensions/capacities positive, and
pressure/high-temperature limits non-negative. Invalid edits show an error and
do not change saved settings. An `unknown` pressure or temperature limit is
not active; its `suggested_default` attribute is a form suggestion, not an
active safety limit.

After upgrading, main-RV dimension and fuel-capacity entities change from
`sensor` to `number`. Update any dashboard or automation references to those
old IDs. Water-tank capacity sensors and read-only profile sensor IDs remain.

## The RV card or dashboard is missing or wrong

- HAVRV 0.5.7 rechecks card and strategy registration after Home Assistant's
  frontend becomes ready, with one delayed fallback. This mitigates a startup
  race where Home Assistant replaces its custom-element registry after the
  HAVRV module loads, causing "Custom element doesn't exist: havrv-rv-card".
  It does not repair failed downloads or incompatible browser engines.
  If Companion fails while a browser works, update Android System WebView and
  Companion, compare the same server URL, and inspect WebView console/network
  errors if the issue persists after upgrading HAVRV and restarting.
- If **HAVRV RV overview** is not offered when adding a card, or a dashboard
  shows "Custom element doesn't exist", restart Home Assistant after installing
  or updating HAVRV. Then refresh the browser, clearing its cache if needed.
  On the companion app, use **Settings → Companion app → Debugging → Reset
  frontend cache**.
- If the card reports that no RV profile was found, add a HAVRV profile, or set
  `device_id` to a HAVRV device.
- If an axle or wheel is missing, check the axle layout and wheel
  configuration in the RV profile. If a tank is missing, configure a capacity
  or source entity for it. Also check `show_tires`/`show_tanks` on the card or
  strategy; they default to `true`, but explicit `false` intentionally hides
  those groups and their generated sections.
- A gray wheel or tank has no pressure or percentage reading. Check its source
  entity, as described in the sections above.
- Tire rows show **Last** before retained numbers and **Offline** (or **Temp
  offline**) with an age on the same line. The underlying sensor remains
  unavailable; these are not live readings. Map each tire's **Last received**
  timestamp sensor to use actual reception time. **?** means unknown, not a
  new outage. Check that the source value is a timezone-aware ISO timestamp,
  not relative text or a numeric age, and is not in the future. Without that
  optional mapping the age describes missing channels' last valid samples.
- If a pressure sparkline is absent, confirm History/Recorder is enabled and
  the HAVRV pressure entity is recorded. It needs two connected valid samples
  within the preceding hour; without Recorder backfill, it can only show reports
  observed while the card is open. Old readings, excluded history and unavailable
  gaps do not produce a fabricated trend. History request failures appear
  explicitly below the drawing; live and retained numbers remain visible.
- A flat pressure sparkline is expected for changes of 1.25 psi or less from
  the last meaningful plotted value. Its scale starts at 3 psi and expands in
  3 psi steps (equivalent in other units). Hover for recorded range and scale;
  open the pressure entity history for unfiltered fluctuations. This display
  filtering does not change numeric readings or pressure problem checks.
- For tanks/electrical readings, the small **clock + age** reports a valid report previously observed by this
  card; hover for the full **Last data** tooltip. **Clock + ?** (**Last data unknown**
  in the tooltip) means at least one missing channel has no cached
  valid timestamp, often because the page opened after the outage or was
  refreshed. It does not mean the outage just began. These ages do not query
  Recorder history; use the source entity's History for earlier reports.
- Vertical electrical readouts now use free slots along the coach, rather than
  always pushing Shore into a second outside column. Very crowded layouts or
  unusually long readings can still widen the drawing and require scrolling.

### The power toggle or placed electrical devices are missing

The current card editor includes toggles for tow vehicle, tires, tanks, placed
power sources, coach information, mapped system sections, header and legend. If these are
missing (for example, only header and legend appear), the browser
is running an older dashboard module, even if backend power configuration works.

Update the integration and restart Home Assistant, then reload the browser or
reset the companion app's frontend cache. In **Settings → Dashboards →
Resources** (advanced mode), remove any old manually added HAVRV JavaScript
resource such as `/local/havrv-dashboard.js` or a HACS frontend copy. HAVRV
automatically loads its bundled card; an older manual resource can register
the card first and prevent the updated implementation from taking effect.
Deleting a resource does not delete your dashboard YAML or RV configuration.

The integration's module URL includes a content revision so frontend-only
updates invalidate cached code even when the integration version is unchanged.
The repository-root JavaScript is a compatibility loader, not a second card.

With the current editor visible, confirm `show_power: true`, the selected
RV's device ID, and each device's saved **Dashboard placement**. Complete all
power edits with **Apply changes** (or complete every screen in the native
options fallback). Colocated devices retain separate
nonoverlapping readout boxes; **Not shown** omits a source from the
overview, not its generated device section.

Crowded drawings now keep readable dimensions and scroll inside the card rather
than shrink without limit. Scroll horizontally or vertically to see all visible
readouts, or use a wider section. `layout: auto` changes orientation with the
card width; `horizontal`/`vertical` pin it. See the
[layout presets and visibility options](DASHBOARD.md#reuse-driving-and-parked-layouts).

## You need to change or remove a source mapping

Open the integration entry's **gear button**, edit **System mappings**,
**Tanks**, **Tires**, or **Power**, then **Apply changes**. The native options
flow remains a recovery alternative. Removing the HAVRV config entry removes
HAVRV's devices and exposed entities, but does not remove source entities or
their integrations.

For configuration steps, see [Set up HAVRV](SETUP.md). For details about
entity behavior and thresholds, see [Features and behavior](FEATURES.md).
