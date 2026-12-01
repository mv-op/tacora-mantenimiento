"""Reporte madre con tareas hijas y descripción del coordinador."""

import uuid
from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from apps.activos.models import CoordinadorMaquina, Nivel, NodoActivo
from apps.notificaciones.models import Notificacion, TipoNotificacion as T
from apps.notificaciones.servicios import notificar_sla
from apps.usuarios.models import AceptacionTerminos, Rol, Usuario

from . import sla
from .models import Especialidad, Estado, EventoTicket, Ticket, TipoEvento
from .servicios import (TransicionInvalida, acciones_permitidas, crear_tarea, crear_ticket, editar_reporte,
                        transicionar)

CIERRE = {
    "causa_raiz": "El soporte de la cámara estaba suelto por vibración.",
    "accion_correctiva": "Se cambió el soporte y se ajustaron los tornillos.",
    "recomendacion_preventiva": "Revisar la fijación cada mes en el plan preventivo.",
}


def usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol=rol, debe_cambiar_clave=False, nombre_visible=username)
    AceptacionTerminos.objects.create(usuario=u, version=settings.TERMINOS_VERSION)
    return u


class Base(TestCase):
    def setUp(self):
        self.operador = usuario("operador", Rol.OPERADOR)
        self.coord = usuario("coord", Rol.COORDINADOR)
        self.ajeno = usuario("coord_ajeno", Rol.COORDINADOR)
        self.mecanico = usuario("mecanico", Rol.TECNICO)
        self.programador = usuario("programador", Rol.TECNICO)
        self.maquina = NodoActivo.objects.create(nombre="Laminadora 6", nivel=Nivel.MAQUINA)
        self.vision = NodoActivo.objects.create(nombre="Sistema de visión", nivel=Nivel.UNIDAD, padre=self.maquina)
        CoordinadorMaquina.objects.create(coordinador=self.coord, maquina=self.maquina)
        self.reporte, _ = crear_ticket(uuid_cliente=uuid.uuid4(), nodo=self.vision, criticidad="urgente",
                                       descripcion="La cámara no detecta las piezas.", reportado_por=self.operador)

    def tarea(self, especialidad=Especialidad.MECANICA, tecnico=None, descripcion="Cambiar el soporte de la cámara 2."):
        return crear_tarea(self.reporte, self.coord, especialidad=especialidad, descripcion=descripcion,
                           tecnico=tecnico or self.mecanico)

    def recargar(self):
        self.reporte.refresh_from_db()

    def terminar(self, tarea):
        """Recorre la tarea hasta cerrarla (iniciar, resolver, validar)."""
        tarea, _ = transicionar(tarea, TipoEvento.INICIAR, tarea.tecnico)
        tarea, _ = transicionar(tarea, TipoEvento.RESOLVER, tarea.tecnico, cierre=CIERRE)
        tarea, _ = transicionar(tarea, TipoEvento.VALIDAR, self.coord)
        return tarea


