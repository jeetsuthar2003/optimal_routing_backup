from django.urls import path
from api.views import map_view, RouteView

urlpatterns = [
    path("", map_view, name="map"),
    path("api/route/", RouteView.as_view(), name="route"),
]
