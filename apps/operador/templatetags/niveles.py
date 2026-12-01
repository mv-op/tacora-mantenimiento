"""Estilo de cada nivel del árbol en el mosaico del operador.

Todos los niveles usan el mismo azul (la paleta de la app tiene solo 4 colores, cada uno con un significado).
En qué nivel está el operador lo dicen el texto ("Elija la unidad"), la barra de pasos y la ruta de arriba.
Rojo, ámbar y verde no se usan aquí: son los colores de la criticidad y los plazos.
Las clases van completas para que Tailwind las encuentre.
"""

from django import template

register = template.Library()

AZUL = {"banda": "bg-blue-600 text-white", "chip": "bg-blue-600 text-white",
        "boton": "border-l-8 border-blue-500 bg-white text-slate-900", "suave": "bg-blue-50 text-blue-950"}
ARTICULOS = {1: "la", 2: "la", 3: "el", 4: "el", 5: "el"}


@register.filter
def estilo_nivel(nivel, clave):
    """Uso: {{ nodo.nivel|estilo_nivel:"boton" }}"""
    try:
        nivel = int(nivel)
    except (TypeError, ValueError):
        return ""
    if nivel not in ARTICULOS:
        return ""
    return ARTICULOS[nivel] if clave == "articulo" else AZUL.get(clave, "")
