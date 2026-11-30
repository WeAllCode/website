from django.conf import settings
from django.conf.urls import include
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path
from django.views import defaults
from django.views.generic import RedirectView

from . import old_views
from .onboarding.start import StartView
from .views import MeetingCalendarView
from .views import MeetingDetailView
from .views import MeetingsView
from .views import PasswordSessionView
from .views import SessionCalendarView
from .views import SessionDetailView
from .views import SessionSignUpView
from .views import WelcomeDoneView
from .views import WelcomeView
from .views import meeting_announce
from .views import meeting_sign_up
from .views.public import MentorDetailView
from .views.public import MentorListView
from .views.public.robots import robots_txt
from .views.unsubscribe import UnsubscribeView

admin.autodiscover()

# Empty to start
urlpatterns = []

# General Pages
urlpatterns += [
    path("", include("weallcode.urls")),
]

# Accounts
urlpatterns += [
    path("account/", include("accounts.urls")),
]

# Old General
urlpatterns += [
    path(
        "old/",
        include(
            [
                # Meetings: legacy links, 301 to /meetings/ (#1668).
                # No announce route: it sends email and nothing links to it.
                path(
                    "meetings/",
                    include(
                        [
                            # /old/meetings/
                            path(
                                "",
                                RedirectView.as_view(
                                    pattern_name="meetings",
                                    permanent=True,
                                    query_string=True,
                                ),
                                name="legacy-meetings",
                            ),
                            # /old/meetings/ID/
                            path(
                                "<int:pk>/",
                                RedirectView.as_view(
                                    pattern_name="meeting-detail",
                                    permanent=True,
                                    query_string=True,
                                ),
                                name="legacy-meeting-detail",
                            ),
                            # /old/meetings/ID/attend/
                            path(
                                "<int:pk>/attend/",
                                RedirectView.as_view(
                                    pattern_name="meeting-attend-start",
                                    permanent=True,
                                    query_string=True,
                                ),
                                name="legacy-meeting-attend-start",
                            ),
                            # /old/meetings/ID/register/
                            path(
                                "<int:pk>/register/",
                                RedirectView.as_view(
                                    pattern_name="meeting-register",
                                    permanent=True,
                                    query_string=True,
                                ),
                                name="legacy-meeting-register",
                            ),
                            # /old/meetings/ID/calendar/
                            path(
                                "<int:pk>/calendar/",
                                RedirectView.as_view(
                                    pattern_name="meeting-calendar",
                                    permanent=True,
                                    query_string=True,
                                ),
                                name="legacy-meeting-calendar",
                            ),
                        ],
                    ),
                ),
            ],
        ),
    ),
]

# Login As
urlpatterns += [
    path("dj-admin/", include("loginas.urls")),
]

# Django Admin
urlpatterns += [
    # /dj-admin/
    path("dj-admin/", admin.site.urls),
]

# Admin
urlpatterns += [
    path(
        "admin/",
        include(
            [
                # Admin
                # /admin/
                path("", old_views.cdc_admin, name="cdc-admin"),
                path(
                    "classes/",
                    include(
                        [
                            # /admin/classes/ID/stats/
                            path(
                                "<int:pk>/stats/",
                                old_views.session_stats,
                                name="stats",
                            ),
                            # /admin/classes/ID/check-in/
                            path(
                                "<int:pk>/check-in/",
                                old_views.session_check_in,
                                name="student-check-in",
                            ),
                            # /admin/classes/ID/check-in-mentors/
                            path(
                                "<int:pk>/check-in-mentors/",
                                old_views.session_check_in_mentors,
                                name="mentor-check-in",
                            ),
                            # /admin/classes/ID/donations/
                            path(
                                "<int:pk>/donations/",
                                old_views.session_donations,
                                name="donations",
                            ),
                        ],
                    ),
                ),
                path(
                    "meetings/",
                    include(
                        [
                            # /admin/meeting/ID/check-in/
                            path(
                                "<int:meeting_id>/check-in/",
                                old_views.meeting_check_in,
                                name="meeting-check-in",
                            ),
                        ],
                    ),
                ),
                # Admin Check System
                # /admin/checksystem/
                path(
                    "checksystem/",
                    old_views.check_system,
                    name="check-system",
                ),
            ],
        ),
    ),
]

