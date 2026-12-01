import logging
from functools import partial

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.generic import TemplateView

from coderdojochi.forms import GuardianForm
from coderdojochi.forms import StudentForm
from coderdojochi.models import Guardian
from coderdojochi.models import Meeting
from coderdojochi.models import Mentor
from coderdojochi.models import Session
from coderdojochi.onboarding import intent
from coderdojochi.onboarding.forms import MentorStartForm
from coderdojochi.util import email

logger = logging.getLogger(__name__)

GUARDIAN_PREFIX = "guardian"
STUDENT_PREFIX = "student"

STEP_TEMPLATES = {
    "role": "onboarding/role.html",
    "guardian": "onboarding/guardian.html",
    "guardian-about": "onboarding/guardian.html",
    "student": "onboarding/guardian.html",
    "mentor": "onboarding/mentor.html",
}

SWITCHES = {
    "guardian": {"role": "mentor", "label": "Not a parent? I'm volunteering"},
    "mentor": {"role": "guardian", "label": "Not volunteering? I'm a parent"},
}


def send_welcome_email(role, user):
    """The welcome email for a new parent or volunteer (sent after commit)."""
    merge_global_data = {
        "user": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
    }

    if role == "mentor":
        # check for next upcoming meeting
        next_meeting = (
            Meeting.objects.filter(is_active=True, is_public=True)
            .order_by("start_date")
            .first()
        )

        if next_meeting:
            merge_global_data["next_intro_meeting_url"] = (
                f"{settings.SITE_URL}{next_meeting.get_absolute_url()}"
            )
            merge_global_data["next_intro_meeting_calendar_url"] = (
                f"{settings.SITE_URL}{next_meeting.get_calendar_url()}"
            )

        email(
            subject="Welcome!",
            template_name="welcome_mentor",
            merge_global_data=merge_global_data,
            recipients=[user.email],
            preheader="Welcome to We All Code! Let's get started..",
        )
    else:
        # check for next upcoming class
        next_class = (
            Session.objects.filter(is_active=True).order_by("start_date").first()
        )

        if next_class:
            merge_global_data["next_class_url"] = (
                f"{settings.SITE_URL}{next_class.get_absolute_url()}"
            )
            merge_global_data["next_class_calendar_url"] = (
                f"{settings.SITE_URL}{next_class.get_calendar_url()}"
            )

        email(
            subject="Welcome!",
            template_name="welcome_guardian",
            merge_global_data=merge_global_data,
            recipients=[user.email],
            preheader="Your adventure awaits!",
        )


def intent_line(request):
    """What the visitor was looking at, for the line at the top of each step."""
    found = intent.get_intent(request)
    if not found:
        return None

    role = intent.pending_role(request)
    if found["kind"] == "session":
        obj = (
            Session.objects.select_related("course")
            .filter(pk=found["pk"], is_active=True)
            .first()
        )
        if obj is None:
            return None
        verb = {"guardian": "Enrolling in", "mentor": "Volunteering at"}.get(
            role, "You were looking at"
        )
        return {"verb": verb, "title": obj.course.title, "when": obj.start_date}
    if found["kind"] == "meeting":
        obj = (
            Meeting.objects.select_related("meeting_type")
            .filter(pk=found["pk"], is_active=True)
            .first()
        )
        if obj is None:
            return None
        verb = "Attending" if role == "mentor" else "You were looking at"
        return {"verb": verb, "title": obj.meeting_type.title, "when": obj.start_date}
    return None


