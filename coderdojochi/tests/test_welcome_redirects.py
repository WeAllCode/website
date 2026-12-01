from datetime import date
from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Mentor
from coderdojochi.models import RaceEthnicity
from coderdojochi.models import Student

EVIL = "https://evil.example/"


def welcome_guardian_emails():
    return [m for m in mail.outbox if m.subject == "Welcome!"]


@override_settings(SECURE_SSL_REDIRECT=False)
class WelcomeRedirectsTest(TestCase):
    def login(self, **user_kwargs):
        user_kwargs.setdefault(
            "email", f"{user_kwargs.get('first_name', 'x')}@example.com".lower()
        )
        user = CDCUserFactory(**user_kwargs)
        self.client.force_login(user)
        return user

    def test_mentor_off_site_next_goes_home(self):
        user = self.login(role="mentor", first_name="Max", last_name="Mentor")
        Mentor.objects.create(
            user=user,
            birthday=date(1990, 1, 1),
            phone="312-555-0101",
            zip="60605",
        )
        response = self.client.get(reverse("welcome"), {"next": EVIL})
        assert response.status_code == 302
        assert response["Location"] == reverse("account_home")

    def test_roleless_user_picking_volunteer_with_off_site_next(self):
        user = self.login(role=None, first_name="Vi", last_name="Volunteer")
        response = self.client.post(
            reverse("welcome") + f"?next={EVIL}",
            {"step": "role", "role": "mentor"},
        )
        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("welcome") + f"?next={EVIL}",
                {
                    "step": "mentor",
                    "birthday": "1990-01-01",
                    "phone": "312-555-0101",
                    "zip": "60605",
                },
            )
        assert response.status_code == 302
        assert response["Location"] == reverse("account_home")
        assert Mentor.objects.get(user=user).zip == "60605"
        assert len(welcome_guardian_emails()) == 1

    def test_legacy_class_enroll_lands_on_sign_up(self):
        session = SessionFactory(
            is_active=True,
            start_date=timezone.now() + timedelta(days=7),
        )
        user = self.login(role=None, first_name="Pat", last_name="Parent")
        race = RaceEthnicity.objects.create(race_ethnicity="Other", is_visible=True)

        response = self.client.get(
            reverse("welcome"),
            {
                "next": reverse("session-detail", kwargs={"pk": session.pk}),
                "enroll": "True",
            },
        )
        assert response.status_code == 200
        assert "guardian-phone" in response.content.decode()

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("welcome"),
                {
                    "step": "guardian",
                    "guardian-phone": "312-555-0100",
                    "guardian-zip": "60605",
                    "guardian-gender": "female",
                    "guardian-birthday": "1985-05-05",
                    "guardian-race_ethnicity": [race.pk],
                    "student-first_name": "Kid",
                    "student-last_name": "Parent",
                    "student-gender": "girl",
                    "student-birthday": (
                        timezone.localdate() - timedelta(days=365 * 10)
                    ).isoformat(),
                    "student-photo_release": "on",
                    "student-consent": "on",
                },
            )
        assert response.status_code == 302, getattr(response, "context", None)
        assert Guardian.objects.get(user=user).phone == "312-555-0100"
        new = Student.objects.get(guardian__user=user)
        assert response["Location"] == reverse(
            "session-sign-up",
            kwargs={"pk": session.pk, "student_id": new.pk},
        )
        assert len(welcome_guardian_emails()) == 1
