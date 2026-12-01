"""Bitácora de la planta: la ven todos los roles, con filtro por máquina, periodo, turno y pendientes."""

import uuid
from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from apps.activos.models import CoordinadorMaquina, Nivel, NodoActivo, OperadorMaquina
from apps.tickets.models import Especialidad, Ticket, TipoEvento
from apps.tickets.servicios import crear_tarea, crear_ticket, transicionar
from apps.usuarios.models import AceptacionTerminos, Rol, Usuario

CIERRE = {
    "causa_raiz": "El sensor estaba desalineado por un golpe.",
    "accion_correctiva": "Se alineó el sensor y se ajustó la base.",
    "recomendacion_preventiva": "Poner una guarda para que no lo golpeen.",
}


def usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol=rol, debe_cambiar_clave=False, nombre_visible=username)
    AceptacionTerminos.objects.create(usuario=u, version=settings.TERMINOS_VERSION)
    return u


class Base(TestCase):
    def setUp(self):
        self.operador = usuario("ana", Rol.OPERADOR)
        self.otro_operador = usuario("luis", Rol.OPERADOR)
        self.coord = usuario("coord", Rol.COORDINADOR)
        self.tecnico = usuario("tec", Rol.TECNICO)
        self.admin = usuario("admin", Rol.ADMIN)
        self.laminadora = NodoActivo.objects.create(nombre="Laminadora 6", nivel=Nivel.MAQUINA)
        self.corte = NodoActivo.objects.create(nombre="Corte", nivel=Nivel.UNIDAD, padre=self.laminadora)
        self.cuchilla = NodoActivo.objects.create(nombre="Cuchilla", nivel=Nivel.SISTEMA, padre=self.corte)
        self.extrusora = NodoActivo.objects.create(nombre="Extrusora 2", nivel=Nivel.MAQUINA)
        CoordinadorMaquina.objects.create(coordinador=self.coord, maquina=self.laminadora)

    def reportar(self, nodo, texto, *, turno=1, grupo=1, por=None, hace=None, criticidad="urgente"):
        ticket, _ = crear_ticket(uuid_cliente=uuid.uuid4(), nodo=nodo, descripcion=texto, criticidad=criticidad,
                                 reportado_por=por or self.operador, turno=turno, grupo=grupo)
        if hace:
            Ticket.objects.filter(pk=ticket.pk).update(reportado_en=timezone.now() - hace)
            ticket.refresh_from_db()
        return ticket

    def ver(self, quien, consulta=""):
        self.client.force_login(quien)
        return self.client.get("/bitacora/" + consulta)


class AccesoTests(Base):
    def test_todos_los_roles_la_ven_en_su_menu(self):
        for quien in (self.operador, self.tecnico, self.coord, self.admin):
            with self.subTest(rol=quien.rol):
                r = self.ver(quien)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, 'href="/bitacora/"')
                # Quien tiene máquinas asignadas ve el nombre de su máquina; los demás, la planta.
                self.assertContains(r, "Bitácora · Laminadora 6" if quien == self.coord else "Bitácora de la planta")

    def test_sin_sesion_va_a_ingresar(self):
        r = self.client.get("/bitacora/")
        self.assertEqual(r.status_code, 302)


class MaquinasAsignadasTests(Base):
    """Operadores y coordinadores con máquinas asignadas ven solo esas; los demás, toda la planta."""

    def setUp(self):
        super().setUp()
        self.reportar(self.cuchilla, "Falla en la laminadora.")
        self.reportar(self.extrusora, "Falla en la extrusora.")

    def test_operador_con_una_maquina_ve_solo_la_suya_sin_botones_de_maquina(self):
        OperadorMaquina.objects.create(operador=self.operador, maquina=self.extrusora)
        r = self.ver(self.operador)
        self.assertContains(r, "Falla en la extrusora.")
        self.assertNotContains(r, "Falla en la laminadora.")
        self.assertContains(r, "Bitácora · Extrusora 2")
        self.assertNotContains(r, "¿De qué máquina?")
        # Ni pidiendo otra máquina por la dirección.
        r = self.ver(self.operador, f"?maquina={self.laminadora.pk}")
        self.assertNotContains(r, "Falla en la laminadora.")

    def test_operador_con_varias_maquinas_elige_entre_las_suyas(self):
        otra = NodoActivo.objects.create(nombre="Cortadora", nivel=Nivel.MAQUINA)
        OperadorMaquina.objects.create(operador=self.operador, maquina=self.extrusora)
        OperadorMaquina.objects.create(operador=self.operador, maquina=otra)
        r = self.ver(self.operador)
        self.assertContains(r, "¿De qué máquina?")
        self.assertContains(r, "Sus máquinas")
        self.assertContains(r, "Cortadora")
        self.assertNotContains(r, "Laminadora 6")

    def test_coordinador_ve_solo_sus_maquinas(self):
        r = self.ver(self.coord)
        self.assertContains(r, "Falla en la laminadora.")
        self.assertNotContains(r, "Falla en la extrusora.")

    def test_sin_maquinas_y_tecnicos_ven_toda_la_planta(self):
        for quien in (self.otro_operador, self.tecnico):
            with self.subTest(rol=quien.rol):
                r = self.ver(quien)
                self.assertContains(r, "Falla en la laminadora.")
                self.assertContains(r, "Falla en la extrusora.")


