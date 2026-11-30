"""Start endpoints: the only views that write an onboarding intent for logged-out visitors.

Each one stores a typed intent from a button click, then sends the visitor to
signup (anonymous) or to wherever the router says (logged in). Never cached,
never indexed, and never linked without ``rel="nofollow"``.
"""

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.urls import reverse
from django.views import View

from coderdojochi.models import Meeting
from coderdojochi.models import Session
from coderdojochi.onboarding import intent
from coderdojochi.views.sessions import SessionDetailView

ROBOTS_TAG = "noindex, nofollow"


class StartView(View):
    kind = "none"
    role = None
    new_student = False

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        response["X-Robots-Tag"] = ROBOTS_TAG
        return response

    def get(self, request, *args, **kwargs):
        if self.kind == "none":
            if not request.user.is_authenticated:
                return redirect_to_login(
                    request.get_full_path(),
                    login_url=reverse("account_login"),
                )
            return self._store_and_go(request, None)

        pk = kwargs["pk"]
        if self.kind == "session":
            denied = self._check_session(request, pk)
            if denied is not None:
                return denied
        else:
            self._check_meeting(request, pk)

        return self._store_and_go(request, pk)

    def _check_session(self, request, pk):
        session_obj = get_object_or_404(Session, pk=pk, is_active=True)
        if (
            session_obj.password
            and not SessionDetailView().validate_partner_session_access(
                request,
                pk,
            )
        ):
            return redirect("session-password", pk=pk)
        return None

    def _check_meeting(self, request, pk):
        meetings = Meeting.objects.filter(is_active=True)
        if not request.user.is_authenticated:
            meetings = meetings.filter(is_public=True)
        get_object_or_404(meetings, pk=pk)

    def _store_and_go(self, request, pk):
        intent.set_intent(request, self.kind, pk, self.role, self.new_student)
        if not request.user.is_authenticated:
            return redirect("account_signup")
        return redirect(intent.next_url(request))
