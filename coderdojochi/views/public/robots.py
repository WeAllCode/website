from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_safe

DISALLOWED_PATHS = (
    "/classes/*/enroll/",
    "/classes/*/volunteer/",
    "/meetings/*/attend/",
    "/old/meetings/*/attend/",
    "/welcome/",
    "/account/",
    "/dj-admin/",
)


@require_safe
def robots_txt(request):
    lines = ["User-agent: *"]
    lines.extend(f"Disallow: {path}" for path in DISALLOWED_PATHS)
    lines.append(f"Sitemap: {settings.SITE_URL}/sitemap.xml")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")
