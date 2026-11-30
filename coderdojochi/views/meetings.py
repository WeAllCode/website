import logging

import arrow
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.http import require_POST
from django.views.generic import DetailView
from django.views.generic import ListView

from coderdojochi.models import Meeting
from coderdojochi.models import MeetingOrder
from coderdojochi.models import Mentor
from coderdojochi.onboarding import intent
from coderdojochi.util import deliverable_recipients
from coderdojochi.util import email
from coderdojochi.util import email_daily_limit
from coderdojochi.views.calendar import CalendarView

logger = logging.getLogger(__name__)

# this will assign User to our custom CDCUser
User = get_user_model()


class MeetingsView(ListView):
    model = Meeting
    template_name = "meetings.html"

    def get_queryset(self):
        objects = self.model.objects.filter(end_date__gte=timezone.now())

        if not self.request.user.is_authenticated:
            objects = objects.filter(is_public=True)

        if not self.request.user.is_staff:
            objects = objects.filter(is_active=True)

        return objects


class MeetingDetailView(DetailView):
    model = Meeting
    template_name = "meeting_detail.html"

    def get_queryset(self):
        objects = self.model.objects.filter()

        if not self.request.user.is_authenticated:
            objects = objects.filter(is_public=True)

        if not self.request.user.is_staff:
            objects = objects.filter(is_active=True)

        return objects

    def get(self, request, *args, **kwargs):
        try:
            self.object = self.get_object()
        except Http404:
            return redirect("meetings")

        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        user = self.request.user

        if user.is_authenticated and user.role == "mentor":
            mentor = get_object_or_404(Mentor, user=self.request.user)

            active_meeting_orders = MeetingOrder.objects.filter(
                meeting=self.object,
                is_active=True,
            )
            context["active_meeting_orders"] = active_meeting_orders
            context["mentor_signed_up"] = active_meeting_orders.filter(
                mentor=mentor,
            ).exists()

        return context


class MeetingCalendarView(CalendarView):
    event_type = "meeting"
    event_kwarg = "pk"
    event_class = Meeting

    def get_summary(self, request, event_obj):
        if event_obj.meeting_type.code:
            event_name = f"{event_obj.meeting_type.code} - "
        else:
            event_name = ""

        event_name += event_obj.meeting_type.title
        return f"We All Code: {event_name}"

    def get_dtstart(self, request, event_obj):
        return arrow.get(event_obj.start_date).format("YYYYMMDDTHHmmss")

    def get_dtend(self, request, event_obj):
        return arrow.get(event_obj.end_date).format("YYYYMMDDTHHmmss")

    def get_description(self, event_obj):
        return strip_tags(event_obj.meeting_type.description)

    def get_location(self, request, event_obj):
        pass


@login_required
def meeting_sign_up(request, pk, template_name="meeting_sign_up.html"):
    meetings = Meeting.objects.filter()
    if not request.user.is_staff:
        meetings = meetings.filter(is_active=True)
    meeting_obj = get_object_or_404(meetings, pk=pk)

    role = intent.user_role(request.user)
    if role is None:
        intent.set_intent(request, "meeting", pk, "mentor")
        return redirect("welcome")
    if role == "guardian":
        messages.info(
            request,
            "Meetings are for volunteers. Parents don't need to attend a meeting.",
        )
        return redirect("meeting-detail", pk)

    mentor = get_object_or_404(Mentor, user=request.user)

    meeting_orders = MeetingOrder.objects.filter(
        meeting=meeting_obj,
        is_active=True,
    )

    user_meeting_order = meeting_orders.filter(mentor=mentor)
    if user_meeting_order.count():
        user_signed_up = True
    else:
        user_signed_up = False

    if request.method == "POST":
        if user_signed_up:
            meeting_order = get_object_or_404(
                MeetingOrder,
                meeting=meeting_obj,
                mentor=mentor,
            )
            meeting_order.is_active = False
            meeting_order.save()

            messages.success(request, "Thanks for letting us know!")

        else:
            if not settings.DEBUG:
                ip = request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get(
                    "REMOTE_ADDR"
                )
            else:
                ip = request.META["REMOTE_ADDR"]

            meeting_order, created = MeetingOrder.objects.get_or_create(
                mentor=mentor,
                meeting=meeting_obj,
            )

            meeting_order.ip = ip
            meeting_order.is_active = True
            meeting_order.save()

            messages.success(request, "Success! See you there!")

            merge_global_data = {
                "first_name": request.user.first_name,
                "last_name": request.user.last_name,
                "order_id": meeting_order.id,
                "meeting_title": meeting_obj.meeting_type.title,
                "meeting_description": meeting_obj.meeting_type.description,
                "meeting_start_date": (
                    arrow.get(meeting_obj.start_date)
                    .to("local")
                    .format("dddd, MMMM D, YYYY")
                ),
                "meeting_start_time": (
                    arrow.get(meeting_obj.start_date).to("local").format("h:mma")
                ),
                "meeting_end_date": (
                    arrow.get(meeting_obj.end_date)
                    .to("local")
                    .format("dddd, MMMM D, YYYY")
                ),
                "meeting_end_time": (
                    arrow.get(meeting_obj.end_date).to("local").format("h:mma")
                ),
                "meeting_location_name": meeting_obj.location.name,
                "meeting_location_address": meeting_obj.location.address,
                "meeting_location_city": meeting_obj.location.city,
                "meeting_location_state": meeting_obj.location.state,
                "meeting_location_zip": meeting_obj.location.zip,
                "meeting_additional_info": meeting_obj.additional_info,
                "meeting_url": (f"{settings.SITE_URL}{meeting_obj.get_absolute_url()}"),
                "meeting_calendar_url": (
                    f"{settings.SITE_URL}{meeting_obj.get_calendar_url()}"
                ),
                "microdata_start_date": (
                    arrow.get(meeting_obj.start_date).to("local").isoformat()
                ),
                "microdata_end_date": (
                    arrow.get(meeting_obj.end_date).to("local").isoformat()
                ),
            }

            email(
                subject="Upcoming mentor meeting confirmation",
                template_name="meeting_confirm_mentor",
                merge_global_data=merge_global_data,
                recipients=[request.user.email],
                preheader=(
                    "Thanks for signing up for our next meeting,"
                    f" {request.user.first_name}. We look forward to seeing"
                    " there."
                ),
            )

        return redirect("meeting-detail", meeting_obj.id)

    return render(
        request,
        template_name,
        {"meeting": meeting_obj, "user_signed_up": user_signed_up},
    )


