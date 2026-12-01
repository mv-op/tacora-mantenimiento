"""Bitácora de la planta: todo lo reportado, del más reciente al más antiguo, agrupado por día y turno.

La ven todos los roles. Sirve para que cada turno se entere de lo que pasó en los anteriores.
Operadores y coordinadores con máquinas asignadas (Usuarios → «Máquinas») ven solo esas máquinas; técnicos,
administradores y quien aún no tiene máquinas ven toda la planta.
Filtros (en la dirección, para poder compartir o recargar): máquina, periodo, turno y solo pendientes.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Prefetch
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.activos.models import CoordinadorMaquina, Nivel, NodoActivo
from apps.activos.servicios import maquinas_asignadas
from apps.tickets.consultas import RAIZ
from apps.tickets.models import Estado, Ticket, Turno
from apps.usuarios.models import Rol

LIMITE = 150

PERIODOS = {
    "24h": ("Últimas 24 horas", timedelta(hours=24)),
    "3d": ("Últimos 3 días", timedelta(days=3)),
    "7d": ("Últimos 7 días", timedelta(days=7)),
    "30d": ("Últimos 30 días", timedelta(days=30)),
}
PERIODO_POR_DEFECTO = "24h"


@dataclass
class Bloque:
    """Reportes seguidos de un mismo día y turno."""

    fecha: object
    turno: int | None
    nuevo_dia: bool
    etiqueta_dia: str = ""
    tickets: list = field(default_factory=list)


def _filtros(request):
    periodo = request.GET.get("periodo", "")
    turno = request.GET.get("turno", "")
    maquina = request.GET.get("maquina", "")
    return {
        "periodo": periodo if periodo in PERIODOS else PERIODO_POR_DEFECTO,
        "turno": int(turno) if turno.isdigit() and int(turno) in Turno.values else None,
        "maquina": int(maquina) if maquina.isdigit() else None,
        "pendientes": request.GET.get("pendientes") == "1",
    }


def _url(filtros, **cambios):
    """Dirección de la bitácora con los filtros actuales más `cambios` (None quita el filtro)."""
    valores = {**filtros, **cambios}
    parametros = {}
    if valores["periodo"] != PERIODO_POR_DEFECTO:
        parametros["periodo"] = valores["periodo"]
    if valores["turno"]:
        parametros["turno"] = valores["turno"]
    if valores["maquina"]:
        parametros["maquina"] = valores["maquina"]
    if valores["pendientes"]:
        parametros["pendientes"] = "1"
    return reverse("bitacora") + ("?" + urlencode(parametros) if parametros else "")


def _etiqueta_dia(fecha, hoy):
    if fecha == hoy:
        return "Hoy"
    if fecha == hoy - timedelta(days=1):
        return "Ayer"
    return ""


def _enlazador(usuario):
    """Función que da la ficha del ticket a la que este usuario tiene acceso (o None)."""
    maquinas = set()
    if usuario.rol == Rol.COORDINADOR:
        maquinas = set(CoordinadorMaquina.objects.filter(coordinador=usuario).values_list("maquina_id", flat=True))

    def enlace(ticket):
        if ticket.raiz in maquinas:
            return reverse("bandeja_ticket", args=[ticket.pk])
        if usuario.rol == Rol.TECNICO and ticket.tecnico_id == usuario.pk:
            return reverse("orden", args=[ticket.pk])
        if ticket.reportado_por_id == usuario.pk:
            return reverse("mi_reporte", args=[ticket.pk])
        if usuario.is_staff:
            return reverse("admin:tickets_ticket_change", args=[ticket.pk])
        return None

    return enlace


@login_required
def bitacora(request):
    filtros = _filtros(request)
    ahora = timezone.now()
    desde = ahora - PERIODOS[filtros["periodo"]][1]

    # Solo reportes (las tareas se muestran dentro de su reporte). Los anulados (duplicados) no aportan.
    base = (Ticket.objects.filter(padre__isnull=True, reportado_en__gte=desde).exclude(estado=Estado.ANULADO)
            .annotate(raiz=RAIZ))
    visibles = maquinas_asignadas(request.user)
    if visibles:
        base = base.filter(raiz__in=visibles)
    if filtros["turno"]:
        base = base.filter(turno=filtros["turno"])
    if filtros["pendientes"]:
        base = base.exclude(estado=Estado.CERRADO)

    # Conteo por máquina con los demás filtros, para mostrarlo en cada botón.
    conteo = dict(base.order_by().values_list("raiz").annotate(n=Count("pk")))
    maquinas = NodoActivo.objects.filter(nivel=Nivel.MAQUINA, is_active=True).order_by("nombre")
    maquinas = list(maquinas.filter(pk__in=visibles) if visibles else maquinas)
    for maquina in maquinas:
        maquina.n = conteo.get(maquina.pk, 0)
        maquina.url = _url(filtros, maquina=maquina.pk)
    maquina_elegida = next((m for m in maquinas if m.pk == filtros["maquina"]), None)
    if filtros["maquina"] and maquina_elegida is None and (not visibles or filtros["maquina"] in visibles):
        # Máquina desactivada o inexistente: se busca igual para no perder su historial.
        maquina_elegida = NodoActivo.objects.filter(pk=filtros["maquina"], nivel=Nivel.MAQUINA).first()

    tickets = base
    if maquina_elegida:
        tickets = tickets.filter(raiz=maquina_elegida.pk)
    tareas = Ticket.objects.select_related("tecnico").prefetch_related("cierres").order_by("pk")
    tickets = list(
        tickets.select_related("nodo__padre__padre__padre__padre", "reportado_por", "tecnico", "diagnostico_por")
        .prefetch_related("cierres", Prefetch("tareas", queryset=tareas))
        .order_by("-reportado_en")[:LIMITE + 1]
    )
    hay_mas = len(tickets) > LIMITE
    tickets = tickets[:LIMITE]

    enlace = _enlazador(request.user)
    hoy = timezone.localdate()
    bloques = []
    for ticket in tickets:
        cierres = list(ticket.cierres.all())
        ticket.ultimo_cierre = cierres[-1] if cierres else None
        ticket.lista_tareas = list(ticket.tareas.all())
        for tarea in ticket.lista_tareas:
            cierres_tarea = list(tarea.cierres.all())
            tarea.ultimo_cierre = cierres_tarea[-1] if cierres_tarea else None
        ticket.tareas_terminadas = sum(t.estado in (Estado.CERRADO, Estado.ANULADO) for t in ticket.lista_tareas)
        ticket.tareas_total = len(ticket.lista_tareas)
        ticket.url_detalle = enlace(ticket)

        fecha = timezone.localtime(ticket.reportado_en).date()
        anterior = bloques[-1] if bloques else None
        if anterior is None or anterior.fecha != fecha or anterior.turno != ticket.turno:
            nuevo_dia = anterior is None or anterior.fecha != fecha
            bloques.append(Bloque(fecha=fecha, turno=ticket.turno, nuevo_dia=nuevo_dia,
                                  etiqueta_dia=_etiqueta_dia(fecha, hoy)))
        bloques[-1].tickets.append(ticket)

    return render(request, "bitacora.html", {
        "bloques": bloques,
        "total": len(tickets),
        "hay_mas": hay_mas,
        "limite": LIMITE,
        "filtros": filtros,
        "maquinas": maquinas,
        # Qué abarca la vista sin elegir máquina: toda la planta, sus máquinas o su única máquina.
        "alcance": ("Toda la planta" if not visibles else maquinas[0].nombre if len(maquinas) == 1 else "Sus máquinas"),
        "maquina_elegida": maquina_elegida,
        "total_planta": sum(conteo.values()),
        "url_todas": _url(filtros, maquina=None),
        "periodos": [(clave, etiqueta, _url(filtros, periodo=clave)) for clave, (etiqueta, _) in PERIODOS.items()],
        "periodo_etiqueta": PERIODOS[filtros["periodo"]][0],
        "turnos": [(None, "Todos", _url(filtros, turno=None))] + [
            (numero, f"Turno {numero}", _url(filtros, turno=numero)) for numero in Turno.values],
        "url_pendientes": _url(filtros, pendientes=not filtros["pendientes"]),
    })
