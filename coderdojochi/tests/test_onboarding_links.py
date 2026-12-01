from datetime import date
from datetime import timedelta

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


def make_session():
    return SessionFactory(
        is_active=True,
        start_date=timezone.now() + timedelta(days=7),
    )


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


def make_guardian(*, with_student=True):
    user = CDCUserFactory(role="guardian", first_name="Pat", last_name="Parent")
    guardian = Guardian.objects.create(user=user, phone="312-555-0100", zip="60605")
    if with_student:
        Student.objects.create(
            guardian=guardian,
            first_name="PatKid",
            last_name="Parent",
            birthday=date(2015, 1, 1),
            gender="girl",
        )
    return user


def make_mentor(birthday=date(1990, 1, 1), **kwargs):
    return MentorFactory(
        user=CDCUserFactory(role="mentor", first_name="Max", last_name="Mentor"),
        birthday=birthday,
        phone="312-555-0101",
        zip="60605",
        **kwargs,
    ).user


@override_settings(SECURE_SSL_REDIRECT=False)
class OnboardingLinksTest(TestCase):
    def get(self, name, pk, user=None):
        if user:
            self.client.force_login(user)
        response = self.client.get(reverse(name, args=[pk]))
        assert response.status_code == 200
        return response.content.decode()

    def test_public_class_has_enroll_and_volunteer_links(self):
        session = make_session()
        html = self.get("session-detail", session.pk)

        enroll = reverse("session-enroll-start", args=[session.pk])
        volunteer = reverse("session-volunteer-start", args=[session.pk])
        assert f'href="{enroll}" rel="nofollow"' in html
        assert f'href="{volunteer}" rel="nofollow"' in html
        assert "Volunteer at this class" in html

    def test_guardian_class_add_student_link(self):
        session = make_session()
        user = make_guardian(with_student=False)
        html = self.get("session-detail", session.pk, user)

        start = reverse("session-add-student-start", args=[session.pk])
        assert f'href="{start}" rel="nofollow"' in html
        assert "Add Students to Enroll" in html

    def test_guardian_class_add_another_student_link(self):
        session = make_session()
        user = make_guardian()
        html = self.get("session-detail", session.pk, user)

        start = reverse("session-add-student-start", args=[session.pk])
        assert f'href="{start}" rel="nofollow"' in html
        assert "Add another student" in html

    def test_meeting_logged_out_shows_log_in_or_sign_up(self):
        meeting = make_meeting()
        html = self.get("meeting-detail", meeting.pk)

        start = reverse("meeting-attend-start", args=[meeting.pk])
        assert f'href="{start}" rel="nofollow"' in html
        assert "Log in or sign up to attend" in html
        assert "Volunteer to attend" not in html
        assert "mentor object" not in html

    def test_meeting_role_less_user_shows_volunteer_to_attend(self):
        meeting = make_meeting()
        user = CDCUserFactory(role="", first_name="Rae", last_name="Roleless")
        html = self.get("meeting-detail", meeting.pk, user)

        start = reverse("meeting-attend-start", args=[meeting.pk])
        assert f'href="{start}" rel="nofollow"' in html
        assert "Volunteer to attend" in html
        assert "Log in or sign up" not in html

    def test_meeting_guardian_sees_text_and_no_link(self):
        meeting = make_meeting()
        user = make_guardian()
        html = self.get("meeting-detail", meeting.pk, user)

        assert "Meetings are for volunteers" in html
        assert reverse("meeting-attend-start", args=[meeting.pk]) not in html
        assert "Volunteer to attend" not in html

    def test_meeting_signed_up_copy_says_meeting(self):
        meeting = make_meeting()
        user = make_mentor()
        mentor = user.mentor_set.get()
        meeting.meetingorder_set.create(mentor=mentor, is_active=True)
        html = self.get("meeting-detail", meeting.pk, user)

        assert "You are signed up to attend this meeting." in html
        assert "this object" not in html

    def test_mentor_class_minor_sees_under_18_note(self):
        session = make_session()
        user = make_mentor(birthday=timezone.localdate() - timedelta(days=365 * 15))
        html = self.get("session-detail", session.pk, user)

        assert "confirm you're under 18" in html
        assert "sterlingvolunteers" not in html

    def test_mentor_class_adult_sees_background_check_link(self):
        session = make_session()
        user = make_mentor()
        html = self.get("session-detail", session.pk, user)

        assert "sterlingvolunteers" in html
        assert "confirm you're under 18" not in html

    def test_mentor_class_cleared_mentor_sees_no_note(self):
        session = make_session()
        user = make_mentor(background_check=True)
        html = self.get("session-detail", session.pk, user)

        assert "sterlingvolunteers" not in html
        assert "confirm you're under 18" not in html

    def test_no_next_in_templates(self):
        session = make_session()
        meeting = make_meeting()
        guardian = make_guardian(with_student=False)
        mentor = make_mentor()

        pages = [
            (
                "public",
                self.get("session-detail", session.pk),
                reverse("session-enroll-start", args=[session.pk]),
            ),
            (
                "guardian",
                self.get("session-detail", session.pk, guardian),
                reverse("session-add-student-start", args=[session.pk]),
            ),
            (
                "mentor",
                self.get("session-detail", session.pk, mentor),
                reverse("session-detail", args=[session.pk]),
            ),
        ]
        self.client.logout()
        pages.append(
            (
                "meeting",
                self.get("meeting-detail", meeting.pk),
                reverse("meeting-attend-start", args=[meeting.pk]),
            ),
        )

        for label, html, href in pages:
            assert href in html, label
            assert "?next=" not in html, label
