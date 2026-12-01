# CMMS Tecnosur Mantenimiento

Sistema de gestión de mantenimiento (CMMS) para la planta de Tecnosur.
Aplicación independiente de Tacora, con la misma estructura técnica.

El plan completo está en `docs/PLAN.md`. Léelo antes de empezar cualquier tarea.

## Cómo trabajar conmigo

- Responde siempre en español.
- Explica en pasos cortos y calmados, uno a la vez.
- Trabajamos una fase del plan a la vez. Al terminar una fase, muestra cómo probarla y espera mi confirmación antes de seguir.
- Antes de cambios grandes (modelos, migraciones, borrar archivos), dime qué vas a hacer y por qué.
- Cuando algo del plan no tenga sentido técnico, dímelo antes de implementarlo.

## Pila técnica

- Python 3, Django 5
- Base de datos: SQLite (la de Django por defecto), en modo WAL, archivo fuera del código
- Frontend: plantillas Django + HTMX + Tailwind CSS
- Historial: `django-simple-history`
- Búsqueda difusa: `rapidfuzz`
- Excel: `openpyxl`
- Configuración por `.env` (nunca subir `.env` a Git)

## Reglas del proyecto

- Zona horaria: `TIME_ZONE = "America/Bogota"`, `USE_TZ = True`. Todo se muestra en hora Bogotá.
- Interfaz en español, pensada para celular y PC.
- Sin `<select>`: toda elección se hace con botones grandes o tarjetas.
- Todo botón de envío se bloquea al primer clic y muestra "Enviando…".
- Encabezado fijo en todas las pantallas: reloj grande (hora Bogotá), nombre y rol del usuario, campana de notificaciones.
- Ingreso con usuario + contraseña. Contraseña inicial común (`CLAVE_INICIAL` en `.env`) que cada usuario cambia en su primer ingreso. Bloqueo de 15 min tras 5 intentos fallidos. La sesión se cierra por inactividad (15 min por defecto, `SESION_INACTIVIDAD_MINUTOS` en `.env`) y al cerrar el navegador.
- Árbol de activos en una sola tabla `NodoActivo` con `nivel` y `padre` (Máquina → Unidad → Sistema → Equipo → Componente). Nunca se borra: se desactiva con `is_active=False`.
- Cada cambio de estado de un ticket pasa por una función de servicio que valida la transición y crea un `EventoTicket`. Las vistas no cambian el estado directamente.
- Todas las notificaciones se crean desde una sola función `notificar()`. Solo notificaciones dentro de la app (sin correo).
- Los textos libres (descripción, causa raíz, acción correctiva, recomendación) se guardan sin modificar.
- Los tiempos de SLA y retrasos se calculan desde las fechas; no se guardan contadores.
- Un reporte puede tener tareas hijas (`Ticket.padre`, un solo nivel), cada una con especialidad y técnico. Se cierra solo cuando terminan su técnico principal (si lo tiene) y todas sus tareas. El texto del operador no se toca: el coordinador agrega el suyo aparte (`diagnostico_coordinador`).
- Cada reporte nuevo lleva turno (1–3) y grupo (1–3), obligatorios e independientes.

## Diseño

- Prioridad: que sea fácil de usar y no sature la vista. Ante dos opciones, la más simple para quien la usa.
- Paleta de 4 colores con un solo significado, más grises para la estructura: azul = acción principal, información y selección; rojo = crítico, vencido o error; ámbar = atención (urgente, por vencer, pausa); verde = bien o terminado. No usar otros colores.
- El color va como acento pequeño (borde fino, punto, color del texto), no en bloques grandes. Lo normal o "a tiempo" va en gris.
- Sin emojis. Íconos solo con `{% icono "nombre" %}` (`apps/core/templatetags/iconos.py`): SVG de línea, de un solo tono, del color del texto.
- Después de cambiar plantillas, compilar Tailwind: `bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css --minify`.

## Despliegue

- Dominio: `tecnosur.mantenimiento.tacorapp.com`
- Misma VM de Tacora: Nginx + Gunicorn + systemd, con servicio, socket y bloque Nginx propios.
- Flujo: editar en local → `git push` → `git pull` en el servidor → reiniciar el servicio.