class DividirTests(Base):
    def test_primera_tarea_divide_el_reporte(self):
        tarea = self.tarea()
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CON_TAREAS)
        self.assertIsNotNone(self.reporte.asignado_en)
        self.assertEqual(tarea.padre, self.reporte)
        self.assertEqual(tarea.estado, Estado.ASIGNADO)
        self.assertEqual(tarea.tecnico, self.mecanico)
        self.assertEqual(tarea.nodo, self.reporte.nodo)
        self.assertEqual(tarea.criticidad, self.reporte.criticidad)
        self.assertEqual(tarea.descripcion, "Cambiar el soporte de la cámara 2.")
        self.assertEqual(list(self.reporte.eventos.values_list("tipo", flat=True)), [TipoEvento.CREAR, TipoEvento.DIVIDIR])
        self.assertEqual(list(tarea.eventos.values_list("tipo", flat=True)), [TipoEvento.CREAR, TipoEvento.ASIGNAR])

    def test_varias_tareas_con_personas_diferentes(self):
        """El caso del coordinador: daño en visión → tarea mecánica + tarea de software."""
        mecanica = self.tarea()
        software = self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")
        self.recargar()
        self.assertEqual(self.reporte.tareas.count(), 2)
        self.assertEqual(self.reporte.eventos.last().tipo, TipoEvento.AGREGAR_TAREA)
        self.assertEqual({mecanica.tecnico, software.tecnico}, {self.mecanico, self.programador})

    def test_validaciones(self):
        with self.assertRaisesMessage(TransicionInvalida, "especialidad"):
            crear_tarea(self.reporte, self.coord, especialidad="", descripcion="Cambiar el soporte de la cámara.",
                        tecnico=self.mecanico)
        with self.assertRaisesMessage(TransicionInvalida, "20 caracteres"):
            crear_tarea(self.reporte, self.coord, especialidad=Especialidad.MECANICA, descripcion="Corto",
                        tecnico=self.mecanico)
        with self.assertRaisesMessage(TransicionInvalida, "técnico"):
            crear_tarea(self.reporte, self.coord, especialidad=Especialidad.MECANICA,
                        descripcion="Cambiar el soporte de la cámara.", tecnico=self.operador)
        with self.assertRaisesMessage(TransicionInvalida, "sus máquinas"):
            crear_tarea(self.reporte, self.ajeno, especialidad=Especialidad.MECANICA,
                        descripcion="Cambiar el soporte de la cámara.", tecnico=self.mecanico)
        self.assertEqual(self.reporte.tareas.count(), 0)

    def test_una_tarea_no_se_subdivide(self):
        tarea = self.tarea()
        with self.assertRaisesMessage(TransicionInvalida, "no aplica a una tarea"):
            crear_tarea(tarea, self.coord, especialidad=Especialidad.SOFTWARE,
                        descripcion="Una subtarea no está permitida.", tecnico=self.programador)

    def test_reporte_cerrado_o_anulado_no_admite_tareas(self):
        transicionar(self.reporte, TipoEvento.ANULAR, self.coord, comentario="Reporte duplicado.")
        with self.assertRaises(TransicionInvalida):
            self.tarea()

    def test_acciones_del_reporte_con_tareas(self):
        self.tarea()
        self.recargar()
        self.assertEqual(acciones_permitidas(self.reporte, self.coord), [TipoEvento.AGREGAR_TAREA])


class CierreDelReporteTests(Base):
    def test_se_cierra_solo_cuando_terminan_todas(self):
        mecanica = self.tarea()
        software = self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")
        self.terminar(mecanica)
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CON_TAREAS)
        self.terminar(software)
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CERRADO)
        self.assertIsNotNone(self.reporte.cerrado_en)
        ultimo = self.reporte.eventos.last()
        self.assertEqual(ultimo.tipo, TipoEvento.CERRAR_POR_TAREAS)
        self.assertEqual(ultimo.actor, self.coord)

    def test_tarea_anulada_cuenta_como_terminada(self):
        mecanica = self.tarea()
        software = self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")
        transicionar(software, TipoEvento.ANULAR, self.coord, comentario="Al final no hizo falta.")
        self.terminar(mecanica)
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CERRADO)
        self.assertIn("Anuladas: 1", self.reporte.eventos.last().comentario)

    def test_si_se_anulan_todas_vuelve_a_por_asignar(self):
        tarea = self.tarea()
        transicionar(tarea, TipoEvento.ANULAR, self.coord, comentario="Se creó por error.")
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.REPORTADO)
        self.assertEqual(self.reporte.eventos.last().tipo, TipoEvento.REABRIR_SIN_TAREAS)
        self.assertIn(TipoEvento.DIVIDIR, acciones_permitidas(self.reporte, self.coord))

    def test_rechazo_de_una_tarea_no_cierra_el_reporte(self):
        tarea = self.tarea()
        tarea, _ = transicionar(tarea, TipoEvento.INICIAR, self.mecanico)
        tarea, _ = transicionar(tarea, TipoEvento.RESOLVER, self.mecanico, cierre=CIERRE)
        transicionar(tarea, TipoEvento.RECHAZAR, self.coord, comentario="La cámara sigue fallando.")
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CON_TAREAS)

    def test_un_reporte_asignado_no_se_anula(self):
        transicionar(self.reporte, TipoEvento.ASIGNAR, self.coord, tecnico=self.mecanico)
        self.reporte.refresh_from_db()
        with self.assertRaisesMessage(TransicionInvalida, "antes de asignarlo"):
            transicionar(self.reporte, TipoEvento.ANULAR, self.coord, comentario="Ya no se necesita.")


