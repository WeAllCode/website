from datetime import date
from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingOrder
from coderdojochi.models import MeetingType
from coderdojochi.models import Mentor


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


def make_mentor():
    user = CDCUserFactory(
        role="mentor",
        first_name="Max",
        last_name="Mentor",
        email="max.mentor@example.com",
    )
    Mentor.objects.create(
        user=user,
        birthday=date(1990, 1, 1),
        phone="312-555-0101",
        zip="60605",
    )
    return user


@override_settings(SECURE_SSL_REDIRECT=False)
class MeetingSignUpTest(TestCase):
    def url(self, meeting):
        return reverse("meeting-register", args=[meeting.pk])

    def test_mentor_post_redirects_to_meeting(self):
        meeting = make_meeting()
        user = make_mentor()
        self.client.force_login(user)

        response = self.client.post(self.url(meeting))

        assert response.status_code == 302
        assert response.url == reverse("meeting-detail", args=[meeting.pk])
        assert MeetingOrder.objects.get(meeting=meeting, mentor__user=user).is_active
        assert len(mail.outbox) == 1

    def test_anonymous_post_goes_to_login(self):
        meeting = make_meeting()

        response = self.client.post(self.url(meeting))

        assert response.status_code == 302
        assert response.url.startswith("/account/login")
        assert not MeetingOrder.objects.exists()

    def test_private_meeting_ok_for_mentor(self):
        meeting = make_meeting(is_public=False)
        user = make_mentor()
        self.client.force_login(user)

        response = self.client.post(self.url(meeting))

        assert response.status_code == 302
        assert response.url == reverse("meeting-detail", args=[meeting.pk])
        assert MeetingOrder.objects.filter(meeting=meeting, is_active=True).count() == 1

    def test_inactive_meeting_404(self):
        meeting = make_meeting(is_active=False)
        user = make_mentor()
        self.client.force_login(user)

        response = self.client.post(self.url(meeting))

        assert response.status_code == 404
        assert not MeetingOrder.objects.exists()

    def test_roleless_user_goes_to_welcome_with_meeting_intent(self):
        meeting = make_meeting()
        user = CDCUserFactory(role=None, first_name="New", last_name="Person")
        self.client.force_login(user)

        response = self.client.post(self.url(meeting))

        assert response.status_code == 302
        assert response.url == reverse("welcome")
        stored = self.client.session["onboarding_intent"]
        assert stored["kind"] == "meeting"
        assert stored["pk"] == meeting.pk
        assert stored["role"] == "mentor"
        assert not MeetingOrder.objects.exists()

    def test_guardian_goes_to_meeting_page_without_order(self):
        meeting = make_meeting()
        user = CDCUserFactory(role="guardian", first_name="Pat", last_name="Parent")
        Guardian.objects.create(user=user, phone="312-555-0100", zip="60605")
        self.client.force_login(user)

        response = self.client.post(self.url(meeting))

        assert response.status_code == 302
        assert response.url == reverse("meeting-detail", args=[meeting.pk])
        assert not MeetingOrder.objects.exists()
        assert "onboarding_intent" not in self.client.session
        assert mail.outbox == []
