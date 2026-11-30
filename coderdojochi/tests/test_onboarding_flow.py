from datetime import date
from datetime import timedelta
from unittest import mock

from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site
from django.core import mail
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingOrder
from coderdojochi.models import MeetingType
from coderdojochi.models import Mentor
from coderdojochi.models import MentorOrder
from coderdojochi.models import RaceEthnicity
from coderdojochi.models import Student
from coderdojochi.onboarding import intent
from coderdojochi.views.sessions import MINOR_WAIVER_MESSAGE

PASSWORD = "correct-horse-battery-staple"  # noqa: S105
WELCOME = "/welcome/"
SIGNUP = "/account/signup/"
ROLE_SCREEN = "Who are you?"


def years_ago(years):
    today = timezone.localdate()
    return today.replace(year=today.year - years) - timedelta(days=1)


def make_session(**kwargs):
    kwargs.setdefault("is_active", True)
    kwargs.setdefault("start_date", timezone.now() + timedelta(days=7))
    kwargs.setdefault("capacity", 20)
    kwargs.setdefault("mentor_capacity", 10)
    return SessionFactory(**kwargs)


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


def welcome_emails():
    return [m for m in mail.outbox if m.subject == "Welcome!"]


def messages_of(response):
    return [str(m) for m in response.context["messages"]]


@override_settings(SECURE_SSL_REDIRECT=False)
class OnboardingFlowTestCase(TestCase):
    def setUp(self):
        app = SocialApp.objects.create(
            provider="google",
            name="google",
            client_id="google-id",
            secret="google-secret",  # noqa: S106
        )
        app.sites.add(Site.objects.get_current())
        self.race = RaceEthnicity.objects.create(
            race_ethnicity="Other", is_visible=True
        )

    # Helpers

    def signup(self, email="new.person@example.com"):
        with mock.patch("django_recaptcha.fields.ReCaptchaField.validate"):
            return self.client.post(
                reverse("account_signup"),
                {
                    "first_name": "New",
                    "last_name": "Person",
                    "email": email,
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                    "g-recaptcha-response": "ok",
                },
            )

    def parent_data(self, step="guardian", **overrides):
        data = {
            "step": step,
            "guardian-phone": "312-555-0100",
            "guardian-zip": "60605",
            "guardian-gender": "female",
            "guardian-birthday": "1985-05-05",
            "guardian-race_ethnicity": [self.race.pk],
        }
        if step == "guardian":
            data.update(self.student_fields())
        data.update(overrides)
        return data

    def student_fields(self, name="Kid"):
        return {
            "student-first_name": name,
            "student-last_name": "Parent",
            "student-gender": "girl",
            "student-birthday": (
                timezone.localdate() - timedelta(days=365 * 10)
            ).isoformat(),
            "student-photo_release": "on",
            "student-consent": "on",
        }

    def volunteer_data(self, birthday="1990-01-01"):
        return {
            "step": "mentor",
            "birthday": birthday,
            "phone": "312-555-0101",
            "zip": "60605",
        }

    def post_welcome(self, data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("welcome"), data)

    def roleless_user(self, **kwargs):
        kwargs.setdefault("first_name", "Nia")
        kwargs.setdefault("last_name", "Newcomer")
        kwargs.setdefault("email", "nia@example.com")
        user = CDCUserFactory(**kwargs)
        user.set_password(PASSWORD)
        user.save()
        self.client.force_login(user)
        return user

    def complete_guardian(self, students=1, **user_kwargs):
        user_kwargs.setdefault("email", "pat@example.com")
        user = CDCUserFactory(
            role="guardian", first_name="Pat", last_name="Parent", **user_kwargs
        )
        user.set_password(PASSWORD)
        user.save()
        guardian = Guardian.objects.create(user=user, phone="312-555-0100", zip="60605")
        for n in range(students):
            Student.objects.create(
                guardian=guardian,
                first_name=f"Kid{n}",
                last_name="Parent",
                birthday=date(2015, 1, 1),
                gender="girl",
            )
        return user, guardian


