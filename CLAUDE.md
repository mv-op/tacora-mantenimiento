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
- Máquinas asignadas (Usuarios → «Máquinas»): coordinadores en `CoordinadorMaquina` (deciden quién recibe avisos)
  y operadores en `OperadorMaquina` (tabla aparte: no reciben avisos de coordinador). Con máquinas, el operador entra
  directo a la suya al reportar y la bitácora de operador y coordinador muestra solo esas. Sin máquinas, toda la
  planta. Técnicos y administradores siempre ven toda la planta. `apps/activos/servicios.maquinas_asignadas()`.

## Diseño

- Prioridad: que sea fácil de usar y no sature la vista. Ante dos opciones, la más simple para quien la usa.
- **Dos colores base y un semáforo**, igual en los tres perfiles:
  - Gris pizarra (`slate`): estructura, textos, fondos y todo lo normal o "a tiempo".
  - Azul: **solo lo que se toca o está elegido** (botones, enlaces, menú activo, opción elegida). Nunca un estado.
  - Semáforo: rojo = crítico, vencido o error; ámbar = atención (urgente, por vencer, en pausa); verde = bien.
    **Siempre acompañado de palabra o ícono** (hay personas que no distinguen rojo de verde).
  - Criticidad: Crítica = rojo, Urgente = ámbar, **Importante = verde** (punto verde). Los estados Resuelto y Cerrado
    también son verdes pero llevan ✓ en vez de punto, para no confundirlos con la criticidad.
  - Tres tonos por color: 50 (fondo suave), 600 (punto, borde, botón; ámbar 500) y 800 (texto). No usar otros colores
    ni otros tonos: `apps/core/tests_paleta.py` falla si aparecen.
- Piezas comunes en `static/src/app.css`; usarlas en vez de repetir clases:
  - Botones: `boton` + `boton-principal` (azul, uno por pantalla), `boton-secundario` (blanco con borde gris) o
    `boton-peligro` (rechazar o anular: borde rojo). Los botones nunca van en verde ni ámbar.
  - Estado y criticidad: `pastilla` + `pastilla-gris|roja|ambar|verde` (punto + palabra); `pastilla-chica` dentro de
    tarjetas. Se incluyen con `operador/_criticidad.html` y `operador/_estado.html`.
  - Avisos: `aviso` + `aviso-info|error|atencion|bien`.
- El color va como acento pequeño (borde fino, punto, color del texto), no en bloques grandes. Excepción pedida por
  el cliente: la **cabecera de cada reporte** va llena del color de la criticidad (ámbar con letra oscura, verde en
  tono 800, rojo con letra blanca) con la criticidad, el número, el turno, la fecha y la hora bien grandes. Es una sola
  pieza, `tickets/_cabecera.html`, usada en las tarjetas (bandeja, mis órdenes, mis reportes), la ficha y la bitácora.
- Letra: Roboto, incluida en `static/fonts/roboto-latin.woff2` (no se carga de internet).
- En la ficha del coordinador, la descripción (sombreado azul) y anular (sombreado rojo) van siempre abiertas.
- Sin emojis. Íconos solo con `{% icono "nombre" %}` (`apps/core/templatetags/iconos.py`): SVG de línea, de un solo tono, del color del texto.
- Después de cambiar plantillas, compilar Tailwind: `bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css --minify`.

## Despliegue

- Dominio: `tecnosur.mantenimiento.tacorapp.com`
- Misma VM de Tacora: Nginx + Gunicorn + systemd, con servicio, socket y bloque Nginx propios.
- Flujo: editar en local → `git push` → `git pull` en el servidor → reiniciar el servicio.
