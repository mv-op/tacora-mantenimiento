from django.urls import path

from . import bitacora, views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("cuenta/", views.cuenta, name="cuenta"),
    path("bitacora/", bitacora.bitacora, name="bitacora"),
]
