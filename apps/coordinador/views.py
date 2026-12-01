"""Pantallas del coordinador: bandeja de sus máquinas y acciones sobre cada ticket."""

from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.tickets import servicios, sla
from apps.tickets.consultas import (ORDEN_CRITICIDAD, RAIZ, con_semaforo, ejecutar, maquinas_de, tecnicos_con_carga,
                                    tickets_de_maquinas)
from apps.tickets.models import Criticidad, Especialidad, Estado, ReglaSLA, Ticket, TipoEvento
from apps.tickets.servicios import (ESTADOS_TERMINADOS, MIN_CARACTERES_DESCRIPCION, MIN_CARACTERES_MOTIVO,
                                    acciones_permitidas, es_coordinador_de)
from apps.usuarios.decoradores import rol_requerido
from apps.usuarios.models import Rol, Usuario

# Acciones de un solo botón (con texto opcional u obligatorio) que llegan por POST.
ACCIONES_CON_TEXTO = {
    "validar": TipoEvento.VALIDAR,
    "rechazar": TipoEvento.RECHAZAR,
    "anular": TipoEvento.ANULAR,
    "responder": TipoEvento.REANUDAR,
}


def _ticket_mio(request, pk):
    ticket = get_object_or_404(Ticket.objects.select_related("nodo", "reportado_por", "tecnico", "padre",
                                                             "diagnostico_por"), pk=pk)
    if not es_coordinador_de(request.user, ticket):
        raise Http404
    return ticket


# Estados que esperan una acción del coordinador (columnas de la bandeja).
ESTADOS_DE_ACCION = (Estado.REPORTADO, Estado.EN_PAUSA, Estado.RESUELTO)
CLAVE_SESION_MAQUINA = "bandeja_maquina"
VISTAS = {"vencidos": "Vencidos", "criticos": "Críticos"}


def _maquina_elegida(request, maquinas):
    """Máquina del filtro: la de la dirección (?maquina=) o la recordada en la sesión. None = todas."""
    if "maquina" in request.GET:
        valor = request.GET["maquina"]
        request.session[CLAVE_SESION_MAQUINA] = int(valor) if valor.isdigit() else None
    elegida = request.session.get(CLAVE_SESION_MAQUINA)
    return next((m for m in maquinas if m.pk == elegida), None)


def _necesita_accion(ticket):
    return ticket.estado in ESTADOS_DE_ACCION


@rol_requerido(Rol.COORDINADOR)
def bandeja(request):
    """Lo que necesita al coordinador, en tres columnas; lo que está en manos de técnicos, plegado abajo.

    - Orden en cada columna: críticos primero y, dentro de cada criticidad, el más cerca de vencer (vencidos arriba).
    - Las tareas hijas solo aparecen sueltas cuando necesitan al coordinador (contra-reporte o por validar);
      mientras se trabajan, se ven como avance dentro de su reporte. Así un reporte no ocupa varias tarjetas.
    - Filtro de máquina (se recuerda en la sesión) y vista rápida de vencidos o críticos.
    """
    maquinas = maquinas_de(request.user)
    maquina = _maquina_elegida(request, maquinas)
    vista = request.GET.get("ver") if request.GET.get("ver") in VISTAS else None

    abiertos = con_semaforo(con_avance_de_tareas(
        tickets_de_maquinas(maquinas).exclude(estado__in=[Estado.CERRADO, Estado.ANULADO])
        .annotate(raiz=RAIZ).select_related("nodo__padre__padre__padre__padre", "tecnico", "padre")))
    # Visibles: todo lo que pide acción y los reportes en manos de técnicos (sin sus tareas en trabajo).
    visibles = [t for t in abiertos if _necesita_accion(t) or not t.padre_id]

    # Botones de máquina: cuántas cosas esperan al coordinador en cada una.
    for m in maquinas:
        m.pendientes = sum(1 for t in visibles if t.raiz == m.pk and _necesita_accion(t))
    if maquina:
        visibles = [t for t in visibles if t.raiz == maquina.pk]

    vencidos = [t for t in visibles if t.sla and t.sla.color == "rojo" and not t.sla.congelado]
    criticos = [t for t in visibles if t.criticidad == Criticidad.CRITICA]
    resumen = {"vencidos": len(vencidos), "criticos": len(criticos)}
    if vista == "vencidos":
        visibles = vencidos
    elif vista == "criticos":
        visibles = criticos

    # Columnas de acción, en el orden en que conviene atenderlas. "punto": el único acento de color de la columna.
    columnas = [
        {"clave": "por-asignar", "titulo": "Por asignar", "ayuda": "Elija un técnico o divida en tareas.",
         "punto": "bg-slate-400",
         "tickets": [t for t in visibles if t.estado == Estado.REPORTADO]},
        {"clave": "contra-reportes", "titulo": "Contra-reportes", "ayuda": "El técnico espera su respuesta.",
         "punto": "bg-amber-500",
         "tickets": [t for t in visibles if t.estado == Estado.EN_PAUSA]},
        {"clave": "por-validar", "titulo": "Por validar", "ayuda": "Revise el cierre: valide o rechace.",
         "punto": "bg-green-600",
         "tickets": [t for t in visibles if t.estado == Estado.RESUELTO]},
    ]
    en_manos = [t for t in visibles if not _necesita_accion(t)]
    return render(request, "coordinador/bandeja.html", {
        "maquinas": maquinas, "maquina": maquina, "vista": vista, "resumen": resumen,
        "columnas": columnas, "en_manos": en_manos,
        "pendientes_total": sum(len(c["tickets"]) for c in columnas),
        "pendientes_todas": sum(m.pendientes for m in maquinas),
        "tecnicos": tecnicos_con_carga(),
    })


