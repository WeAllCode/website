from datetime import date

from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse

from accounts.test_onboarding_redirects import make_meeting
from accounts.test_onboarding_redirects import make_user
from accounts.test_onboarding_redirects import seed_intent
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Student
from coderdojochi.onboarding import intent


@override_settings(SECURE_SSL_REDIRECT=False)
class OnboardingTemplatesTest(TestCase):
    def setUp(self):
        app = SocialApp.objects.create(
            provider="google",
            name="google",
            client_id="google-id",
            secret="google-secret",  # noqa: S106
        )
        app.sites.add(Site.objects.get_current())

    def test_signup_has_no_enroll_or_unencoded_next_in_action(self):
        url = reverse("account_signup") + "?next=/classes/1/&enroll=1"
        html = self.client.get(url).content.decode()
        action = f'action="{reverse("account_signup")}"'
        assert action in html
        assert "enroll" not in html
        assert f"{reverse('account_signup')}?next" not in html

    def test_class_intent_shows_title_on_signup_and_login(self):
        session = SessionFactory(is_active=True)
        seed_intent(self.client, "session", session.pk)
        for name in ("account_signup", "account_login"):
            html = self.client.get(reverse(name)).content.decode()
            assert session.course.title in html

    def test_meeting_intent_shows_meeting_type(self):
        meeting = make_meeting()
        seed_intent(self.client, "meeting", meeting.pk)
        html = self.client.get(reverse("account_signup")).content.decode()
        assert "Mentor Meeting" in html

    def test_no_intent_no_line(self):
        for name in ("account_signup", "account_login"):
            html = self.client.get(reverse(name)).content.decode()
            assert "intent-line" not in html

    def test_inactive_session_shows_no_line(self):
        session = SessionFactory(is_active=False)
        seed_intent(self.client, "session", session.pk)
        html = self.client.get(reverse("account_signup")).content.decode()
        assert "intent-line" not in html

    def test_rendering_does_not_write_session(self):
        session = SessionFactory(is_active=True)
        seed_intent(self.client, "session", session.pk)
        before = dict(self.client.session)
        self.client.get(reverse("account_signup"))
        assert dict(self.client.session) == before
        assert self.client.session.get(intent.SESSION_KEY) is not None

    def test_guardian_home_add_student_link(self):
        user = make_user("guardian", email="parent@example.com")
        guardian = Guardian.objects.create(user=user, phone="312-555-0101", zip="60605")
        Student.objects.create(
            guardian=guardian,
            first_name="Kid",
            last_name="Tester",
            birthday=date(2015, 1, 1),
        )
        self.client.force_login(user)
        html = self.client.get(reverse("account_home")).content.decode()
        assert f'href="{reverse("add-student-start")}"' in html
        assert reverse("add-student-start") == "/welcome/add-student/"
        assert "welcome/?next" not in html