class RoundTripTest(OnboardingFlowTestCase):
    def test_class_enroll_round_trip(self):
        session = make_session()

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))
        assert response["Location"] == SIGNUP

        response = self.signup()
        assert response.status_code == 302
        assert response["Location"] == WELCOME

        response = self.client.get(WELCOME)
        html = response.content.decode()
        assert response.status_code == 200
        assert ROLE_SCREEN not in html
        assert "guardian-phone" in html
        assert "student-first_name" in html

        response = self.post_welcome(self.parent_data())

        new = Student.objects.get(guardian__user__email="new.person@example.com")
        assert response["Location"] == reverse(
            "session-sign-up",
            kwargs={"pk": session.pk, "student_id": new.pk},
        )
        assert len(welcome_emails()) == 1
        assert self.client.get(response["Location"]).status_code == 200
        # The intent is used once.
        assert intent.SESSION_KEY not in self.client.session

    def test_meeting_round_trip(self):
        meeting = make_meeting()

        response = self.client.get(reverse("meeting-attend-start", args=[meeting.pk]))
        assert response["Location"] == SIGNUP

        response = self.signup()
        assert response["Location"] == WELCOME

        response = self.client.get(WELCOME)
        html = response.content.decode()
        assert ROLE_SCREEN not in html
        assert 'name="birthday"' in html

        response = self.post_welcome(self.volunteer_data())
        assert response["Location"] == meeting.get_absolute_url()
        assert len(welcome_emails()) == 1

        response = self.client.get(meeting.get_absolute_url())
        assert response.status_code == 200

        response = self.client.post(reverse("meeting-register", args=[meeting.pk]))
        assert response["Location"] == meeting.get_absolute_url()
        assert MeetingOrder.objects.get(
            meeting=meeting, mentor__user__email="new.person@example.com"
        ).is_active

    def test_class_volunteer_round_trip(self):
        session = make_session()

        response = self.client.get(
            reverse("session-volunteer-start", args=[session.pk]),
        )
        assert response["Location"] == SIGNUP
        self.signup()

        html = self.client.get(WELCOME).content.decode()
        assert ROLE_SCREEN not in html
        assert 'name="birthday"' in html
        assert "guardian-phone" not in html

        response = self.post_welcome(self.volunteer_data(birthday="1990-01-01"))
        class_page = reverse("session-detail", kwargs={"pk": session.pk})
        assert response["Location"] == class_page

        # An adult still needs a background check: the class page says so, and a
        # sign-up attempt flashes the message and stays on the class.
        page = self.client.get(class_page)
        assert page.status_code == 200
        assert "2 minutes to complete" in page.content.decode()

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk]),
            HTTP_REFERER="https://evil.example/",
            follow=True,
        )
        assert response.redirect_chain[-1][0] == class_page
        assert any("background search form" in m for m in messages_of(response))
        assert not MentorOrder.objects.exists()

    def test_minor_volunteer_sees_waiver_note(self):
        session = make_session()
        self.client.get(reverse("session-volunteer-start", args=[session.pk]))
        self.signup()

        assert 'name="birthday"' in self.client.get(WELCOME).content.decode()
        response = self.post_welcome(
            self.volunteer_data(birthday=years_ago(16).isoformat())
        )

        class_page = reverse("session-detail", kwargs={"pk": session.pk})
        assert response["Location"] == class_page
        assert Mentor.objects.get(user__email="new.person@example.com").is_minor

        page = self.client.get(class_page)
        assert "confirm you're under 18" in page.content.decode()

        response = self.client.post(
            reverse("session-sign-up", args=[session.pk]),
            follow=True,
        )
        assert response.redirect_chain[-1][0] == class_page
        assert MINOR_WAIVER_MESSAGE in messages_of(response)

    def test_existing_user_login_round_trip(self):
        session = make_session()
        user, _ = self.complete_guardian()

        response = self.client.get(reverse("session-enroll-start", args=[session.pk]))
        assert response["Location"] == SIGNUP
        assert self.client.get(SIGNUP).status_code == 200
        assert self.client.get(reverse("account_login")).status_code == 200

        response = self.client.post(
            reverse("account_login"),
            {"login": user.email, "password": PASSWORD},
        )
        assert response["Location"] == reverse(
            "session-detail", kwargs={"pk": session.pk}
        )
        assert intent.SESSION_KEY not in self.client.session


