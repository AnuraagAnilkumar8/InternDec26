from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.contrib.staticfiles.views import serve as static_serve
from django.urls import include, path, re_path
from django.views.generic import RedirectView

urlpatterns = [
    # Admin signs in through the app's own (throttled) sign-in page.
    path('admin/login/', login_not_required(RedirectView.as_view(pattern_name='neon:login', query_string=True))),
    path('favicon.ico', login_not_required(RedirectView.as_view(url='/static/neon/favicon.svg', permanent=True))),
    path('admin/', admin.site.urls),
    path('api/', include('ocsf.urls')),
    path('', include('neon.urls')),
]

if not settings.DEBUG:
    # runserver only serves static files in debug mode; serve the app's own files here so the
    # safe default (debug off) still works. Fine for a small app; a real web server is faster.
    urlpatterns.insert(0, re_path(r'^static/(?P<path>.*)$', login_not_required(static_serve), {'insecure': True}))
