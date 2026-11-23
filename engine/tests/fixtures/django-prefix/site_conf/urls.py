from django.conf import settings
from django.urls import include, path

from shop import api_urls, views

prefix = ""
if settings.SITE_ROOT:
    prefix = f"{settings.SITE_ROOT}/"

urlpatterns = [
    path(f"{prefix}login/", views.login),
    path(prefix, include("shop.urls")),
    path("inline/", include([path("one/", views.one), path("two/", views.two)])),
    path("mod/", include(api_urls)),
    path(views.computed(), include("shop.hidden_urls")),
]