class TareasDeApoyoTests(Base):
    """Reporte con técnico principal al que el coordinador le agrega tareas de otras especialidades."""

    def setUp(self):
        super().setUp()
        self.reporte, _ = transicionar(self.reporte, TipoEvento.ASIGNAR, self.coord, tecnico=self.mecanico)
        self.reporte, _ = transicionar(self.reporte, TipoEvento.INICIAR, self.mecanico)

    def apoyo(self):
        return self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")

    def resolver_principal(self):
        self.reporte, _ = transicionar(self.reporte, TipoEvento.RESOLVER, self.mecanico, cierre=CIERRE)

    def test_desde_un_contra_reporte(self):
        """El caso pedido: el técnico pausa, el coordinador agrega software y responde. El técnico no pierde nada."""
        self.reporte, _ = transicionar(self.reporte, TipoEvento.PAUSAR, self.mecanico,
                                       comentario="Ya cambié el soporte, pero hay que recalibrar el programa.")
        self.assertIn(TipoEvento.AGREGAR_TAREA, acciones_permitidas(self.reporte, self.coord))
        apoyo = self.apoyo()
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.EN_PAUSA)  # no cambia
        self.assertEqual(self.reporte.tecnico, self.mecanico)
        self.assertEqual(apoyo.tecnico, self.programador)
        self.assertEqual(self.reporte.eventos.last().tipo, TipoEvento.AGREGAR_TAREA)
        transicionar(self.reporte, TipoEvento.REANUDAR, self.coord, comentario="Ya pedí software, termine su parte.")
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.EN_PROCESO)

    def test_se_permite_en_asignado_en_proceso_y_resuelto(self):
        self.assertIn(TipoEvento.AGREGAR_TAREA, acciones_permitidas(self.reporte, self.coord))  # en proceso
        self.resolver_principal()
        self.assertIn(TipoEvento.AGREGAR_TAREA, acciones_permitidas(self.reporte, self.coord))  # resuelto
        self.apoyo()
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.RESUELTO)

    def test_validar_al_principal_con_tareas_abiertas_espera(self):
        apoyo = self.apoyo()
        self.resolver_principal()
        self.reporte, evento = transicionar(self.reporte, TipoEvento.VALIDAR, self.coord)
        self.assertEqual(self.reporte.estado, Estado.CON_TAREAS)
        self.assertIsNone(self.reporte.cerrado_en)
        self.assertIn("Tareas abiertas: 1", evento.comentario)
        self.assertEqual(acciones_permitidas(self.reporte, self.coord), [TipoEvento.AGREGAR_TAREA])
        self.terminar(apoyo)
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CERRADO)
        self.assertEqual(self.reporte.eventos.last().tipo, TipoEvento.CERRAR_POR_TAREAS)
        self.assertIn("técnico principal", self.reporte.eventos.last().comentario)

    def test_si_la_tarea_termina_antes_espera_al_principal(self):
        self.terminar(self.apoyo())
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.EN_PROCESO)
        self.resolver_principal()
        self.reporte, _ = transicionar(self.reporte, TipoEvento.VALIDAR, self.coord)
        self.assertEqual(self.reporte.estado, Estado.CERRADO)
        self.assertEqual(self.reporte.eventos.last().tipo, TipoEvento.VALIDAR)

    def test_anular_todas_las_tareas_no_afecta_al_principal(self):
        transicionar(self.apoyo(), TipoEvento.ANULAR, self.coord, comentario="Al final no hizo falta.")
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.EN_PROCESO)
        self.assertEqual(self.reporte.tecnico, self.mecanico)

    def test_anular_la_ultima_tarea_cierra_si_el_principal_ya_fue_validado(self):
        apoyo = self.apoyo()
        self.resolver_principal()
        transicionar(self.reporte, TipoEvento.VALIDAR, self.coord)
        transicionar(apoyo, TipoEvento.ANULAR, self.coord, comentario="Al final no hizo falta.")
        self.recargar()
        self.assertEqual(self.reporte.estado, Estado.CERRADO)

    def test_rechazo_del_principal_sigue_igual(self):
        self.apoyo()
        self.resolver_principal()
        self.reporte, _ = transicionar(self.reporte, TipoEvento.RECHAZAR, self.coord, comentario="Sigue vibrando.")
        self.assertEqual(self.reporte.estado, Estado.EN_PROCESO)

    def test_avisos(self):
        Notificacion.objects.all().delete()
        apoyo = self.apoyo()
        # El técnico principal se entera de la ayuda; el de apoyo, de su tarea; el operador, de nada.
        self.assertEqual(self.avisos(self.mecanico), [T.TAREA_APOYO])
        self.assertIn("Software con programador", Notificacion.objects.get(destinatario=self.mecanico).mensaje)
        self.assertEqual(self.avisos(self.programador), [T.TICKET_ASIGNADO])
        self.assertEqual(self.avisos(self.operador), [])

        self.resolver_principal()
        Notificacion.objects.all().delete()
        transicionar(self.reporte, TipoEvento.VALIDAR, self.coord)
        self.assertEqual(self.avisos(self.operador), [])  # aún no está cerrado
        self.assertIn("espera sus tareas de apoyo", Notificacion.objects.get(destinatario=self.mecanico).mensaje)

        Notificacion.objects.all().delete()
        self.terminar(apoyo)
        self.assertEqual(self.avisos(self.operador), [T.TICKET_CERRADO])

    def test_plazo_con_tareas_no_avisa_al_principal_que_ya_termino(self):
        self.apoyo()
        self.resolver_principal()
        self.reporte, _ = transicionar(self.reporte, TipoEvento.VALIDAR, self.coord)
        self.reporte.reportado_en = timezone.now() - timedelta(days=5)
        self.reporte.save()
        creadas = notificar_sla(self.reporte, sla.semaforo(self.reporte))
        self.assertEqual([n.destinatario for n in creadas], [self.coord])

    def avisos(self, usuario):
        return list(Notificacion.objects.filter(destinatario=usuario).values_list("tipo", flat=True))

    def test_pantallas(self):
        self.reporte, _ = transicionar(self.reporte, TipoEvento.PAUSAR, self.mecanico,
                                       comentario="Hay que recalibrar el programa.")
        self.client.force_login(self.coord)
        r = self.client.get(f"/bandeja/{self.reporte.pk}/")
        self.assertContains(r, "+ Agregar tarea de apoyo")
        r = self.client.get(f"/bandeja/{self.reporte.pk}/tareas/nueva/")
        self.assertContains(r, "Técnico principal: mecanico")
        self.client.post(f"/bandeja/{self.reporte.pk}/tareas/nueva/", {
            "especialidad": "software", "descripcion": "Recalibrar el programa de detección.",
            "tecnico": str(self.programador.pk)})
        r = self.client.get(f"/bandeja/{self.reporte.pk}/")
        self.assertContains(r, "Técnico principal")
        self.assertContains(r, "Tareas de apoyo · 0 de 1")
        r = self.client.get("/bandeja/")
        self.assertContains(r, "Apoyo 0/1")

        # El técnico principal ve la tarea de apoyo en su orden.
        self.client.force_login(self.mecanico)
        r = self.client.get(f"/ordenes/{self.reporte.pk}/")
        self.assertContains(r, "Tareas de apoyo")
        self.assertContains(r, "programador")

        # Validar con tareas abiertas: botón y mensaje claros.
        transicionar(self.reporte, TipoEvento.REANUDAR, self.mecanico)
        self.reporte.refresh_from_db()
        self.resolver_principal()
        self.client.force_login(self.coord)
        r = self.client.get(f"/bandeja/{self.reporte.pk}/")
        self.assertContains(r, "Validar trabajo de mecanico")
        r = self.client.post(f"/bandeja/{self.reporte.pk}/validar/", follow=True)
        self.assertContains(r, "Trabajo de mecanico validado. El reporte se cerrará solo cuando terminen")


