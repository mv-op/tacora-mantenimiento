from django.contrib import admin
from django.urls import include, path

from apps.usuarios.views import admin_login

urlpatterns = [
    # El admin usa el mismo ingreso de la app (con bloqueo por intentos).
    path("admin/login/", admin_login),
    path("admin/", admin.site.urls),
    path("", include("apps.usuarios.urls")),
    path("", include("apps.operador.urls")),
    path("", include("apps.tecnico.urls")),
    path("", include("apps.coordinador.urls")),
    path("", include("apps.notificaciones.urls")),
    path("", include("apps.core.urls")),
]
