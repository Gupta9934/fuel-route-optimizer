from django.urls import path

from . import views

app_name = "fuelroute"

urlpatterns = [
    path("health/", views.health, name="health"),
    path("cities/", views.cities, name="cities"),
    path("route/", views.RouteView.as_view(), name="route"),
]