class PlazosTests(Base):
    def test_la_tarea_usa_el_plazo_del_reporte(self):
        self.reporte.reportado_en = timezone.now() - timedelta(hours=3)
        self.reporte.save()
        tarea = self.tarea()
        s_tarea, s_reporte = sla.semaforo(tarea), sla.semaforo(Ticket.objects.get(pk=self.reporte.pk))
        self.assertEqual(s_tarea.meta, "resolver")
        self.assertEqual(s_tarea.limite, s_reporte.limite)

    def test_aviso_de_plazo_de_una_tarea_solo_al_tecnico(self):
        self.reporte.reportado_en = timezone.now() - timedelta(days=3)
        self.reporte.save()
        tarea = self.tarea()
        creadas = notificar_sla(tarea, sla.semaforo(tarea))
        self.assertEqual([n.destinatario for n in creadas], [self.mecanico])


class NotificacionesTests(Base):
    def avisos(self, usuario):
        return list(Notificacion.objects.filter(destinatario=usuario).values_list("tipo", flat=True))

    def test_avisos_al_dividir_y_al_cerrar(self):
        Notificacion.objects.all().delete()
        tarea = self.tarea()
        self.assertEqual(self.avisos(self.mecanico), [T.TICKET_ASIGNADO])
        self.assertEqual(self.avisos(self.operador), [T.TICKET_ASIGNADO])  # "se dividió en tareas"
        self.assertEqual(self.avisos(self.coord), [])  # lo hizo él mismo

        Notificacion.objects.all().delete()
        self.terminar(tarea)
        # El operador no recibe los pasos de la tarea, solo el cierre del reporte.
        self.assertEqual(self.avisos(self.operador), [T.TICKET_CERRADO])
        self.assertIn("terminaron todas sus tareas", Notificacion.objects.get(destinatario=self.operador).mensaje)

    def test_tarea_anulada_avisa_al_tecnico(self):
        tarea = self.tarea()
        self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")
        Notificacion.objects.all().delete()
        transicionar(tarea, TipoEvento.ANULAR, self.coord, comentario="Al final no hizo falta.")
        self.assertEqual(self.avisos(self.mecanico), [T.TICKET_ANULADO])
        self.assertEqual(self.avisos(self.operador), [])


