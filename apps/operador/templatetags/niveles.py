"""Estilo de cada nivel del árbol en el mosaico del operador.

Todos los niveles se ven igual. El azul marca lo que se toca o lo elegido (ruta, pasos, tarjetas, lugar actual);
la franja con la pregunta ("Elija la unidad") va en gris oscuro, como los títulos de la bitácora, porque no se toca.
Rojo, ámbar y verde no se usan aquí: son el semáforo de la criticidad y los plazos.
Las clases van completas para que Tailwind las encuentre.
"""

from django import template

register = template.Library()

AZUL = {"banda": "bg-slate-800 text-white", "chip": "bg-blue-600 text-white",
        "boton": "border-l-8 border-blue-600 bg-white text-slate-900", "suave": "bg-blue-50 text-blue-800"}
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
