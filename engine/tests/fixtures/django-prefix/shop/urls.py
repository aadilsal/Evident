from django.urls import include, path

from . import views

item_urls = [
    path("edit/", views.edit),
    path("remove/", views.remove),
]

extra = [path("extra/", views.one)]

urlpatterns = [
    path("items/<int:pk>/", include(item_urls)),
    path("v2/items/<int:pk>/", include((item_urls, "shop"))),
] + extra
