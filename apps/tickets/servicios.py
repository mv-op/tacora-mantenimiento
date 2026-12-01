"""Funciones de servicio de tickets. Las vistas nunca cambian el estado directamente.

Todo cambio de estado pasa por `transicionar()`, que valida la transición y crea el EventoTicket.
"""

import uuid
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.activos.models import CoordinadorMaquina
from apps.notificaciones.servicios import notificar_evento
from apps.usuarios.models import Rol

from .models import (CierreTecnico, ContraReporte, Criticidad, Especialidad, Estado, EventoTicket, ReglaSLA, Ticket,
                     TipoEvento)

MIN_CARACTERES_DESCRIPCION = 20
MIN_CARACTERES_CIERRE = 20
MIN_CARACTERES_MOTIVO = 10


class TransicionInvalida(Exception):
    """El cambio de estado no está permitido; el mensaje se muestra tal cual al usuario."""


@dataclass(frozen=True)
class Regla:
    desde: frozenset
    hacia: str | None  # None: el estado no cambia (reasignar)
    roles: frozenset


# Transiciones permitidas: (desde qué estados, a cuál, quién la hace).
TRANSICIONES = {
    TipoEvento.ASIGNAR: Regla(frozenset({Estado.REPORTADO}), Estado.ASIGNADO, frozenset({Rol.COORDINADOR})),
    TipoEvento.REASIGNAR: Regla(frozenset({Estado.ASIGNADO, Estado.EN_PAUSA}), None, frozenset({Rol.COORDINADOR})),
    TipoEvento.INICIAR: Regla(frozenset({Estado.ASIGNADO}), Estado.EN_PROCESO, frozenset({Rol.TECNICO})),
    TipoEvento.PAUSAR: Regla(frozenset({Estado.EN_PROCESO}), Estado.EN_PAUSA, frozenset({Rol.TECNICO})),
    TipoEvento.REANUDAR: Regla(frozenset({Estado.EN_PAUSA}), Estado.EN_PROCESO,
                               frozenset({Rol.COORDINADOR, Rol.TECNICO})),
    TipoEvento.RESOLVER: Regla(frozenset({Estado.EN_PROCESO}), Estado.RESUELTO, frozenset({Rol.TECNICO})),
    TipoEvento.VALIDAR: Regla(frozenset({Estado.RESUELTO}), Estado.CERRADO, frozenset({Rol.COORDINADOR})),
    TipoEvento.RECHAZAR: Regla(frozenset({Estado.RESUELTO}), Estado.EN_PROCESO, frozenset({Rol.COORDINADOR})),
    # Un reporte se anula solo si está sin asignar; una tarea hija, mientras no esté resuelta.
    TipoEvento.ANULAR: Regla(frozenset({Estado.REPORTADO, Estado.ASIGNADO, Estado.EN_PROCESO, Estado.EN_PAUSA}),
                             Estado.ANULADO, frozenset({Rol.COORDINADOR})),
    # Tareas: en un reporte sin asignar, la primera tarea lo divide ("Con tareas"). En un reporte que ya tiene
    # técnico principal, las tareas son de apoyo: el técnico sigue con su orden y el estado no cambia.
    TipoEvento.DIVIDIR: Regla(frozenset({Estado.REPORTADO}), Estado.CON_TAREAS, frozenset({Rol.COORDINADOR})),
    TipoEvento.AGREGAR_TAREA: Regla(
        frozenset({Estado.ASIGNADO, Estado.EN_PROCESO, Estado.EN_PAUSA, Estado.RESUELTO, Estado.CON_TAREAS}),
        None, frozenset({Rol.COORDINADOR})),
}

# Acciones que solo aplican a reportes (no a tareas hijas).
SOLO_REPORTES = {TipoEvento.ASIGNAR, TipoEvento.DIVIDIR, TipoEvento.AGREGAR_TAREA}

ESTADOS_TERMINADOS = (Estado.CERRADO, Estado.ANULADO)

# Estados en los que el ticket está en manos de un técnico.
ESTADOS_ACTIVOS_TECNICO = (Estado.ASIGNADO, Estado.EN_PROCESO, Estado.EN_PAUSA)


