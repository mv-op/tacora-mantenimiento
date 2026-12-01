from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render

from apps.activos.servicios import maquinas_sin_coordinador
from apps.tickets.models import Ticket

from .menu import pantalla_principal, tiene_mis_reportes_en_menu

MENSAJE_PAGINA_VIEJA = (
    "La página estaba desactualizada (por ejemplo, porque alguien ingresó con otro usuario en este mismo "
    "navegador). No se guardó nada. Recárguela e intente de nuevo."
)


@login_required
def inicio(request):
    """Lleva a cada rol a su pantalla principal."""
    return redirect(pantalla_principal(request.user))


@login_required
def cuenta(request):
    # Quien no tiene "Mis reportes" en el menú (coordinador, administrador) lo abre desde aquí.
    mis_reportes = None
    if not tiene_mis_reportes_en_menu(request.user):
        mis_reportes = Ticket.objects.filter(reportado_por=request.user, padre__isnull=True).count()
    return render(request, "cuenta.html", {
        "mis_reportes": mis_reportes,
        # Al administrador se le avisa si alguna máquina quedó sin coordinador: sus reportes no le llegarían a nadie.
        "sin_coordinador": maquinas_sin_coordinador() if request.user.is_staff else [],
    })


def fallo_csrf(request, reason=""):
    """Reemplaza la página técnica de Django cuando el código de seguridad del formulario ya no es válido."""
    if request.headers.get("HX-Request"):
        # HTMX no muestra respuestas de error: se recarga la página completa y ahí se ve el aviso.
        messages.warning(request, MENSAJE_PAGINA_VIEJA)
        respuesta = HttpResponse(status=403)
        respuesta["HX-Refresh"] = "true"
        return respuesta
    return render(request, "fallo_csrf.html", {"mensaje": MENSAJE_PAGINA_VIEJA}, status=403)
