"""Íconos de la app: SVG de línea, de un solo tono, que toman el color del texto (currentColor).

Uso en plantillas:  {% load iconos %} ... {% icono "check" %}   o   {% icono "libro" "h-10 w-10" %}
No se usan emojis: se ven distinto en cada equipo y sus colores compiten con los de criticidad y plazos.
"""

from django import template
from django.utils.html import format_html, mark_safe

register = template.Library()

# Trazos en una cuadrícula de 24 × 24.
ICONOS = {
    "usuario": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "herramienta": ('<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.8-3.8a6 6 0 0 1-7.9 7.9'
                    'l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9z"/>'),
    "planta": '<path d="M3 21h18"/><path d="M5 21V11l5 3v-3l5 3V7h4v14"/>',
    "libro": ('<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/>'
              '<path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>'),
    "campana": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
    "reloj": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2"/><path d="M10 2h4"/>',
    "iniciar": '<path d="M7 4v16l13-8z"/>',
    "pausa": '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "alerta": ('<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
               '<path d="M12 9v4"/><path d="M12 17h.01"/>'),
    "cerrar": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "lapiz": '<path d="M17 3a2.8 2.8 0 0 1 4 4L7.5 20.5 2 22l1.5-5.5z"/>',
    "casilla": '<rect x="3" y="3" width="18" height="18" rx="3"/>',
    "casilla_marcada": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m8 12 3 3 5-6"/>',
}

BASE = ('<svg class="inline-block shrink-0 align-[-0.15em] {}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>')


@register.simple_tag
def icono(nombre, clase="h-[1.1em] w-[1.1em]"):
    return format_html(BASE, clase, mark_safe(ICONOS[nombre]))
