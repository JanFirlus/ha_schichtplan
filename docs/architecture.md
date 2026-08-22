# Architecture

This document records the non-obvious decisions behind the Shift Calendar
integration, so future changes don't accidentally reverse them.

## One config entry per person

Each person is a separate `ConfigEntry` (unique_id = slugified person
name), not one entry holding a list of persons. This is what makes
persons addable/editable/removable independently from
**Settings → Devices & Services**, gives each person their own device
(needed for the device-trigger picker in the Automation UI, see below),
and lets each person have an independent `DataUpdateCoordinator` and
update interval without one person's failing source affecting another's.

## A person doesn't need an ICS source

Adding a person only requires a name; the ICS source step accepts "Kein
Import (manueller Kalender)", which skips `initial_source` entirely. The
coordinator's `_async_update_data` treats zero ICS sources as trivially
successful (`any_success = not sources`) rather than short-circuiting
with an empty return, specifically so a manual-only person still runs
the rest of the pipeline — merging `store.manual_events`, diffing,
scheduling point-in-time triggers, firing `schedule_updated`. Manual
events (`models.ManualEvent`) are their own store list, not
`EventOverride`s, because an override always modifies an existing
ICS-sourced event; a manual event has no ICS event underneath it to
override. They get `source_id = "manual"` and merge into the same
`ShiftEvent` list an ICS import would produce, so calendar/sensors/card
can't tell the difference and every event/service that already existed
(`set_override`, overnight-shift default times, etc.) works on them
unmodified.

## Storage: config entry vs. `Store`

Identity/display settings (name, color, icon, timezone, active) live in
`entry.data`, since HA already persists and versions that, and the
options flow can update it via `async_update_entry`. Everything that
isn't natural "config" — ICS source list, per-event overrides, custom
shift types, and the last-successfully-parsed event cache — lives in a
`homeassistant.helpers.storage.Store` per entry (see `storage.py`). The
event cache is what lets a temporary source outage keep serving the last
good data instead of clearing entities (`DataUpdateCoordinator` already
keeps `self.data` on `UpdateFailed`; the `Store` cache additionally
survives a full HA restart).

## ICS parsing: `icalendar` + `recurring_ical_events`

Hand-rolling RRULE/EXDATE/RECURRENCE-ID expansion, VTIMEZONE handling and
DST correctness is a well-known source of subtle bugs. `ics_parser.py`
delegates parsing to `icalendar` and recurrence expansion to
`recurring_ical_events.of(...).between(...)`, which already handles the
tricky cases (folded lines, encodings, missing DTEND, all-day events,
changed instances of a recurring event). Our code stays focused on
mapping the result into `RawEvent` and tolerating a single malformed
`VEVENT` without failing the whole source.

## Shift detection is a separate, pure step

`shift_detection.py` has no Home Assistant or ICS dependency: it takes a
summary/description and a list of `ShiftTypeConfig` and returns the best
keyword match (longest keyword first, word-boundary aware so short codes
like `F`/`N` don't match inside unrelated words). This keeps it unit
testable in isolation and keeps the coordinator's job to orchestration
only (`coordinator.py` calls it once per parsed event).

## Overrides are keyed by `event_uid + recurrence_id`, never by list index

`EventOverride.key` = `f"{event_uid}|{recurrence_id or ''}"`. Since the
ICS source is re-fetched and re-parsed on every update, anything keyed
by position or by our own coordinator-wide `uid` (which embeds the
source id) would break the moment a person adds/removes a source or the
provider reorders events. The original event UID is the one thing a
well-behaved ICS provider guarantees to be stable.

## Automations: bus events + point-in-time scheduling, not polling

Every coordinator refresh fires `shift_calendar_schedule_updated` and, by
diffing the previous and new event maps, `shift_calendar_event_changed` /
`_deleted` for anything that changed since the last successful sync.
Start/end events (`shift_calendar_shift_started/_ended`,
`shift_calendar_event_started/_ended`) can't come from that diff, since
"a shift starts" is a point in time, not a state change detected at poll
time. Instead, after each refresh the coordinator cancels its previous
`async_track_point_in_time` listeners and schedules new ones for every
event start/end within a 14-day lookahead window
(`TRIGGER_LOOKAHEAD_DAYS`). This fires accurately regardless of the
polling interval.

## One HA device per person, for device triggers

`entity.py`'s `ShiftCalendarEntity` attaches every entity (calendar,
sensors) to one `DeviceInfo` keyed by `person_id`. `device_trigger.py`
uses that device to offer "Shift Calendar → shift started/ended →
[shift type]" as a native trigger in the Automation UI, by wrapping the
generic `homeassistant.components.homeassistant.triggers.event` platform
with the person/shift-type filter pre-filled — rather than reimplementing
event-trigger matching from scratch.

## A small authenticated REST view backs the Lovelace card

The built-in `/api/calendar/<entity>/events` endpoint only serializes
generic `CalendarEvent` fields (summary/start/end/description/location/
uid) — it drops shift-specific metadata. Rather than smuggling
`shift_id`/color/category into the description text and parsing it back
out in JavaScript, `http_views.py` registers two authenticated views
(`/api/shift_calendar/persons`, `/api/shift_calendar/{person_id}/events`)
that return the full structured `ShiftEvent` payload the card needs to
render colored, typed shift cells.

## The Lovelace card ships as plain JS; TypeScript source is the maintained mirror

`dist/shift-calendar-card.js` is a dependency-free native Web Component
(no Lit, no framework) so HACS can install it as a single static file
with zero build step. `src/shift-calendar-card.ts` is the typed source
of truth for future changes; `package.json`'s `build` script (esbuild)
regenerates `dist/shift-calendar-card.js` from it. Keep both in sync when
changing card behavior.

## The integration and the card are two separate HACS repository entries

HACS treats a repository as exactly one category per "Add custom
repository" entry — Integration, or Plugin (Dashboard) — it doesn't
auto-detect and install both from a single add, even though this repo's
`custom_components/shift_calendar/` and `dist/shift-calendar-card.js`
happily coexist. The card file therefore lives in `dist/` (checked by
HACS's Plugin file resolution before the repo root) rather than `www/`,
which HACS never scans at all — installing via HACS Integration alone
silently skips the card. To get both, the same repository URL is added
twice in HACS: once as **Integration**, once as **Dashboard**. See the
[README](../README.md#installation) for the exact steps.

## Security posture

- ICS URLs are never logged in full; `ICSSourceConfig.redacted_value`
  strips userinfo, query string and path before anything gets logged or
  surfaced in diagnostics.
- There is deliberately no "skip SSL verification" option anywhere in the
  config/options flow — `async_get_clientsession(hass)` always uses HA's
  verifying client session.
- `diagnostics.py` never returns `username`/`password`/raw `url`, only
  `redacted_value`.

## Forward-compatibility choices

- `ICSSourceConfig.source_type` is a string ("file" | "url" today) rather
  than a closed enum, so a future "caldav"/"rest" source type is an
  additive change to `coordinator._async_fetch_source`, not a schema
  migration.
- A person can already have >1 `ICSSourceConfig` (shift plan + vacation +
  on-call calendars merging into one calendar entity) — the config flow
  UI only guides you through adding one source at a time, but the model
  and coordinator never assumed exactly one.
- `ShiftEvent`/`ShiftTypeConfig` carry a `category` field
  (work/absence/free/other) specifically so future statistics (worked
  days, overtime, vacation balances) can aggregate without re-deriving
  category from keywords again.
