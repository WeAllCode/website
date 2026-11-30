from django import template
from django.utils import timezone

from coderdojochi.models import Meeting
from coderdojochi.models import Session
from coderdojochi.onboarding.intent import peek_intent

register = template.Library()


@register.simple_tag(takes_context=True)
def onboarding_intent(context):
    """The pending intent's kind, title and date, or None. Never writes the session."""
    request = context.get("request")
    if getattr(request, "session", None) is None:
        return None
    intent = peek_intent(request)
    if intent is None:
        return None

    if intent["kind"] == "session":
        obj = (
            Session.objects.select_related("course")
            .filter(pk=intent["pk"], is_active=True)
            .first()
        )
        if obj is None:
            return None
        title, date = obj.course.title, obj.start_date
    elif intent["kind"] == "meeting":
        obj = (
            Meeting.objects.select_related("meeting_type")
            .filter(pk=intent["pk"], is_active=True)
            .first()
        )
        if obj is None:
            return None
        title, date = obj.meeting_type.title, obj.start_date
    else:
        return None

    return {
        "kind": intent["kind"],
        "role": intent["role"],
        "title": title,
        "date": timezone.localtime(date) if date else None,
    }