class ContenidoTests(Base):
    def test_el_operador_ve_lo_de_toda_la_planta_con_turno_grupo_hora_y_autor(self):
        self.reportar(self.cuchilla, "La cuchilla corta disparejo.", turno=2, grupo=3, por=self.otro_operador)
        self.reportar(self.extrusora, "La extrusora se calienta demasiado.", turno=1, grupo=1)
        r = self.ver(self.operador)
        self.assertContains(r, "La cuchilla corta disparejo.")
        self.assertContains(r, "La extrusora se calienta demasiado.")
        self.assertContains(r, "Turno 2")
        self.assertContains(r, "Grupo 3")
        self.assertContains(r, "Publicó: <strong class=\"text-slate-700\">luis</strong>", html=False)
        # Dónde: la máquina como título y la pieza debajo, sin la cadena intermedia del árbol (Corte).
        self.assertContains(r, '<h3 class="mt-3 text-lg font-bold leading-snug text-slate-900">Laminadora 6</h3>', html=False)
        self.assertContains(r, '<p class="font-medium leading-snug text-slate-600">Cuchilla</p>', html=False)
        self.assertNotContains(r, "Laminadora 6 › Corte")

    def test_orden_y_agrupacion_por_dia_y_turno(self):
        # Horas fijas (ayer y anteayer, hora Bogotá) para que la prueba no dependa de la hora en que corre.
        ayer = timezone.localtime().replace(hour=10, minute=0, second=0, microsecond=0) - timedelta(days=1)
        anteayer = ayer - timedelta(days=1)
        ahora = timezone.now()
        self.reportar(self.cuchilla, "Reporte de anteayer en el turno 3.", turno=3, hace=ahora - anteayer)
        self.reportar(self.cuchilla, "Primero del turno 1 de ayer.", turno=1, hace=ahora - ayer)
        self.reportar(self.cuchilla, "Segundo del turno 1 de ayer.", turno=1, hace=ahora - (ayer + timedelta(hours=1)))
        r = self.ver(self.operador, "?periodo=3d")
        bloques = r.context["bloques"]
        textos = [t.descripcion for b in bloques for t in b.tickets]
        self.assertEqual(textos, ["Segundo del turno 1 de ayer.", "Primero del turno 1 de ayer.",
                                  "Reporte de anteayer en el turno 3."])
        self.assertEqual(bloques[0].turno, 1)
        self.assertEqual(len(bloques[0].tickets), 2)
        self.assertEqual(bloques[0].etiqueta_dia, "Ayer")
        self.assertTrue(bloques[1].nuevo_dia)

    def test_no_muestra_tareas_sueltas_ni_anulados(self):
        reporte = self.reportar(self.cuchilla, "La cuchilla corta disparejo.")
        crear_tarea(reporte, self.coord, especialidad=Especialidad.MECANICA,
                    descripcion="Cambiar la cuchilla por una nueva.", tecnico=self.tecnico)
        anulado = self.reportar(self.cuchilla, "Reporte duplicado de la cuchilla.")
        transicionar(anulado, TipoEvento.ANULAR, self.coord, comentario="Es un duplicado.")
        r = self.ver(self.operador)
        self.assertEqual(r.context["total"], 1)
        self.assertNotContains(r, "Reporte duplicado de la cuchilla.")
        # La tarea aparece dentro de su reporte.
        self.assertContains(r, "Mecánica")
        self.assertContains(r, "Tareas · 0 de 1")

    def test_muestra_que_se_hizo_cuando_se_resolvio(self):
        ticket = self.reportar(self.cuchilla, "El sensor de la cuchilla falla.")
        ticket, _ = transicionar(ticket, TipoEvento.ASIGNAR, self.coord, tecnico=self.tecnico)
        ticket, _ = transicionar(ticket, TipoEvento.INICIAR, self.tecnico)
        ticket, _ = transicionar(ticket, TipoEvento.RESOLVER, self.tecnico, cierre=CIERRE)
        transicionar(ticket, TipoEvento.VALIDAR, self.coord)
        r = self.ver(self.operador)
        self.assertContains(r, "Se alineó el sensor y se ajustó la base.")
        self.assertContains(r, "El sensor estaba desalineado por un golpe.")

    def test_reportes_antiguos_sin_turno(self):
        crear_ticket(uuid_cliente=uuid.uuid4(), nodo=self.cuchilla, descripcion="Reporte de antes del cambio.",
                     criticidad="urgente", reportado_por=self.operador)
        r = self.ver(self.operador)
        self.assertContains(r, "Sin turno registrado")

    def test_enlace_a_la_ficha_segun_el_rol(self):
        ticket = self.reportar(self.cuchilla, "La cuchilla corta disparejo.", por=self.otro_operador)
        self.assertContains(self.ver(self.coord), f"/bandeja/{ticket.pk}/")  # es de sus máquinas
        self.assertNotContains(self.ver(self.operador), f"/reportes/{ticket.pk}/")  # no es suyo
        self.assertContains(self.ver(self.otro_operador), f"/reportes/{ticket.pk}/")  # sí es suyo


