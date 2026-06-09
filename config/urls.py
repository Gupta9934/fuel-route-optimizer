"""Root URL configuration."""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("fuelroute.urls")),
    # Single-page frontend (Three.js globe + Leaflet map).
    path("", TemplateView.as_view(template_name="index.html"), name="home"),
]