class EditarReporteTests(Base):
    def test_descripcion_del_coordinador_sin_tocar_la_del_operador(self):
        self.assertTrue(editar_reporte(self.reporte, self.coord, criticidad="urgente",
                                       diagnostico="Revisé en sitio: la cámara 2 vibra y el lente está sucio."))
        self.recargar()
        self.assertEqual(self.reporte.descripcion, "La cámara no detecta las piezas.")
        self.assertEqual(self.reporte.diagnostico_coordinador, "Revisé en sitio: la cámara 2 vibra y el lente está sucio.")
        self.assertEqual(self.reporte.diagnostico_por, self.coord)
        evento = self.reporte.eventos.last()
        self.assertEqual(evento.tipo, TipoEvento.EDITAR)
        self.assertEqual(evento.estado_desde, evento.estado_hacia)
        self.assertEqual(self.reporte.history.first().history_change_reason, TipoEvento.EDITAR.label)

    def test_criticidad_pasa_a_las_tareas_abiertas(self):
        tarea = self.tarea()
        editar_reporte(self.reporte, self.coord, criticidad="critica", diagnostico="")
        tarea.refresh_from_db()
        self.recargar()
        self.assertEqual(self.reporte.criticidad, "critica")
        self.assertEqual(tarea.criticidad, "critica")
        self.assertIn("Urgente → Crítica", self.reporte.eventos.last().comentario)

    def test_sin_cambios_no_crea_evento(self):
        antes = EventoTicket.objects.count()
        self.assertFalse(editar_reporte(self.reporte, self.coord, criticidad="urgente", diagnostico=""))
        self.assertEqual(EventoTicket.objects.count(), antes)

    def test_reglas(self):
        with self.assertRaisesMessage(TransicionInvalida, "20 caracteres"):
            editar_reporte(self.reporte, self.coord, criticidad="urgente", diagnostico="Muy corto")
        with self.assertRaisesMessage(TransicionInvalida, "sus máquinas"):
            editar_reporte(self.reporte, self.ajeno, criticidad="urgente",
                           diagnostico="Revisé en sitio: la cámara 2 vibra.")
        editar_reporte(self.reporte, self.coord, criticidad="urgente", diagnostico="Revisé en sitio: la cámara 2 vibra.")
        with self.assertRaisesMessage(TransicionInvalida, "vacía"):
            editar_reporte(self.reporte, self.coord, criticidad="urgente", diagnostico="  ")
        tarea = self.tarea()
        with self.assertRaisesMessage(TransicionInvalida, "reporte madre"):
            editar_reporte(tarea, self.coord, criticidad="critica", diagnostico="")


