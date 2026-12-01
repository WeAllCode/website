import logging
from datetime import timedelta

import arrow
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.html import strip_tags
from django.views.generic import TemplateView
from django.views.generic import View

from coderdojochi.mixins import RoleRedirectMixin
from coderdojochi.mixins import RoleTemplateMixin
from coderdojochi.models import Guardian
from coderdojochi.models import Mentor
from coderdojochi.models import MentorOrder
from coderdojochi.models import Order
from coderdojochi.models import PartnerPasswordAccess
from coderdojochi.models import Session
from coderdojochi.models import Student
from coderdojochi.onboarding import intent
from coderdojochi.util import email

from . import guardian
from . import mentor
from . import public
from .calendar import CalendarView

logger = logging.getLogger(__name__)

# this will assign User to our custom CDCUser
User = get_user_model()


def session_confirm_mentor(request, session_obj, order):
    merge_global_data = {
        "first_name": request.user.first_name,
        "last_name": request.user.last_name,
        "class_code": session_obj.course.code,
        "class_title": session_obj.course.title,
        "class_description": session_obj.course.description,
        "class_start_date": (
            arrow.get(session_obj.mentor_start_date)
            .to("local")
            .format("dddd, MMMM D, YYYY")
        ),
        "class_start_time": (
            arrow.get(session_obj.mentor_start_date).to("local").format("h:mma")
        ),
        "class_end_date": (
            arrow.get(session_obj.mentor_end_date)
            .to("local")
            .format("dddd, MMMM D, YYYY")
        ),
        "class_end_time": (
            arrow.get(session_obj.mentor_end_date).to("local").format("h:mma")
        ),
        "class_location_name": session_obj.location.name,
        "class_location_address": session_obj.location.address,
        "class_location_city": session_obj.location.city,
        "class_location_state": session_obj.location.state,
        "class_location_zip": session_obj.location.zip,
        "class_additional_info": session_obj.additional_info,
        "class_url": f"{settings.SITE_URL}{session_obj.get_absolute_url()}",
        "class_calendar_url": (f"{settings.SITE_URL}{session_obj.get_calendar_url()}"),
        "microdata_start_date": (
            arrow.get(session_obj.mentor_start_date).to("local").isoformat()
        ),
        "microdata_end_date": (
            arrow.get(session_obj.mentor_end_date).to("local").isoformat()
        ),
        "order_id": order.id,
        "online_video_link": session_obj.online_video_link,
        "online_video_description": session_obj.online_video_description,
    }

    email(
        subject="Mentoring confirmation for {} class".format(
            arrow.get(session_obj.mentor_start_date).to("local").format("MMMM D"),
        ),
        template_name="class_confirm_mentor",
        merge_global_data=merge_global_data,
        recipients=[request.user.email],
        preheader="It's time to use your powers for good.",
    )


def session_confirm_guardian(request, session_obj, order, student):
    merge_global_data = {
        "first_name": request.user.first_name,
        "last_name": request.user.last_name,
        "student_first_name": student.first_name,
        "student_last_name": student.last_name,
        "class_code": session_obj.course.code,
        "class_title": session_obj.course.title,
        "class_description": session_obj.course.description,
        "class_start_date": (
            arrow.get(session_obj.start_date).to("local").format("dddd, MMMM D, YYYY")
        ),
        "class_start_time": (
            arrow.get(session_obj.start_date).to("local").format("h:mma")
        ),
        "class_end_date": (
            arrow.get(session_obj.end_date).to("local").format("dddd, MMMM D, YYYY")
        ),
        "class_end_time": (arrow.get(session_obj.end_date).to("local").format("h:mma")),
        "class_location_name": session_obj.location.name,
        "class_location_address": session_obj.location.address,
        "class_location_city": session_obj.location.city,
        "class_location_state": session_obj.location.state,
        "class_location_zip": session_obj.location.zip,
        "class_additional_info": session_obj.additional_info,
        "class_url": session_obj.get_absolute_url(),
        "class_calendar_url": session_obj.get_calendar_url(),
        "microdata_start_date": (
            arrow.get(session_obj.start_date).to("local").isoformat()
        ),
        "microdata_end_date": (arrow.get(session_obj.end_date).to("local").isoformat()),
        "order_id": order.id,
        "online_video_link": session_obj.online_video_link,
        "online_video_description": session_obj.online_video_description,
    }

    email(
        subject=f"Upcoming class confirmation for {student.full_name}",
        template_name="class_confirm_guardian",
        merge_global_data=merge_global_data,
        recipients=[request.user.email],
        preheader=(
            "Magical wizards have generated this confirmation. All thanks to"
            " the mystical power of coding."
        ),
    )


