from datetime import date
from datetime import timedelta

from django.contrib.messages import get_messages
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import MentorFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import MentorOrder
from coderdojochi.models import Order
from coderdojochi.models import Student
from coderdojochi.onboarding import intent

EVIL = "https://evil.example/"
PARTNER_PW = "open-sesame"


def years_ago(years):
    today = timezone.localdate()
    return today.replace(year=today.year - years) - timedelta(days=1)


def make_guardian(first_name="Pat", **user_kwargs):
    user = CDCUserFactory(
        role="guardian",
        first_name=first_name,
        last_name="Parent",
        **user_kwargs,
    )
    guardian = Guardian.objects.create(user=user, phone="312-555-0100", zip="60605")
    student = Student.objects.create(
        guardian=guardian,
        first_name=f"{first_name}Kid",
        last_name="Parent",
        birthday=date(2015, 1, 1),
        gender="girl",
    )
    return user, guardian, student


def make_mentor(birthday, *, waived=False):
    return MentorFactory(
        user=CDCUserFactory(role="mentor", first_name="Max", last_name="Mentor"),
        birthday=birthday,
        phone="312-555-0101",
        zip="60605",
        background_check=False,
        background_check_waived=waived,
    )


def make_session(days=7, **kwargs):
    return SessionFactory(
        is_active=True,
        start_date=timezone.now() + timedelta(days=days),
        **kwargs,
    )


def flashed(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


@override_settings(SECURE_SSL_REDIRECT=False)
class MentorBlockedRedirectTest(TestCase):
    def post_blocked(self, mentor):
        session = make_session()
        self.client.force_login(mentor.user)
        response = self.client.post(
            reverse("session-sign-up", args=[session.pk]),
            HTTP_REFERER=EVIL,
        )
        return session, response

    def test_blocked_mentor_not_sent_to_referer(self):
        mentor = make_mentor(years_ago(30))
        assert mentor.needs_background_check
        session, response = self.post_blocked(mentor)

        assert response.status_code == 302
        assert response["Location"] == session.get_absolute_url()
        assert not MentorOrder.objects.filter(session=session).exists()

    def test_unwaived_minor_mentor_not_sent_to_referer(self):
        mentor = make_mentor(years_ago(16))
        assert mentor.awaiting_minor_waiver
        session, response = self.post_blocked(mentor)

        assert response["Location"] == session.get_absolute_url()
        assert not MentorOrder.objects.filter(session=session).exists()


@override_settings(SECURE_SSL_REDIRECT=False)
class GuardianSignUpTest(TestCase):
    def test_cannot_enroll_other_guardians_student(self):
        _, _, student_a = make_guardian("Alice")
        user_b, _, _ = make_guardian("Bob")
        session = make_session()
        self.client.force_login(user_b)

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk, student_a.pk]),
        )

        assert response.status_code == 404
        assert not Order.objects.filter(session=session).exists()

    def test_own_student_can_enroll(self):
        user, _, student = make_guardian()
        session = make_session()
        self.client.force_login(user)

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk, student.pk]),
        )

        assert response["Location"] == session.get_absolute_url()
        assert Order.objects.filter(
            session=session,
            student=student,
            is_active=True,
        ).exists()

    def test_student_less_sign_up_is_404(self):
        user, _, _ = make_guardian()
        session = make_session()
        self.client.force_login(user)

        response = self.client.get(reverse("session-sign-up", args=[session.pk]))

        assert response.status_code == 404

    def test_sign_up_refused_before_window(self):
        user, _, student = make_guardian()
        session = make_session(days=31)
        self.client.force_login(user)

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk, student.pk]),
        )

        assert response["Location"] == session.get_absolute_url()
        assert any("aren't open yet" in m for m in flashed(response))
        assert not Order.objects.filter(session=session).exists()

    def test_external_enrollment_url_refused(self):
        user, _, student = make_guardian()
        session = make_session(external_enrollment_url="https://partner.example/")
        self.client.force_login(user)

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk, student.pk]),
        )

        assert response["Location"] == session.get_absolute_url()
        assert flashed(response)
        assert not Order.objects.filter(session=session).exists()

    def test_cancelling_still_works_before_window(self):
        user, guardian, student = make_guardian()
        session = make_session(days=31)
        order = Order.objects.create(
            guardian=guardian,
            student=student,
            session=session,
            is_active=True,
        )
        self.client.force_login(user)

        self.client.post(reverse("session-sign-up", args=[session.pk, student.pk]))

        order.refresh_from_db()
        assert not order.is_active


@override_settings(SECURE_SSL_REDIRECT=False)
class RolelessSessionTest(TestCase):
    def test_roleless_class_page_goes_to_onboarding(self):
        session = make_session()
        self.client.force_login(CDCUserFactory(role=None))

        response = self.client.get(reverse("session-detail", args=[session.pk]))

        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")

    def test_browsed_class_keeps_role_screen(self):
        session = make_session()
        self.client.force_login(CDCUserFactory(role=None))

        response = self.client.get(reverse("session-detail", args=[session.pk]))

        assert response["Location"] == "/welcome/"
        stored = intent.get_intent(response.wsgi_request)
        assert stored["kind"] == "session"
        assert stored["pk"] == session.pk
        assert stored["role"] is None

    def test_unknown_role_class_page_goes_to_onboarding(self):
        session = make_session()
        self.client.force_login(CDCUserFactory(role="teacher"))

        response = self.client.get(reverse("session-detail", args=[session.pk]))

        assert response["Location"] == "/welcome/"

    def test_unknown_role_on_sign_up_goes_to_welcome_not_500(self):
        session = make_session()
        self.client.force_login(CDCUserFactory(role="teacher"))

        response = self.client.get(reverse("session-sign-up", args=[session.pk]))

        assert response.status_code == 302
        assert response["Location"] == "/welcome/"

    def test_enroll_param_sets_guardian_role_on_sign_up(self):
        session = make_session()
        self.client.force_login(CDCUserFactory(role=None))

        response = self.client.get(
            reverse("session-sign-up", args=[session.pk]) + "?enroll=True",
        )

        assert response["Location"] == "/welcome/"
        stored = intent.get_intent(response.wsgi_request)
        assert stored["role"] == "guardian"


@override_settings(SECURE_SSL_REDIRECT=False)
class PasswordSessionSignUpTest(TestCase):
    def test_locked_session_sends_to_password_page(self):
        user, _, student = make_guardian()
        session = make_session(password=PARTNER_PW)
        self.client.force_login(user)

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk, student.pk]),
        )

        assert response["Location"] == reverse("session-password", args=[session.pk])
        assert not Order.objects.filter(session=session).exists()

    def test_unlocked_session_signs_up(self):
        user, _, student = make_guardian()
        session = make_session(password=PARTNER_PW)
        self.client.force_login(user)
        self.client.post(
            reverse("session-password", args=[session.pk]), {"password": PARTNER_PW}
        )

        self.client.post(reverse("session-sign-up", args=[session.pk, student.pk]))

        assert Order.objects.filter(session=session, student=student).exists()
