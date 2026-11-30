from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.utils import get_next_redirect_url

from coderdojochi.onboarding import intent


class AccountAdapter(DefaultAccountAdapter):
    """Send people where their onboarding intent says, never to a stored URL."""

    def get_login_redirect_url(self, request):
        return intent.next_url(request)

    def get_signup_redirect_url(self, request):
        return intent.next_url(request)

    def post_login(self, request, user, **kwargs):
        # A validated `next` (including Google's, passed as redirect_url) beats the
        # redirect methods above, so the stored intent would outlive this login.
        if kwargs.get("redirect_url") or get_next_redirect_url(request):
            intent.clear_intent(request)
        return super().post_login(request, user, **kwargs)
