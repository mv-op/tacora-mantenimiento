"""Bandeja del coordinador: columnas de acción, "en manos de técnicos", filtro de máquina y vistas rápidas."""

import uuid
from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from apps.activos.models import CoordinadorMaquina, Nivel, NodoActivo
from apps.tickets.models import Especialidad, Ticket, TipoEvento
from apps.tickets.servicios import crear_tarea, crear_ticket, transicionar
from apps.usuarios.models import AceptacionTerminos, Rol, Usuario

CIERRE = {
    "causa_raiz": "Rodamiento desgastado por falta de lubricación.",
    "accion_correctiva": "Se cambió el rodamiento y se lubricó el eje.",
    "recomendacion_preventiva": "Lubricar cada 15 días según el plan.",
}


def usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol=rol, debe_cambiar_clave=False, nombre_visible=username)
    AceptacionTerminos.objects.create(usuario=u, version=settings.TERMINOS_VERSION)
    return u


class Base(TestCase):
    def setUp(self):
        self.op = usuario("op", Rol.OPERADOR)
        self.coord = usuario("coord", Rol.COORDINADOR)
        self.otro_coord = usuario("coord2", Rol.COORDINADOR)
        self.tec = usuario("tec", Rol.TECNICO)
        self.tec2 = usuario("tec2", Rol.TECNICO)
        self.lam = NodoActivo.objects.create(nombre="Laminadora 6", nivel=Nivel.MAQUINA)
        self.corte = NodoActivo.objects.create(nombre="Corte", nivel=Nivel.UNIDAD, padre=self.lam)
        self.ext = NodoActivo.objects.create(nombre="Extrusora 2", nivel=Nivel.MAQUINA)
        self.ajena = NodoActivo.objects.create(nombre="Máquina ajena", nivel=Nivel.MAQUINA)
        CoordinadorMaquina.objects.create(coordinador=self.coord, maquina=self.lam)
        CoordinadorMaquina.objects.create(coordinador=self.coord, maquina=self.ext)
        CoordinadorMaquina.objects.create(coordinador=self.otro_coord, maquina=self.ajena)
        self.client.force_login(self.coord)

    def reportar(self, nodo, criticidad="urgente", hace=None, texto="Falla de prueba en la máquina."):
        t, _ = crear_ticket(uuid_cliente=uuid.uuid4(), nodo=nodo, descripcion=texto, criticidad=criticidad,
                            reportado_por=self.op, turno=1, grupo=1)
        if hace:
            Ticket.objects.filter(pk=t.pk).update(reportado_en=timezone.now() - hace)
            t.refresh_from_db()
        return t

    def t(self, ticket, tipo, actor, **kw):
        return transicionar(ticket, tipo, actor, **kw)[0]

    def bandeja(self, consulta=""):
        return self.client.get("/bandeja/" + consulta)

    @staticmethod
    def pks(lista):
        return [t.pk for t in lista]


class ColumnasTests(Base):
    def test_cada_estado_en_su_lugar(self):
        por_asignar = self.reportar(self.corte)
        en_pausa = self.t(self.t(self.t(self.reportar(self.corte), TipoEvento.ASIGNAR, self.coord, tecnico=self.tec),
                                 TipoEvento.INICIAR, self.tec), TipoEvento.PAUSAR, self.tec, comentario="Falta el repuesto.")
        resuelto = self.t(self.t(self.t(self.reportar(self.corte), TipoEvento.ASIGNAR, self.coord, tecnico=self.tec),
                                 TipoEvento.INICIAR, self.tec), TipoEvento.RESOLVER, self.tec, cierre=CIERRE)
        asignado = self.t(self.reportar(self.corte), TipoEvento.ASIGNAR, self.coord, tecnico=self.tec)
        r = self.bandeja()
        columnas = r.context["columnas"]
        self.assertEqual(self.pks(columnas[0]["tickets"]), [por_asignar.pk])
        self.assertEqual(self.pks(columnas[1]["tickets"]), [en_pausa.pk])
        self.assertEqual(self.pks(columnas[2]["tickets"]), [resuelto.pk])
        self.assertEqual(self.pks(r.context["en_manos"]), [asignado.pk])
        self.assertEqual(r.context["pendientes_total"], 3)
        self.assertContains(r, "En manos de técnicos")

    def test_tareas_en_trabajo_no_ocupan_tarjeta_pero_suben_si_necesitan_al_coordinador(self):
        reporte = self.reportar(self.corte)
        mecanica = crear_tarea(reporte, self.coord, especialidad=Especialidad.MECANICA, tecnico=self.tec,
                               descripcion="Cambiar el soporte de la cuchilla.")
        software = crear_tarea(reporte, self.coord, especialidad=Especialidad.SOFTWARE, tecnico=self.tec2,
                               descripcion="Ajustar el programa de corte.")
        r = self.bandeja()
        self.assertEqual(self.pks(r.context["en_manos"]), [reporte.pk])  # una sola fila, con su avance
        self.assertEqual(r.context["pendientes_total"], 0)
        # La tarea de software se pausa: sube a contra-reportes, con su etiqueta de tarea.
        self.t(self.t(software, TipoEvento.INICIAR, self.tec2), TipoEvento.PAUSAR, self.tec2,
               comentario="Necesito la clave del PLC.")
        r = self.bandeja()
        self.assertEqual(self.pks(r.context["columnas"][1]["tickets"]), [software.pk])
        self.assertContains(r, f"reporte #{reporte.pk}")
        self.assertNotIn(mecanica.pk, self.pks(r.context["en_manos"]))

    def test_sin_pendientes_lo_dice_y_abre_la_lista(self):
        self.t(self.reportar(self.corte), TipoEvento.ASIGNAR, self.coord, tecnico=self.tec)
        r = self.bandeja()
        self.assertContains(r, "Nada espera su acción")

    def test_no_ve_maquinas_ajenas(self):
        self.reportar(self.ajena)
        r = self.bandeja()
        self.assertEqual(r.context["pendientes_total"], 0)


