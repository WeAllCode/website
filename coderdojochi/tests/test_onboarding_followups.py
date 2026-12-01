from datetime import date
from datetime import timedelta

from django.conf import settings
from django.test import RequestFactory
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.forms import StudentForm
from coderdojochi.models import Guardian
from coderdojochi.models import Order
from coderdojochi.models import Student


def make_session(**kwargs):
    return SessionFactory(
        is_active=True,
        start_date=timezone.now() + timedelta(days=7),
        **kwargs,
    )


def fill_class(session, count):
    for i in range(count):
        guardian = Guardian.objects.create(
            user=CDCUserFactory(role="guardian"),
            phone="312-555-0100",
            zip="60605",
        )
        student = Student.objects.create(
            guardian=guardian,
            first_name=f"Kid{i}",
            last_name="Tester",
            birthday=date(2015, 1, 1),
            gender="other",
        )
        Order.objects.create(guardian=guardian, session=session, student=student)


class StudentFormLabelTest(TestCase):
    def test_medical_labels_are_plain(self):
        form = StudentForm()

        assert form.fields["medications"].label == "Medications"
        assert form.fields["medical_conditions"].label == "Medical Conditions"

    def test_preferred_name_help_renders_as_small_hint(self):
        from django.template.loader import render_to_string

        html = render_to_string(
            "account/_field.html",
            {"field": StudentForm()["preferred_name"]},
        )

        assert (
            '<div class="mb-1"><small>What they like to be called, '
            "if different from their first name.</small></div>"
        ) in html


@override_settings(SECURE_SSL_REDIRECT=False)
class LoginUrlTest(TestCase):
    def test_login_settings_end_with_slash(self):
        assert settings.LOGIN_URL == "/account/login/"
        assert settings.LOGIN_REDIRECT_URL == "/account/"

    def test_logged_out_welcome_redirects_straight_to_login(self):
        response = self.client.get("/welcome/")

        assert response.status_code == 302
        assert response["Location"].startswith("/account/login/")


@override_settings(SECURE_SSL_REDIRECT=False)
class PublicClassPageTest(TestCase):
    def get_page(self, session):
        response = self.client.get(reverse("session-detail", args=[session.pk]))
        assert response.status_code == 200
        assert settings.SESSION_COOKIE_NAME not in response.cookies
        return response.content.decode()

    def test_open_class_shows_enroll_and_volunteer(self):
        session = make_session(capacity=2)

        html = self.get_page(session)

        assert reverse("session-enroll-start", args=[session.pk]) in html
        assert reverse("session-volunteer-start", args=[session.pk]) in html
        assert "no available spots" not in html

    def test_full_class_hides_enroll_but_keeps_volunteer(self):
        session = make_session(capacity=2)
        fill_class(session, 2)

        html = self.get_page(session)

        assert reverse("session-enroll-start", args=[session.pk]) not in html
        assert reverse("session-volunteer-start", args=[session.pk]) in html
        assert "no available spots" in html


@override_settings(SECURE_SSL_REDIRECT=False)
class RobotsTxtTest(TestCase):
    def test_robots_txt(self):
        response = self.client.get("/robots.txt")

        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/plain")
        assert not response.cookies
        body = response.content.decode()
        for path in (
            "/classes/*/enroll/",
            "/classes/*/volunteer/",
            "/meetings/*/attend/",
            "/old/meetings/*/attend/",
            "/welcome/",
            "/account/",
            "/dj-admin/",
        ):
            assert f"Disallow: {path}\n" in body, path

    def test_robots_txt_view_needs_no_session(self):
        request = RequestFactory().get("/robots.txt")

        from coderdojochi.views.public.robots import robots_txt

        response = robots_txt(request)

        assert response.status_code == 200
        assert not response.cookies