def crear_ticket(*, uuid_cliente, nodo, descripcion, criticidad, reportado_por, turno=None, grupo=None):
    """Crea el ticket y su evento "crear". Si el UUID ya existe (reenvío), devuelve el existente.

    `turno` y `grupo` los exige la pantalla de reporte; aquí son opcionales (datos de prueba, importaciones).

    Devuelve (ticket, creado).
    """
    existente = Ticket.objects.filter(uuid_cliente=uuid_cliente).first()
    if existente:
        return existente, False
    try:
        with transaction.atomic():
            ticket = Ticket.objects.create(
                uuid_cliente=uuid_cliente, nodo=nodo, descripcion=descripcion,
                criticidad=criticidad, reportado_por=reportado_por, turno=turno, grupo=grupo,
            )
            evento = EventoTicket.objects.create(
                ticket=ticket, tipo=TipoEvento.CREAR, estado_desde="", estado_hacia=Estado.REPORTADO,
                actor=reportado_por, fecha=ticket.reportado_en,
            )
    except IntegrityError:
        # Dos envíos simultáneos del mismo reporte: el otro ya lo creó.
        return Ticket.objects.get(uuid_cliente=uuid_cliente), False
    notificar_evento(evento)
    return ticket, True


def ajustar_sla(criticidad, minutos_para_asignar, minutos_para_resolver, usuario):
    """Cambia la regla SLA activa de una criticidad. El cambio queda en el historial con el usuario."""
    if usuario.rol not in (Rol.COORDINADOR, Rol.ADMIN):
        raise TransicionInvalida("Su rol no permite ajustar los plazos.")
    if minutos_para_asignar <= 0 or minutos_para_resolver <= 0:
        raise TransicionInvalida("Los tiempos deben ser mayores que cero.")
    if minutos_para_asignar >= minutos_para_resolver:
        raise TransicionInvalida("El tiempo para asignar debe ser menor que el tiempo para resolver.")
    regla = ReglaSLA.objects.get(criticidad=criticidad, activa=True)
    if (regla.minutos_para_asignar, regla.minutos_para_resolver) == (minutos_para_asignar, minutos_para_resolver):
        return regla, False
    regla.minutos_para_asignar = minutos_para_asignar
    regla.minutos_para_resolver = minutos_para_resolver
    regla.modificada_por = usuario
    regla._change_reason = "Ajuste desde la pantalla del coordinador"
    regla.save()
    return regla, True


def es_coordinador_de(usuario, ticket):
    return usuario.rol == Rol.COORDINADOR and CoordinadorMaquina.objects.filter(
        coordinador=usuario, maquina=ticket.nodo.maquina).exists()


def acciones_permitidas(ticket, usuario):
    """Tipos de evento que `usuario` puede hacer ahora sobre `ticket` (para mostrar los botones)."""
    return [tipo for tipo in TRANSICIONES if _motivo_de_rechazo(ticket, tipo, usuario) is None]


def _motivo_de_rechazo(ticket, tipo, actor):
    regla = TRANSICIONES.get(tipo)
    if regla is None:
        return "Acción desconocida."
    if ticket.estado not in regla.desde:
        return (f"El ticket está «{ticket.get_estado_display()}» y no permite esta acción. "
                "Puede que otra persona lo haya cambiado hace un momento.")
    if tipo in SOLO_REPORTES and ticket.padre_id:
        return "Esta acción no aplica a una tarea."
    if tipo == TipoEvento.ANULAR and not ticket.padre_id and ticket.estado != Estado.REPORTADO:
        return (f"El ticket está «{ticket.get_estado_display()}» y no permite esta acción. "
                "Un reporte solo se anula antes de asignarlo.")
    if actor.rol not in regla.roles:
        return "Su rol no permite esta acción."
    if actor.rol == Rol.TECNICO and ticket.tecnico_id != actor.pk:
        return "Este ticket está asignado a otro técnico."
    if actor.rol == Rol.COORDINADOR and not es_coordinador_de(actor, ticket):
        return "Este ticket no es de una de sus máquinas."
    return None


def _exigir_texto(texto, minimo, nombre):
    if len((texto or "").strip()) < minimo:
        raise TransicionInvalida(f"Escriba {nombre} con al menos {minimo} caracteres.")


