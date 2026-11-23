from django.urls import path

from . import views

urlpatterns = [path("hidden/", views.two)]
