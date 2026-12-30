# Shift2Family ICS for Home Assistant

Import shift schedules from ICS/iCalendar files or URLs into Home
Assistant — one calendar per person, automatic shift-type detection,
native HA events for automations, and a configurable Lovelace week-view
card.

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

> **Shift2Family app:** plan shifts on your iPhone and send them to Home
> Assistant without an ICS file. The app is **currently in testing** and not yet
> in the App Store. It uses its own integration,
> [Shift2Family](https://github.com/JanFirlus/ha-shift2family); both can run side by side, and the
> [Shift2Family card](https://github.com/JanFirlus/ha-schichtplan-card) shows both.

The integration was called "Shift Calendar" up to version 1.1.0. Its domain
`shift_calendar`, services, events and entity IDs are unchanged.

## Features

- **Multiple persons**, each independently configured, updated and
  removable via the HA UI (no YAML required).
- **ICS import** from a local file or an HTTP(S) URL, using the
  `icalendar` + `recurring_ical_events` libraries for robust RRULE,
  EXDATE, RECURRENCE-ID, VTIMEZONE, DST and all-day event handling.
- **Configurable shift-type detection** from event text (`Frühschicht`,
  `Früh`, `F`, ...), with built-in defaults for early/late/night/on-call/
  homeoffice/vacation/sick/off shifts, extensible via the options flow.
- **One `calendar.*` entity per person** with full native HA calendar
  support (month/week/day views, `calendar.get_events`, ...).
- **Sensors** per person: current shift, next shift, next shift start,
  shift type, and work days this week.
- **HA bus events** for automations: shift started/ended, calendar event
  started/ended/changed/deleted, schedule updated — filterable by person
  and shift type, including native **device triggers** in the Automation
  UI.
- **Manual overrides**: rename an event, reassign its shift type, change
  times/color/icon, or ignore it — survives the next ICS re-import,
  keyed by the event's stable UID (+ recurrence id).
- **Diagnostics** and **Home Assistant Storage**-backed persistence (no
  ad-hoc JSON files in `config/`).
- **A Lovelace card** (`shift2family-card`) showing a colored week grid
  of every configured person's shifts, installable via HACS — ships from
  the companion [ha-schichtplan-card](https://github.com/JanFirlus/ha-schichtplan-card)
  repository (see below).

## Installation

### Home Assistant 2026.11 or later: Marketplace

HACS is built into Home Assistant as the **Marketplace** since 2026.11.

[![Open in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=JanFirlus&repository=ha_schichtplan&category=integration)

Or open **Settings › Marketplace › Add from link** and enter
`https://github.com/JanFirlus/ha_schichtplan`. Home Assistant asks for a
GitHub connection the first time. Then install **Shift2Family ICS** and restart Home Assistant
if it asks for it.

### Home Assistant 2026.10 or earlier: HACS

HACS → ⋮ → Custom repositories → add `https://github.com/JanFirlus/ha_schichtplan`
as type **Integration**, then install **Shift2Family ICS** and restart Home Assistant
if it asks for it.

### The card

The [Shift2Family card](https://github.com/JanFirlus/ha-schichtplan-card#installation)
is a repository of its own, because each repository can only hold one type.

### Manual

1. Copy `custom_components/shift_calendar/` into your HA `config/custom_components/`.
2. For the card, follow the manual install steps in the
   [ha-schichtplan-card README](https://github.com/JanFirlus/ha-schichtplan-card#manual).
3. Restart Home Assistant.

## Configuration

**Settings → Devices & Services → Add Integration → Shift2Family ICS.**

The setup leads through three steps:

1. **Person:** name and color. The name also gives the stable person ID (slug).
2. **Source:** choose where the schedule comes from. Only the fields that source
   needs are shown.

   | Source | Use it for |
   |---|---|
   | Calendar link | A subscription link (`https://` or `webcal://`), optionally with login. Refreshed regularly. |
   | Upload an ICS file | A one-time `.ics` export, replaceable later. |
   | Paste text | Apps that only share the schedule as text, see below. |
   | File on the server | A path Home Assistant can read, e.g. `/config/plan.ics`. Refreshed regularly. |
   | No import | An empty calendar for shifts you enter yourself, see "Manual events". |

3. **Check:** the schedule is loaded once and summarized: number of entries,
   period, recognized shifts and titles that match no shift type. Nothing is
   saved until you confirm; you can go back and choose another source.

If a source cannot be used, the dialog says why (not reachable, login refused,
web page instead of a calendar, no month line in the text, ...).

Open a person's **Configure** dialog afterwards to add further sources (e.g. a
vacation calendar, merged into the same calendar entity), upload or paste the
next schedule, enter shifts by hand, add shift types or change the basic
settings. The menu only lists what applies to that person, and every change is
visible immediately.

### Uploading an ICS file

The file's content is stored in Home Assistant's Storage alongside the rest of
the person's data, not on disk. For the next roster choose **Configure › Upload
new schedule**: it replaces the old content. A file that cannot be read is
rejected and leaves the current schedule untouched.

### Pasting a text schedule

Some shift-planning apps only offer a plain-text/WhatsApp-style share
function, not an ICS export — for example the Android/iOS app
**Arbeitsschicht Kalender**, whose share output looks like this:

```
Oktober 2026

1 (DON): Urlaub
2 (FRE): Urlaub
3 (SAM): Urlaub
...
31 (SAM): Freizeit

Erstellt mit ARBEITSSCHICHT KALENDER
...
```

Choosing **Paste text** as the source lets you paste that
text directly — no ICS file needed. Each `<day> (<weekday>): <shift>`
line becomes one all-day entry for that calendar day; the month/year
header line (`Oktober 2026`) determines the month, and unrelated lines
(app branding, store links, blank lines) are ignored. Pasting several
month blocks at once (each with its own header line) works too. The
pasted text is stored in Home Assistant's Storage, same as an uploaded
file — not on disk.

If a day has both a shift and an unrelated appointment, separate them
with `/` and each side becomes its own event instead of being merged
into one entry:

```
4 (FRE): Vormittag / PA Treffen ab 14.30 Uhr
```

produces two separate all-day events on that day — `Vormittag` and
`PA Treffen ab 14.30 Uhr`. The appointment text is kept as-is (no time
is parsed out of it into a timed event); use an override
(`shift_calendar.set_override`) afterwards if it needs a precise
start/end time.

For the next month's export choose **Configure › Paste new schedule text**.

### Manual events (no ICS import)

A person's calendar isn't required to come from an ICS source at all —
entries can be added directly, either through **Configure ›
Enter a shift or event** or via service call:

```yaml
action: shift_calendar.add_manual_event
data:
  person_id: jan
  summary: Frühschicht
  shift_id: early
  start: "2026-08-24T06:00:00+02:00"
  end: "2026-08-24T14:00:00+02:00"
response_variable: result   # result.event_id, for shift_calendar.remove_manual_event later
```

Manual events behave exactly like imported ones — they show up in the
calendar entity, feed the sensors, and fire the same
`shift_calendar_shift_started`/`_ended` and `shift_calendar_event_*`
bus events. Remove one with `shift_calendar.remove_manual_event` (needs
the `event_id` from the response above, or picked from **Configure ›
Remove own entries**). This is independent of, and can be
combined with, an ICS import on the same person.

### Shift types

Built-in shift types (`const.py: DEFAULT_SHIFT_TYPES`) match against the
event summary/description using whole-word, case-insensitive keyword
matching (so `F` matches "F" but not the "F" inside "Feiertag"):

| ID | Name | Keywords | Default time |
|---|---|---|---|
| `early` | Frühschicht | Frühschicht, Früh, F, FS | 06:00–14:00 |
| `late` | Spätschicht | Spätschicht, Spät, S, SS | 14:00–22:00 |
| `night` | Nachtschicht | Nachtschicht, Nacht, N, NS | 22:00–06:00 |
| `on_call` | Bereitschaft | Bereitschaft, Bereitschaftsdienst, Rufbereitschaft | – |
| `homeoffice` | Homeoffice | Homeoffice, Home Office, HO | – |
| `vacation` | Urlaub | Urlaub, Ferien, Vacation, U | – |
| `sick` | Krank | Krank, Krankheit, Sick, AU | – |
| `off` | Frei | Frei, Off, X | – |

If an ICS event is **all-day** and matches a shift type that has a
default start/end time, the event is converted into a properly timed
shift using those defaults (overnight shifts like 22:00–06:00 correctly
roll over to the next day). If the ICS event already carries explicit
times, those always win. An event that matches no shift type is still
kept as a plain calendar event — nothing is dropped.

Add your own shift types via **Configure › Add shift type**.

### Overrides

Every imported event can be permanently adjusted without being
overwritten on the next sync, either via **Developer Tools → Actions**
or automations:

```yaml
action: shift_calendar.set_override
data:
  person_id: jan
  event_uid: "123456@provider.example"
  shift_id: early
  label: "Frühschicht (Vertretung)"
```

Overrides are keyed by `event_uid` (+ `recurrence_id` for a single
changed instance of a recurring series), so they survive re-imports even
if the event's position in the ICS feed changes.

## Lovelace card

Installed from the separate
[ha-schichtplan-card](https://github.com/JanFirlus/ha-schichtplan-card)
repository (see [Installation](#installation) above). Once installed:

```yaml
type: custom:shift2family-card
```

The card finds every active person by itself. All options are described in its
[README](https://github.com/JanFirlus/ha-schichtplan-card#configuration).

## Automation examples

Trigger on a specific person's specific shift type starting:

```yaml
alias: Heizung Frühschicht
triggers:
  - trigger: event
    event_type: shift_calendar_shift_started
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.person_id == 'jan' }}"
  - condition: template
    value_template: "{{ trigger.event.data.shift_type == 'early' }}"
actions:
  - action: climate.set_temperature
    target:
      entity_id: climate.wohnzimmer
    data:
      temperature: 21
```

Or use the native **device trigger** instead of a generic event trigger
— open the Automation editor, add a trigger, choose **Device**, pick the
person's device, then **Schicht beginnt** / **Schicht endet** /
**Kalendertermin beginnt** / **Kalendertermin endet**, optionally filtered
to a shift type.

React to any calendar event (not just recognized shifts) ending soon:

```yaml
alias: Erinnerung Termin endet
triggers:
  - trigger: event
    event_type: shift_calendar_event_ended
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.person_id == 'partner' }}"
actions:
  - action: notify.mobile_app
    data:
      message: "{{ trigger.event.data.summary }} ist zu Ende."
```

### Event reference

| Event | Fired when | Key data fields |
|---|---|---|
| `shift_calendar_shift_started` / `_ended` | A recognized shift starts/ends | `person_id`, `person_name`, `shift_id`, `shift_type`, `shift_name`, `start`, `end`, `uid` |
| `shift_calendar_event_started` / `_ended` | Any calendar event starts/ends | `person_id`, `event_uid`, `summary`, `description`, `location`, `start`, `end`, `shift_type` |
| `shift_calendar_event_changed` / `_deleted` | An event's data changed / disappeared since the last sync | same as `event_started` |
| `shift_calendar_schedule_updated` | Every successful sync | `person_id`, `person_name`, `event_count` |

## Services

| Service | Purpose | Data |
|---|---|---|
| `shift_calendar.refresh` | Re-fetch ICS source(s) now | `person_id` (optional) |
| `shift_calendar.import` | Alias of `refresh` | `person_id` (optional) |
| `shift_calendar.clear_overrides` | Remove all overrides for a person | `person_id` |
| `shift_calendar.set_override` | Adjust a single event permanently | `person_id`, `event_uid`, `recurrence_id`, `name`/`label`, `shift_id`, `start`, `end`, `color`, `icon`, `category`, `ignored` |
| `shift_calendar.add_manual_event` | Add a shift/event with no ICS source involved; returns `event_id` | `person_id`, `summary`, `start`, `end`, `all_day`, `shift_id`, `location`, `description`, `color`, `icon` |
| `shift_calendar.remove_manual_event` | Remove a manually added shift/event | `person_id`, `event_id` |

## Troubleshooting

- **"ICS source unavailable"** — check the URL/path from the device the
  file lives on; HTTP/auth errors and timeouts are surfaced without
  leaking the URL's credentials to the log.
- **Data disappeared after a source outage** — it shouldn't: a failed
  fetch keeps the last successfully imported data. If entities go
  unavailable, check **Settings → Devices & Services → Shift2Family ICS →
  (person) → Diagnostics** for `source_status` and `parser_status`.
- **Wrong shift detected / no shift detected** — check the keyword list
  under the person's shift types, or add an override for that specific
  event.
- **Automation doesn't trigger** — event triggers only fire going
  forward from the moment the event is scheduled by a sync; a shift that
  already started before Home Assistant restarted won't retroactively
  fire `shift_calendar_shift_started`. Use the sensors
  (`sensor.<person>_aktuelle_schicht`) for the current state instead.
- Enable debug logging for detailed parser/fetch diagnostics:

```yaml
logger:
  logs:
    custom_components.shift_calendar: debug
```

## Development

```bash
pip install pytest-homeassistant-custom-component   # first: pins the Home Assistant version
pip install -e ".[dev]" -c "$(python -c 'import pathlib, homeassistant; print(pathlib.Path(homeassistant.__file__).parent / "package_constraints.txt")')"
pytest
ruff check .
black --check .
```

The Lovelace card's source lives in the separate
[ha-schichtplan-card](https://github.com/JanFirlus/ha-schichtplan-card)
repository.

See [`docs/architecture.md`](docs/architecture.md) for the reasoning
behind the bigger design decisions (per-person config entries, the
`icalendar`/`recurring_ical_events` parsing strategy, override key
stability, the point-in-time event scheduling, the device-per-person
model for device triggers, and the small authenticated REST view backing
the card).

### Releasing

Raise `version` in `manifest.json` in a pull request, merge it, then run
**Actions → Release → Run workflow** on `main`. The Marketplace and HACS offer the release as an update.

## License

MIT — see [`LICENSE`](LICENSE).
