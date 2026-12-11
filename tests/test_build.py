import tempfile
import unittest
from datetime import date, time
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from scripts import build


class ScheduleArchiveTests(unittest.TestCase):
    def test_archiving_preserves_meeting_details(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meetings_dir = root / "meetings"
            meetings_dir.mkdir()
            page_yaml = root / "page.yaml"
            page_yaml.write_text("default_timezone: America/Denver\n", encoding="utf-8")
            (meetings_dir / "meeting.md").write_text(
                """---
series: kswg
title: Working group
date: "2026-12-08"
start: "15:00"
end: "16:00"
timezone: America/New_York
status: upcoming
topic: A topic
topic_url: https://example.com/topic
notes: Meeting notes
join_url: https://example.com/join?a=1&b=2
meeting_id: "12345"
---
""",
                encoding="utf-8",
            )
            with patch.object(build, "MEETINGS_DIR", meetings_dir), patch.object(
                build, "PAGE_YAML", page_yaml
            ):
                page, upcoming = build.load_all(today=date(2026, 12, 8))
                _, past = build.load_all(today=date(2026, 12, 9))

            for name, before, after in (
                ("markdown", build.build_schedule_md(page, upcoming), build.build_schedule_md(page, past)),
                ("html", build.build_schedule_html(page, upcoming), build.build_previous_html(past)),
            ):
                for detail in (
                    "Working group", "Mountain Time", "1 PM", "Eastern Time",
                    "3 PM", "Central Europe (CET)", "21:00", "1 hour",
                    "A topic", "https://example.com/topic", "Meeting notes",
                    "https://example.com/join?a=1", "12345",
                ):
                    with self.subTest(renderer=name, detail=detail):
                        self.assertIn(detail, before)
                        self.assertIn(detail, after)
            self.assertIn("https://example.com/join?a=1&amp;b=2", build.build_previous_html(past))
            self.assertIn("kfmca-card--no-image", build.build_previous_html(past))

    def test_past_dates_are_archived_without_losing_cancelled_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meetings_dir = root / "meetings"
            meetings_dir.mkdir()
            page_yaml = root / "page.yaml"
            page_yaml.write_text("default_timezone: America/Denver\n", encoding="utf-8")
            for name, meeting_date, status in (
                ("past", "2026-12-07", "upcoming"),
                ("cancelled", "2026-12-07", "cancelled"),
                ("note", "2026-12-07", "note"),
                ("today", "2026-12-08", "upcoming"),
                ("current-cancellation", "2026-12-08", "cancelled"),
                ("future", "2026-12-09", "cancelled"),
                ("manually-past", "2026-12-09", "past"),
            ):
                (meetings_dir / f"{name}.md").write_text(
                    f"""---
series: other
title: {name} meeting
date: "{meeting_date}"
start: "09:00"
end: "10:00"
timezone: America/Denver
status: {status}
notes: Details for {name}
topic: Topic for {name}
topic_url: https://example.com/{name}
---
""",
                    encoding="utf-8",
                )
            with patch.object(build, "MEETINGS_DIR", meetings_dir), patch.object(
                build, "PAGE_YAML", page_yaml
            ):
                page, meetings = build.load_all(today=date(2026, 12, 8))

            self.assertEqual(
                next(m.status for m in meetings if m.title == "cancelled meeting"),
                "cancelled",
            )
            md_upcoming, md_previous = build.build_schedule_md(page, meetings).split("## Previous meetings", 1)
            for upcoming, previous in (
                (md_upcoming, md_previous),
                (build.build_schedule_html(page, meetings), build.build_previous_html(meetings)),
            ):
                for title in (
                    "past meeting", "cancelled meeting", "note meeting", "manually-past meeting"
                ):
                    self.assertNotIn(title, upcoming)
                    self.assertIn(title, previous)
                for title in ("today meeting", "current-cancellation meeting", "future meeting"):
                    self.assertIn(title, upcoming)
                    self.assertNotIn(title, previous)
                self.assertIn("Cancelled", previous)
                self.assertIn("Details for cancelled", previous)
                self.assertIn("https://example.com/past", previous)
            self.assertNotIn('id="previous-meetings"', build.build_schedule_html(page, meetings))
            self.assertNotIn('id="upcoming-meetings"', build.build_previous_html(meetings))


class MeetingDirectoryTests(unittest.TestCase):
    def test_nested_meetings_are_loaded_and_renamed_in_place(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meetings_dir = root / "meetings"
            year_dir = meetings_dir / "2027"
            year_dir.mkdir(parents=True)
            page_yaml = root / "page.yaml"
            page_yaml.write_text("default_timezone: America/Denver\n", encoding="utf-8")
            (year_dir / "draft.md").write_text(
                """---
series: other
title: Nested meeting
date: "2027-01-12"
start: "09:00"
end: "10:00"
timezone: America/Denver
status: upcoming
slug: nested
---
""",
                encoding="utf-8",
            )
            with patch.object(build, "MEETINGS_DIR", meetings_dir), patch.object(
                build, "PAGE_YAML", page_yaml
            ):
                _, meetings = build.load_all(today=date(2026, 12, 8))
                build.sync_filenames(meetings, fix=True)

            expected_path = year_dir / "2027-01-12-0900-1000-nested.md"
            self.assertTrue(expected_path.is_file())
            self.assertEqual(meetings[0].path, expected_path)


class MeetingStyleTests(unittest.TestCase):
    def test_each_meeting_series_retains_its_card_class(self):
        series = (
            "kfmca",
            "setup",
            "management",
            "kswg",
            "implementers",
            "didwebs",
            "advisory",
            "general-announcement",
        )
        meetings = [
            build.Meeting(
                path=Path(f"{name}.md"),
                series=name,
                title=f"{name} meeting",
                date=date(2027, 1, 1),
                start=build.parse_hhmm("09:00", "start"),
                end=build.parse_hhmm("10:00", "end"),
                timezone="America/Denver",
                status="upcoming",
            )
            for name in series
        ]

        output = build.build_schedule_html({}, meetings)
        for name in series:
            with self.subTest(series=name):
                self.assertIn(f'class="kfmca-card kfmca-card--upcoming kfmca-card--{name}"', output)


class MeetingFilterTests(unittest.TestCase):
    def test_announcements_have_their_own_filter_label_and_preserve_the_message(self):
        meeting = build.Meeting(
            path=Path("announcement.md"),
            series="general-announcement",
            title="KERI Foundation Market & Community Advisory Meeting",
            date=date(2026, 12, 22),
            start=build.parse_hhmm("09:00", "start"),
            end=build.parse_hhmm("10:00", "end"),
            timezone="America/Denver",
            status="cancelled",
            notes="because of Christmas time",
        )
        for render in (build.render_upcoming_card, build.render_past_card):
            with self.subTest(renderer=render.__name__):
                output = render(meeting)
                self.assertIn('data-meeting-title="General announcement"', output)
                self.assertIn("kfmca-card--general-announcement", output)
                self.assertIn("Community Advisory Meeting", output)
                self.assertIn("because of Christmas time", output)
                self.assertNotIn("kfmca-card--kfmca", output)
        self.assertIn(
            "NO KERI Foundation Market &amp; Community Advisory Meeting, because of Christmas time",
            build.render_upcoming_card(meeting),
        )

    def test_title_metadata_is_escaped_and_independent_of_cancellation_text(self):
        meeting = build.Meeting(
            path=Path("meeting.md"),
            series="other",
            title='Working group & "Review"',
            date=date(2027, 1, 1),
            start=build.parse_hhmm("09:00", "start"),
            end=build.parse_hhmm("10:00", "end"),
            timezone="America/Denver",
            status="cancelled",
            notes="No meeting this week",
        )
        for render in (build.render_upcoming_card, build.render_past_card):
            with self.subTest(renderer=render.__name__):
                output = render(meeting)
                self.assertIn(
                    'data-meeting-title="Working group &amp; &quot;Review&quot;"',
                    output,
                )
                self.assertIn("No meeting this week", output)


class MeetingLayoutTests(unittest.TestCase):
    def test_upcoming_date_and_times_are_grouped_before_meeting_details(self):
        meeting = build.Meeting(
            path=Path("meeting.md"),
            series="other",
            title="Working group",
            date=date(2027, 1, 1),
            start=build.parse_hhmm("09:00", "start"),
            end=build.parse_hhmm("10:00", "end"),
            timezone="America/Denver",
            status="upcoming",
        )

        output = build.render_upcoming_card(meeting)
        schedule = output.index('class="kfmca-card-schedule"')
        date_label = output.index('datetime="2027-01-01"')
        times = output.index('class="kfmca-times"')
        details = output.index('class="kfmca-card-content"')
        title = output.index("Working group", details)
        self.assertLess(schedule, date_label)
        self.assertLess(date_label, times)
        self.assertLess(times, details)
        self.assertLess(details, title)

    def test_previous_date_and_times_are_grouped_before_meeting_title(self):
        meeting = build.Meeting(
            path=Path("meeting.md"),
            series="other",
            title="Working group",
            date=date(2026, 12, 1),
            start=build.parse_hhmm("09:00", "start"),
            end=build.parse_hhmm("10:00", "end"),
            timezone="America/Denver",
            status="past",
        )

        output = build.render_past_card(meeting)
        schedule = output.index('class="kfmca-past-schedule"')
        date_label = output.index('datetime="2026-12-01"')
        times = output.index('class="kfmca-times"')
        details = output.index('class="kfmca-card-body"')
        title = output.index("Working group", details)
        self.assertLess(schedule, date_label)
        self.assertLess(date_label, times)
        self.assertLess(times, details)
        self.assertLess(details, title)


class MeetingLinkTests(unittest.TestCase):
    def test_upcoming_card_uses_generic_join_label_or_custom_label(self):
        meeting = build.Meeting(
            path=Path("meeting.md"),
            series="other",
            title="Working group",
            date=date(2027, 1, 1),
            start=build.parse_hhmm("09:00", "start"),
            end=build.parse_hhmm("10:00", "end"),
            timezone="America/Denver",
            status="upcoming",
            join_url="https://example.com/join?a=1&b=2",
        )

        output = build.render_upcoming_card(meeting)
        self.assertIn(
            '<a class="kfmca-join" href="https://example.com/join?a=1&amp;b=2" '
            'title="Join meeting">',
            output,
        )
        self.assertIn('<span>Join</span>', output)
        self.assertIn('<svg aria-hidden="true" focusable="false"', output)
        self.assertIn(': Working group, Friday, Jan 1, 2027</span>', output)
        self.assertEqual(output.count('class="kfmca-join"'), 1)
        self.assertNotIn("Zoom", output)

        meeting.join_label = "Register to access the meeting link"
        output = build.render_upcoming_card(meeting)
        self.assertIn('<span>Register</span>', output)
        self.assertIn('title="Register to access the meeting link"', output)
        self.assertNotIn("&amp;amp;", output)

        meeting.join_label = "Register & access the meeting link"
        output = build.render_upcoming_card(meeting)
        self.assertIn('<span>Register &amp; access the meeting link</span>', output)
        self.assertNotIn('title="Register &amp; access the meeting link"', output)

        meeting.join_url = ""
        self.assertNotIn('class="kfmca-join"', build.render_upcoming_card(meeting))

        meeting.join_url = "https://example.com/join"
        meeting.status = "cancelled"
        self.assertNotIn('class="kfmca-join"', build.render_upcoming_card(meeting))

    def test_page_meeting_link_has_service_neutral_label(self):
        output = build.build_schedule_html(
            {"meeting_url": "https://example.com/meeting"}, []
        )

        self.assertIn(">meeting link</a>", output)
        self.assertNotIn("Zoom link", output)

    def test_subscribe_links_use_webcal_and_encoded_google_cid(self):
        output = build.build_schedule_html(
            {"subscribe_url": "https://example.com/feed/schedule.ics"}, []
        )

        self.assertIn('href="webcal://example.com/feed/schedule.ics"', output)
        self.assertIn(
            "calendar/render?cid=webcal%3A%2F%2Fexample.com%2Ffeed%2Fschedule.ics", output
        )
        self.assertIn('href="https://example.com/feed/schedule.ics"', output)
        self.assertNotIn("kfmca-subscribe", build.build_schedule_html({}, []))

    def test_subscription_panel_is_separate_from_intro_and_join_links(self):
        class Containers(HTMLParser):
            def __init__(self):
                super().__init__()
                self.stack = []
                self.parents = {}

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                if tag in ("div", "section"):
                    name = attributes.get("class", "")
                    self.parents[name] = tuple(self.stack)
                    self.stack.append(name)

            def handle_endtag(self, tag):
                if tag in ("div", "section"):
                    self.stack.pop()

        for join_links in ({}, {
            "calendar_url": "https://example.com/calendar",
            "meeting_url": "https://example.com/join",
        }):
            with self.subTest(join_links=join_links):
                output = build.build_schedule_html({
                    "intro": ["Join our meetings"],
                    "read_more": ["More about our meetings"],
                    "subscribe_url": "https://example.com/schedule.ics",
                    **join_links,
                }, [])
                parser = Containers()
                parser.feed(output)
                self.assertEqual(parser.parents["kfmca-intro"], ("kfmca",))
                self.assertEqual(parser.parents["kfmca-subscriptions"], ("kfmca",))
                if join_links:
                    self.assertEqual(
                        parser.parents["kfmca-ctas"], ("kfmca", "kfmca-intro")
                    )
                else:
                    self.assertNotIn("kfmca-ctas", parser.parents)
                self.assertIn('aria-labelledby="meeting-subscriptions"', output)
                self.assertIn('id="meeting-subscriptions"', output)
                self.assertLess(output.index("kfmca-subscriptions"), output.index("upcoming-meetings"))

    def test_each_series_gets_its_own_feed_and_subscribe_links(self):
        def meeting(series, title, day):
            return build.Meeting(
                path=Path(f"{series}-{day}.md"), series=series, title=title,
                date=date(2027, 1, day), start=time(9), end=time(10),
                timezone="America/Denver", status="upcoming", slug=series,
            )

        meetings = [
            meeting("kswg", "KSWG", 5),
            meeting("kfmca", "KFMCA", 12),
            meeting("kfmca", "KFMCA renamed once", 19),
            meeting("kfmca", "KFMCA", 26),
            meeting("general-announcement", "KFMCA", 27),
        ]
        feeds = build.build_series_ics({}, meetings)

        self.assertEqual(list(feeds), ["kfmca", "kswg", "general-announcement"])
        self.assertEqual(feeds["kfmca"].count("BEGIN:VEVENT"), 3)
        self.assertIn("X-WR-CALNAME:KERI Foundation: KFMCA\r\n", feeds["kfmca"])
        self.assertIn(
            "X-WR-CALNAME:KERI Foundation KSWG\r\n",
            build.build_series_ics({}, [meeting("kswg", "KERI Foundation KSWG", 5)])["kswg"],
        )
        self.assertNotIn("2027-01-27", feeds["kfmca"])
        self.assertIn("UID:2027-01-27-general-announcement@keri.foundation", feeds["general-announcement"])
        self.assertIn("KERI Foundation: General announcements", feeds["general-announcement"])

        html = build.build_schedule_html(
            {"subscribe_url": "https://example.com/feed/schedule.ics"}, meetings
        )
        self.assertIn('href="webcal://example.com/feed/calendars/kswg.ics"', html)
        self.assertIn('href="https://example.com/feed/calendars/general-announcement.ics"', html)
        self.assertLess(html.index("<strong>KFMCA</strong>"), html.index("<strong>KSWG</strong>"))

    def test_ics_feed_converts_times_to_utc_and_marks_cancellations(self):
        def meeting(slug, meeting_date, start, end, tz, status, **extra):
            return build.Meeting(
                path=Path(f"{slug}.md"), series="kswg", title="Working group, NA; EU",
                date=meeting_date, start=start, end=end, timezone=tz,
                status=status, slug=slug, **extra,
            )

        feed = build.build_schedule_ics({}, [
            # January 15:00 New York (EST) is 20:00 UTC.
            meeting("kswg", date(2027, 1, 5), time(15), time(16), "America/New_York",
                    "upcoming", join_url="https://example.com/j?a=1", notes="é" * 60),
            # July 09:00 Denver (MDT) is 15:00 UTC; ending at midnight rolls to the next day.
            meeting("late", date(2027, 7, 6), time(9), time(0), "America/Denver", "cancelled"),
        ])

        self.assertTrue(feed.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(feed.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", feed.replace("\r\n", ""))
        self.assertTrue(all(len(line.encode()) <= 75 for line in feed.split("\r\n")))

        unfolded = feed.replace("\r\n ", "")
        self.assertIn("UID:2027-01-05-kswg@keri.foundation", unfolded)
        self.assertIn("DTSTART:20270105T200000Z\r\nDTEND:20270105T210000Z", unfolded)
        self.assertIn("SUMMARY:Working group\\, NA\\; EU", unfolded)
        self.assertIn("Join meeting: https://example.com/j?a=1\\n" + "é" * 60, unfolded)
        self.assertIn("DTSTART:20270706T150000Z\r\nDTEND:20270707T060000Z", unfolded)
        self.assertIn("SUMMARY:Cancelled: Working group", unfolded)
        self.assertEqual(unfolded.count("STATUS:CANCELLED"), 1)
        self.assertEqual(build.build_schedule_ics({}, []), build.build_schedule_ics({}, []))

        duplicate = [
            meeting("kswg", date(2027, 1, 5), time(15), time(16), "America/New_York", "upcoming"),
            meeting("kswg", date(2027, 1, 5), time(17), time(18), "America/New_York", "upcoming"),
        ]
        with self.assertRaises(SystemExit):
            build.build_schedule_ics({}, duplicate)


if __name__ == "__main__":
    unittest.main()
