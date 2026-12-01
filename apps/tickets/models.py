from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from simple_history.models import HistoricalRecords

from apps.activos.models import NodoActivo


class Criticidad(models.TextChoices):
    CRITICA = "critica", "Crítica"
    URGENTE = "urgente", "Urgente"
    IMPORTANTE = "importante", "Importante"


class Estado(models.TextChoices):
    REPORTADO = "reportado", "Reportado"
    ASIGNADO = "asignado", "Asignado"
    EN_PROCESO = "en_proceso", "En proceso"
    EN_PAUSA = "en_pausa", "En pausa"
    CON_TAREAS = "con_tareas", "Con tareas"
    RESUELTO = "resuelto", "Resuelto (pendiente de validación)"
    CERRADO = "cerrado", "Cerrado"
    ANULADO = "anulado", "Anulado"


class TipoEvento(models.TextChoices):
    CREAR = "crear", "Reporte creado"
    ASIGNAR = "asignar", "Asignado a técnico"
    REASIGNAR = "reasignar", "Reasignado a otro técnico"
    INICIAR = "iniciar", "Trabajo iniciado"
    PAUSAR = "pausar", "Pausado (contra-reporte)"
    REANUDAR = "reanudar", "Reanudado"
    RESOLVER = "resolver", "Resuelto"
    VALIDAR = "validar", "Validado y cerrado"
    RECHAZAR = "rechazar", "Cierre rechazado"
    ANULAR = "anular", "Anulado"
    EDITAR = "editar", "Editado por el coordinador"
    DIVIDIR = "dividir", "Dividido en tareas"
    AGREGAR_TAREA = "agregar_tarea", "Tarea agregada"
    CERRAR_POR_TAREAS = "cerrar_tareas", "Cerrado (todas las tareas terminaron)"
    REABRIR_SIN_TAREAS = "reabrir", "Vuelve a por asignar (se anularon todas las tareas)"


class Turno(models.IntegerChoices):
    T1 = 1, "Turno 1"
    T2 = 2, "Turno 2"
    T3 = 3, "Turno 3"


class Grupo(models.IntegerChoices):
    """Cuadrilla del operador. Es independiente del turno: el grupo 3 puede estar en el turno 2."""

    G1 = 1, "Grupo 1"
    G2 = 2, "Grupo 2"
    G3 = 3, "Grupo 3"


class Especialidad(models.TextChoices):
    """Tipo de trabajo de una tarea hija."""

    MECANICA = "mecanica", "Mecánica"
    ELECTRONICA = "electronica", "Electrónica"
    NEUMATICA = "neumatica", "Neumática"
    APLICACION_GOMA = "aplicacion_goma", "Aplicación de goma"
    ELECTRICA = "electrica", "Eléctrica"
    SOFTWARE = "software", "Software"


def formato_minutos(minutos):
    """30 → '30 min', 120 → '2 h', 90 → '1 h 30 min'."""
    horas, resto = divmod(minutos, 60)
    if not horas:
        return f"{resto} min"
    return f"{horas} h" + (f" {resto} min" if resto else "")


