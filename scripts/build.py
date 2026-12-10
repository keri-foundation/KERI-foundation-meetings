#!/usr/bin/env python3
"""Build SCHEDULE.md and HTML fragments from meetings/**/*.md + page.yaml.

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
from datetime import date, datetime, time
from pathlib import Path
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
        f'      <article class="{" ".join(classes)}">',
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
        f'      <article class="{" ".join(classes)}">',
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


STYLE = """<style>
  .kfmca {
    --kfmca-border: #d9dde3;
    --kfmca-bg: #f7f8fa;
    --kfmca-muted: #5b6470;
    --kfmca-radius: 10px;
    --kfmca-gap: 1.25rem;
    --kfmca-kfmca-bg: #e7f4ec;
    --kfmca-kfmca-border: #c5dfd0;
    --kfmca-setup-bg: #e8f0fa;
    --kfmca-setup-border: #c5d4ea;
    --kfmca-management-bg: #f0eafa;
    --kfmca-management-border: #d8c8ed;
    --kfmca-kswg-bg: #fff4df;
    --kfmca-kswg-border: #eed9a8;
    --kfmca-implementers-bg: #e3f3f5;
    --kfmca-implementers-border: #b9dce1;
    --kfmca-didwebs-bg: #fae9ef;
    --kfmca-didwebs-border: #eac5d1;
    --kfmca-advisory-bg: #fbeadf;
    --kfmca-advisory-border: #edc9ad;
    box-sizing: border-box;
    width: min(80rem, calc(100vw - 3rem));
    max-width: none;
    position: relative;
    left: 50%;
    transform: translateX(-50%);
  }
  .kfmca > p {
    margin: 0.55rem 0;
    line-height: 1.45;
    max-width: 48rem;
  }
  .kfmca details,
  .kfmca .kfmca-ctas { max-width: 48rem; }
  .kfmca h2 {
    margin: 1.35rem 0 0.35rem;
    line-height: 1.2;
  }
  .kfmca h3 {
    margin: 0.85rem 0 0.3rem;
    line-height: 1.2;
    font-size: 1.05rem;
  }
  .kfmca .kfmca-ctas { display: grid; gap: 0.4rem; margin: 1rem 0 0.25rem; }
  .kfmca .kfmca-ctas p {
    margin: 0; padding: 0.55rem 0.8rem; border: 1px solid var(--kfmca-border);
    border-radius: var(--kfmca-radius); background: var(--kfmca-bg); text-align: center;
    line-height: 1.35;
  }
  .kfmca .kfmca-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr));
    gap: var(--kfmca-gap);
    margin: 0.35rem 0 1.25rem;
  }
  .kfmca .kfmca-card {
    box-sizing: border-box; width: 100%; max-width: 30rem; min-width: 0;
    margin: 0; padding: 0.7rem 0.85rem; border: 1px solid var(--kfmca-border);
    border-radius: var(--kfmca-radius); background: #fff;
  }
  .kfmca .kfmca-card--upcoming {
    display: flex; flex-direction: column; gap: 0.75rem;
  }
  .kfmca .kfmca-card-schedule,
  .kfmca .kfmca-card-content { min-width: 0; }
  .kfmca .kfmca-card-title { margin: 0; font-size: 1.05rem; line-height: 1.3; }
  .kfmca .kfmca-join {
    display: inline-flex; align-items: center; justify-content: center; gap: 0.5rem;
    align-self: flex-start; margin-top: auto;
    box-sizing: border-box; max-width: 100%; min-height: 44px;
    padding: 0.55rem 0.85rem; border: 1px solid #71939f; border-radius: 8px;
    background: #fff; color: #144b61; font-weight: 600; line-height: 1.25;
    text-decoration: none; overflow-wrap: anywhere;
  }
  .kfmca .kfmca-join:hover { background: #e8f1f3; color: #0c3546; }
  .kfmca .kfmca-join:focus-visible { outline: 3px solid #144b61; outline-offset: 3px; }
  .kfmca .kfmca-join svg { flex: 0 0 1.1rem; width: 1.1rem; height: 1.1rem; }
  .kfmca .kfmca-visually-hidden {
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
    overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
  }
  .kfmca .kfmca-card--kfmca {
    background: var(--kfmca-kfmca-bg); border-color: var(--kfmca-kfmca-border);
  }
  .kfmca .kfmca-card--setup {
    background: var(--kfmca-setup-bg); border-color: var(--kfmca-setup-border);
  }
  .kfmca .kfmca-card--management {
    background: var(--kfmca-management-bg); border-color: var(--kfmca-management-border);
  }
  .kfmca .kfmca-card--kswg {
    background: var(--kfmca-kswg-bg); border-color: var(--kfmca-kswg-border);
  }
  .kfmca .kfmca-card--implementers {
    background: var(--kfmca-implementers-bg); border-color: var(--kfmca-implementers-border);
  }
  .kfmca .kfmca-card--didwebs {
    background: var(--kfmca-didwebs-bg); border-color: var(--kfmca-didwebs-border);
  }
  .kfmca .kfmca-card--advisory {
    background: var(--kfmca-advisory-bg); border-color: var(--kfmca-advisory-border);
  }
  .kfmca .kfmca-card--past { padding: 0; overflow: hidden; }
  .kfmca .kfmca-card h3, .kfmca .kfmca-card h4 {
    margin: 0; font-size: 1rem; line-height: 1.25; font-weight: 600;
  }
  .kfmca .kfmca-card h4 { color: var(--kfmca-muted); font-size: 0.92rem; font-weight: 600; }
  .kfmca .kfmca-card-schedule > h4,
  .kfmca .kfmca-past-schedule > h3 {
    display: inline-block;
    margin: 0 0 0.45rem;
    padding: 0.25rem 0.55rem;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.82);
    color: #144b61;
    font-size: 1.05rem;
    font-weight: 700;
    line-height: 1.25;
  }
  .kfmca .kfmca-past-schedule > h3 a { color: inherit; }
  .kfmca .kfmca-card p { margin: 0.2rem 0 0; line-height: 1.35; }
  .kfmca .kfmca-card figure { margin: 0; }
  .kfmca .kfmca-card img { display: block; width: 100%; height: auto; }
  .kfmca .kfmca-past-schedule { min-width: 0; padding: 0.7rem 0.85rem 0; }
  .kfmca .kfmca-past-schedule h3 { margin: 0; }
  .kfmca .kfmca-card-body { min-width: 0; padding: 0.55rem 0.85rem 0.75rem; }
  .kfmca .kfmca-times {
    display: grid;
    gap: 0.05rem;
    width: max-content;
    max-width: 100%;
    margin: 0.35rem 0 0;
  }
  .kfmca .kfmca-time {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 0.85rem;
    align-items: baseline;
    margin: 0;
    padding: 0;
    line-height: 1.25;
    font-size: 0.95rem;
  }
  .kfmca .kfmca-zone,
  .kfmca .kfmca-when {
    margin: 0;
    padding: 0;
    line-height: 1.25;
  }
  .kfmca .kfmca-zone { color: var(--kfmca-muted); font-weight: 600; }
  .kfmca .kfmca-when { font-variant-numeric: tabular-nums; white-space: nowrap; }
  .kfmca .kfmca-duration {
    margin: 0.28rem 0 0;
    padding: 0;
    color: var(--kfmca-muted);
    font-size: 0.82rem;
    line-height: 1.3;
  }
  .kfmca .kfmca-card dl {
    display: grid; grid-template-columns: 6.5rem 1fr; gap: 0.15rem 0.65rem; margin: 0.35rem 0 0;
    line-height: 1.3;
  }
  .kfmca .kfmca-card dt,
  .kfmca .kfmca-card dd {
    min-width: 0; margin: 0; padding: 0; line-height: 1.3; overflow-wrap: anywhere;
  }
  .kfmca .kfmca-card dt { color: var(--kfmca-muted); font-weight: 600; }
</style>
"""


def build_schedule_html(page: dict, meetings: list[Meeting]) -> str:
    upcoming = [m for m in meetings if not m.is_previous]

    parts = [STYLE.strip(), "", '<div class="kfmca">']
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


def build_previous_html(meetings: list[Meeting]) -> str:
    past = [m for m in meetings if m.is_previous]
    parts = [STYLE.strip(), "", '<div class="kfmca">']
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
    print(
        f"Wrote {OUT_MD.relative_to(ROOT)}, {OUT_HTML.relative_to(ROOT)}, "
        f"and {OUT_PREVIOUS_HTML.relative_to(ROOT)} "
        f"({len(meetings)} meetings)"
    )


if __name__ == "__main__":
    main()
