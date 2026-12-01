"""Enlace a un archivo estático con su versión, para que el navegador no use una copia vieja después de un cambio.

Uso en plantillas:  {% load estaticos %} ... <link rel="stylesheet" href="{% estatico 'css/app.css' %}">
Devuelve la URL de `{% static %}` con `?v=<fecha de modificación del archivo>`: si el archivo cambia (nuevo CSS
compilado, `git pull` en el servidor), cambia la URL y el navegador lo descarga de nuevo.
"""

from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def estatico(ruta):
    url = static(ruta)
    archivo = finders.find(ruta)
    if not archivo:
        return url
    return f"{url}?v={int(Path(archivo).stat().st_mtime)}"
