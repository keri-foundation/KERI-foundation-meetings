# KERI Foundation meetings

Source of truth for KERI Foundation meeting schedules. Each meeting is one Markdown file; a build step aggregates them into `SCHEDULE.md` and `schedule.html` for keri.foundation.

## Layout

```
meetings/                 # one file per meeting (strict format)
page.yaml                 # page intro, calendar/zoom links
scripts/build.py          # generates SCHEDULE.md + schedule.html
SCHEDULE.md               # generated aggregate (do not edit by hand)
schedule.html             # generated HTML fragment for the website
```

## Meeting filenames

```
YYYY-MM-DD-HHMM-HHMM-slug.md
```

Example: `2027-01-12-0900-1000-kfmca.md`

Files sort chronologically by name. The date and start/end times in the filename must match the YAML front matter.

## Front matter

See [`meetings/TEMPLATE.md`](meetings/TEMPLATE.md). Required fields:

| Field | Values |
| --- | --- |
| `series` | `kfmca`, `setup`, `management`, `kswg`, `implementers`, `didwebs`, `other` |
| `title` | Display title |
| `date` | `YYYY-MM-DD` |
| `start` / `end` | `HH:MM` (Mountain Time by default) |
| `status` | `upcoming`, `past`, `cancelled`, `note` |

Optional: `timezone`, `topic`, `topic_url`, `speakers`, `organisation`, `recording_url`, `image`, `notes`, `join_url`, `meeting_id`.

Past KFMCA cards use `speakers`, `organisation`, `topic`, `recording_url`, and `image`.

## Build locally

```bash
pip install -r requirements.txt
python scripts/build.py
```

## GitHub Action

On every push to `main`/`master`, `.github/workflows/build-schedule.yml` rebuilds `SCHEDULE.md` and `schedule.html` and commits them if they changed.

## Consuming from keri.foundation

Point a Custom JS (or small PHP proxy) at the raw `schedule.html` on the default branch, for example:

```text
https://raw.githubusercontent.com/<org>/KERI-foundation-meetings/main/schedule.html
```

Styles are embedded in `schedule.html` for now.
