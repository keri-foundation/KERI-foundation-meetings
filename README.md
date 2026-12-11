# KERI Foundation meetings

Source of truth for KERI Foundation meeting schedules. Each meeting is one Markdown file; a build step aggregates them into `SCHEDULE.md` and separate upcoming and previous HTML fragments for keri.foundation.

## Layout

```
meetings/YYYY/            # meeting files grouped by year (strict format)
meetings/TEMPLATE.md      # template for new meetings
page.yaml                 # page intro, calendar/zoom links
scripts/build.py          # syncs filenames + generates schedule outputs
SCHEDULE.md               # generated aggregate (do not edit by hand)
schedule.html             # generated upcoming meetings HTML fragment
schedule-previous.html    # generated previous meetings HTML fragment
schedule.ics              # generated iCalendar subscription feed (all meetings)
calendars/<series>.ics    # generated iCalendar feed per meeting series
```

## Front matter is the source of truth

Edit `date`, `start`, `end`, and optional `slug` in the YAML front matter only. Filenames are derived:

```
YYYY-MM-DD-HHMM-HHMM-slug.md
```

Example: `2027-01-12-0900-1000-kfmca.md`

After changing those fields, sync the filename:

```bash
python scripts/build.py --fix-names
```

Without `--fix-names`, the build fails if a filename is out of sync and prints the expected rename.
Keep each meeting in the subdirectory matching its `date` year; filename fixes preserve that directory.

## Front matter fields

See [`meetings/TEMPLATE.md`](meetings/TEMPLATE.md). Required:

| Field | Values |
| --- | --- |
| `series` | `kfmca`, `setup`, `management`, `kswg`, `implementers`, `didwebs`, `advisory`, `general-announcement`, `other` |
| `title` | Display title |
| `date` | `"YYYY-MM-DD"` (always double-quoted) |
| `start` / `end` | `"HH:MM"` wall clock in `timezone` (always double-quoted) |
| `timezone` | IANA name, e.g. `"America/Denver"` or `"America/New_York"` (required) |
| `status` | `upcoming`, `past`, `cancelled`, `note` |

`start`/`end` are local to `timezone`. The build converts them to Mountain, Eastern, and Europe/Amsterdam for display. KFMCA and setup meetings usually use `"America/Denver"` because that is how the foundation publishes the public schedule; other series (e.g. KSWG) set their own zone explicitly.

Optional: `slug`, `topic`, `topic_url`, `speakers`, `organisation`, `recording_url`, `image`, `notes`, `join_url`, `join_label`, `meeting_id`.

Use `series: general-announcement` for general notices. These cards have their own color and are grouped under **General announcement** in the title filter, while their displayed title, cancellation wording, and notes are preserved.

The January-June 2027 KSWG entries recur every four weeks from December 8, 2026, at 15:00-16:00 America/New_York. The published title remains **KERI Suite (KSWG) Monthly NAEU**; these dates are not a second-Tuesday monthly recurrence.

Through June 2027, Implementers calls run every two weeks from January 12 at 09:00-10:00 America/Denver. KFMCA (from January 12) and Setup (from January 26) alternate after those calls at 10:00, each on a four-week cycle. Internal management follows Setup at 10:30; its meeting link is private. The did:webs and dossier meeting runs every four weeks from January 19 at 09:00-10:00 America/Denver.

Use `join_url` for any meeting service. Upcoming buttons display `Join` for the default `Join meeting` label and `Register` for `Register to access the meeting link`; the original phrase is retained in the button's `title` attribute. Other custom `join_label` values display unchanged.

Past KFMCA cards use `speakers`, `organisation`, `topic`, `recording_url`, and `image`.
The `image` mapping uses a single `src` URL, plus `alt`, `width`, and `height`; no responsive-image metadata is needed.
Copy the exact image URLs and dimensions from the original media; WordPress thumbnail filenames and aspect ratios vary.

## Build locally

```bash
pip install -r requirements.txt
python scripts/build.py --fix-names   # rename if needed, then build
python scripts/build.py                 # check names + build
python scripts/build.py --check-names --skip-build
```

## GitHub Action

On push to `main`/`master`, manual dispatch on the default branch, and nightly at 08:00 UTC, the workflow runs `--fix-names`, rebuilds the schedule, and commits renamed meeting files plus `SCHEDULE.md`, both HTML fragments, `schedule.ics`, and `calendars/` when needed.