def transicionar(ticket, tipo, actor, *, comentario="", tecnico=None, cierre=None):
    """Hace un cambio de estado: valida, actualiza el ticket y crea el EventoTicket.

    - asignar / reasignar: `tecnico` (usuario con rol técnico).
    - pausar: `comentario` = motivo del contra-reporte.
    - reanudar: `comentario` = respuesta (obligatoria si la hace el coordinador).
    - resolver: `cierre` = dict con causa_raiz, accion_correctiva, recomendacion_preventiva y repuestos.
    - rechazar / anular: `comentario` = motivo.

    Los textos se guardan tal como los escribió el usuario. Lanza TransicionInvalida si no se puede.
    """
    with transaction.atomic():
        # Se vuelve a leer dentro de la transacción: otro usuario pudo cambiarlo hace un instante.
        ticket = Ticket.objects.select_related("nodo").get(pk=ticket.pk)
        motivo = _motivo_de_rechazo(ticket, tipo, actor)
        if motivo:
            raise TransicionInvalida(motivo)

        ahora = timezone.now()
        regla = TRANSICIONES[tipo]
        hacia = regla.hacia  # validar puede cambiarlo a "Con tareas" si quedan tareas de apoyo abiertas
        estado_desde = ticket.estado
        tecnico_anterior = ticket.tecnico

        if tipo in (TipoEvento.ASIGNAR, TipoEvento.REASIGNAR):
            if tecnico is None or tecnico.rol != Rol.TECNICO or not tecnico.is_active:
                raise TransicionInvalida("Elija un técnico.")
            if tipo == TipoEvento.REASIGNAR and tecnico.pk == ticket.tecnico_id:
                raise TransicionInvalida("Ese técnico ya tiene el ticket.")
            if tipo == TipoEvento.REASIGNAR:
                comentario = comentario or f"De {tecnico_anterior} a {tecnico}."
            ticket.tecnico = tecnico
            ticket.asignado_en = ticket.asignado_en or ahora

        elif tipo == TipoEvento.INICIAR:
            ticket.iniciado_en = ticket.iniciado_en or ahora

        elif tipo == TipoEvento.PAUSAR:
            _exigir_texto(comentario, MIN_CARACTERES_MOTIVO, "el motivo de la pausa")
            ContraReporte.objects.create(ticket=ticket, tecnico=actor, motivo=comentario, fecha=ahora)

        elif tipo == TipoEvento.REANUDAR:
            if actor.rol == Rol.COORDINADOR:
                _exigir_texto(comentario, MIN_CARACTERES_MOTIVO, "la respuesta al contra-reporte")
            pendiente = ticket.contra_reportes.filter(respondido_en__isnull=True).order_by("-fecha").first()
            if pendiente:
                pendiente.respuesta = comentario
                pendiente.respondido_por = actor
                pendiente.respondido_en = ahora
                pendiente.save()

        elif tipo == TipoEvento.RESOLVER:
            cierre = cierre or {}
            _exigir_texto(cierre.get("causa_raiz"), MIN_CARACTERES_CIERRE, "la causa raíz")
            _exigir_texto(cierre.get("accion_correctiva"), MIN_CARACTERES_CIERRE, "la acción correctiva")
            _exigir_texto(cierre.get("recomendacion_preventiva"), MIN_CARACTERES_CIERRE, "la recomendación preventiva")
            CierreTecnico.objects.create(
                ticket=ticket, tecnico=actor, intento=ticket.cierres.count() + 1, creado_en=ahora,
                causa_raiz=cierre["causa_raiz"], accion_correctiva=cierre["accion_correctiva"],
                repuestos=cierre.get("repuestos", ""), recomendacion_preventiva=cierre["recomendacion_preventiva"],
            )
            ticket.resuelto_en = ahora

        elif tipo == TipoEvento.VALIDAR:
            abiertas = 0 if ticket.padre_id else ticket.tareas.exclude(estado__in=ESTADOS_TERMINADOS).count()
            if abiertas:
                # El trabajo del técnico principal queda validado, pero el reporte espera sus tareas de apoyo.
                hacia = Estado.CON_TAREAS
                comentario = comentario or f"Trabajo del técnico principal validado. Tareas abiertas: {abiertas}."
            else:
                ticket.cerrado_en = ahora

        elif tipo == TipoEvento.RECHAZAR:
            _exigir_texto(comentario, MIN_CARACTERES_MOTIVO, "el motivo del rechazo")
            ticket.resuelto_en = None  # vuelve a trabajo: deberá escribir un cierre nuevo

        elif tipo == TipoEvento.ANULAR:
            _exigir_texto(comentario, MIN_CARACTERES_MOTIVO, "el motivo de la anulación")
            ticket.anulado_en = ahora

        if hacia:
            ticket.estado = hacia
        ticket._change_reason = TipoEvento(tipo).label
        ticket.save()
        evento = EventoTicket.objects.create(
            ticket=ticket, tipo=tipo, estado_desde=estado_desde, estado_hacia=ticket.estado,
            actor=actor, comentario=comentario, fecha=ahora,
        )
        # Al terminar una tarea hija, se revisa si el reporte madre ya puede cerrarse.
        evento_padre = None
        if ticket.padre_id and ticket.estado in ESTADOS_TERMINADOS:
            evento_padre = _revisar_padre(ticket.padre_id, actor, ahora)
    notificar_evento(evento, tecnico_anterior=tecnico_anterior)
    if evento_padre:
        notificar_evento(evento_padre)
    return ticket, evento


