"""Menú de navegación por rol. La primera opción es la pantalla principal del rol (a donde llega al entrar)."""

from dataclasses import dataclass

from apps.usuarios.models import Rol


@dataclass(frozen=True)
class Opcion:
    etiqueta: str
    url: str                   # nombre de la URL
    pantallas: frozenset       # nombres de URL donde esta opción queda resaltada


REPORTAR = Opcion("Reportar falla", "reportar", frozenset({"reportar", "reportar_nodo", "crear_nodo", "describir"}))
MIS_REPORTES = Opcion("Mis reportes", "mis_reportes", frozenset({"mis_reportes", "mi_reporte"}))
CUENTA = Opcion("Cuenta", "cuenta", frozenset({"cuenta", "cambiar_clave", "terminos"}))
BITACORA = Opcion("Bitácora", "bitacora", frozenset({"bitacora"}))
# Coordinador y administrador no tienen "Mis reportes" en el menú (ya es largo): lo abren desde Cuenta,
# y mientras lo ven queda resaltada "Cuenta".
CUENTA_CON_REPORTES = Opcion("Cuenta", "cuenta", CUENTA.pantallas | MIS_REPORTES.pantallas)

MENUS = {
    Rol.OPERADOR: [REPORTAR, BITACORA, MIS_REPORTES, CUENTA],
    Rol.TECNICO: [
        Opcion("Mis órdenes", "mis_ordenes", frozenset({"mis_ordenes", "orden", "orden_pausar", "orden_finalizar"})),
        REPORTAR, BITACORA, MIS_REPORTES, CUENTA,
    ],
    Rol.COORDINADOR: [
        Opcion("Bandeja", "bandeja", frozenset({"bandeja", "bandeja_ticket", "bandeja_nueva_tarea"})),
        BITACORA,
        Opcion("Máquinas", "maquinas", frozenset({"maquinas", "historial_maquina"})),
        Opcion("Plazos", "ajustar_sla", frozenset({"ajustar_sla"})),
        Opcion("Reportar", "reportar", REPORTAR.pantallas),
        CUENTA_CON_REPORTES,
    ],
    Rol.ADMIN: [CUENTA_CON_REPORTES, Opcion("Admin", "admin:index", frozenset()), BITACORA, REPORTAR],
}


def menu_de(usuario):
    return MENUS.get(usuario.rol, [CUENTA])


def tiene_mis_reportes_en_menu(usuario):
    return any(opcion.url == "mis_reportes" for opcion in menu_de(usuario))


def pantalla_principal(usuario):
    return menu_de(usuario)[0].url
