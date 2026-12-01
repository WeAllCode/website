from django.contrib import messages
from django.shortcuts import redirect

from coderdojochi.onboarding import intent


class RoleTemplateMixin:
    def get_template_names(self):
        role = intent.user_role(self.request.user)

        if self.request.user.is_authenticated and role:
            return [f"{role}/{self.template_name}"]

        return [self.template_name]


class RoleRedirectMixin:
    def dispatch(self, request, *args, **kwargs):
        session_obj = kwargs.get("session_obj")
        user = request.user

        if user.is_authenticated and session_obj and not intent.user_role(user):
            messages.warning(
                request,
                "Please select one of the following options to continue.",
            )

            intent.set_intent(
                request,
                "session",
                session_obj.pk,
                "guardian" if "enroll" in request.GET else None,
            )

            return redirect("welcome")

        return super().dispatch(
            request,
            *args,
            **kwargs,
        )
