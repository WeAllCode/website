from datetime import date
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.contrib.messages import get_messages
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from coderdojochi.factories import CDCUserFactory
from coderdojochi.factories import LocationFactory
from coderdojochi.factories import SessionFactory
from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import MeetingType
from coderdojochi.models import Mentor
from coderdojochi.models import Student
from coderdojochi.onboarding import intent


def make_request(user=None, path="/", data=None):
    request = RequestFactory().get(path, data or {})
    SessionMiddleware(lambda r: None).process_request(request)
    MessageMiddleware(lambda r: None).process_request(request)
    request.session.save()
    request.user = user if user is not None else AnonymousUser()
    return request


def flashed(request):
    return [str(m) for m in get_messages(request)]


def make_guardian(role="guardian", phone="312-555-0100", zip_code="60605", students=1):
    user = CDCUserFactory(role=role, first_name="Pat", last_name="Parent")
    guardian = Guardian.objects.create(user=user, phone=phone, zip=zip_code)
    for n in range(students):
        Student.objects.create(
            guardian=guardian,
            first_name=f"Kid{n}",
            last_name="Parent",
            birthday=date(2015, 1, 1),
            gender="girl",
        )
    return user, guardian


def make_mentor(zip_code="60605"):
    user = CDCUserFactory(role="mentor", first_name="Max", last_name="Mentor")
    mentor = Mentor.objects.create(
        user=user,
        birthday=date(1990, 1, 1),
        phone="312-555-0101",
        zip=zip_code,
    )
    return user, mentor


def make_meeting(**kwargs):
    kwargs.setdefault("is_active", True)
    return Meeting.objects.create(
        meeting_type=MeetingType.objects.create(title="Mentor Meeting"),
        location=LocationFactory(),
        **kwargs,
    )


class UserRoleTest(TestCase):
    def test_known_roles(self):
        assert intent.user_role(CDCUserFactory(role="guardian")) == "guardian"
        assert intent.user_role(CDCUserFactory(role="mentor")) == "mentor"

    def test_unknown_or_missing_role_is_none(self):
        assert intent.user_role(CDCUserFactory(role="teacher")) is None
        assert intent.user_role(CDCUserFactory(role=None)) is None
        assert intent.user_role(CDCUserFactory(role="")) is None
        assert intent.user_role(AnonymousUser()) is None


@override_settings(SECURE_SSL_REDIRECT=False)
class LegacyNextTest(TestCase):
    def convert(self, next_value, **extra):
        request = make_request(data={"next": next_value, **extra})
        intent.intent_from_legacy_next(request)
        return request, intent.get_intent(request)

    def test_off_site_next_is_ignored(self):
        for bad in [
            "https://evil.example/classes/1/",
            "//evil.example/classes/1/",
            "/\\evil.example",
            "https:/evil.example",
            "javascript:alert(1)",
            "account_home",
            "/account/logout/",
            "/dj-admin/",
        ]:
            with self.subTest(next=bad):
                request, found = self.convert(bad, enroll="True")
                assert found is None
                assert intent.SESSION_KEY not in request.session

    def test_missing_next_is_ignored(self):
        request = make_request()
        intent.intent_from_legacy_next(request)
        assert intent.get_intent(request) is None

    def test_class_with_enroll_is_guardian(self):
        _, found = self.convert("/classes/1/", enroll="True")
        assert found["kind"] == "session"
        assert found["pk"] == 1
        assert found["role"] == "guardian"

    def test_class_without_enroll_has_no_role(self):
        _, found = self.convert("/classes/1/")
        assert found["kind"] == "session"
        assert found["role"] is None

    def test_meeting_has_no_role(self):
        _, found = self.convert("/old/meetings/1/")
        assert found["kind"] == "meeting"
        assert found["pk"] == 1
        assert found["role"] is None

    def test_new_meeting_path_has_no_role(self):
        _, found = self.convert("/meetings/1/")
        assert found["kind"] == "meeting"
        assert found["pk"] == 1
        assert found["role"] is None

    def test_sign_up_urls_resolve_to_the_class(self):
        for path in ["/classes/7/sign-up/", "/classes/7/sign-up/3/"]:
            with self.subTest(path=path):
                _, found = self.convert(path)
                assert found["kind"] == "session"
                assert found["pk"] == 7

    def test_meeting_register_resolves_to_the_meeting(self):
        _, found = self.convert("/old/meetings/9/register/")
        assert found["kind"] == "meeting"
        assert found["pk"] == 9

    def test_new_meeting_register_resolves_to_the_meeting(self):
        _, found = self.convert("/meetings/9/register/")
        assert found["kind"] == "meeting"
        assert found["pk"] == 9

    def test_same_host_absolute_url_is_accepted(self):
        _, found = self.convert("http://testserver/classes/4/")
        assert found["pk"] == 4

    def test_query_string_in_next_never_reaches_the_intent(self):
        _, found = self.convert("/classes/5/?x=https://evil.example/&role=mentor")
        assert found["pk"] == 5
        assert found["role"] is None
        assert "evil" not in repr(found)