def con_avance_de_tareas(tickets):
    """Agrega a cada reporte el número de tareas y cuántas terminaron (para mostrar "2 de 3")."""
    return tickets.annotate(
        tareas_total=Count("tareas", distinct=True),
        tareas_terminadas=Count("tareas", filter=Q(tareas__estado__in=ESTADOS_TERMINADOS), distinct=True),
    )


def _tareas_de(ticket):
    return list(ticket.tareas.select_related("tecnico").order_by("pk"))


@rol_requerido(Rol.COORDINADOR)
def ticket(request, pk):
    ticket = _ticket_mio(request, pk)
    acciones = acciones_permitidas(ticket, request.user)
    tareas = _tareas_de(ticket)
    return render(request, "coordinador/ticket.html", {
        "ticket": ticket,
        "tareas": tareas,
        "tareas_terminadas": sum(t.estado in ESTADOS_TERMINADOS for t in tareas),
        "tareas_abiertas": sum(t.estado not in ESTADOS_TERMINADOS for t in tareas),
        "puede_editar": not ticket.padre_id and ticket.estado not in ESTADOS_TERMINADOS,
        "criticidades": Criticidad.choices,
        "minimo_descripcion": MIN_CARACTERES_DESCRIPCION,
        "s": sla.semaforo(ticket),
        "pausa": sla.tiempo_en_pausa(ticket),
        "acciones": acciones,
        "tecnicos": tecnicos_con_carga() if {TipoEvento.ASIGNAR, TipoEvento.REASIGNAR} & set(acciones) else [],
        "contra_reporte": ticket.contra_reportes.filter(respondido_en__isnull=True).first(),
        "eventos": ticket.eventos.select_related("actor"),
        "cierres": ticket.cierres.select_related("tecnico"),
        "minimo": MIN_CARACTERES_MOTIVO,
    })


@require_POST
@rol_requerido(Rol.COORDINADOR)
def editar(request, pk):
    """Guarda la descripción del coordinador y la criticidad del reporte."""
    ticket = _ticket_mio(request, pk)
    try:
        cambio = servicios.editar_reporte(ticket, request.user, diagnostico=request.POST.get("diagnostico", ""),
                                          criticidad=request.POST.get("criticidad", ""))
    except servicios.TransicionInvalida as error:
        messages.error(request, str(error))
    else:
        if cambio:
            messages.success(request, "Reporte actualizado.")
        else:
            messages.info(request, "No hubo cambios.")
    return redirect("bandeja_ticket", pk)


@rol_requerido(Rol.COORDINADOR)
def nueva_tarea(request, pk):
    """Divide el reporte en tareas: una a la vez, cada una con especialidad, descripción y técnico."""
    ticket = _ticket_mio(request, pk)
    acciones = acciones_permitidas(ticket, request.user)
    if not {TipoEvento.DIVIDIR, TipoEvento.AGREGAR_TAREA} & set(acciones):
        messages.error(request, "Este reporte ya no admite tareas nuevas.")
        return redirect("bandeja_ticket", pk)

    datos = {"especialidad": "", "descripcion": "", "tecnico": ""}
    if request.method == "POST":
        datos = {campo: request.POST.get(campo, "") for campo in datos}
        tecnico = Usuario.objects.filter(pk=datos["tecnico"]).first() if datos["tecnico"].isdigit() else None
        try:
            tarea = servicios.crear_tarea(ticket, request.user, especialidad=datos["especialidad"],
                                          descripcion=datos["descripcion"], tecnico=tecnico)
        except servicios.TransicionInvalida as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Tarea #{tarea.pk} de {tarea.get_especialidad_display()} creada y "
                                      f"asignada a {tarea.tecnico}. Puede agregar otra o volver al reporte.")
            return redirect("bandeja_nueva_tarea", pk)

    tareas = _tareas_de(ticket)
    return render(request, "coordinador/nueva_tarea.html", {
        "ticket": ticket,
        "tareas": tareas,
        "tareas_terminadas": sum(t.estado in ESTADOS_TERMINADOS for t in tareas),
        "especialidades": Especialidad.choices,
        "tecnicos": tecnicos_con_carga(),
        "datos": datos,
        "minimo": MIN_CARACTERES_DESCRIPCION,
    })