class OrdenTests(Base):
    def test_criticos_primero_y_dentro_el_mas_vencido(self):
        urgente_a_tiempo = self.reportar(self.corte, "urgente")
        urgente_vencido = self.reportar(self.corte, "urgente", hace=timedelta(hours=5))
        critico_a_tiempo = self.reportar(self.corte, "critica")
        importante_vencido = self.reportar(self.corte, "importante", hace=timedelta(days=2))
        r = self.bandeja()
        self.assertEqual(self.pks(r.context["columnas"][0]["tickets"]),
                         [critico_a_tiempo.pk, urgente_vencido.pk, urgente_a_tiempo.pk, importante_vencido.pk])


class FiltroMaquinaTests(Base):
    def setUp(self):
        super().setUp()
        self.de_lam = self.reportar(self.corte)  # cuelga de la laminadora
        self.de_ext = self.reportar(self.ext)

    def test_botones_con_pendientes_por_maquina(self):
        r = self.bandeja()
        self.assertEqual({m.nombre: m.pendientes for m in r.context["maquinas"]}, {"Laminadora 6": 1, "Extrusora 2": 1})
        self.assertEqual(r.context["pendientes_todas"], 2)
        self.assertContains(r, "Todas mis máquinas")
        self.assertNotContains(r, "Máquina ajena")

    def test_filtra_y_se_recuerda_en_la_sesion(self):
        r = self.bandeja(f"?maquina={self.lam.pk}")
        self.assertEqual(self.pks(r.context["columnas"][0]["tickets"]), [self.de_lam.pk])
        self.assertEqual(r.context["maquina"], self.lam)
        r = self.bandeja()  # sin parámetro: recuerda la laminadora
        self.assertEqual(r.context["maquina"], self.lam)
        r = self.bandeja("?maquina=")  # "Todas mis máquinas"
        self.assertIsNone(r.context["maquina"])
        self.assertEqual(r.context["pendientes_total"], 2)

    def test_maquina_ajena_o_rara_se_ignora(self):
        for valor in (str(self.ajena.pk), "abc", "999"):
            r = self.bandeja(f"?maquina={valor}")
            self.assertIsNone(r.context["maquina"])
            self.assertEqual(r.context["pendientes_total"], 2)

    def test_con_una_sola_maquina_no_muestra_el_filtro(self):
        CoordinadorMaquina.objects.filter(coordinador=self.coord, maquina=self.ext).delete()
        self.assertNotContains(self.bandeja(), "Todas mis máquinas")


class VistasRapidasTests(Base):
    def test_vencidos_y_criticos(self):
        vencido = self.reportar(self.corte, "urgente", hace=timedelta(hours=5))
        critico = self.reportar(self.corte, "critica")
        self.reportar(self.ext, "importante")
        r = self.bandeja()
        self.assertEqual(r.context["resumen"], {"vencidos": 1, "criticos": 1})
        self.assertEqual(self.pks(self.bandeja("?ver=vencidos").context["columnas"][0]["tickets"]), [vencido.pk])
        r = self.bandeja("?ver=criticos")
        self.assertEqual(self.pks(r.context["columnas"][0]["tickets"]), [critico.pk])
        self.assertContains(r, ">Todo<")
