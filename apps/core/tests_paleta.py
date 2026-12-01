"""La paleta de la app: dos colores base (gris pizarra y azul) y el semáforo (rojo, ámbar, verde).

Cada color del semáforo y el azul usan solo tres tonos: 50 (fondo suave), 600 (punto, borde, botón; en ámbar 500)
y 800 (texto). Esta prueba revisa plantillas, Python y JavaScript, y falla si aparece otro color u otro tono.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE = Path(settings.BASE_DIR)
CARPETAS = ["templates", "apps", "static/js", "static/src"]
EXTENSIONES = {".html", ".py", ".js", ".css"}

PREFIJOS = r"(?:bg|text|border(?:-[lrtbxy])?|ring|outline|divide|fill|stroke|from|via|to|decoration|accent|caret|shadow)"
CLASE_COLOR = re.compile(rf"\b{PREFIJOS}-([a-z]+)-(\d{{2,3}})\b")
TONOS = {
    "slate": None,  # la estructura puede usar cualquier gris
    "blue": {"50", "600", "800"},
    "red": {"50", "600", "800"},
    "amber": {"50", "500", "800"},
    "green": {"50", "600", "800"},
}
# Nombres de color de Tailwind que no son de la paleta (los demás "x-NNN" no son colores: p. ej. "border-l-8").
OTROS = {"gray", "zinc", "neutral", "stone", "orange", "yellow", "lime", "emerald", "teal", "cyan", "sky",
         "indigo", "violet", "purple", "fuchsia", "pink", "rose"}


class PaletaTests(SimpleTestCase):
    def test_solo_colores_y_tonos_de_la_paleta(self):
        errores = []
        for carpeta in CARPETAS:
            for archivo in (BASE / carpeta).rglob("*"):
                if archivo.suffix not in EXTENSIONES or "migrations" in archivo.parts or archivo.name == Path(__file__).name:
                    continue
                for numero, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
                    for coincidencia in CLASE_COLOR.finditer(linea):
                        color, tono = coincidencia.groups()
                        if color in OTROS or (color in TONOS and TONOS[color] and tono not in TONOS[color]):
                            errores.append(f"{archivo.relative_to(BASE)}:{numero}: {coincidencia.group(0)}")
        self.assertEqual(errores, [], "Colores fuera de la paleta (ver CLAUDE.md, Diseño):\n" + "\n".join(errores))