class IntentStorageTest(TestCase):
    def test_round_trip(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian", new_student=True)
        found = intent.get_intent(request)
        assert found["kind"] == "session"
        assert found["pk"] == 3
        assert found["role"] == "guardian"
        assert found["new_student"] is True
        assert found["created"]

    def test_none_kind_has_no_pk(self):
        request = make_request()
        intent.set_intent(request, "none", 5, "guardian")
        assert intent.get_intent(request)["pk"] is None

    def test_role_less_set_keeps_role_for_same_object(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        intent.set_intent(request, "session", 3, None)
        assert intent.get_intent(request)["role"] == "guardian"

    def test_role_less_set_does_not_keep_role_for_other_object(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        intent.set_intent(request, "session", 4, None)
        assert intent.get_intent(request)["role"] is None

    def test_new_role_replaces_old_one(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        intent.set_intent(request, "session", 3, "mentor")
        assert intent.get_intent(request)["role"] == "mentor"

    def test_invalid_arguments_raise(self):
        request = make_request()
        with self.assertRaises(ValueError):  # noqa: PT027
            intent.set_intent(request, "url", 1, None)
        with self.assertRaises(ValueError):  # noqa: PT027
            intent.set_intent(request, "session", 1, "teacher")
        with self.assertRaises(ValueError):  # noqa: PT027
            intent.set_intent(request, "session", "1", None)

    def test_tampered_session_data_is_none(self):
        now = timezone.now().isoformat()
        for raw in [
            {"kind": "url", "pk": 1, "role": None, "created": now},
            {"kind": "session", "pk": "1", "role": None, "created": now},
            {"kind": "session", "pk": None, "role": None, "created": now},
            {"kind": "session", "pk": 1, "role": "teacher", "created": now},
            {"kind": "session", "pk": 1, "role": None},
            {"kind": "session", "pk": 1, "role": None, "created": "yesterday"},
            "https://evil.example/",
        ]:
            with self.subTest(raw=raw):
                request = make_request()
                request.session[intent.SESSION_KEY] = raw
                assert intent.get_intent(request) is None

    def test_intent_older_than_a_day_is_ignored_and_cleared(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        later = timezone.now() + timedelta(hours=24, minutes=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            assert intent.get_intent(request) is None
        assert intent.SESSION_KEY not in request.session

    def test_intent_under_a_day_old_is_kept(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        later = timezone.now() + timedelta(hours=23)
        with mock.patch("django.utils.timezone.now", return_value=later):
            assert intent.get_intent(request) is not None

    def test_clear_intent_drops_all_three_keys(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "guardian")
        intent.set_pending_role(request, "guardian")
        intent.set_last_student(request, 8)
        intent.clear_intent(request)
        assert intent.SESSION_KEY not in request.session
        assert intent.ROLE_KEY not in request.session
        assert intent.LAST_STUDENT_KEY not in request.session

    def test_pending_role_on_class_swaps_role(self):
        request = make_request()
        intent.set_intent(request, "session", 3, "mentor")
        intent.set_pending_role(request, "guardian")
        assert request.session[intent.ROLE_KEY] == "guardian"
        found = intent.get_intent(request)
        assert found["kind"] == "session"
        assert found["role"] == "guardian"

    def test_pending_role_guardian_on_meeting_becomes_none_kind(self):
        request = make_request()
        intent.set_intent(request, "meeting", 3, "mentor")
        intent.set_pending_role(request, "guardian")
        found = intent.get_intent(request)
        assert found["kind"] == "none"
        assert found["pk"] is None
        assert found["role"] == "guardian"

    def test_pending_role_mentor_keeps_meeting(self):
        request = make_request()
        intent.set_intent(request, "meeting", 3, None)
        intent.set_pending_role(request, "mentor")
        found = intent.get_intent(request)
        assert found["kind"] == "meeting"
        assert found["role"] == "mentor"

    def test_pending_role_without_intent_only_stores_role(self):
        request = make_request()
        intent.set_pending_role(request, "mentor")
        assert request.session[intent.ROLE_KEY] == "mentor"
        assert intent.get_intent(request) is None

    def test_pending_role_rejects_unknown_role(self):
        with self.assertRaises(ValueError):  # noqa: PT027
            intent.set_pending_role(make_request(), "teacher")


@override_settings(SECURE_SSL_REDIRECT=False)
class RouterTest(TestCase):
    def setUp(self):
        self.session = SessionFactory(is_active=True)
        self.meeting = make_meeting()
        self.welcome = reverse("welcome")
        self.home = reverse("account_home")

    def route(self, user, kind=None, pk=None, role=None, new_student=False):  # noqa: FBT002
        request = make_request(user)
        if kind:
            intent.set_intent(request, kind, pk, role, new_student)
        return request, intent.next_url(request)

    # Step 2: no pending role goes to the role step.

    def test_roleless_user_goes_to_welcome_for_any_intent(self):
        user = CDCUserFactory(first_name="Nia")
        for kind, pk, role in [
            ("session", self.session.pk, "guardian"),
            ("session", self.session.pk, "mentor"),
            ("session", self.session.pk, None),
            ("meeting", self.meeting.pk, "mentor"),
            ("none", None, "guardian"),
        ]:
            with self.subTest(kind=kind, role=role):
                _, url = self.route(user, kind, pk, role)
                assert url == self.welcome

    def test_roleless_mentor_intent_gets_the_volunteer_step(self):
        user = CDCUserFactory(first_name="Nia")
        request, url = self.route(user, "meeting", self.meeting.pk, "mentor")
        assert url == self.welcome
        assert intent.current_step(request) == "mentor"
        found = intent.get_intent(request)
        assert found["kind"] == "meeting"
        assert found["role"] == "mentor"

    def test_roleless_enroll_intent_skips_the_role_step(self):
        user = CDCUserFactory(first_name="Nia")
        request, _ = self.route(user, "session", self.session.pk, "guardian")
        assert intent.current_step(request) == "guardian"

    def test_browsed_class_keeps_the_role_step(self):
        user = CDCUserFactory(first_name="Nia")
        request, _ = self.route(user, "session", self.session.pk, None)
        assert intent.current_step(request) == "role"

    def test_chosen_role_beats_the_intent_role(self):
        user = CDCUserFactory(first_name="Nia")
        request = make_request(user)
        intent.set_intent(request, "session", self.session.pk, "guardian")
        request.session[intent.ROLE_KEY] = "mentor"
        assert intent.pending_role(request) == "mentor"
        assert intent.current_step(request) == "mentor"

    def test_saved_role_beats_the_chosen_role(self):
        user, _ = make_mentor()
        request = make_request(user)
        request.session[intent.ROLE_KEY] = "guardian"
        assert intent.pending_role(request) == "mentor"

    def test_roleless_user_without_intent_goes_to_welcome(self):
        _, url = self.route(CDCUserFactory(first_name="Nia"))
        assert url == self.welcome

    def test_unknown_role_counts_as_no_role(self):
        user = CDCUserFactory(role="teacher", first_name="Tom")
        request, url = self.route(user, "session", self.session.pk, "guardian")
        assert url == self.welcome
        # The intent's role is the pending role; the saved "teacher" is no role.
        assert intent.current_step(request) == "guardian"
        assert intent.user_role(user) is None

    def test_anonymous_user_goes_to_welcome(self):
        _, url = self.route(AnonymousUser(), "session", self.session.pk, None)
        assert url == self.welcome

    # Steps 3, 4 and 5: guardian pages and the volunteer step.

    def test_guardian_with_students_missing_phone_or_zip_gets_about_only(self):
        for phone, zip_code in [("", "60605"), ("312-555-0100", ""), ("", "")]:
            with self.subTest(phone=phone, zip=zip_code):
                user, _ = make_guardian(phone=phone, zip_code=zip_code)
                request, url = self.route(user, "session", self.session.pk, "guardian")
                assert url == self.welcome
                assert intent.current_step(request) == "guardian-about"
                assert intent.get_intent(request) is not None

    def test_guardian_without_students_or_contact_gets_the_full_page(self):
        user, _ = make_guardian(phone="", zip_code="", students=0)
        request, url = self.route(user, "session", self.session.pk, "guardian")
        assert url == self.welcome
        assert intent.current_step(request) == "guardian"

    def test_guardian_without_a_row_gets_the_full_page(self):
        user = CDCUserFactory(role="guardian", first_name="Pat")
        request, _ = self.route(user, "session", self.session.pk, "guardian")
        assert intent.current_step(request) == "guardian"

    def test_mentor_missing_birthday_phone_or_zip_gets_the_volunteer_step(self):
        for field in ("birthday", "phone", "zip"):
            with self.subTest(missing=field):
                user, mentor = make_mentor()
                setattr(mentor, field, None if field != "zip" else "")
                mentor.save()
                request, url = self.route(user, "meeting", self.meeting.pk, "mentor")
                assert url == self.welcome
                assert intent.current_step(request) == "mentor"
                assert intent.get_intent(request) is not None

    def test_complete_mentor_has_no_step(self):
        user, _ = make_mentor()
        request = make_request(user)
        assert intent.current_step(request) is None

    def test_guardian_without_students_goes_to_welcome(self):
        user, _ = make_guardian(students=0)
        request, url = self.route(user, "session", self.session.pk, "guardian")
        assert url == self.welcome
        assert intent.current_step(request) == "student"

    def test_new_student_without_last_student_goes_to_welcome(self):
        user, _ = make_guardian()
        request, url = self.route(
            user, "session", self.session.pk, "guardian", new_student=True
        )
        assert url == self.welcome
        assert intent.current_step(request) == "student"

    def test_new_student_with_last_student_goes_to_sign_up(self):
        user, guardian = make_guardian()
        student = guardian.get_students().first()
        request = make_request(user)
        intent.set_intent(
            request, "session", self.session.pk, "guardian", new_student=True
        )
        intent.set_last_student(request, student.pk)
        assert intent.next_url(request) == reverse(
            "session-sign-up",
            kwargs={"pk": self.session.pk, "student_id": student.pk},
        )

    def test_other_guardians_student_is_not_a_last_student(self):
        user, _ = make_guardian()
        _, other = make_guardian()
        request = make_request(user)
        intent.set_intent(
            request, "session", self.session.pk, "guardian", new_student=True
        )
        intent.set_last_student(request, other.get_students().first().pk)
        assert intent.next_url(request) == self.welcome

    # Step 6: destinations.

    def test_guardian_with_class_intent_goes_to_class(self):
        user, _ = make_guardian()
        _, url = self.route(user, "session", self.session.pk, "guardian")
        assert url == reverse("session-detail", kwargs={"pk": self.session.pk})

    def test_guardian_with_last_student_goes_to_sign_up(self):
        user, guardian = make_guardian()
        student = guardian.get_students().first()
        request = make_request(user)
        intent.set_intent(request, "session", self.session.pk, "guardian")
        intent.set_last_student(request, student.pk)
        assert intent.next_url(request) == reverse(
            "session-sign-up",
            kwargs={"pk": self.session.pk, "student_id": student.pk},
        )

    def test_parent_window_closed_goes_to_class_not_sign_up(self):
        far = SessionFactory(
            is_active=True, start_date=timezone.now() + timedelta(days=40)
        )
        user, guardian = make_guardian()
        request = make_request(user)
        intent.set_intent(request, "session", far.pk, "guardian")
        intent.set_last_student(request, guardian.get_students().first().pk)
        assert intent.next_url(request) == reverse(
            "session-detail", kwargs={"pk": far.pk}
        )

    def test_external_enrollment_goes_to_class_not_sign_up(self):
        external = SessionFactory(
            is_active=True, external_enrollment_url="https://tickets.example/x"
        )
        user, guardian = make_guardian()
        request = make_request(user)
        intent.set_intent(request, "session", external.pk, "guardian")
        intent.set_last_student(request, guardian.get_students().first().pk)
        assert intent.next_url(request) == reverse(
            "session-detail", kwargs={"pk": external.pk}
        )

    def test_mentor_with_class_intent_goes_to_class(self):
        user, _ = make_mentor()
        _, url = self.route(user, "session", self.session.pk, "mentor")
        assert url == reverse("session-detail", kwargs={"pk": self.session.pk})

    def test_mentor_with_meeting_intent_goes_to_meeting(self):
        user, _ = make_mentor()
        _, url = self.route(user, "meeting", self.meeting.pk, "mentor")
        assert url == self.meeting.get_absolute_url()

    def test_mentor_with_no_zip_and_no_intent_gets_the_volunteer_step(self):
        user, _ = make_mentor(zip_code="")
        request, url = self.route(user)
        assert url == self.welcome
        assert intent.current_step(request) == "mentor"

    def test_no_intent_goes_home(self):
        for user in (make_guardian()[0], make_mentor()[0]):
            _, url = self.route(user)
            assert url == self.home

    def test_guardian_just_added_student_without_intent_goes_to_welcome_done(self):
        user, guardian = make_guardian()
        request = make_request(user)
        intent.set_last_student(request, guardian.get_students().first().pk)
        assert intent.next_url(request) == reverse("welcome-done")
        assert intent.LAST_STUDENT_KEY not in request.session

    def test_intent_cleared_after_destination(self):
        user, _ = make_mentor()
        request, url = self.route(user, "meeting", self.meeting.pk, "mentor")
        assert url == self.meeting.get_absolute_url()
        assert intent.get_intent(request) is None
        assert intent.SESSION_KEY not in request.session
        # The next call has no intent, so it takes the normal default.
        assert intent.next_url(request) == self.home

    def test_intent_kept_while_a_step_is_pending(self):
        user, _ = make_guardian(zip_code="")
        request, _ = self.route(user, "session", self.session.pk, "guardian")
        assert intent.get_intent(request) is not None

    def test_router_only_returns_reversed_paths(self):
        user, _ = make_guardian()
        request = make_request(user, data={"next": "https://evil.example/"})
        intent.intent_from_legacy_next(request)
        assert intent.next_url(request) == self.home

    # Stale objects.

    def test_inactive_session_clears_and_goes_home(self):
        inactive = SessionFactory(is_active=False)
        user, _ = make_guardian()
        request, url = self.route(user, "session", inactive.pk, "guardian")
        assert url == self.home
        assert intent.get_intent(request) is None

    def test_missing_session_clears_and_goes_home(self):
        user, _ = make_mentor()
        request, url = self.route(user, "session", 999999, "mentor")
        assert url == self.home
        assert intent.get_intent(request) is None

    def test_inactive_meeting_clears_and_goes_home(self):
        inactive = make_meeting(is_active=False)
        user, _ = make_mentor()
        request, url = self.route(user, "meeting", inactive.pk, "mentor")
        assert url == self.home
        assert intent.get_intent(request) is None

    def test_missing_meeting_clears_and_goes_home(self):
        user, _ = make_mentor()
        request, url = self.route(user, "meeting", 999999, "mentor")
        assert url == self.home
        assert intent.get_intent(request) is None

    def test_expired_intent_is_ignored_by_router(self):
        user, _ = make_mentor()
        request = make_request(user)
        intent.set_intent(request, "meeting", self.meeting.pk, "mentor")
        later = timezone.now() + timedelta(hours=25)
        with mock.patch("django.utils.timezone.now", return_value=later):
            assert intent.next_url(request) == self.home

    # Step 1: role mismatch.

    def test_role_mismatch_goes_to_object_page(self):
        user, _ = make_guardian()
        request, url = self.route(user, "meeting", self.meeting.pk, "mentor")
        assert url == self.meeting.get_absolute_url()
        assert flashed(request) == [intent.MISMATCH_MESSAGE["guardian"]]
        assert intent.get_intent(request) is None

    def test_guardian_with_meeting_intent_and_no_role_is_a_mismatch(self):
        user, _ = make_guardian()
        request, url = self.route(user, "meeting", self.meeting.pk, None)
        assert url == self.meeting.get_absolute_url()
        assert flashed(request) == [intent.MISMATCH_MESSAGE["guardian"]]

    def test_mentor_with_parent_class_intent_is_a_mismatch(self):
        user, _ = make_mentor()
        request, url = self.route(user, "session", self.session.pk, "guardian")
        assert url == reverse("session-detail", kwargs={"pk": self.session.pk})
        assert flashed(request) == [intent.MISMATCH_MESSAGE["mentor"]]
        assert intent.get_intent(request) is None

    def test_mentor_with_none_kind_intent_goes_to_account_home(self):
        user, _ = make_mentor()
        request, url = self.route(user, "none", None, "guardian", new_student=True)
        assert url == self.home
        assert flashed(request) == [intent.MISMATCH_MESSAGE["mentor"]]

    def test_mismatch_skips_the_other_roles_forms(self):
        # A guardian with no phone would hit step 3 first, but step 1 runs first.
        user, _ = make_guardian(phone="", zip_code="")
        request, url = self.route(user, "meeting", self.meeting.pk, "mentor")
        assert url == self.meeting.get_absolute_url()

    def test_matching_role_flashes_nothing(self):
        user, _ = make_guardian()
        request, _ = self.route(user, "session", self.session.pk, "guardian")
        assert flashed(request) == []

    def test_browsed_class_then_volunteer_no_mismatch(self):
        # A role-less user browsed a class (role=None), then chose Volunteer and
        # finished; the saved role is now mentor.
        request = make_request(CDCUserFactory(first_name="Nia"))
        intent.set_intent(request, "session", self.session.pk, None)
        assert intent.next_url(request) == self.welcome

        user, _ = make_mentor()
        request.user = user
        assert intent.next_url(request) == reverse(
            "session-detail", kwargs={"pk": self.session.pk}
        )
        assert flashed(request) == []

    def test_browsed_class_is_never_a_mismatch_for_a_guardian(self):
        user, _ = make_guardian()
        request, url = self.route(user, "session", self.session.pk, None)
        assert url == reverse("session-detail", kwargs={"pk": self.session.pk})
        assert flashed(request) == []

    def test_switched_guardian_on_meeting_is_not_a_mismatch(self):
        # set_pending_role rewrote the intent to kind none, so step 1 stays quiet.
        user, _ = make_guardian()
        request = make_request(user)
        intent.set_intent(request, "meeting", self.meeting.pk, "mentor")
        intent.set_pending_role(request, "guardian")
        assert intent.next_url(request) == self.home
        assert flashed(request) == []
