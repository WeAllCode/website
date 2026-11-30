from datetime import date
from unittest import mock

from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site
from django.test import RequestFactory
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse

from accounts.adapter import AccountAdapter
from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingType
from coderdojochi.models import Mentor
from coderdojochi.onboarding import intent
from coderdojochi.tests.test_onboarding_intent import make_request

PASSWORD = "correct-horse-battery-staple"  # noqa: S105


def make_meeting():
    return Meeting.objects.create(
        meeting_type=MeetingType.objects.create(title="Mentor Meeting"),
        location=LocationFactory(),
        is_active=True,
    )


def make_user(role=None, email="onboard@example.com"):
    user = CDCUserFactory(
        role=role,
        email=email,
        first_name="Max",
        last_name="Mentor",
    )
    user.set_password(PASSWORD)
    user.save()
    return user


def make_complete_mentor():
    user = make_user("mentor")
    Mentor.objects.create(
        user=user,
        birthday=date(1990, 1, 1),
        phone="312-555-0101",
        zip="60605",
    )
    return user


def seed_intent(client, kind, pk, role=None):
    """Store an intent in the client's session the way a start button would."""
    request = make_request()
    intent.set_intent(request, kind, pk, role)
    session = client.session
    session[intent.SESSION_KEY] = request.session[intent.SESSION_KEY]
    session.save()


@override_settings(SECURE_SSL_REDIRECT=False)
class OnboardingRedirectTest(TestCase):
    def setUp(self):
        app = SocialApp.objects.create(
            provider="google",
            name="google",
            client_id="google-id",
            secret="google-secret",  # noqa: S106
        )
        app.sites.add(Site.objects.get_current())

    def login(self, user, **extra):
        return self.client.post(
            reverse("account_login"),
            {"login": user.email, "password": PASSWORD, **extra},
        )

    def test_login_with_meeting_intent(self):
        meeting = make_meeting()
        user = make_complete_mentor()
        seed_intent(self.client, "meeting", meeting.pk, "mentor")

        response = self.login(user)

        assert response.status_code == 302
        assert response["Location"] == meeting.get_absolute_url()

    def test_valid_next_clears_intent(self):
        meeting = make_meeting()
        user = make_complete_mentor()
        seed_intent(self.client, "meeting", meeting.pk, "mentor")

        response = self.login(user, next="/account/")

        assert response.status_code == 302
        assert response["Location"] == "/account/"
        assert intent.SESSION_KEY not in self.client.session

        # Google's callback: `next` arrives as redirect_url, not in the request.
        request = make_request(user)
        intent.set_intent(request, "meeting", meeting.pk, "mentor")
        assert intent.get_intent(request)
        AccountAdapter().post_login(
            request,
            user,
            email_verification="optional",
            signal_kwargs=None,
            email=None,
            signup=False,
            redirect_url="/account/",
        )
        assert intent.SESSION_KEY not in request.session

    def test_legacy_meeting_next_still_works(self):
        meeting = make_meeting()
        user = make_user()
        self.client.force_login(user)

        response = self.client.get(
            reverse("account_home"),
            {"next": meeting.get_absolute_url()},
        )

        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")
        stored = intent.get_intent(self._request_for_session())
        assert stored["kind"] == "meeting"
        assert stored["pk"] == meeting.pk

        response = self.client.post(
            reverse("welcome"),
            {"step": "role", "role": "mentor"},
        )

        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")

        response = self.client.post(
            reverse("welcome"),
            {
                "step": "mentor",
                "birthday": "1990-01-01",
                "phone": "312-555-0101",
                "zip": "60605",
            },
        )

        assert response.status_code == 302
        assert response["Location"] == meeting.get_absolute_url()

    def test_external_next_goes_to_welcome(self):
        self.client.force_login(make_user())

        response = self.client.get(
            reverse("account_home"),
            {"next": "https://evil.example/"},
        )

        assert response.status_code == 302
        assert response["Location"] == "/welcome/"
        assert intent.SESSION_KEY not in self.client.session

    def test_signup_with_intent_goes_to_welcome(self):
        meeting = make_meeting()
        seed_intent(self.client, "meeting", meeting.pk, "mentor")

        with mock.patch("django_recaptcha.fields.ReCaptchaField.validate"):
            response = self.client.post(
                reverse("account_signup"),
                {
                    "first_name": "New",
                    "last_name": "Person",
                    "email": "new.person@example.com",
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                    "g-recaptcha-response": "ok",
                },
            )

        assert response.status_code == 302
        assert response["Location"] == "/welcome/"

    def test_logged_in_user_on_login_page_with_intent(self):
        meeting = make_meeting()
        user = make_complete_mentor()
        self.client.force_login(user)
        seed_intent(self.client, "meeting", meeting.pk, "mentor")

        response = self.client.get(reverse("account_login"))

        assert response.status_code == 302
        assert response["Location"] == meeting.get_absolute_url()

    def _request_for_session(self):
        request = RequestFactory().get("/")
        request.session = self.client.session
        return request