class FiltrosTests(Base):
    def setUp(self):
        super().setUp()
        self.reportar(self.cuchilla, "Falla en la cuchilla, turno 2.", turno=2)
        self.reportar(self.extrusora, "Falla en la extrusora, turno 1.", turno=1)
        self.viejo = self.reportar(self.extrusora, "Falla vieja de la extrusora.", turno=3, hace=timedelta(days=5))

    def test_filtro_por_maquina_incluye_todo_su_arbol(self):
        r = self.ver(self.operador, f"?maquina={self.laminadora.pk}")
        self.assertContains(r, "Falla en la cuchilla, turno 2.")  # la cuchilla cuelga de la laminadora
        self.assertNotContains(r, "Falla en la extrusora")
        self.assertEqual(r.context["maquina_elegida"], self.laminadora)

    def test_botones_de_maquina_con_conteo(self):
        r = self.ver(self.operador)
        conteos = {m.nombre: m.n for m in r.context["maquinas"]}
        self.assertEqual(conteos, {"Extrusora 2": 1, "Laminadora 6": 1})
        self.assertEqual(r.context["total_planta"], 2)
        self.assertContains(r, "Toda la planta")

    def test_periodo(self):
        self.assertNotContains(self.ver(self.operador), "Falla vieja de la extrusora.")
        self.assertContains(self.ver(self.operador, "?periodo=7d"), "Falla vieja de la extrusora.")

    def test_turno(self):
        r = self.ver(self.operador, "?turno=2")
        self.assertContains(r, "Falla en la cuchilla, turno 2.")
        self.assertNotContains(r, "Falla en la extrusora, turno 1.")

    def test_solo_pendientes(self):
        cerrado = self.reportar(self.cuchilla, "Falla ya resuelta en la cuchilla.")
        cerrado, _ = transicionar(cerrado, TipoEvento.ASIGNAR, self.coord, tecnico=self.tecnico)
        cerrado, _ = transicionar(cerrado, TipoEvento.INICIAR, self.tecnico)
        cerrado, _ = transicionar(cerrado, TipoEvento.RESOLVER, self.tecnico, cierre=CIERRE)
        transicionar(cerrado, TipoEvento.VALIDAR, self.coord)
        self.assertContains(self.ver(self.operador), "Falla ya resuelta en la cuchilla.")
        self.assertNotContains(self.ver(self.operador, "?pendientes=1"), "Falla ya resuelta en la cuchilla.")

    def test_filtros_se_combinan_y_los_botones_los_conservan(self):
        r = self.ver(self.operador, f"?periodo=7d&turno=3&maquina={self.extrusora.pk}")
        self.assertEqual([t.descripcion for b in r.context["bloques"] for t in b.tickets], ["Falla vieja de la extrusora."])
        # El botón "Toda la planta" quita solo la máquina y deja periodo y turno.
        self.assertEqual(r.context["url_todas"], "/bitacora/?periodo=7d&turno=3")

    def test_valores_raros_no_rompen(self):
        r = self.ver(self.operador, "?periodo=xx&turno=9&maquina=abc")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["total"], 2)
