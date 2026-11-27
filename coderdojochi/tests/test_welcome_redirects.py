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

    def test_named_new_mentor_no_loop(self):
        user = self.login(role="mentor", first_name="Max", last_name="Mentor")
        Mentor.objects.create(user=user)
        response = self.client.get(reverse("welcome"))
        assert response.status_code == 302
        assert response["Location"] == reverse("account_home")

    def test_nameless_mentor_still_gets_the_form(self):
        user = self.login(role="mentor")
        Mentor.objects.create(user=user)
        response = self.client.get(reverse("welcome"), {"next": EVIL})
        assert response.status_code == 200
        assert "form" in response.context

    def test_roleless_user_picking_volunteer_with_off_site_next(self):
        self.login(role=None, first_name="Vi", last_name="Volunteer")
        response = self.client.post(
            reverse("welcome") + f"?next={EVIL}",
            {"role": "mentor"},
        )
        assert response.status_code == 302
        assert response["Location"] == reverse("account_home")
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

        response = self.client.post(reverse("welcome"), {"role": "parent"})
        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")
        assert len(welcome_guardian_emails()) == 1

        response = self.client.post(
            reverse("welcome"),
            {
                "phone": "312-555-0100",
                "zip": "60605",
                "gender": "female",
                "birthday": "1985-05-05",
                "race_ethnicity": [race.pk],
            },
        )
        assert response.status_code == 302
        assert response["Location"] == reverse("welcome")
        assert Guardian.objects.get(user=user).phone == "312-555-0100"

        response = self.client.post(
            reverse("welcome"),
            {
                "first_name": "Kid",
                "last_name": "Parent",
                "gender": "girl",
                "birthday": (
                    timezone.localdate() - timedelta(days=365 * 10)
                ).isoformat(),
                "photo_release": "on",
                "consent": "on",
            },
        )
        assert response.status_code == 302, getattr(response, "context", None)
        new = Student.objects.get(guardian__user=user)
        assert response["Location"] == reverse(
            "session-sign-up",
            kwargs={"pk": session.pk, "student_id": new.pk},
        )
        assert len(welcome_guardian_emails()) == 1
