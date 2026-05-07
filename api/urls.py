from django.urls import path
from api.views import map_view, RouteView, RouteGeometryView

urlpatterns = [
    path("", map_view, name="map"),
    path("api/route/geometry/", RouteGeometryView.as_view(), name="route_geometry"),
    path("api/route/", RouteView.as_view(), name="route"),
]
