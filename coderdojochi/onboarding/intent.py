"""Onboarding intent: what a visitor clicked, kept in the session as typed data.

An intent is never a URL. Where to go next is always computed with ``reverse()``
from ``(kind, pk)`` after checking the object still exists, so nothing from a
request can decide a redirect target.
"""

from datetime import datetime
from datetime import timedelta
from urllib.parse import urlsplit

import arrow
from django.conf import settings
from django.contrib import messages
from django.urls import Resolver404
from django.urls import resolve
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import Mentor
from coderdojochi.models import Session

SESSION_KEY = "onboarding_intent"
ROLE_KEY = "onboarding_role"
LAST_STUDENT_KEY = "onboarding_last_student"

KINDS = ("session", "meeting", "none")
ROLES = ("guardian", "mentor")
MAX_AGE = timedelta(hours=24)

MISMATCH_MESSAGE = {
    "guardian": (
        "You're signed in as a parent, so you can't sign up as a volunteer "
        "with this account. Here's the page you were looking at."
    ),
    "mentor": (
        "You're signed in as a volunteer, so you can't enroll students with "
        "this account. Here's the page you were looking at."
    ),
}

# URL names the legacy `?next=` converter accepts, and the intent kind each maps to.
LEGACY_URL_KINDS = {
    "session-detail": "session",
    "session-sign-up": "session",
    "meeting-detail": "meeting",
    "meeting-register": "meeting",
    # The old `/old/meetings/` URLs resolve to redirect routes with these names.
    "legacy-meeting-detail": "meeting",
    "legacy-meeting-register": "meeting",
}


def user_role(user) -> str | None:
    """The user's saved role, or None for no role or any unknown value."""
    role = getattr(user, "role", None)
    return role if role in ROLES else None


def set_intent(
    request,
    kind: str,
    pk: int | None,
    role: str | None,
    new_student: bool = False,  # noqa: FBT001, FBT002
) -> None:
    if kind not in KINDS:
        raise ValueError(f"Unknown intent kind: {kind!r}")
    if role is not None and role not in ROLES:
        raise ValueError(f"Unknown intent role: {role!r}")
    if kind == "none":
        pk = None
    elif not isinstance(pk, int) or isinstance(pk, bool):
        raise ValueError("A session or meeting intent needs an integer pk")

    if role is None:
        existing = get_intent(request)
        if existing and existing["kind"] == kind and existing["pk"] == pk:
            role = existing["role"]
    else:
        # The latest button click wins over an earlier role-screen choice.
        request.session.pop(ROLE_KEY, None)

    request.session[SESSION_KEY] = {
        "kind": kind,
        "pk": pk,
        "role": role,
        "new_student": bool(new_student),
        "created": timezone.now().isoformat(),
    }


def get_intent(request) -> dict | None:
    """The stored intent if it's well formed and under 24 hours old, else None."""
    raw = request.session.get(SESSION_KEY)
    if raw is None:
        return None

    intent = _validate(raw)
    if intent is None:
        request.session.pop(SESSION_KEY, None)
    return intent


def peek_intent(request) -> dict | None:
    """Like get_intent, but never writes the session (safe for template tags)."""
    raw = request.session.get(SESSION_KEY)
    return None if raw is None else _validate(raw)


def _validate(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    pk = raw.get("pk")
    role = raw.get("role")
    bad_role = role is not None and role not in ROLES
    bad_pk = kind != "none" and (not isinstance(pk, int) or isinstance(pk, bool))
    if kind not in KINDS or bad_role or bad_pk:
        return None
    try:
        created = datetime.fromisoformat(raw["created"])
    except (KeyError, TypeError, ValueError):
        return None
    if timezone.is_naive(created) or timezone.now() - created > MAX_AGE:
        return None
    return {
        "kind": kind,
        "pk": None if kind == "none" else pk,
        "role": role,
        "new_student": bool(raw.get("new_student")),
        "created": raw["created"],
    }


def clear_intent(request) -> None:
    for key in (SESSION_KEY, ROLE_KEY, LAST_STUDENT_KEY):
        request.session.pop(key, None)


def set_pending_role(request, role: str) -> None:
    """Role step and switch link. Rewrites the intent so the mismatch rule can't fire."""
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role!r}")
    request.session[ROLE_KEY] = role

    intent = get_intent(request)
    if intent is None:
        return
    if intent["kind"] == "meeting" and role == "guardian":
        # A parent can't attend a mentor meeting.
        intent["kind"] = "none"
        intent["pk"] = None
    intent["role"] = role
    request.session[SESSION_KEY] = intent


