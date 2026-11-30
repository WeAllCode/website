"""The check-in pages keep each row's POST form valid HTML.

A ``<form>`` directly inside a ``<tr>`` is invalid: the parser pulls it out of
the table and its controls only work through the parser's form-element pointer.
Each row's form lives in one of its cells, and the row's other controls name it
with ``form="<id>"``.
"""

from datetime import date
from datetime import timedelta
from html.parser import HTMLParser

from django.contrib.auth import get_user_model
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
from coderdojochi.models import MeetingOrder
from coderdojochi.models import MeetingType
from coderdojochi.models import MentorOrder
from coderdojochi.models import Order
from coderdojochi.models import Student

CONTROLS = {"button", "input", "select", "textarea"}
VOID = {"input", "br", "hr", "img", "meta", "link", "col", "source", "wbr"}


class FormAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.forms = {}  # id -> set of hidden input names
        self.form_ids = []
        self.bad_forms = []  # <form> directly in a <tr>
        self.controls = []  # (tag, attrs, enclosing form id or None) inside a <tr>

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            for ancestor in reversed(self.stack):
                if ancestor[0] in {"td", "th"}:
                    break
                if ancestor[0] == "tr":
                    self.bad_forms.append(attrs.get("id"))
                    break
            self.form_ids.append(attrs.get("id"))
            if attrs.get("id"):
                self.forms[attrs["id"]] = set()
        if tag in CONTROLS:
            form = next((a[1] for a in reversed(self.stack) if a[0] == "form"), None)
            if tag == "input" and attrs.get("type") == "hidden" and form:
                self.forms[form].add(attrs.get("name"))
            if any(a[0] == "tr" for a in self.stack):
                self.controls.append((tag, attrs, form))
        if tag not in VOID:
            self.stack.append((tag, attrs.get("id") if tag == "form" else None))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


@override_settings(SECURE_SSL_REDIRECT=False)
class CheckInFormsTest(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username="staff",
            email="staff@example.com",
            is_staff=True,
        )
        self.client.force_login(self.staff)

    def audit(self, path, needs):
        response = self.client.get(path)
        assert response.status_code == 200
        audit = FormAudit()
        audit.feed(response.content.decode())
        assert audit.bad_forms == [], "<form> directly inside a <tr>"
        assert len(audit.form_ids) == len(set(audit.form_ids)), "form ids"
        submits = [
            c
            for c in audit.controls
            if c[0] == "button"
            or (c[0] == "input" and c[1].get("type") in {"submit", "image"})
        ]
        assert submits, "page has no check-in buttons"
        for tag, attrs, enclosing in audit.controls:
            if attrs.get("type") == "hidden":
                continue
            target = enclosing or attrs.get("form")
            assert target in audit.forms, f"<{tag} {attrs}> has no form"
        for tag, attrs, enclosing in submits:
            assert needs <= audit.forms[enclosing or attrs.get("form")], (
                f"<{tag} {attrs}> form lacks {needs}"
            )
        return audit

    def test_session_check_in(self):
        session = SessionFactory()
        guardian = Guardian.objects.create(
            user=CDCUserFactory(username="guardian"),
        )
        for n, checked_in in enumerate([None, timezone.now()]):
            student = Student.objects.create(
                guardian=guardian,
                first_name=f"Kid{n}",
                last_name="Tester",
                birthday=date(2015, 1, 1),
                gender="other",
            )
            Order.objects.create(
                guardian=guardian,
                session=session,
                student=student,
                check_in=checked_in,
            )
        audit = self.audit(
            reverse("student-check-in", args=[session.pk]),
            {"order_id"},
        )
        # The alternate-guardian text field posts with the row's form.
        names = [c[1].get("name") for c in audit.controls]
        assert "order_alternate_guardian" in names
        for _tag, attrs, enclosing in audit.controls:
            if attrs.get("name") == "order_alternate_guardian":
                assert enclosing or attrs.get("form")

    def test_session_check_in_mentors(self):
        session = SessionFactory()
        for n, checked_in in enumerate([None, timezone.now()]):
            MentorOrder.objects.create(
                mentor=MentorFactory(user=CDCUserFactory(username=f"mentor{n}")),
                session=session,
                check_in=checked_in,
            )
        self.audit(reverse("mentor-check-in", args=[session.pk]), {"order_id"})

    def test_meeting_check_in(self):
        meeting = Meeting.objects.create(
            meeting_type=MeetingType.objects.create(title="Mentor meeting"),
            start_date=timezone.now(),
            end_date=timezone.now() + timedelta(hours=1),
            location=LocationFactory(),
        )
        for n, checked_in in enumerate([None, timezone.now()]):
            MeetingOrder.objects.create(
                mentor=MentorFactory(user=CDCUserFactory(username=f"mentor{n}")),
                meeting=meeting,
                check_in=checked_in,
            )
        self.audit(reverse("meeting-check-in", args=[meeting.pk]), {"order_id"})