The build moves meetings dated before today to Previous meetings, including cancelled meetings and notes. "Today" uses `default_timezone` from `page.yaml` (currently America/Denver); a meeting remains upcoming throughout its calendar date. Meeting source files are not changed when they move. Archived entries retain their displayed times, topic, notes, join link, and meeting ID, alongside any recording and speaker details.

Pull requests only `--check-names` (no auto-rename commit).

## Consuming from keri.foundation

The website loads the fragments independently from the default branch:

```text
https://raw.githubusercontent.com/keri-foundation/KERI-foundation-meetings/main/schedule.html
https://raw.githubusercontent.com/keri-foundation/KERI-foundation-meetings/main/schedule-previous.html
```

Use `#keri-foundation-meetings` for upcoming meetings and `#keri-foundation-meetings-previous` for previous meetings. The website's `custom/js/modules/meetings-schedule.js` loads the fragments and adds a separate meeting-title dropdown to each list, defaulting to **All meetings**. Selecting a title hides other cards and empty agenda years; a live count reports the number shown. Cancelled meetings retain their original title for filtering.

On the WordPress page URL, use `?view=calendar` or `?view=cards` to share a specific view. Changing views updates that URL without reloading; Cards remains the default.

Styles live in the website repository at `custom/css/_meetings-schedule.css`, imported by `custom/css/index.css`; fragments no longer embed CSS. Deploy the website CSS before publishing rebuilt fragments. Cards include escaped `data-meeting-title` metadata for the filter.

The schedule uses a responsive CSS grid within an 80rem-wide section. Each meeting card is capped at 30rem; columns adapt to the available space and collapse to one on narrow screens. Dates and times remain grouped within each card.

Above the agenda, `.kfmca-intro` centers the block containing the introduction, Read more disclosure, and join links while keeping the text left-aligned. Calendar subscriptions sit in a separate, centered `.kfmca-subscriptions` panel with all-meetings links and a collapsible series list. Deploy the matching website CSS alongside these markup changes.

## Calendar subscription feed

The build also writes `schedule.ics`, an iCalendar (RFC 5545) feed containing every meeting from every series, past and upcoming. Anyone can subscribe to it in Google Calendar, Apple Calendar, Outlook, Thunderbird, and other calendar apps. Its permalink is `subscribe_url` in `page.yaml`:

```text
https://raw.githubusercontent.com/keri-foundation/KERI-foundation-meetings/main/schedule.ics
```

When `subscribe_url` is set, `schedule.html` shows subscribe links for Google Calendar, Apple Calendar/Outlook (`webcal://`), and the plain feed URL for other apps.

### Per-series feeds

For people who attend only some meetings, the build also writes one feed per series to `calendars/<series>.ics`, e.g.:

```text
https://raw.githubusercontent.com/keri-foundation/KERI-foundation-meetings/main/calendars/kfmca.ics
https://raw.githubusercontent.com/keri-foundation/KERI-foundation-meetings/main/calendars/kswg.ics
```

The URLs are derived from `subscribe_url` (same directory, plus `calendars/`). `schedule.html` lists every series in a collapsible **Or subscribe to one meeting series only** section, each with Google, Apple/Outlook, and `.ics` links. A series feed is named after the series' most common meeting title; `general-announcement` is named **General announcements** (see `SERIES_FEED_LABEL` in `scripts/build.py`). General announcements appear in their own feed and the all-meetings feed, not in other series feeds. Events keep the same `UID` in every feed.

The `calendars/` directory is fully generated: a series' feed is removed when it no longer has any meeting files. Changing a meeting's `series` moves it to another feed.

### Feed notes

- Subscribers keep polling the original URL, so do not move or rename the feed once announced.
- Each event's `UID` is `<date>-<slug>@keri.foundation`. Changing a meeting's times updates the existing event. Changing its date or slug replaces it with a new event. Two meetings on the same date need distinct slugs; the build fails otherwise.
- Times are written in UTC, converted from each meeting's `timezone`. Cancelled meetings get `STATUS:CANCELLED`.
- Deleting a meeting file removes the event from subscribers' calendars on their next refresh. Keep past meetings in the repository.
- Calendar apps refresh on their own schedule: usually a few hours for Apple and Outlook, and up to a day or more for Google.
- `.gitattributes` keeps the feed's CRLF line endings intact.