class ReglaSLA(models.Model):
    """Tiempos por criticidad, en minutos. Solo una regla activa por criticidad."""

    criticidad = models.CharField("criticidad", max_length=20, choices=Criticidad.choices)
    minutos_para_asignar = models.PositiveIntegerField("minutos para asignar")
    minutos_para_resolver = models.PositiveIntegerField("minutos para resolver")
    modificada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="modificada por",
    )
    modificada_en = models.DateTimeField("modificada en", auto_now=True)
    activa = models.BooleanField("activa", default=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "plazo de atención (SLA)"
        verbose_name_plural = "plazos de atención (SLA)"
        constraints = [
            models.UniqueConstraint(fields=["criticidad"], condition=Q(activa=True), name="una_regla_activa_por_criticidad"),
        ]

    def __str__(self):
        return (f"{self.get_criticidad_display()}: asignar {formato_minutos(self.minutos_para_asignar)}, "
                f"resolver {formato_minutos(self.minutos_para_resolver)}")


class Ticket(models.Model):
    """El estado solo cambia por la función de servicio de transiciones (Fase 5), nunca desde las vistas.

    Un ticket puede ser un reporte (sin padre) o una tarea hija de un reporte (con padre). El coordinador divide
    un reporte en tareas, cada una con su especialidad y su técnico; las tareas siguen el ciclo normal y el
    reporte madre se cierra cuando todas terminan. Solo hay un nivel: una tarea no se subdivide.
    """

    uuid_cliente = models.UUIDField("UUID del cliente", unique=True)
    padre = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="tareas",
        verbose_name="reporte madre",
    )
    especialidad = models.CharField("especialidad", max_length=20, choices=Especialidad.choices, blank=True)
    nodo = models.ForeignKey(NodoActivo, on_delete=models.PROTECT, related_name="tickets", verbose_name="activo")
    descripcion = models.TextField("descripción")
    criticidad = models.CharField("criticidad", max_length=20, choices=Criticidad.choices)
    # Turno y grupo de quien reporta. Obligatorios en los reportes nuevos; vacíos en tareas y reportes antiguos.
    turno = models.PositiveSmallIntegerField("turno", choices=Turno.choices, null=True, blank=True)
    grupo = models.PositiveSmallIntegerField("grupo", choices=Grupo.choices, null=True, blank=True)
    estado = models.CharField("estado", max_length=20, choices=Estado.choices, default=Estado.REPORTADO)
    reportado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tickets_reportados",
        verbose_name="reportado por",
    )
    tecnico = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="tickets_asignados", verbose_name="técnico",
    )
    # Texto del coordinador que amplía el reporte. El del operador (descripcion) nunca se modifica.
    diagnostico_coordinador = models.TextField("descripción del coordinador", blank=True)
    diagnostico_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="descripción escrita por",
    )
    diagnostico_en = models.DateTimeField("descripción actualizada en", null=True, blank=True)
    # Fechas por hito. El detalle completo (pausas, rechazos) está en EventoTicket.
    reportado_en = models.DateTimeField("reportado en", default=timezone.now)
    asignado_en = models.DateTimeField("asignado en", null=True, blank=True)
    iniciado_en = models.DateTimeField("iniciado en", null=True, blank=True)
    resuelto_en = models.DateTimeField("resuelto en", null=True, blank=True)
    cerrado_en = models.DateTimeField("cerrado en", null=True, blank=True)
    anulado_en = models.DateTimeField("anulado en", null=True, blank=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "ticket"
        verbose_name_plural = "tickets"
        ordering = ["-reportado_en"]
        indexes = [models.Index(fields=["estado", "criticidad"])]

    def __str__(self):
        if self.padre_id:
            return f"#{self.pk} · Tarea {self.get_especialidad_display()} de #{self.padre_id} · {self.get_estado_display()}"
        return f"#{self.pk} · {self.nodo.nombre} · {self.get_estado_display()}"

    @property
    def es_tarea(self):
        return self.padre_id is not None


class EventoTicket(models.Model):
    """Línea de tiempo del ticket: un registro por cada transición."""

    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="eventos", verbose_name="ticket")
    tipo = models.CharField("tipo", max_length=20, choices=TipoEvento.choices)
    estado_desde = models.CharField("estado desde", max_length=20, choices=Estado.choices, blank=True)
    estado_hacia = models.CharField("estado hacia", max_length=20, choices=Estado.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", verbose_name="actor")
    comentario = models.TextField("comentario", blank=True)
    fecha = models.DateTimeField("fecha", default=timezone.now)

    class Meta:
        verbose_name = "evento de ticket"
        verbose_name_plural = "eventos de tickets"
        ordering = ["fecha", "pk"]

    def __str__(self):
        return f"#{self.ticket_id} · {self.get_tipo_display()}"


class CierreTecnico(models.Model):
    """Un registro por intento: si el coordinador rechaza, el técnico escribe un cierre nuevo."""

    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="cierres", verbose_name="ticket")
    tecnico = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", verbose_name="técnico")
    intento = models.PositiveSmallIntegerField("intento")
    causa_raiz = models.TextField("causa raíz")
    accion_correctiva = models.TextField("acción correctiva")
    repuestos = models.TextField("repuestos", blank=True)
    recomendacion_preventiva = models.TextField("recomendación preventiva")
    creado_en = models.DateTimeField("creado en", default=timezone.now)

    class Meta:
        verbose_name = "cierre técnico"
        verbose_name_plural = "cierres técnicos"
        ordering = ["ticket", "intento"]
        constraints = [models.UniqueConstraint(fields=["ticket", "intento"], name="cierre_unico_por_intento")]

    def __str__(self):
        return f"#{self.ticket_id} · intento {self.intento}"


class ContraReporte(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="contra_reportes", verbose_name="ticket")
    tecnico = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", verbose_name="técnico")
    motivo = models.TextField("motivo")
    fecha = models.DateTimeField("fecha", default=timezone.now)
    respuesta = models.TextField("respuesta del coordinador", blank=True)
    respondido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="respondido por",
    )
    respondido_en = models.DateTimeField("respondido en", null=True, blank=True)

    class Meta:
        verbose_name = "contra-reporte"
        verbose_name_plural = "contra-reportes"
        ordering = ["-fecha"]

    def __str__(self):
        return f"#{self.ticket_id} · {timezone.localtime(self.fecha):%Y-%m-%d %H:%M}"