def _revisar_padre(padre_id, actor, ahora):
    """Si el reporte madre solo esperaba sus tareas ("Con tareas") y ya no quedan abiertas, lo cierra.

    Si el reporte tiene técnico principal y aún está trabajando, no hace nada: se cierra al validar su trabajo.
    Si no tiene técnico principal y todas las tareas se anularon, vuelve a "Reportado".
    Devuelve el EventoTicket creado en el reporte madre, o None.
    """
    padre = Ticket.objects.get(pk=padre_id)
    if padre.estado != Estado.CON_TAREAS:
        return None
    estados = list(padre.tareas.values_list("estado", flat=True))
    if any(estado not in ESTADOS_TERMINADOS for estado in estados):
        return None
    cerradas, anuladas = estados.count(Estado.CERRADO), estados.count(Estado.ANULADO)
    if cerradas or padre.tecnico_id:  # con técnico principal, su trabajo ya fue validado
        tipo = TipoEvento.CERRAR_POR_TAREAS
        padre.estado = Estado.CERRADO
        padre.resuelto_en = padre.resuelto_en or ahora
        padre.cerrado_en = ahora
        comentario = f"Tareas cerradas: {cerradas}." + (f" Anuladas: {anuladas}." if anuladas else "")
        if padre.tecnico_id:
            comentario = "Trabajo del técnico principal validado. " + comentario
    else:
        tipo = TipoEvento.REABRIR_SIN_TAREAS
        padre.estado = Estado.REPORTADO
        padre.asignado_en = None
        comentario = "Se anularon todas las tareas. Elija de nuevo cómo atender el reporte."
    padre._change_reason = TipoEvento(tipo).label
    padre.save()
    return EventoTicket.objects.create(
        ticket=padre, tipo=tipo, estado_desde=Estado.CON_TAREAS, estado_hacia=padre.estado,
        actor=actor, comentario=comentario, fecha=ahora,
    )