def intent_from_legacy_next(request) -> None:
    """Read `?next=` once and store an intent if it names a class or meeting page."""
    url = request.GET.get("next")
    if not url:
        return
    if not url_has_allowed_host_and_scheme(
        url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return
    try:
        match = resolve(urlsplit(url).path)
    except Resolver404:
        return
    kind = LEGACY_URL_KINDS.get(match.url_name)
    pk = match.kwargs.get("pk")
    if kind is None or not isinstance(pk, int):
        return
    role = "guardian" if "enroll" in request.GET else None
    set_intent(request, kind, pk, role)


def set_last_student(request, student_id: int) -> None:
    request.session[LAST_STUDENT_KEY] = int(student_id)


def _guardian(user) -> Guardian | None:
    return Guardian.objects.filter(user=user).first()


def _last_student(request, guardian) -> int | None:
    """The just-added student id, only if it really is this guardian's."""
    student_id = request.session.get(LAST_STUDENT_KEY)
    if not isinstance(student_id, int) or guardian is None:
        return None
    if guardian.get_students().filter(pk=student_id).exists():
        return student_id
    return None


def _object_is_live(intent) -> bool:
    if intent["kind"] == "session":
        return Session.objects.filter(pk=intent["pk"], is_active=True).exists()
    if intent["kind"] == "meeting":
        return Meeting.objects.filter(pk=intent["pk"], is_active=True).exists()
    return True


def _live_intent(request) -> dict | None:
    """get_intent, minus an intent whose class or meeting is gone or inactive."""
    intent = get_intent(request)
    if intent is not None and not _object_is_live(intent):
        # Drop only the intent: a just-added student still decides the default.
        request.session.pop(SESSION_KEY, None)
        return None
    return intent


def _is_mismatch(intent, saved: str | None) -> bool:
    return bool(
        saved
        and (
            (intent["role"] and intent["role"] != saved)
            or (intent["kind"] == "meeting" and saved == "guardian")
            or (intent["kind"] == "none" and saved == "mentor")
        )
    )


def pending_role(request) -> str | None:
    """The role the user has, else the one chosen on the role step, else the intent's."""
    saved = user_role(request.user)
    if saved:
        return saved
    chosen = request.session.get(ROLE_KEY)
    if chosen in ROLES:
        return chosen
    intent = get_intent(request)
    return intent["role"] if intent else None


def _mentor(user) -> Mentor | None:
    return Mentor.objects.filter(user=user).first()


def current_step(request) -> str | None:
    """Which /welcome/ screen applies (router steps 1-5), or None for no step."""
    user = request.user
    intent = _live_intent(request)
    saved = user_role(user)

    if intent and _is_mismatch(intent, saved):
        return None

    pending = pending_role(request)
    if pending is None or not user.is_authenticated:
        return "role"
    if pending == "guardian":
        return _guardian_step(request, user, saved, intent)
    return _mentor_step(user, saved)


def _guardian_step(request, user, saved, intent) -> str | None:
    guardian = _guardian(user)
    has_students = guardian is not None and guardian.get_students().exists()
    # A user with no saved role always gets their page, so the submit saves the role.
    if saved is None or guardian is None or not guardian.phone or not guardian.zip:
        return "guardian-about" if has_students else "guardian"
    if not has_students:
        return "student"
    if intent and intent["new_student"] and _last_student(request, guardian) is None:
        return "student"
    return None


def _mentor_step(user, saved) -> str | None:
    mentor = _mentor(user)
    if (
        saved is None
        or mentor is None
        or not (mentor.birthday and mentor.phone and mentor.zip)
    ):
        return "mentor"
    return None


def _session_destination(request, intent, guardian) -> str:
    session_obj = Session.objects.get(pk=intent["pk"])
    student_id = _last_student(request, guardian)
    if student_id is not None and not session_obj.external_enrollment_url:
        open_time = (
            arrow.get(session_obj.start_date)
            .to(settings.TIME_ZONE)
            .shift(days=-settings.MAX_DAYS_FOR_PARENTS)
        )
        if open_time <= arrow.now():
            return reverse(
                "session-sign-up",
                kwargs={"pk": session_obj.pk, "student_id": student_id},
            )
    return reverse("session-detail", kwargs={"pk": session_obj.pk})


def _object_page(intent) -> str:
    if intent["kind"] == "session":
        return reverse("session-detail", kwargs={"pk": intent["pk"]})
    if intent["kind"] == "meeting":
        return reverse("meeting-detail", kwargs={"pk": intent["pk"]})
    return reverse("account_home")


def next_url(request) -> str:
    """The first thing the user still needs, else the destination. Always a reverse()."""
    user = request.user
    intent = _live_intent(request)
    saved = user_role(user)

    if intent and _is_mismatch(intent, saved):
        destination = _object_page(intent)
        clear_intent(request)
        messages.info(request, MISMATCH_MESSAGE[saved], fail_silently=True)
        return destination

    if current_step(request):
        return reverse("welcome")

    guardian = _guardian(user) if saved == "guardian" else None
    if intent and intent["kind"] == "session":
        destination = _session_destination(request, intent, guardian)
    elif intent and intent["kind"] == "meeting":
        destination = reverse("meeting-detail", kwargs={"pk": intent["pk"]})
    elif _last_student(request, guardian) is not None:
        destination = reverse("welcome-done")
    else:
        destination = reverse("account_home")

    clear_intent(request)
    return destination