class SessionDetailView(View):
    def get(self, request, *args, **kwargs):
        pk = kwargs["pk"]
        session = get_object_or_404(Session, id=pk)

        if session.password and not self.validate_partner_session_access(
            request,
            pk,
        ):
            return redirect(reverse("session-password", kwargs=kwargs))

        if request.user.is_authenticated:
            role = intent.user_role(request.user)
            if role is None:
                intent.set_intent(request, "session", pk, None)
                return redirect("welcome")
            if role == "mentor":
                return mentor.SessionDetailView.as_view()(
                    request,
                    *args,
                    **kwargs,
                )
            return guardian.SessionDetailView.as_view()(
                request,
                *args,
                **kwargs,
            )
        return public.SessionDetailView.as_view()(request, *args, **kwargs)

    def validate_partner_session_access(self, request, pk):
        authed_sessions = request.session.get("authed_partner_sessions")

        if authed_sessions and pk in authed_sessions:
            if request.user.is_authenticated:
                PartnerPasswordAccess.objects.get_or_create(
                    session_id=pk,
                    user=request.user,
                )
            return True

        if request.user.is_authenticated:
            try:
                PartnerPasswordAccess.objects.get(
                    session_id=pk,
                    user_id=request.user.id,
                )
            except PartnerPasswordAccess.DoesNotExist:
                return False
            else:
                return True

        else:
            return False


CANCEL_REASON_MAX = 255  # Order.cancel_reason max_length

# Mentors can't drop a class this close to their arrival time (#843); staff can.
MENTOR_CANCEL_CUTOFF = timedelta(hours=24)
TOO_LATE_TO_CANCEL = (
    "It's less than 24 hours before this class, so you can't cancel online."
    " Please email hello@weallcode.org so we can plan around it."
)


# Under-18 volunteers skip the background check once staff confirm their age (#553).
MINOR_WAIVER_MESSAGE = (
    "Volunteers under 18 don't need a background check, but we need to confirm your"
    " age first. Please email hello@weallcode.org and we'll set you up."
)


def mentor_cancel_too_late(user, session_obj):
    if user.is_staff:
        return False
    return session_obj.mentor_start_date - timezone.now() < MENTOR_CANCEL_CUTOFF