class StepSelectionTest(OnboardingFlowTestCase):
    def test_enroll_intent_skips_role_screen(self):
        session = make_session()
        meeting = make_meeting()
        self.roleless_user()

        self.client.get(reverse("session-enroll-start", args=[session.pk]))
        html = self.client.get(WELCOME).content.decode()
        assert ROLE_SCREEN not in html
        assert "guardian-phone" in html

        self.client.get(reverse("meeting-attend-start", args=[meeting.pk]))
        html = self.client.get(WELCOME).content.decode()
        assert ROLE_SCREEN not in html
        assert 'name="birthday"' in html

    def test_latest_button_beats_earlier_role_choice(self):
        session = make_session()
        self.roleless_user()
        self.post_welcome({"step": "role", "role": "guardian"})

        self.client.get(reverse("session-volunteer-start", args=[session.pk]))

        html = self.client.get(WELCOME).content.decode()
        assert 'name="birthday"' in html
        assert "guardian-phone" not in html

    def test_browsed_class_still_shows_role_screen(self):
        session = make_session()
        self.roleless_user()

        response = self.client.get(reverse("session-detail", args=[session.pk]))
        assert response["Location"] == WELCOME

        html = self.client.get(WELCOME).content.decode()
        assert ROLE_SCREEN in html

    def test_switch_role_has_no_orphan(self):
        user = self.roleless_user()

        response = self.post_welcome({"step": "role", "role": "guardian"})
        assert response["Location"] == WELCOME
        assert "guardian-phone" in self.client.get(WELCOME).content.decode()
        # Choosing a role saves nothing.
        assert not Guardian.objects.filter(user=user).exists()
        user.refresh_from_db()
        assert user.role is None

        response = self.post_welcome({"step": "role", "role": "mentor"})
        assert response["Location"] == WELCOME
        assert 'name="birthday"' in self.client.get(WELCOME).content.decode()

        response = self.post_welcome(self.volunteer_data())
        assert response["Location"] == reverse("account_home")
        assert not Guardian.objects.filter(user=user).exists()
        assert Mentor.objects.filter(user=user).count() == 1
        user.refresh_from_db()
        assert user.role == "mentor"

    def test_guardian_with_students_gets_about_only(self):
        session = make_session()
        user, guardian = self.complete_guardian()
        guardian.zip = ""
        guardian.save()
        self.client.force_login(user)

        self.client.get(reverse("session-enroll-start", args=[session.pk]))
        html = self.client.get(WELCOME).content.decode()
        assert "guardian-phone" in html
        assert "student-first_name" not in html

        response = self.post_welcome(self.parent_data(step="guardian-about"))
        assert response["Location"] == reverse(
            "session-detail", kwargs={"pk": session.pk}
        )
        assert Student.objects.filter(guardian=guardian).count() == 1
        assert Guardian.objects.filter(user=user).count() == 1
        # An existing parent gets no second welcome.
        assert welcome_emails() == []

    def test_welcome_done_guardians_only(self):
        response = self.client.get(reverse("welcome-done"))
        assert response.status_code == 302
        assert response["Location"].startswith("/account/login")

        mentor = CDCUserFactory(role="mentor", first_name="Max", last_name="Mentor")
        self.client.force_login(mentor)
        response = self.client.get(reverse("welcome-done"))
        assert response["Location"] == reverse("account_home")

        user, _ = self.complete_guardian()
        self.client.force_login(user)
        response = self.client.get(reverse("welcome-done"))
        assert response.status_code == 200
        assert "Find a class" in response.content.decode()