# Sessions
urlpatterns += [
    path(
        "classes/",
        include(
            [
                # Classes
                # /classes/
                path(
                    "",
                    RedirectView.as_view(pattern_name="weallcode-programs"),
                    name="sessions",
                ),
                # Individual Class
                # /classes/ID/
                path(
                    "<int:pk>/",
                    SessionDetailView.as_view(),
                    name="session-detail",
                ),
                # Start endpoints: store an onboarding intent, never cached
                path(
                    "<int:pk>/enroll/",
                    StartView.as_view(kind="session", role="guardian"),
                    name="session-enroll-start",
                ),
                path(
                    "<int:pk>/enroll/new-student/",
                    StartView.as_view(
                        kind="session",
                        role="guardian",
                        new_student=True,
                    ),
                    name="session-add-student-start",
                ),
                path(
                    "<int:pk>/volunteer/",
                    StartView.as_view(kind="session", role="mentor"),
                    name="session-volunteer-start",
                ),
                # Password
                # /classes/ID/password/
                path(
                    "<int:pk>/password/",
                    PasswordSessionView.as_view(),
                    name="session-password",
                ),
                # Announce
                # /classes/ID/announce/mentors/
                path(
                    "<int:pk>/announce/mentors/",
                    old_views.session_announce_mentors,
                    name="session-announce-mentors",
                ),
                # /classes/ID/announce/guardians/
                path(
                    "<int:pk>/announce/guardians/",
                    old_views.session_announce_guardians,
                    name="session-announce-guardians",
                ),
                # Calendar
                # /classes/ID/calendar/
                path(
                    "<int:pk>/calendar/",
                    SessionCalendarView.as_view(),
                    name="session-calendar",
                ),
                # Sign up
                # /classes/ID/sign-up/
                path(
                    "<int:pk>/sign-up/",
                    SessionSignUpView.as_view(),
                    name="session-sign-up",
                ),
                # /classes/ID/sign-up/STUDENT-ID/
                path(
                    "<int:pk>/sign-up/<int:student_id>/",
                    SessionSignUpView.as_view(),
                    name="session-sign-up",
                ),
            ],
        ),
    ),
]

# Mentors
# TODO: Uncomment `app_name` after we move mentors to it's own app.
# app_name = 'mentors'
urlpatterns += [
    path(
        "mentors/",
        include(
            [
                # Mentors
                # /
                path("", MentorListView.as_view(), name="mentors"),
                # /ID/
                path(
                    "<int:pk>/",
                    MentorDetailView.as_view(),
                    name="mentor-detail",
                ),
                # /ID/reject-avatar/
                path(
                    "<int:pk>/reject-avatar/",
                    old_views.mentor_reject_avatar,
                    name="mentor-reject-avatar",
                ),
                # /ID/approve-avatar/
                path(
                    "<int:pk>/approve-avatar/",
                    old_views.mentor_approve_avatar,
                    name="mentor-approve-avatar",
                ),
            ],
        ),
    ),
]

# Students
urlpatterns += [
    # Student
    # /student/ID/
    path(
        "students/<int:student_id>/",
        old_views.student_detail,
        name="student-detail",
    ),
]

# Dojo
urlpatterns += [
    # Dojo / Account
    # /dojo/
    # path('dojo/', old_views.dojo, name='dojo'),
    # Welcome
    # /welcome/
    path("welcome/", WelcomeView.as_view(), name="welcome"),
    path(
        "welcome/add-student/",
        StartView.as_view(kind="none", role="guardian", new_student=True),
        name="add-student-start",
    ),
    path("welcome/done/", WelcomeDoneView.as_view(), name="welcome-done"),
]

# Meetings
urlpatterns += [
    path(
        "meetings/",
        include(
            [
                # Meetings
                # /meetings/
                path("", MeetingsView.as_view(), name="meetings"),
                # Individual Meeting
                # /meetings/ID/
                path(
                    "<int:pk>/",
                    MeetingDetailView.as_view(),
                    name="meeting-detail",
                ),
                # Start endpoint: store an onboarding intent, never cached
                # /meetings/ID/attend/
                path(
                    "<int:pk>/attend/",
                    StartView.as_view(kind="meeting", role="mentor"),
                    name="meeting-attend-start",
                ),
                # Announce
                # /meetings/ID/announce/
                path(
                    "<int:pk>/announce/",
                    meeting_announce,
                    name="meeting-announce",
                ),
                # Register
                # /meetings/ID/register/
                path(
                    "<int:pk>/register/",
                    meeting_sign_up,
                    name="meeting-register",
                ),
                # Calendar
                # /meetings/ID/calendar/
                path(
                    "<int:pk>/calendar/",
                    MeetingCalendarView.as_view(),
                    name="meeting-calendar",
                ),
            ],
        ),
    ),
]

# Email unsubscribe
urlpatterns += [
    path(
        "unsubscribe/<str:token>/",
        UnsubscribeView.as_view(),
        name="email-unsubscribe",
    ),
]

# robots.txt
urlpatterns += [
    path("robots.txt", robots_txt, name="robots-txt"),
]

# Anymail
urlpatterns += [
    path("anymail/", include("anymail.urls")),
]

# Media
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.DEBUG:
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns

    urlpatterns += staticfiles_urlpatterns()

    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            defaults.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            defaults.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            defaults.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", defaults.server_error),
    ]

    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [
            path("__debug__/", include(debug_toolbar.urls)),
        ] + urlpatterns
