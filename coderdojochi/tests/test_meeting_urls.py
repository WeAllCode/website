from datetime import datetime
from datetime import timedelta
from http import HTTPStatus
from urllib.parse import urlsplit

from django.conf import settings
from django.core import mail
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from icalendar import Calendar

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingType


def make_meeting():
    start = timezone.now() + timedelta(days=7)
    return Meeting.objects.create(
        meeting_type=MeetingType.objects.create(title="Mentor Meeting"),
        location=LocationFactory(),
        start_date=start,
        end_date=start + timedelta(hours=1),
        is_active=True,
        is_public=True,
    )


@override_settings(SECURE_SSL_REDIRECT=False)
class MeetingUrlsTest(TestCase):
    def setUp(self):
        self.meeting = make_meeting()
        self.pk = self.meeting.pk

    def _event(self, url):
        # Same checks as CalendarViewTest._event in test_calendar_view.py.
        response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        assert response["Content-Type"].startswith("text/calendar")
        (event,) = Calendar.from_ical(response.content).walk("VEVENT")

        dtstamp = event.decoded("dtstamp")
        assert isinstance(dtstamp, datetime)
        assert dtstamp.tzinfo is not None
        assert dtstamp.utcoffset() == timedelta(0)
        assert isinstance(event.decoded("dtstart"), datetime)
        return event

    def test_new_paths(self):
        pk = self.pk
        assert reverse("meetings") == "/meetings/"
        for name, path in [
            ("meeting-detail", f"/meetings/{pk}/"),
            ("meeting-attend-start", f"/meetings/{pk}/attend/"),
            ("meeting-announce", f"/meetings/{pk}/announce/"),
            ("meeting-register", f"/meetings/{pk}/register/"),
            ("meeting-calendar", f"/meetings/{pk}/calendar/"),
        ]:
            with self.subTest(name=name):
                assert reverse(name, kwargs={"pk": pk}) == path

        assert self.meeting.get_absolute_url() == f"/meetings/{pk}/"
        assert self.meeting.get_sign_up_url() == f"/meetings/{pk}/register/"
        assert self.meeting.get_calendar_url() == f"/meetings/{pk}/calendar/"

    def test_meeting_pages_load(self):
        pk = self.pk
        for path in ["/meetings/", f"/meetings/{pk}/"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                assert response.status_code == HTTPStatus.OK

        event = self._event(f"/meetings/{pk}/calendar/")
        assert str(event["URL"]) == f"{settings.SITE_URL}/meetings/{pk}/"

    def test_legacy_paths_redirect(self):
        pk = self.pk
        for old, new in [
            ("/old/meetings/", "/meetings/"),
            (f"/old/meetings/{pk}/", f"/meetings/{pk}/"),
            (f"/old/meetings/{pk}/attend/", f"/meetings/{pk}/attend/"),
            (f"/old/meetings/{pk}/register/", f"/meetings/{pk}/register/"),
            (f"/old/meetings/{pk}/calendar/", f"/meetings/{pk}/calendar/"),
        ]:
            with self.subTest(path=old):
                response = self.client.get(f"{old}?utm_source=x")
                assert response.status_code == HTTPStatus.MOVED_PERMANENTLY
                assert response["Location"] == f"{new}?utm_source=x"

        response = self.client.get("/old/meetings/abc/")
        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_legacy_announce_is_gone(self):
        staff = CDCUserFactory(is_staff=True, first_name="Sam", last_name="Staff")
        self.client.force_login(staff)

        response = self.client.get(f"/old/meetings/{self.pk}/announce/")

        assert response.status_code == HTTPStatus.NOT_FOUND
        assert len(mail.outbox) == 0

    def test_legacy_redirect_keeps_next_on_site(self):
        response = self.client.get(
            f"/old/meetings/{self.pk}/?next=https://evil.example/"
        )

        assert response.status_code == HTTPStatus.MOVED_PERMANENTLY
        location = urlsplit(response["Location"])
        assert location.netloc == ""
        assert location.path == f"/meetings/{self.pk}/"