@require_POST
@rol_requerido(Rol.COORDINADOR)
def asignar(request, pk):
    ticket = _ticket_mio(request, pk)
    tecnico_id = request.POST.get("tecnico", "")
    tecnico = Usuario.objects.filter(pk=tecnico_id).first() if tecnico_id.isdigit() else None
    # La acción viene de la página que vio el coordinador: si otro coordinador ya asignó mientras tanto,
    # "asignar" falla con un aviso en vez de convertirse en una reasignación sin querer.
    tipo = TipoEvento.REASIGNAR if request.POST.get("tipo") == TipoEvento.REASIGNAR else TipoEvento.ASIGNAR
    if ejecutar(request, ticket, tipo, tecnico=tecnico) and tipo == TipoEvento.ASIGNAR:
        return redirect("bandeja")
    return redirect("bandeja_ticket", pk)


def _minutos(request, prefijo):
    """Lee los campos <prefijo>_horas y <prefijo>_min del formulario y devuelve minutos (o None)."""
    horas, minutos = request.POST.get(f"{prefijo}_horas", "0") or "0", request.POST.get(f"{prefijo}_min", "0") or "0"
    if not (horas.isdigit() and minutos.isdigit()):
        return None
    return int(horas) * 60 + int(minutos)


@rol_requerido(Rol.COORDINADOR)
def ajustar_sla(request):
    if request.method == "POST":
        criticidad = request.POST.get("criticidad", "")
        asignar, resolver = _minutos(request, "asignar"), _minutos(request, "resolver")
        if criticidad not in Criticidad.values or asignar is None or resolver is None:
            messages.error(request, "Escriba horas y minutos con números enteros.")
        else:
            try:
                regla, cambio = servicios.ajustar_sla(criticidad, asignar, resolver, request.user)
            except servicios.TransicionInvalida as error:
                messages.error(request, str(error))
            else:
                if cambio:
                    messages.success(request, f"Plazos actualizados: {regla}.")
                else:
                    messages.info(request, "No hubo cambios.")
        return redirect("ajustar_sla")

    reglas = []
    for regla in ReglaSLA.objects.filter(activa=True):
        regla.asignar = divmod(regla.minutos_para_asignar, 60)
        regla.resolver = divmod(regla.minutos_para_resolver, 60)
        reglas.append(regla)
    reglas.sort(key=lambda r: ORDEN_CRITICIDAD.get(r.criticidad, 9))
    cambios = ReglaSLA.history.select_related("history_user").order_by("-history_date")[:15]
    return render(request, "coordinador/sla.html", {"reglas": reglas, "cambios": cambios})


@rol_requerido(Rol.COORDINADOR)
def maquinas(request):
    lista = maquinas_de(request.user)
    for maquina in lista:
        tickets = tickets_de_maquinas([maquina])
        maquina.total = tickets.count()
        maquina.abiertos = tickets.exclude(estado__in=[Estado.CERRADO, Estado.ANULADO]).count()
    return render(request, "coordinador/maquinas.html", {"maquinas": lista})


@rol_requerido(Rol.COORDINADOR)
def historial_maquina(request, pk):
    maquina = next((m for m in maquinas_de(request.user) if m.pk == pk), None)
    if maquina is None:
        raise Http404
    tickets = list(tickets_de_maquinas([maquina]).select_related("nodo", "tecnico")
                   .prefetch_related("cierres").order_by("-reportado_en")[:200])
    for t in tickets:
        cierres = list(t.cierres.all())
        t.ultimo_cierre = cierres[-1] if cierres else None
    return render(request, "coordinador/historial_maquina.html", {"maquina": maquina, "tickets": tickets})


@require_POST
@rol_requerido(Rol.COORDINADOR)
def accion(request, pk, nombre):
    tipo = ACCIONES_CON_TEXTO.get(nombre)
    if tipo is None:
        raise Http404
    ticket = _ticket_mio(request, pk)
    if ejecutar(request, ticket, tipo, comentario=request.POST.get("comentario", "")) and tipo != TipoEvento.REANUDAR:
        return redirect("bandeja")
    return redirect("bandeja_ticket", pk)
