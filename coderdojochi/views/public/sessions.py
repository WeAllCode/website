from django.views.generic import DetailView

from ...models import Mentor
from ...models import MentorOrder
from ...models import Session


class SessionDetailView(DetailView):
    model = Session
    template_name = "public/session_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["spots_remaining"] = (
            self.object.capacity - self.object.get_active_student_count()
        ) > 0
        context["active_mentors"] = Mentor.objects.filter(
            id__in=MentorOrder.objects.filter(
                session=self.object,
                is_active=True,
            ).values("mentor__id"),
        )

        return context