class SessionSignUpView(RoleRedirectMixin, RoleTemplateMixin, TemplateView):
    template_name = "session_sign_up.html"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        session_obj = get_object_or_404(Session, id=kwargs["pk"])
        kwargs["session_obj"] = session_obj

        if (
            session_obj.password
            and not SessionDetailView().validate_partner_session_access(
                request,
                session_obj.pk,
            )
        ):
            return redirect("session-password", pk=session_obj.pk)

        role = intent.user_role(request.user)

        if role == "mentor":
            session_orders = MentorOrder.objects.filter(
                session=session_obj,
                is_active=True,
            )
            kwargs["mentor"] = get_object_or_404(Mentor, user=request.user)
            kwargs["user_signed_up"] = session_orders.filter(
                mentor=kwargs["mentor"],
            ).exists()

        elif role == "guardian":
            kwargs["guardian"] = get_object_or_404(Guardian, user=request.user)
            kwargs["student"] = get_object_or_404(
                Student,
                id=kwargs.get("student_id"),
                guardian=kwargs["guardian"],
            )
            kwargs["user_signed_up"] = kwargs["student"].is_registered_for_session(
                session_obj
            )

        access_dict = self.check_access(request, *args, **kwargs)

        if access_dict.get("message"):
            if access_dict.get("redirect") == "account_home":
                messages.warning(request, access_dict["message"])
            else:
                messages.error(request, access_dict["message"])

            return redirect(access_dict["redirect"])

        return super().dispatch(
            request,
            *args,
            **kwargs,
        )

    def check_access(self, request, *args, **kwargs):
        BG_CHECK_LINK = "https://app.sterlingvolunteers.com/promoorder/3df76c55-9961-46e1-8e5f-f6b38e2ec4dc"

        access_dict = {}
        # Returns a message and redirect url if not working as dict
        if kwargs.get("mentor"):
            if kwargs["mentor"].awaiting_minor_waiver:
                access_dict = {
                    "message": MINOR_WAIVER_MESSAGE,
                    "redirect": kwargs["session_obj"].get_absolute_url(),
                }
            elif kwargs["mentor"].needs_background_check:
                access_dict = {
                    "message": (
                        "You cannot sign up for a class until you <a"
                        f' href="{BG_CHECK_LINK}" target="_blank">fill out the'
                        " background search form</a>."
                    ),
                    "redirect": kwargs["session_obj"].get_absolute_url(),
                }

        if kwargs.get("student"):
            closed = self.new_sign_up_closed(
                kwargs["session_obj"],
                kwargs["user_signed_up"],
            )
            if closed:
                return {
                    "message": closed,
                    "redirect": kwargs["session_obj"].get_absolute_url(),
                }

            limits = self.student_limitations(
                kwargs["student"],
                kwargs["session_obj"],
                kwargs["user_signed_up"],
            )
            if limits:
                access_dict = {
                    "message": limits,
                    "redirect": kwargs["session_obj"].get_absolute_url(),
                }

        return access_dict

    def new_sign_up_closed(self, session_obj, user_signed_up):
        """Why a parent can't sign up here yet, or False. Cancelling stays open."""
        if user_signed_up:
            return False

        if session_obj.external_enrollment_url:
            return "Sign-ups for this class happen on the organizer's site."

        # MAX_DAYS_FOR_PARENTS (30) days before the class start time
        open_signup_time = (
            arrow.get(session_obj.start_date)
            .to(
                settings.TIME_ZONE,
            )
            .shift(days=-settings.MAX_DAYS_FOR_PARENTS)
        )

        if open_signup_time > arrow.now():
            return (
                "Sign-ups for this class aren't open yet. They open"
                f" {open_signup_time.humanize(arrow.now())}."
            )

        return False

    def student_limitations(self, student, session_obj, user_signed_up):
        if not student.is_within_gender_limitation(
            session_obj.gender_limitation,
        ):
            return (
                "Sorry, this class is limited to"
                f" {session_obj.gender_limitation}s this time around."
            )

        if not student.is_within_age_range(
            session_obj.minimum_age,
            session_obj.maximum_age,
        ):
            return (
                "Sorry, this class is limited to students between ages"
                f" {session_obj.minimum_age} and {session_obj.maximum_age}."
            )

        if (
            not user_signed_up
            and session_obj.capacity <= session_obj.get_active_student_count()
        ):
            return (
                "Sorry this class has sold out. Please sign up for the wait"
                " list and/or check back later."
            )

        return False

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["session"] = kwargs["session_obj"]
        context["user_signed_up"] = kwargs.get("user_signed_up")
        context["student"] = kwargs.get("student")
        context["too_late_to_cancel"] = bool(
            kwargs.get("mentor")
            and kwargs.get("user_signed_up")
            and mentor_cancel_too_late(self.request.user, kwargs["session_obj"])
        )
        context["too_late_message"] = TOO_LATE_TO_CANCEL
        return context

    def post(self, request, *args, **kwargs):
        session_obj = kwargs["session_obj"]
        user_signed_up = kwargs["user_signed_up"]
        mentor = kwargs.get("mentor")
        guardian = kwargs.get("guardian")
        student = kwargs.get("student")

        if user_signed_up:
            if mentor and mentor_cancel_too_late(request.user, session_obj):
                messages.error(request, TOO_LATE_TO_CANCEL)
                return redirect(session_obj.get_absolute_url())
            if mentor:
                order = get_object_or_404(
                    MentorOrder,
                    mentor=mentor,
                    session=session_obj,
                )
            elif student:
                order = get_object_or_404(
                    Order,
                    student=student,
                    session=session_obj,
                    is_active=True,
                )
                # Optional, from the guardian's cancel form (#930).
                reason = request.POST.get("cancel_reason", "").strip()
                order.cancel_reason = reason[:CANCEL_REASON_MAX]
            order.is_active = False
            order.save()

            messages.success(request, "Thanks for letting us know!")
        else:
            ip = request.META["REMOTE_ADDR"]

            if not settings.DEBUG:
                ip = request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get(
                    "REMOTE_ADDR"
                )

            if mentor:
                order, created = MentorOrder.objects.get_or_create(
                    mentor=mentor,
                    session=session_obj,
                )
            else:
                order, created = Order.objects.get_or_create(
                    guardian=guardian,
                    student=student,
                    session=session_obj,
                )

            order.ip = ip
            order.is_active = True
            if not mentor:
                order.cancel_reason = ""
            order.save()

            messages.success(request, "Success! See you there!")

            if mentor:
                session_confirm_mentor(request, session_obj, order)
            else:
                session_confirm_guardian(request, session_obj, order, student)

        return redirect(session_obj.get_absolute_url())


