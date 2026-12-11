#!/usr/bin/env python3
"""Build SCHEDULE.md, HTML fragments, and an iCalendar feed from meetings/**/*.md + page.yaml.

Front matter is the source of truth for date/start/end. Filenames are derived:

    YYYY-MM-DD-HHMM-HHMM-slug.md

Use --fix-names to rename files to match front matter, or --check-names to
fail if any filename is out of sync.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

try:
    import yaml
except ImportError:
    sys.stderr.write("PyYAML is required. Run: pip install -r requirements.txt\n")
    raise

ROOT = Path(__file__).resolve().parents[1]
MEETINGS_DIR = ROOT / "meetings"
PAGE_YAML = ROOT / "page.yaml"
OUT_MD = ROOT / "SCHEDULE.md"
OUT_HTML = ROOT / "schedule.html"
OUT_PREVIOUS_HTML = ROOT / "schedule-previous.html"
OUT_ICS = ROOT / "schedule.ics"
CALENDARS_DIR = ROOT / "calendars"
ICS_UID_DOMAIN = "keri.foundation"

FILENAME_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})-(?P<start>\d{4})-(?P<end>\d{4})-(?P<slug>[a-z0-9-]+)\.md$"
)
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONT_MATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n(.*))?$", re.S)

SERIES_CLASS = {
    "kfmca": "kfmca-card--kfmca",
    "setup": "kfmca-card--setup",
    "management": "kfmca-card--management",
    "kswg": "kfmca-card--kswg",
    "implementers": "kfmca-card--implementers",
    "didwebs": "kfmca-card--didwebs",
    "advisory": "kfmca-card--advisory",
    "general-announcement": "kfmca-card--general-announcement",
}

# Feed names for series whose meeting titles don't describe the series.
# Other series use their most common meeting title.
SERIES_FEED_LABEL = {
    "general-announcement": "General announcements",
}

REQUIRED_FIELDS = ("series", "title", "date", "start", "end", "timezone", "status")
VALID_STATUS = {"upcoming", "past", "cancelled", "note"}


@dataclass
class Meeting:
    path: Path
    series: str
    title: str
    date: date
    start: time
    end: time
    timezone: str
    status: str
    topic: str = ""
    topic_url: str = ""
    speakers: list[str] = field(default_factory=list)
    organisation: str = ""
    recording_url: str = ""
    image: dict = field(default_factory=dict)
    notes: str = ""
    join_url: str = ""
    join_label: str = ""
    meeting_id: str = ""
    body: str = ""
    slug: str = ""
    is_previous: bool = False

    @property
    def series_class(self) -> str:
        return SERIES_CLASS.get(self.series, "")

    @property
    def filter_title(self) -> str:
        return "General announcement" if self.series == "general-announcement" else self.title

    @property
    def sort_key(self) -> tuple:
        return (self.date.isoformat(), self.start.isoformat(), self.slug)

    @property
    def expected_filename(self) -> str:
        return (
            f"{self.date.isoformat()}-"
            f"{self.start.strftime('%H%M')}-"
            f"{self.end.strftime('%H%M')}-"
            f"{self.slug}.md"
        )


def parse_hhmm(value, label: str) -> time:
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    if isinstance(value, datetime):
        return value.time().replace(second=0, microsecond=0)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # YAML 1.1 may parse HH:MM as sexagesimal minutes
        total = int(value)
        if 0 <= total < 24 * 60:
            return time(total // 60, total % 60)
    raw = str(value).strip()
    if re.fullmatch(r"\d{4}", raw):
        return time(int(raw[:2]), int(raw[2:]))
    if re.fullmatch(r"\d{1,2}:\d{2}", raw):
        h, m = raw.split(":")
        return time(int(h), int(m))
    raise ValueError(f"Invalid {label}: {value!r} (use HH:MM or HHMM)")


def parse_date(value, label: str = "date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def parse_speakers(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(s).strip() for s in value if str(s).strip()]
    return [s.strip() for s in re.split(r"\s*(?:,| and )\s*", str(value)) if s.strip()]


def resolve_slug(path: Path, data: dict, series: str) -> str:
    if data.get("slug"):
        slug = str(data["slug"]).strip().lower()
    else:
        match = FILENAME_RE.match(path.name)
        if match:
            slug = match.group("slug")
        else:
            slug = series
    if not SLUG_RE.match(slug):
        raise ValueError(
            f"{path.name}: slug {slug!r} must be lowercase alphanumeric with hyphens"
        )
    return slug


def load_meeting(path: Path) -> Meeting:
    text = path.read_text(encoding="utf-8")
    fm = FRONT_MATTER_RE.match(text)
    if not fm:
        raise ValueError(f"{path.name}: missing YAML front matter")

    data = yaml.safe_load(fm.group(1)) or {}
    body = (fm.group(2) or "").strip()

    missing = [k for k in REQUIRED_FIELDS if k not in data or data[k] in (None, "")]
    if missing:
        raise ValueError(f"{path.name}: missing required fields: {', '.join(missing)}")

    status = str(data["status"]).strip().lower()
    if status not in VALID_STATUS:
        raise ValueError(f"{path.name}: status must be one of {sorted(VALID_STATUS)}")

    series = str(data["series"]).strip().lower()
    meeting_date = parse_date(data["date"])
    start = parse_hhmm(data["start"], "start")
    end = parse_hhmm(data["end"], "end")
    slug = resolve_slug(path, data, series)

    image = data.get("image") or {}
    if image and not isinstance(image, dict):
        raise ValueError(f"{path.name}: image must be a mapping")

    return Meeting(
        path=path,
        series=series,
        title=str(data["title"]).strip(),
        date=meeting_date,
        start=start,
        end=end,
        timezone=str(data["timezone"]).strip(),
        status=status,
        topic=str(data.get("topic") or "").strip(),
        topic_url=str(data.get("topic_url") or "").strip(),
        speakers=parse_speakers(data.get("speakers")),
        organisation=str(data.get("organisation") or "").strip(),
        recording_url=str(data.get("recording_url") or "").strip(),
        image={k: v for k, v in image.items() if v not in (None, "")},
        notes=str(data.get("notes") or "").strip(),
        join_url=str(data.get("join_url") or "").strip(),
        join_label=str(data.get("join_label") or "").strip(),
        meeting_id=str(data.get("meeting_id") or "").strip(),
        body=body,
        slug=slug,
    )


def filename_mismatches(meetings: list[Meeting]) -> list[tuple[Meeting, str]]:
    return [(m, m.expected_filename) for m in meetings if m.path.name != m.expected_filename]


def sync_filenames(meetings: list[Meeting], *, fix: bool) -> list[str]:
    """Rename meeting files to match front matter, or report mismatches."""
    mismatches = filename_mismatches(meetings)
    if not mismatches:
        return []

    messages: list[str] = []
    if not fix:
        for meeting, expected in mismatches:
            messages.append(f"{meeting.path.name} → rename to {expected}")
        raise SystemExit(
            "Meeting filenames out of sync with front matter:\n- "
            + "\n- ".join(messages)
            + "\n\nRun: python scripts/build.py --fix-names"
        )

    # Two-phase rename avoids clobbering when swapping names
    temps: list[tuple[Path, Path, Path]] = []
    for meeting, expected in mismatches:
        dest = meeting.path.with_name(expected)
        if dest.exists() and dest.resolve() != meeting.path.resolve():
            raise SystemExit(
                f"Cannot rename {meeting.path.name} → {expected}: target already exists"
            )
        temp = meeting.path.with_name(f".{meeting.path.name}.renaming")
        meeting.path.rename(temp)
        temps.append((temp, dest, meeting.path))

    for temp, dest, _old in temps:
        temp.rename(dest)
        messages.append(f"renamed {_old.name} → {dest.name}")

    # Refresh paths on meeting objects
    for meeting, expected in mismatches:
        meeting.path = meeting.path.with_name(expected)

    return messages


def duration_label(start: time, end: time) -> str:
    start_m = start.hour * 60 + start.minute
    end_m = end.hour * 60 + end.minute
    if end_m <= start_m:
        end_m += 24 * 60
    mins = end_m - start_m
    if mins % 60 == 0:
        hours = mins // 60
        return "1 hour" if hours == 1 else f"{hours} hours"
    if mins < 60:
        return f"{mins} minutes"
    hours, rem = divmod(mins, 60)
    return f"{hours}h {rem}m"


def _hour12(dt: datetime) -> str:
    hour = dt.strftime("%-I").lstrip() if sys.platform != "win32" else dt.strftime("%I").lstrip("0")
    ampm = dt.strftime("%p")
    if dt.minute == 0:
        return f"{hour} {ampm}"
    return f"{hour}:{dt.strftime('%M')} {ampm}"


def _hour24(dt: datetime) -> str:
    if dt.minute == 0:
        return f"{dt.hour}:00"
    return f"{dt.hour}:{dt.strftime('%M')}"


def europe_zone_label(dt: datetime) -> str:
    tzname = dt.tzname() or "CET"
    if "CEST" in tzname or tzname in {"CEST", "+02"}:
        return "Central Europe (CEST)"
    if "CET" in tzname or tzname in {"CET", "+01"}:
        return "Central Europe (CET)"
    return tzname


def time_rows(meeting: Meeting) -> list[tuple[str, str]]:
    """Timezone display name → local start time for that zone."""
    tz = ZoneInfo(meeting.timezone)
    start_local = datetime.combine(meeting.date, meeting.start, tzinfo=tz)
    mt = start_local.astimezone(ZoneInfo("America/Denver"))
    et = start_local.astimezone(ZoneInfo("America/New_York"))
    eu = start_local.astimezone(ZoneInfo("Europe/Amsterdam"))
    return [
        ("Mountain Time", _hour12(mt)),
        ("Eastern Time", _hour12(et)),
        (europe_zone_label(eu), _hour24(eu)),
    ]


def render_time_table_md(meeting: Meeting) -> list[str]:
    rows = time_rows(meeting)
    lines = [
        "| Time zone | Time |",
        "| --- | --- |",
    ]
    for zone, when in rows:
        lines.append(f"| {zone} | {when} |")
    lines.append(f"| Duration | {duration_label(meeting.start, meeting.end)} |")
    return lines


def render_time_table_html(meeting: Meeting) -> str:
    rows = time_rows(meeting)
    parts = ['        <div class="kfmca-times">']
    for zone, when in rows:
        parts.append('          <div class="kfmca-time">')
        parts.append(f'            <span class="kfmca-zone">{esc(zone)}</span>')
        parts.append(f'            <span class="kfmca-when">{esc(when)}</span>')
        parts.append("          </div>")
    parts.append("        </div>")
    parts.append(
        f'        <p class="kfmca-duration">{esc(duration_label(meeting.start, meeting.end))}</p>'
    )
    return "\n".join(parts)


def weekday_long(d: date) -> str:
    return d.strftime("%A, %b %-d, %Y") if sys.platform != "win32" else d.strftime("%A, %b %d, %Y").replace(" 0", " ")


def past_date_label(d: date) -> str:
    day = d.day
    suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return d.strftime(f"%B {day}{suffix}, %Y")


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def resolve_status(meeting: Meeting, today: date) -> str:
    if meeting.status in {"cancelled", "note"}:
        return meeting.status
    if meeting.status == "past" or meeting.date < today:
        return "past"
    return "upcoming"


def load_all(today: date | None = None) -> tuple[dict, list[Meeting]]:
    page = yaml.safe_load(PAGE_YAML.read_text(encoding="utf-8")) or {}
    default_tz = page.get("default_timezone") or "America/Denver"
    today = today or datetime.now(ZoneInfo(default_tz)).date()

    meetings: list[Meeting] = []
    errors: list[str] = []
    for path in sorted(MEETINGS_DIR.rglob("*.md")):
        if path.name.upper().startswith("TEMPLATE"):
            continue
        try:
            meetings.append(load_meeting(path))
        except Exception as exc:  # noqa: BLE001 - collect all file errors
            errors.append(str(exc))
    if errors:
        raise SystemExit("Meeting validation failed:\n- " + "\n- ".join(errors))

    meetings.sort(key=lambda m: m.sort_key)
    for m in meetings:
        m.status = resolve_status(m, today)
        m.is_previous = m.status == "past" or m.date < today
    return page, meetings


def speakers_text(meeting: Meeting) -> str:
    if not meeting.speakers:
        return ""
    if len(meeting.speakers) == 1:
        return meeting.speakers[0]
    if len(meeting.speakers) == 2:
        return f"{meeting.speakers[0]} and {meeting.speakers[1]}"
    return ", ".join(meeting.speakers[:-1]) + f", and {meeting.speakers[-1]}"


def build_schedule_md(page: dict, meetings: list[Meeting]) -> str:
    lines = [f"# {page.get('title', 'Schedule')}", ""]
    for para in page.get("intro") or []:
        lines.append(para)
        lines.append("")

    upcoming = [m for m in meetings if not m.is_previous]
    past = [m for m in meetings if m.is_previous]

    lines.append("## Upcoming meetings")
    lines.append("")
    by_year: dict[int, list[Meeting]] = {}
    for m in upcoming:
        by_year.setdefault(m.date.year, []).append(m)
    for year in sorted(by_year):
        lines.append(f"### Agenda {year}")
        lines.append("")
        for m in by_year[year]:
            lines.append(f"#### {weekday_long(m.date)}")
            lines.append("")
            if m.status == "cancelled":
                lines.append(f"- **Cancelled:** {m.title}" + (f" — {m.notes}" if m.notes else ""))
            else:
                lines.append(f"- **{m.title}** (`{m.series}`)")
                lines.append("")
                lines.extend(render_time_table_md(m))
                lines.append("")
                if m.topic:
                    topic = f"[{m.topic}]({m.topic_url})" if m.topic_url else m.topic
                    lines.append(f"- Topic: {topic}")
                if m.join_url:
                    lines.append(f"- Join: {m.join_url}")
                if m.meeting_id:
                    lines.append(f"- Meeting ID: {m.meeting_id}")
                if m.notes:
                    lines.append(f"- Notes: {m.notes}")
            lines.append("")

    lines.append("## Previous meetings")
    lines.append("")
    for m in reversed(past):
        lines.append(f"### {past_date_label(m.date)}")
        lines.append("")
        label = "Cancelled" if m.status == "cancelled" else "Meeting"
        lines.append(f"- **{label}:** {m.title}")
        lines.append("")
        lines.extend(render_time_table_md(m))
        lines.append("")
        if m.topic:
            topic = f"[{m.topic}]({m.topic_url})" if m.topic_url else m.topic
            lines.append(f"- **Topic:** {topic}")
        if m.join_url:
            lines.append(f"- **Join:** {m.join_url}")
        if m.meeting_id:
            lines.append(f"- **Meeting ID:** {m.meeting_id}")
        if m.speakers:
            lines.append(f"- **Speakers:** {speakers_text(m)}")
        if m.organisation:
            lines.append(f"- **Organisation:** {m.organisation}")
        if m.recording_url:
            lines.append(f"- **Recording:** {m.recording_url}")
        if m.image.get("src"):
            lines.append(f"- **Image:** {m.image['src']}")
        if m.notes:
            lines.append(f"- **Notes:** {m.notes}")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("_Generated by `scripts/build.py`. Do not edit by hand._")
    lines.append("")
    return "\n".join(lines)


def render_upcoming_card(m: Meeting) -> str:
    classes = ["kfmca-card", "kfmca-card--upcoming"]
    if m.series_class:
        classes.append(m.series_class)
    bits = [
        f'      <article class="{" ".join(classes)}" data-meeting-title="{esc(m.filter_title)}">',
        '        <div class="kfmca-card-schedule">',
        f'        <h4><time datetime="{m.date.isoformat()}">{esc(weekday_long(m.date))}</time></h4>',
    ]
    if m.status == "cancelled":
        msg = f"NO {m.title}"
        if m.notes:
            msg += f", {m.notes}"
        bits.extend([
            "        </div>",
            '        <div class="kfmca-card-content">',
            f'          <p class="kfmca-card-title">{esc(msg)}</p>',
        ])
        bits.append("        </div>")
        bits.append("      </article>")
        return "\n".join(bits)

    bits.append(render_time_table_html(m))
    bits.extend([
        "        </div>",
        '        <div class="kfmca-card-content">',
        f'          <p class="kfmca-card-title"><strong>{esc(m.title)}</strong></p>',
    ])
    meta_parts: list[str] = []
    if m.topic:
        if m.topic_url:
            meta_parts.append(f'Topic: <a href="{esc(m.topic_url)}">{esc(m.topic)}</a>')
        else:
            meta_parts.append(f"Topic: {esc(m.topic)}")
    if m.meeting_id:
        meta_parts.append(f"Meeting ID: {esc(m.meeting_id)}")
    if m.notes:
        meta_parts.append(f"<em>{esc(m.notes)}</em>")
    if meta_parts:
        bits.append("        <p>\n          " + "<br>\n          ".join(meta_parts) + "\n        </p>")
    bits.append("        </div>")
    if m.join_url:
        join_label = m.join_label or "Join meeting"
        button_label = {
            "Join meeting": "Join",
            "Register to access the meeting link": "Register",
        }.get(join_label, join_label)
        title_attr = f' title="{esc(join_label)}"' if button_label != join_label else ""
        bits.extend([
            f'        <a class="kfmca-join" href="{esc(m.join_url)}"{title_attr}>',
            '          <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">',
            '            <path d="M7 17 17 7M8 7h9v9" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
            "          </svg>",
            f'          <span>{esc(button_label)}</span>',
            f'          <span class="kfmca-visually-hidden">: {esc(m.title)}, '
            f'{esc(weekday_long(m.date))}</span>',
            "        </a>",
        ])
    bits.append("      </article>")
    return "\n".join(bits)


def render_past_card(m: Meeting) -> str:
    classes = ["kfmca-card", "kfmca-card--past"]
    if m.series_class:
        classes.append(m.series_class)
    if not m.image.get("src"):
        classes.append("kfmca-card--no-image")
    label = past_date_label(m.date)
    if m.recording_url:
        heading = (
            f'          <a href="{esc(m.recording_url)}" target="_blank" '
            f'rel="noreferrer noopener">'
            f'<time datetime="{m.date.isoformat()}">{esc(label)}</time></a>'
        )
    else:
        heading = f'          <time datetime="{m.date.isoformat()}">{esc(label)}</time>'

    lines = [
        f'      <article class="{" ".join(classes)}" data-meeting-title="{esc(m.filter_title)}">',
        '        <div class="kfmca-past-schedule">',
        "        <h3>",
        heading,
        "        </h3>",
        render_time_table_html(m),
        "        </div>",
    ]
    if m.image.get("src"):
        alt = m.image.get("alt") or m.topic or m.title
        width = m.image.get("width", 1024)
        height = m.image.get("height", 576)
        lines += [
            "        <figure>",
            f'          <img src="{esc(str(m.image["src"]))}" '
            f'width="{esc(str(width))}" height="{esc(str(height))}" '
            f'alt="{esc(str(alt))}" loading="lazy" decoding="async">',
            "        </figure>",
        ]
    lines.append('        <div class="kfmca-card-body">')
    title = f"Cancelled: {m.title}" if m.status == "cancelled" else m.title
    lines.append(f"          <p><strong>{esc(title)}</strong></p>")
    lines.append("          <dl>")
    if m.speakers:
        lines.append("            <dt>Speakers</dt>")
        lines.append(f"            <dd>{esc(speakers_text(m))}</dd>")
    if m.organisation:
        lines.append("            <dt>Organisation</dt>")
        lines.append(f"            <dd>{esc(m.organisation)}</dd>")
    if m.topic:
        lines.append("            <dt>Topic</dt>")
        topic = (
            f'<a href="{esc(m.topic_url)}">{esc(m.topic)}</a>'
            if m.topic_url
            else esc(m.topic)
        )
        lines.append(f"            <dd>{topic}</dd>")
    if m.join_url:
        lines.append(f"            <dt>{esc(m.join_label or 'Join')}</dt>")
        lines.append(
            f'            <dd><a href="{esc(m.join_url)}">'
            f'{esc(m.join_label or "Join meeting")}</a></dd>'
        )
    if m.meeting_id:
        lines.append("            <dt>Meeting ID</dt>")
        lines.append(f"            <dd>{esc(m.meeting_id)}</dd>")
    if m.recording_url:
        lines.append("            <dt>Recording</dt>")
        lines.append(
            "            <dd>"
            f'<a href="{esc(m.recording_url)}" target="_blank" '
            'rel="noreferrer noopener">See GitHub</a></dd>'
        )
    if m.notes:
        lines.append("            <dt>Notes</dt>")
        lines.append(f"            <dd>{esc(m.notes)}</dd>")
    lines.append("          </dl>")
    lines.append("        </div>")
    lines.append("      </article>")
    return "\n".join(lines)


def build_schedule_html(page: dict, meetings: list[Meeting]) -> str:
    upcoming = [m for m in meetings if not m.is_previous]

    parts = ['<div class="kfmca">', '  <div class="kfmca-intro">']
    for para in page.get("intro") or []:
        parts.append(f"  <p>{esc(para)}</p>")
        parts.append("")

    read_more = page.get("read_more") or []
    if read_more:
        parts.append("  <details>")
        parts.append("    <summary>Read more</summary>")
        for para in read_more:
            parts.append(f"    <p>{esc(para)}</p>")
        parts.append("  </details>")
        parts.append("")

    calendar_url = page.get("calendar_url") or ""
    meeting_url = page.get("meeting_url") or ""
    subscribe_url = page.get("subscribe_url") or ""
    if calendar_url or meeting_url:
        parts.append('  <div class="kfmca-ctas">')
        if calendar_url:
            parts.append("    <p>")
            parts.append(
                "      <strong>Sign up via the "
                f'<a href="{esc(calendar_url)}" target="_blank" rel="noreferrer noopener">'
                "Google Calendar</a> and feel free to join whenever you like!</strong>"
            )
            parts.append("    </p>")
        if meeting_url:
            parts.append("    <p>")
            parts.append(
                "      <strong>Or join the meetings using this direct "
                f'<a href="{esc(meeting_url)}" target="_blank" rel="noreferrer noopener">'
                "meeting link</a>.</strong>"
            )
            parts.append("    </p>")
        parts.append("  </div>")
        parts.append("")

    parts.append("  </div>")
    if subscribe_url:
        parts.append('  <section class="kfmca-subscriptions" aria-labelledby="meeting-subscriptions">')
        parts.append('    <h2 id="meeting-subscriptions">Add meetings to your calendar</h2>')
        parts.append(render_subscribe_html(subscribe_url, meetings))
        parts.append("  </section>")
        parts.append("")

    parts.append('  <section aria-labelledby="upcoming-meetings">')
    parts.append('    <h2 id="upcoming-meetings">Upcoming meetings</h2>')
    by_year: dict[int, list[Meeting]] = {}
    for m in upcoming:
        by_year.setdefault(m.date.year, []).append(m)
    for year in sorted(by_year):
        parts.append(f"    <h3>Agenda {year}</h3>")
        parts.append('    <div class="kfmca-grid">')
        for m in by_year[year]:
            parts.append(render_upcoming_card(m))
            parts.append("")
        parts.append("    </div>")
        parts.append("")
    parts.append("  </section>")
    parts.append("</div>")
    parts.append("")
    return "\n".join(parts)


def webcal_url(url: str) -> str:
    return re.sub(r"^https?://", "webcal://", url)


def series_feed_url(subscribe_url: str, series: str) -> str:
    """Per-series feeds live in calendars/ next to the all-meetings feed."""
    return f"{subscribe_url.rsplit('/', 1)[0]}/{CALENDARS_DIR.name}/{series}.ics"


def series_label(series: str, meetings: list[Meeting]) -> str:
    if series in SERIES_FEED_LABEL:
        return SERIES_FEED_LABEL[series]
    titles = [m.title for m in meetings if m.series == series]
    return max(set(titles), key=lambda t: (titles.count(t), t))


def feed_series(meetings: list[Meeting]) -> list[str]:
    """Series that have meetings, in SERIES_CLASS order, then alphabetically."""
    present = {m.series for m in meetings}
    order = list(SERIES_CLASS)
    return sorted(present, key=lambda s: (order.index(s) if s in order else len(order), s))


def subscribe_links_html(feed_url: str, labels: tuple[str, str, str]) -> str:
    webcal = webcal_url(feed_url)
    google = "https://calendar.google.com/calendar/render?cid=" + quote(webcal, safe="")
    return " ".join(
        f'<a href="{esc(href)}" target="_blank" rel="noreferrer noopener">{esc(label)}</a>'
        for label, href in zip(labels, (google, webcal, feed_url))
    )


def render_subscribe_html(subscribe_url: str, meetings: list[Meeting]) -> str:
    links = subscribe_links_html(
        subscribe_url,
        ("Google Calendar", "Apple Calendar / Outlook", "feed URL (.ics) for other apps"),
    )
    parts = [
        "    <h3>Subscribe to all meetings</h3>",
        '    <p class="kfmca-subscribe-links">',
        f"      {links}",
        "    </p>",
    ]
    series_list = feed_series(meetings)
    if series_list:
        parts += [
            '    <details class="kfmca-subscribe-series">',
            "      <summary>Or subscribe to one meeting series only</summary>",
            "      <ul>",
        ]
        for series in series_list:
            links = subscribe_links_html(
                series_feed_url(subscribe_url, series),
                ("Google", "Apple / Outlook", ".ics URL"),
            )
            parts.append(
                f"        <li><strong>{esc(series_label(series, meetings))}</strong> {links}</li>"
            )
        parts += ["      </ul>", "    </details>"]
    return "\n".join(parts)


def ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def ics_fold(line: str) -> str:
    """Fold to 75-octet lines (RFC 5545 §3.1) without splitting UTF-8 characters."""
    chunks: list[str] = []
    current = ""
    limit = 75
    for char in line:
        if len((current + char).encode("utf-8")) > limit:
            chunks.append(current)
            current = char
            limit = 74  # continuation lines start with a space
        else:
            current += char
    chunks.append(current)
    return "\r\n ".join(chunks)


def ics_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def meeting_bounds(m: Meeting) -> tuple[datetime, datetime]:
    tz = ZoneInfo(m.timezone)
    start = datetime.combine(m.date, m.start, tzinfo=tz)
    end = datetime.combine(m.date, m.end, tzinfo=tz)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def meeting_uid(m: Meeting) -> str:
    # Excludes start/end so a time change updates the existing event for subscribers.
    return f"{m.date.isoformat()}-{m.slug}@{ICS_UID_DOMAIN}"


def ics_description(m: Meeting) -> str:
    lines: list[str] = []
    if m.topic:
        lines.append(f"Topic: {m.topic}")
    if m.topic_url:
        lines.append(f"More info: {m.topic_url}")
    if m.speakers:
        lines.append(f"Speakers: {speakers_text(m)}")
    if m.organisation:
        lines.append(f"Organisation: {m.organisation}")
    if m.join_url:
        lines.append(f"{m.join_label or 'Join meeting'}: {m.join_url}")
    if m.meeting_id:
        lines.append(f"Meeting ID: {m.meeting_id}")
    if m.recording_url:
        lines.append(f"Recording: {m.recording_url}")
    if m.notes:
        lines.append(m.notes)
    return "\n".join(lines)


def build_series_ics(page: dict, meetings: list[Meeting]) -> dict[str, str]:
    """Return {series: feed text} with one feed per series that has meetings."""
    feeds: dict[str, str] = {}
    for series in feed_series(meetings):
        label = series_label(series, meetings)
        name = label if label.startswith("KERI Foundation") else f"KERI Foundation: {label}"
        feed_page = {
            "feed_name": name,
            "feed_description": f"{label} from the KERI Foundation meeting schedule.",
        }
        feeds[series] = build_schedule_ics(
            feed_page, [m for m in meetings if m.series == series]
        )
    return feeds


def write_series_ics(page: dict, meetings: list[Meeting]) -> list[Path]:
    CALENDARS_DIR.mkdir(exist_ok=True)
    written: list[Path] = []
    for series, text in build_series_ics(page, meetings).items():
        path = CALENDARS_DIR / f"{series}.ics"
        path.write_text(text, encoding="utf-8", newline="")
        written.append(path)
    # Generated directory: drop feeds for series that no longer have meetings.
    for stale in set(CALENDARS_DIR.glob("*.ics")) - set(written):
        stale.unlink()
    return written


def build_schedule_ics(page: dict, meetings: list[Meeting]) -> str:
    name = page.get("feed_name") or "KERI Foundation Meetings"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//KERI Foundation//Meetings schedule//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"NAME:{ics_escape(name)}",
        f"X-WR-CALNAME:{ics_escape(name)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    if page.get("feed_description"):
        desc = ics_escape(str(page["feed_description"]))
        lines += [f"DESCRIPTION:{desc}", f"X-WR-CALDESC:{desc}"]

    seen: dict[str, Path] = {}
    for m in meetings:
        uid = meeting_uid(m)
        if uid in seen:
            raise SystemExit(
                f"Duplicate calendar UID {uid}: {seen[uid].name} and {m.path.name} "
                "share a date and slug; give one a distinct `slug`."
            )
        seen[uid] = m.path

        start, end = meeting_bounds(m)
        summary = f"Cancelled: {m.title}" if m.status == "cancelled" else m.title
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            # Derived from the meeting, not the build time, so unchanged
            # meetings produce an identical file on every nightly build.
            f"DTSTAMP:{ics_utc(start)}",
            f"DTSTART:{ics_utc(start)}",
            f"DTEND:{ics_utc(end)}",
            f"SUMMARY:{ics_escape(summary)}",
            f"CATEGORIES:{ics_escape(m.series)}",
        ]
        description = ics_description(m)
        if description:
            lines.append(f"DESCRIPTION:{ics_escape(description)}")
        url = m.join_url or m.recording_url or m.topic_url
        if url:
            lines.append(f"URL:{url}")
        if m.join_url:
            lines.append(f"LOCATION:{ics_escape(m.join_url)}")
        if m.status == "cancelled":
            lines += ["STATUS:CANCELLED", "TRANSP:TRANSPARENT"]
        elif m.status == "note":
            lines.append("TRANSP:TRANSPARENT")
        else:
            lines.append("STATUS:CONFIRMED")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(line) for line in lines) + "\r\n"


def build_previous_html(meetings: list[Meeting]) -> str:
    past = [m for m in meetings if m.is_previous]
    parts = ['<div class="kfmca">']
    parts.append('  <section aria-labelledby="previous-meetings">')
    parts.append('    <h2 id="previous-meetings">Previous meetings</h2>')
    parts.append('    <div class="kfmca-grid">')
    for m in reversed(past):
        parts.append(render_past_card(m))
        parts.append("")
    parts.append("    </div>")
    parts.append("  </section>")
    parts.append("</div>")
    parts.append("")
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--today",
        help="Override 'today' as YYYY-MM-DD (for deterministic builds/tests)",
    )
    names = parser.add_mutually_exclusive_group()
    names.add_argument(
        "--fix-names",
        action="store_true",
        help="Rename meeting files so they match front-matter date/start/end/slug",
    )
    names.add_argument(
        "--check-names",
        action="store_true",
        help="Fail if any meeting filename does not match front matter (default)",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Only sync/check filenames; do not write the schedule outputs",
    )
    args = parser.parse_args()
    today = date.fromisoformat(args.today) if args.today else None
    page, meetings = load_all(today=today)

    # Default behavior is check-names (fail with rename hints)
    renames = sync_filenames(meetings, fix=args.fix_names)
    for line in renames:
        print(line)

    if args.skip_build:
        return

    # Reload after renames so paths and sorting stay consistent
    if renames:
        page, meetings = load_all(today=today)

    OUT_MD.write_text(build_schedule_md(page, meetings), encoding="utf-8")
    OUT_HTML.write_text(build_schedule_html(page, meetings), encoding="utf-8")
    OUT_PREVIOUS_HTML.write_text(build_previous_html(meetings), encoding="utf-8")
    # newline="" keeps the CRLF line endings that RFC 5545 requires.
    OUT_ICS.write_text(build_schedule_ics(page, meetings), encoding="utf-8", newline="")
    series_feeds = write_series_ics(page, meetings)
    print(
        f"Wrote {OUT_MD.relative_to(ROOT)}, {OUT_HTML.relative_to(ROOT)}, "
        f"{OUT_PREVIOUS_HTML.relative_to(ROOT)}, {OUT_ICS.relative_to(ROOT)}, and "
        f"{len(series_feeds)} series feeds in {CALENDARS_DIR.relative_to(ROOT)}/ "
        f"({len(meetings)} meetings)"
    )


if __name__ == "__main__":
    main()
