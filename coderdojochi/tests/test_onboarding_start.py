from datetime import date
from datetime import timedelta

from django.conf import settings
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
from coderdojochi.models import Student
from coderdojochi.onboarding import intent

PARTNER_PW = "open-sesame"


def make_session(**kwargs):
    return SessionFactory(
        is_active=True,
        start_date=timezone.now() + timedelta(days=7),
        **kwargs,
    )


def make_meeting(**kwargs):
    kwargs.setdefault("is_active", True)
    kwargs.setdefault("is_public", True)
    start = timezone.now() + timedelta(days=7)
    return Meeting.objects.create(
        meeting_type=MeetingType.objects.create(title="Mentor Meeting"),
        location=LocationFactory(),
        start_date=start,
        end_date=start + timedelta(hours=1),
        **kwargs,
    )


def make_guardian():
    user = CDCUserFactory(role="guardian", first_name="Pat", last_name="Parent")
    guardian = Guardian.objects.create(user=user, phone="312-555-0100", zip="60605")
    Student.objects.create(
        guardian=guardian,
        first_name="PatKid",
        last_name="Parent",
        birthday=date(2015, 1, 1),
        gender="girl",
    )
    return user


def make_mentor():
    return MentorFactory(
        user=CDCUserFactory(role="mentor", first_name="Max", last_name="Mentor"),
        birthday=date(1990, 1, 1),
        phone="312-555-0101",
        zip="60605",
    ).user


def stored_intent(client):
    return client.session.get(intent.SESSION_KEY)


@override_settings(SECURE_SSL_REDIRECT=False)
class AnonymousStartTest(TestCase):
    def test_enroll_start_goes_to_signup_and_stores_intent(self):
        session = make_session()

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))

        assert response.status_code == 302
        assert response["Location"] == "/account/signup/"
        assert settings.SESSION_COOKIE_NAME in response.cookies
        stored = stored_intent(self.client)
        assert stored["kind"] == "session"
        assert stored["pk"] == session.pk
        assert stored["role"] == "guardian"
        assert stored["new_student"] is False

    def test_volunteer_start_stores_mentor_intent(self):
        session = make_session()

        response = self.client.get(
            reverse("session-volunteer-start", args=[session.pk])
        )

        assert response["Location"] == "/account/signup/"
        assert stored_intent(self.client)["role"] == "mentor"

    def test_meeting_attend_start_stores_meeting_intent(self):
        meeting = make_meeting()

        response = self.client.get(reverse("meeting-attend-start", args=[meeting.pk]))

        assert response["Location"] == "/account/signup/"
        stored = stored_intent(self.client)
        assert stored["kind"] == "meeting"
        assert stored["pk"] == meeting.pk
        assert stored["role"] == "mentor"

    def test_public_class_page_sets_no_cookie(self):
        session = make_session()

        response = self.client.get(reverse("session-detail", args=[session.pk]))

        assert response.status_code == 200
        assert settings.SESSION_COOKIE_NAME not in response.cookies
        assert stored_intent(self.client) is None

    def test_non_public_meeting_attend_link_404s(self):
        meeting = make_meeting(is_public=False)

        response = self.client.get(reverse("meeting-attend-start", args=[meeting.pk]))

        assert response.status_code == 404
        assert stored_intent(self.client) is None

    def test_inactive_class_and_meeting_404(self):
        session = SessionFactory(is_active=False)
        meeting = make_meeting(is_active=False)

        for name, pk in (
            ("session-enroll-start", session.pk),
            ("session-volunteer-start", session.pk),
            ("meeting-attend-start", meeting.pk),
        ):
            assert self.client.get(reverse(name, args=[pk])).status_code == 404

    def test_password_session_not_unlocked_goes_to_password_page(self):
        session = make_session(password=PARTNER_PW)

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))

        assert response["Location"] == reverse("session-password", args=[session.pk])
        assert stored_intent(self.client) is None

    def test_add_student_start_goes_to_login_without_intent(self):
        response = self.client.get(reverse("add-student-start"))

        assert response.status_code == 302
        assert response["Location"] == "/account/login/?next=/welcome/add-student/"
        assert stored_intent(self.client) is None

    def test_responses_carry_robots_header(self):
        session = make_session()
        meeting = make_meeting()

        for name, args in (
            ("session-enroll-start", [session.pk]),
            ("session-add-student-start", [session.pk]),
            ("session-volunteer-start", [session.pk]),
            ("meeting-attend-start", [meeting.pk]),
            ("add-student-start", []),
        ):
            response = self.client.get(reverse(name, args=args))
            assert response["X-Robots-Tag"] == "noindex, nofollow", name


@override_settings(SECURE_SSL_REDIRECT=False)
class LoggedInStartTest(TestCase):
    def test_complete_guardian_enroll_goes_to_class_page(self):
        session = make_session()
        self.client.force_login(make_guardian())

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))

        assert response["Location"] == reverse("session-detail", args=[session.pk])
        assert response["X-Robots-Tag"] == "noindex, nofollow"

    def test_complete_guardian_new_student_goes_to_welcome(self):
        session = make_session()
        self.client.force_login(make_guardian())

        response = self.client.get(
            reverse("session-add-student-start", args=[session.pk]),
        )

        assert response["Location"] == reverse("welcome")
        stored = stored_intent(self.client)
        assert stored["new_student"] is True
        assert stored["pk"] == session.pk

    def test_add_student_start_goes_to_welcome(self):
        self.client.force_login(make_guardian())

        response = self.client.get(reverse("add-student-start"))

        assert response["Location"] == reverse("welcome")
        stored = stored_intent(self.client)
        assert stored["kind"] == "none"
        assert stored["new_student"] is True

    def test_mentor_on_enroll_gets_class_page_and_intent_cleared(self):
        session = make_session()
        self.client.force_login(make_mentor())

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))

        assert response["Location"] == reverse("session-detail", args=[session.pk])
        assert stored_intent(self.client) is None