# POST only: a GET (link prefetch, crawler, <img src>) must never send email.
@require_POST
def meeting_announce(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied

    meeting_obj = get_object_or_404(Meeting, pk=pk)

    if not meeting_obj.announced_date:
        merge_data = {}
        merge_global_data = {
            "meeting_title": meeting_obj.meeting_type.title,
            "meeting_description": meeting_obj.meeting_type.description,
            "meeting_start_date": (
                arrow.get(meeting_obj.start_date)
                .to("local")
                .format("dddd, MMMM D, YYYY")
            ),
            "meeting_start_time": (
                arrow.get(meeting_obj.start_date).to("local").format("h:mma")
            ),
            "meeting_end_date": (
                arrow.get(meeting_obj.end_date).to("local").format("dddd, MMMM D, YYYY")
            ),
            "meeting_end_time": (
                arrow.get(meeting_obj.end_date).to("local").format("h:mma")
            ),
            "meeting_location_name": meeting_obj.location.name,
            "meeting_location_address": meeting_obj.location.address,
            "meeting_location_city": meeting_obj.location.city,
            "meeting_location_state": meeting_obj.location.state,
            "meeting_location_zip": meeting_obj.location.zip,
            "meeting_additional_info": meeting_obj.additional_info,
            "meeting_url": (f"{settings.SITE_URL}{meeting_obj.get_absolute_url()}"),
            "meeting_calendar_url": (
                f"{settings.SITE_URL}{meeting_obj.get_calendar_url()}"
            ),
        }

        mentors = Mentor.objects.filter(
            is_active=True,
            user__is_active=True,
        )

        recipients = []
        for mentor in mentors:
            recipients.append(mentor.email)
            merge_data[mentor.email] = {
                "first_name": mentor.first_name,
                "last_name": mentor.last_name,
            }

        # Check the daily limit first, so an over-limit list is never marked announced.
        template_name = "meeting_announcement_mentor"
        deliverable = deliverable_recipients(recipients, template_name)
        if len(deliverable) > email_daily_limit():
            messages.error(
                request,
                f"{len(deliverable)} recipients exceeds the daily email limit of"
                f" {email_daily_limit()}; nothing sent.",
            )
            return redirect("cdc-admin")

        # Mark announced before sending so a retried request never re-mails anyone.
        meeting_obj.announced_date = timezone.now()
        meeting_obj.save()

        try:
            email(
                subject="New meeting announced!",
                template_name=template_name,
                merge_data=merge_data,
                merge_global_data=merge_global_data,
                recipients=recipients,
                preheader=(
                    "A new meeting has been announced."
                    " Come join us for some amazing fun!"
                ),
            )
        except ValueError as e:
            # Raised before any send (no recipients or over the daily limit).
            meeting_obj.announced_date = None
            meeting_obj.save()
            messages.error(request, f"Meeting not announced: {e}")
            return redirect("cdc-admin")

        messages.success(
            request,
            f"Meeting announced to {mentors.count()} mentors.",
        )
    else:
        messages.warning(request, "Meeting already announced.")

    return redirect("cdc-admin")
