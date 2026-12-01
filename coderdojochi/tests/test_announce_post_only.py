"""Announce routes send email only on a staff POST (#1682).

A GET (link prefetch, crawler, `<img src>` on another page) must never send.
"""

from datetime import timedelta
from http import HTTPStatus

from django.core import mail
from django.test import Client
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.factories import MentorFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingType
from coderdojochi.models import Session


@override_settings(SECURE_SSL_REDIRECT=False)
class AnnouncePostOnlyTest(TestCase):
    def setUp(self):
        # Staff with a mentor profile, so the class page renders its staff tools.
        self.staff = CDCUserFactory(
            is_staff=True,
            email="staff@example.com",
            role="mentor",
        )
        self.client.force_login(self.staff)

        instructor = MentorFactory(user=self.staff)
        for name in ["ada", "grace"]:
            MentorFactory(user=CDCUserFactory(email=f"{name}@example.com"))
            Guardian.objects.create(
                user=CDCUserFactory(email=f"parent-{name}@example.com"),
            )
        self.mentor_count = 3

        start = timezone.now() + timedelta(days=7)
        self.meeting = Meeting.objects.create(
            meeting_type=MeetingType.objects.create(
                code="M",
                title="Mentor meeting",
                slug="mentor-meeting",
            ),
            location=LocationFactory(),
            start_date=start,
            end_date=start + timedelta(hours=2),
            is_active=True,
        )
        self.session = SessionFactory(
            instructor=instructor,
            start_date=start,
            is_active=True,
        )

        # (url, how many emails a POST sends, the field it sets)
        self.routes = [
            (
                reverse("meeting-announce", kwargs={"pk": self.meeting.pk}),
                self.mentor_count,
                lambda: Meeting.objects.get(pk=self.meeting.pk).announced_date,
            ),
            (
                reverse("session-announce-mentors", kwargs={"pk": self.session.pk}),
                self.mentor_count,
                lambda: Session.objects.get(pk=self.session.pk).announced_date_mentors,
            ),
            (
                reverse("session-announce-guardians", kwargs={"pk": self.session.pk}),
                2,
                lambda: (
                    Session.objects.get(pk=self.session.pk).announced_date_guardians
                ),
            ),
        ]

    def test_get_is_405_and_sends_nothing(self):
        for url, _, announced in self.routes:
            with self.subTest(url=url):
                response = self.client.get(url)

                assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
                assert len(mail.outbox) == 0
                assert announced() is None

    def test_staff_post_sends_once(self):
        for url, count, announced in self.routes:
            with self.subTest(url=url):
                mail.outbox = []

                response = self.client.post(url)

                assert response.status_code == HTTPStatus.FOUND
                assert len(mail.outbox) == count
                assert announced() is not None

                # A second POST is a no-op: already announced.
                self.client.post(url)
                assert len(mail.outbox) == count

    def test_non_staff_post_is_403(self):
        self.client.force_login(CDCUserFactory(email="mentor@example.com"))
        for url, _, announced in self.routes:
            with self.subTest(url=url):
                response = self.client.post(url)

                assert response.status_code == HTTPStatus.FORBIDDEN
                assert len(mail.outbox) == 0
                assert announced() is None

    def test_post_without_csrf_token_is_rejected(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        for url, _, announced in self.routes:
            with self.subTest(url=url):
                response = client.post(url)

                assert response.status_code == HTTPStatus.FORBIDDEN
                assert len(mail.outbox) == 0
                assert announced() is None

    def test_detail_pages_post_with_csrf(self):
        pages = [
            (self.meeting.get_absolute_url(), self.routes[0][0]),
            (self.session.get_absolute_url(), self.routes[1][0]),
            (self.session.get_absolute_url(), self.routes[2][0]),
        ]
        for page, url in pages:
            with self.subTest(page=page, url=url):
                response = self.client.get(page)
                html = response.content.decode()

                assert response.status_code == HTTPStatus.OK

                assert f'<form method="post" action="{url}">' in html
                assert f'href="{url}"' not in html
                assert "csrfmiddlewaretoken" in html