def crear_tarea(padre, actor, *, especialidad, descripcion, tecnico):
    """Crea una tarea hija del reporte `padre`, ya asignada a `tecnico`.

    En un reporte sin asignar, la primera tarea lo pasa a "Con tareas" (evento "dividir"). En los demás casos
    queda como "tarea agregada" y el reporte no cambia de estado (si tiene técnico principal, sigue con su orden). La tarea hereda el activo y la criticidad del reporte, y su plazo es el del reporte.
    La descripción se guarda tal como la escribió el coordinador. Devuelve la tarea.
    Lanza TransicionInvalida si no se puede.
    """
    with transaction.atomic():
        padre = Ticket.objects.select_related("nodo").get(pk=padre.pk)
        tipo = TipoEvento.DIVIDIR if padre.estado == Estado.REPORTADO else TipoEvento.AGREGAR_TAREA
        motivo = _motivo_de_rechazo(padre, tipo, actor)
        if motivo:
            raise TransicionInvalida(motivo)
        if especialidad not in Especialidad.values:
            raise TransicionInvalida("Elija la especialidad de la tarea.")
        _exigir_texto(descripcion, MIN_CARACTERES_DESCRIPCION, "la descripción de la tarea")
        if tecnico is None or tecnico.rol != Rol.TECNICO or not tecnico.is_active:
            raise TransicionInvalida("Elija el técnico de la tarea.")

        ahora = timezone.now()
        tarea = Ticket(
            uuid_cliente=uuid.uuid4(), padre=padre, nodo=padre.nodo, especialidad=especialidad,
            descripcion=descripcion, criticidad=padre.criticidad, reportado_por=actor, reportado_en=ahora,
            estado=Estado.ASIGNADO, tecnico=tecnico, asignado_en=ahora,
        )
        tarea._change_reason = "Tarea creada por el coordinador"
        tarea.save()
        EventoTicket.objects.create(ticket=tarea, tipo=TipoEvento.CREAR, estado_desde="",
                                    estado_hacia=Estado.REPORTADO, actor=actor, fecha=ahora)
        evento_tarea = EventoTicket.objects.create(
            ticket=tarea, tipo=TipoEvento.ASIGNAR, estado_desde=Estado.REPORTADO, estado_hacia=Estado.ASIGNADO,
            actor=actor, fecha=ahora,
        )

        estado_desde = padre.estado
        if tipo == TipoEvento.DIVIDIR:
            padre.estado = Estado.CON_TAREAS
            padre.asignado_en = padre.asignado_en or ahora  # se cumplió el plazo para asignar
            padre._change_reason = TipoEvento(tipo).label
            padre.save()
        evento_padre = EventoTicket.objects.create(
            ticket=padre, tipo=tipo, estado_desde=estado_desde, estado_hacia=padre.estado, actor=actor, fecha=ahora,
            comentario=f"Tarea #{tarea.pk} · {tarea.get_especialidad_display()} · {tecnico}: {descripcion}",
        )
    notificar_evento(evento_padre)
    notificar_evento(evento_tarea)
    return tarea


def editar_reporte(ticket, actor, *, diagnostico, criticidad):
    """El coordinador amplía el reporte con su propia descripción y puede corregir la criticidad.

    La descripción del operador no se toca. El cambio de criticidad pasa también a las tareas abiertas.
    Devuelve True si hubo cambios. Lanza TransicionInvalida si no se puede.
    """
    with transaction.atomic():
        ticket = Ticket.objects.select_related("nodo").get(pk=ticket.pk)
        if ticket.padre_id:
            raise TransicionInvalida("Las tareas no se editan; edite el reporte madre.")
        if not es_coordinador_de(actor, ticket):
            raise TransicionInvalida("Este ticket no es de una de sus máquinas.")
        if ticket.estado in ESTADOS_TERMINADOS:
            raise TransicionInvalida("El reporte ya está cerrado o anulado; no se puede editar.")
        if criticidad not in Criticidad.values:
            raise TransicionInvalida("Elija la criticidad.")

        cambios = []
        diagnostico = diagnostico or ""
        if diagnostico.strip() != ticket.diagnostico_coordinador.strip():
            if not diagnostico.strip():
                raise TransicionInvalida("La descripción del coordinador no puede quedar vacía.")
            _exigir_texto(diagnostico, MIN_CARACTERES_DESCRIPCION, "la descripción del coordinador")
            ticket.diagnostico_coordinador = diagnostico
            ticket.diagnostico_por = actor
            ticket.diagnostico_en = timezone.now()
            cambios.append("Descripción del coordinador actualizada.")
        if criticidad != ticket.criticidad:
            antes = ticket.get_criticidad_display()
            ticket.criticidad = criticidad
            cambios.append(f"Criticidad: {antes} → {ticket.get_criticidad_display()}.")
            for tarea in ticket.tareas.exclude(estado__in=ESTADOS_TERMINADOS):
                tarea.criticidad = criticidad
                tarea._change_reason = "Criticidad cambiada en el reporte madre"
                tarea.save()
        if not cambios:
            return False

        ticket._change_reason = TipoEvento.EDITAR.label
        ticket.save()
        EventoTicket.objects.create(
            ticket=ticket, tipo=TipoEvento.EDITAR, estado_desde=ticket.estado, estado_hacia=ticket.estado,
            actor=actor, comentario=" ".join(cambios),
        )
    return True