class PasswordSessionView(TemplateView):
    template_name = "session_partner_password.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        session_obj = get_object_or_404(Session, id=kwargs.get("pk"))

        context["partner_message"] = session_obj.partner_message

        return context

    def post(self, request, *args, **kwargs):
        session_obj = get_object_or_404(Session, id=kwargs.get("pk"))
        password_input = request.POST.get("password")

        context = self.get_context_data(**kwargs)

        if not password_input:
            context["error"] = "Must enter a password."
            return render(request, self.template_name, context)

        if session_obj.password != password_input:
            context["error"] = "Invalid password."
            return render(request, self.template_name, context)

        # Get from user session or create an empty set
        authed_partner_sessions = request.session.get(
            "authed_partner_sessions",
            [],
        )

        # Add course session id to user session
        authed_partner_sessions.append(kwargs.get("pk"))

        # Remove duplicates
        authed_partner_sessions = list(set(authed_partner_sessions))

        # Store it.
        request.session["authed_partner_sessions"] = authed_partner_sessions

        if request.user.is_authenticated:
            PartnerPasswordAccess.objects.get_or_create(
                session=session_obj,
                user=request.user,
            )

        return redirect(session_obj)


class SessionCalendarView(CalendarView):
    event_type = "class"
    event_kwarg = "pk"
    event_class = Session

    def get_summary(self, request, event_obj):
        return f"We All Code: {event_obj.course.code} - {event_obj.course.title}"

    def get_dtstart(self, request, event_obj):
        dtstart = f"{arrow.get(event_obj.start_date).format('YYYYMMDDTHHmmss')}Z"

        if request.user.is_authenticated and request.user.role == "mentor":
            dtstart = (
                f"{arrow.get(event_obj.mentor_start_date).format('YYYYMMDDTHHmmss')}Z"
            )

        return dtstart

    def get_dtend(self, request, event_obj):
        dtend = f"{arrow.get(event_obj.end_date).format('YYYYMMDDTHHmmss')}Z"
        if request.user.is_authenticated and request.user.role == "mentor":
            dtend = f"{arrow.get(event_obj.mentor_end_date).format('YYYYMMDDTHHmmss')}Z"
        return dtend

    def get_description(self, event_obj):
        return strip_tags(event_obj.course.description)

    def get_location(self, request, event_obj):
        # Set default location to the name of the location
        location = f"{event_obj.location.name}"

        # If user has a ticket with us, show online link
        if event_obj.online_video_link and self.request.user.is_authenticated:
            if self.request.user.role == "mentor":
                try:
                    mentor = Mentor.objects.get(user=self.request.user)
                    mentor_signed_up = MentorOrder.objects.filter(
                        session=event_obj,
                        is_active=True,
                        mentor=mentor,
                    ).exists()

                    if mentor_signed_up:
                        location = event_obj.online_video_link

                except Mentor.DoesNotExist:
                    pass

            elif self.request.user.role == "guardian":
                try:
                    guardian = Guardian.objects.get(user=self.request.user)
                    students = guardian.get_students()
                    students_signed_up = Order.objects.filter(
                        session=event_obj,
                        is_active=True,
                        student__in=students,
                    ).exists()

                    if students_signed_up:
                        location = event_obj.online_video_link

                except Guardian.DoesNotExist:
                    pass

        elif event_obj.location.address:
            location = (
                f"{event_obj.location.name}, {event_obj.location.address},"
                f" {event_obj.location.city}, {event_obj.location.state},"
                f" {event_obj.location.zip}"
            )

        return location