class WelcomeView(View):
    """The onboarding steps. `intent.current_step` says which one applies."""

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        intent.intent_from_legacy_next(request)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        step = intent.current_step(request)
        if step is None:
            return redirect(intent.next_url(request))
        return self.render_step(request, step)

    def post(self, request, *args, **kwargs):
        # The hidden `step` picks the handler, not the current step, so a stale
        # second submit still reaches the duplicate guards.
        handlers = {
            "role": self.post_role,
            "guardian": self.post_guardian,
            "guardian-about": self.post_guardian,
            "student": self.post_student,
            "mentor": self.post_mentor,
        }
        step = request.POST.get("step")
        handler = handlers.get(step)
        if handler is None:
            return self.get(request)
        return handler(request, step)

    # Rendering

    def render_step(self, request, step, **forms):
        user = request.user
        saved = intent.user_role(user)
        pending = intent.pending_role(request)
        guardian = Guardian.objects.filter(user=user).first()
        has_students = guardian is not None and guardian.get_students().exists()

        if "guardian_form" not in forms and step in ("guardian", "guardian-about"):
            forms["guardian_form"] = GuardianForm(
                instance=guardian, prefix=GUARDIAN_PREFIX
            )
        if "student_form" not in forms and step in ("guardian", "student"):
            forms["student_form"] = StudentForm(prefix=STUDENT_PREFIX)
        if "mentor_form" not in forms and step == "mentor":
            forms["mentor_form"] = MentorStartForm(
                instance=Mentor.objects.filter(user=user).first()
            )

        context = {
            "step": step,
            "intent_line": intent_line(request),
            "switch": SWITCHES.get(pending)
            if saved is None and step != "role"
            else None,
            "has_students": has_students,
            **forms,
        }
        return render(request, STEP_TEMPLATES[step], context)

    # Handlers

    def post_role(self, request, step):
        if intent.user_role(request.user):
            return redirect(intent.next_url(request))
        role = request.POST.get("role")
        if role not in intent.ROLES:
            return self.get(request)
        intent.set_pending_role(request, role)
        return redirect(intent.next_url(request))

    def post_guardian(self, request, step):
        # Validate before anything is created: no Guardian row without a saved page.
        guardian_form = GuardianForm(
            request.POST,
            instance=Guardian.objects.filter(user=request.user).first(),
            prefix=GUARDIAN_PREFIX,
        )
        student_form = (
            StudentForm(request.POST, prefix=STUDENT_PREFIX)
            if step == "guardian"
            else None
        )
        forms_valid = [guardian_form.is_valid()]
        if student_form is not None:
            forms_valid.append(student_form.is_valid())
        if not all(forms_valid):
            invalid = {"guardian_form": guardian_form}
            if student_form is not None:
                invalid["student_form"] = student_form
            return self.render_step(request, step, **invalid)

        with transaction.atomic():
            # Lock and re-read the user: a double submit waits here and then sees the role.
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            request.user = user
            role = intent.user_role(user)
            # Already a parent (double submit) on the first-time page, or a volunteer.
            if role == "mentor" or (step == "guardian" and role is not None):
                return redirect(intent.next_url(request))

            # Guardian.user is a ForeignKey, so a second row would break every lookup.
            guardian, _ = Guardian.objects.get_or_create(user=user)
            bound = GuardianForm(
                request.POST, instance=guardian, prefix=GUARDIAN_PREFIX
            )
            bound.is_valid()
            bound.save()
            if role is None:
                user.role = "guardian"
                user.save(update_fields=["role"])
                transaction.on_commit(partial(send_welcome_email, "guardian", user))
            if student_form is not None:
                student = student_form.save(commit=False)
                student.guardian = guardian
                student.save()
                student_form.save_m2m()
                intent.set_last_student(request, student.pk)

        if step == "guardian":
            messages.success(request, "Student Registered.")
        else:
            messages.success(request, "Profile information saved.")
        return redirect(intent.next_url(request))

    def post_student(self, request, step):
        guardian = Guardian.objects.filter(user=request.user).first()
        if intent.user_role(request.user) != "guardian" or guardian is None:
            return redirect(intent.next_url(request))

        form = StudentForm(request.POST, prefix=STUDENT_PREFIX)
        if not form.is_valid():
            return self.render_step(request, step, student_form=form)

        student = form.save(commit=False)
        student.guardian = guardian
        student.save()
        form.save_m2m()
        intent.set_last_student(request, student.pk)
        messages.success(request, "Student Registered.")
        return redirect(intent.next_url(request))

    def post_mentor(self, request, step):
        # Validate before anything is created: Mentor.save() posts to Slack on create.
        form = MentorStartForm(
            request.POST,
            instance=Mentor.objects.filter(user=request.user).first(),
        )
        if not form.is_valid():
            return self.render_step(request, step, mentor_form=form)

        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            request.user = user
            role = intent.user_role(user)
            if role == "guardian":
                return redirect(intent.next_url(request))

            mentor, _ = Mentor.objects.get_or_create(user=user)
            bound = MentorStartForm(request.POST, instance=mentor)
            bound.is_valid()
            bound.save()
            # Only a first submit sends the welcome: a mentor missing a zip just saves.
            if role is None:
                user.role = "mentor"
                user.save(update_fields=["role"])
                transaction.on_commit(partial(send_welcome_email, "mentor", user))

        messages.success(request, "Profile information saved.")
        return redirect(intent.next_url(request))


class WelcomeDoneView(TemplateView):
    """The "N students registered / Find a class / Done" page. Never a router step."""

    template_name = "welcome.html"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if intent.user_role(request.user) != "guardian":
            return redirect("account_home")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        guardian = Guardian.objects.filter(user=self.request.user).first()
        context["students"] = guardian.get_students().count() if guardian else 0
        return context