class SubmitTest(OnboardingFlowTestCase):
    def test_double_submit_one_guardian(self):
        user = self.roleless_user()
        self.post_welcome({"step": "role", "role": "guardian"})
        data = self.parent_data()

        first = self.post_welcome(data)
        second = self.post_welcome(data)

        assert first.status_code == 302
        assert second.status_code == 302
        assert Guardian.objects.filter(user=user).count() == 1
        assert Student.objects.filter(guardian__user=user).count() == 1
        assert len(welcome_emails()) == 1

    def test_stray_guardian_row_reused(self):
        user = self.roleless_user()
        stray = Guardian.objects.create(user=user)
        self.post_welcome({"step": "role", "role": "guardian"})

        response = self.post_welcome(self.parent_data())

        assert response.status_code == 302
        assert Guardian.objects.filter(user=user).count() == 1
        stray.refresh_from_db()
        assert stray.phone == "312-555-0100"
        assert Student.objects.filter(guardian=stray).count() == 1
        user.refresh_from_db()
        assert user.role == "guardian"

    def test_guardian_race_ethnicity_is_saved(self):
        user = self.roleless_user()
        self.post_welcome({"step": "role", "role": "guardian"})
        self.post_welcome(self.parent_data())
        guardian = Guardian.objects.get(user=user)
        assert list(guardian.race_ethnicity.all()) == [self.race]

    def test_invalid_parent_page_creates_nothing(self):
        user = self.roleless_user()
        self.post_welcome({"step": "role", "role": "guardian"})

        response = self.post_welcome(self.parent_data(**{"guardian-zip": ""}))

        assert response.status_code == 200
        assert not Guardian.objects.filter(user=user).exists()
        assert not Student.objects.exists()
        assert welcome_emails() == []

    def test_invalid_volunteer_step_creates_nothing(self):
        user = self.roleless_user()
        self.post_welcome({"step": "role", "role": "mentor"})
        data = self.volunteer_data()
        data["zip"] = ""

        response = self.post_welcome(data)

        assert response.status_code == 200
        assert not Mentor.objects.filter(user=user).exists()
        assert welcome_emails() == []

    def test_unknown_step_rerenders_the_current_step(self):
        self.roleless_user()
        response = self.post_welcome({"step": "bogus"})
        assert response.status_code == 200
        assert ROLE_SCREEN in response.content.decode()

    def test_switch_on_volunteer_intent_reaches_parent_page(self):
        session = make_session()
        user = self.roleless_user()
        self.client.get(reverse("session-volunteer-start", args=[session.pk]))
        assert 'name="birthday"' in self.client.get(WELCOME).content.decode()

        response = self.post_welcome({"step": "role", "role": "guardian"})
        assert response["Location"] == WELCOME
        assert "guardian-phone" in self.client.get(WELCOME).content.decode()

        response = self.post_welcome(self.parent_data())

        new = Student.objects.get(guardian__user=user)
        assert response["Location"] == reverse(
            "session-sign-up",
            kwargs={"pk": session.pk, "student_id": new.pk},
        )
        page = self.client.get(response["Location"])
        flashed = messages_of(page)
        assert intent.MISMATCH_MESSAGE["guardian"] not in flashed
        assert intent.MISMATCH_MESSAGE["mentor"] not in flashed

    def test_existing_mentor_step_sends_no_welcome(self):
        user = CDCUserFactory(
            role="mentor",
            first_name="Max",
            last_name="Mentor",
            email="max@example.com",
        )
        mentor = Mentor.objects.create(
            user=user,
            birthday=date(1990, 1, 1),
            phone="312-555-0101",
            zip="",
        )
        self.client.force_login(user)

        assert 'name="birthday"' in self.client.get(WELCOME).content.decode()
        response = self.post_welcome(self.volunteer_data())

        assert response["Location"] == reverse("account_home")
        mentor.refresh_from_db()
        assert mentor.zip == "60605"
        assert Mentor.objects.filter(user=user).count() == 1
        assert welcome_emails() == []

    def test_unknown_role_completes_parent_page(self):
        user = self.roleless_user(role="bogus")
        assert ROLE_SCREEN in self.client.get(WELCOME).content.decode()
        self.post_welcome({"step": "role", "role": "guardian"})

        response = self.post_welcome(self.parent_data())

        assert response.status_code == 302
        assert Guardian.objects.filter(user=user).count() == 1
        user.refresh_from_db()
        assert user.role == "guardian"
        assert response["Location"] == reverse("welcome-done")
        assert len(welcome_emails()) == 1

    def test_add_student_does_not_loop(self):
        user, guardian = self.complete_guardian()
        self.client.force_login(user)

        response = self.client.get(reverse("add-student-start"))
        assert response["Location"] == WELCOME
        html = self.client.get(WELCOME).content.decode()
        assert "student-first_name" in html
        assert "guardian-phone" not in html

        response = self.post_welcome({"step": "student", **self.student_fields()})
        assert response["Location"] == reverse("welcome-done")
        assert Student.objects.filter(guardian=guardian).count() == 2
        assert (
            "2 Students Registered"
            in self.client.get(reverse("welcome-done")).content.decode()
        )

        response = self.client.get(WELCOME)
        assert response["Location"] == reverse("account_home")