class PantallasTests(Base):
    def test_coordinador_divide_desde_la_pantalla(self):
        self.client.force_login(self.coord)
        r = self.client.get(f"/bandeja/{self.reporte.pk}/")
        self.assertContains(r, "Dividir en tareas")
        r = self.client.get(f"/bandeja/{self.reporte.pk}/tareas/nueva/")
        self.assertContains(r, "Aplicación de goma")
        self.assertContains(r, "Neumática")
        r = self.client.post(f"/bandeja/{self.reporte.pk}/tareas/nueva/", {
            "especialidad": "software", "descripcion": "Recalibrar el programa de detección.",
            "tecnico": str(self.programador.pk)}, follow=True)
        self.assertContains(r, "creada y asignada a programador")
        tarea = self.reporte.tareas.get()
        r = self.client.get(f"/bandeja/{self.reporte.pk}/")
        self.assertContains(r, "+ Agregar tarea")
        self.assertContains(r, f"#{tarea.pk}")
        r = self.client.get("/bandeja/")
        # El reporte aparece una vez, con su avance; la tarea en trabajo no ocupa una tarjeta aparte.
        self.assertContains(r, "Con tareas · 0 de 1")
        self.assertEqual([t.pk for t in r.context["en_manos"]], [self.reporte.pk])
        self.assertNotContains(r, f"reporte #{self.reporte.pk}")

    def test_coordinador_edita_y_el_operador_lo_ve_debajo(self):
        self.client.force_login(self.coord)
        self.client.post(f"/bandeja/{self.reporte.pk}/editar/", {
            "criticidad": "urgente", "diagnostico": "Revisé en sitio: la cámara 2 vibra y el lente está sucio."})
        self.client.force_login(self.operador)
        r = self.client.get(f"/reportes/{self.reporte.pk}/")
        contenido = r.content.decode()
        self.assertIn("Descripción del coordinador", contenido)
        self.assertLess(contenido.index("La cámara no detecta las piezas."), contenido.index("Revisé en sitio"))

    def test_tecnico_ve_la_tarea_con_el_reporte_original(self):
        self.tarea(Especialidad.SOFTWARE, self.programador, "Recalibrar el programa de detección.")
        tarea = self.reporte.tareas.get()
        self.client.force_login(self.programador)
        r = self.client.get("/ordenes/")
        self.assertContains(r, "Tarea Software")
        r = self.client.get(f"/ordenes/{tarea.pk}/")
        self.assertContains(r, "Recalibrar el programa de detección.")
        self.assertContains(r, "La cámara no detecta las piezas.")

    def test_operador_ve_el_avance_y_no_ve_tareas_en_mis_reportes(self):
        self.tarea()
        self.client.force_login(self.operador)
        r = self.client.get(f"/reportes/{self.reporte.pk}/")
        self.assertContains(r, "0 de 1 terminada")
        r = self.client.get("/reportes/")
        self.assertEqual(len(r.context["tickets"]), 1)
