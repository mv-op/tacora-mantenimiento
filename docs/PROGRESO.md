# Progreso del proyecto — CMMS Tecnosur Mantenimiento

Última actualización: 1 de diciembre de 2026 (noche).
**Estado:** todo está en producción (hasta el commit `ab4dafd`), con la base reiniciada desde cero por el usuario y sus
máquinas y usuarios creados desde el admin. Empieza el **piloto**.
Siguiente sesión: **recoger lo que pase en el piloto** (qué le cuesta a cada perfil, errores, pedidos) y ajustar.
Pendientes cercanos: sección 6 (manual y presentación desactualizados, repositorio público, puerto 8000 de Tacora).

---

## 1. Estado general

| Fase | Estado | Commit |
| --- | --- | --- |
| 1. Base del proyecto | ✅ Lista | `bbb7efd` |
| 2. Modelo de datos y admin | ✅ Lista (falta cargar el Excel real) | `1d0615c`, `db303f1`, `ec09466` |
| 3. Acceso y cumplimiento | ✅ Lista | `0126ae7` |
| 4. Pantalla del operador | ✅ Lista | `15522a8` |
| 5. Coordinador y técnico | ✅ Lista | `3fb42e8` |
| 6. Notificaciones | ✅ Lista | `d3aa606` |
| 7. Despliegue piloto | ⏳ **Piloto en marcha** desde el 1 dic 2026: app en https://tecnosur.mantenimiento.tacorapp.com con datos reales. Cierre: una semana sin pérdida de reportes | `fcd9c76` … `ac33460` |
| 7b. Mejoras pedidas por el cliente (sección 2b) | ✅ **En producción** | `a4f64fd`, `6bbbf7a`, `edfe6b2`, `11d72e5`, `cee3112`, `ab4dafd` |
| 8. Dashboards | Pendiente | — |
| 9. Agente de monitoreo | Pendiente | — |

- 208 pruebas automáticas, todas pasan: `.venv\Scripts\python manage.py test apps`
- Repositorio en GitHub: https://github.com/mv-op/tacora-mantenimiento (rama `main`). **Hoy está público** (ver pendientes).

---

## 2. Decisiones que cambiaron respecto al plan original

Ya están reflejadas en `docs/PLAN.md` y `CLAUDE.md` cuando aplica.

1. **Acceso sin PIN.** Usuario + contraseña. Contraseña inicial común (`CLAVE_INICIAL` en `.env`) que cada persona cambia en su primer ingreso: mínimo 8 caracteres, no solo números, distinta de la inicial. El admin crea usuarios sin escribir contraseña y puede "Restablecer contraseña inicial" y "Desbloquear".
2. **Bloqueo:** 5 intentos fallidos → 15 minutos.
3. **Inactividad:** 15 min (`SESION_INACTIVIDAD_MINUTOS` en `.env`), con aviso "Seguir conectado" un minuto antes. La sesión también se cierra al cerrar el navegador.
4. **Términos:** texto genérico en plantilla; versión en `.env` (`TERMINOS_VERSION`). Al subirla, todos aceptan de nuevo.
5. **SLA guardado en minutos.** En la interfaz se llama **"Plazos"**. El reloj **no se detiene en pausa**; el tiempo en pausa se muestra aparte.
6. **Reportar en cualquier nivel** del árbol, no solo en Componente. Descripción mínima: 20 caracteres.
7. **Cierre técnico:** 3 campos obligatorios (20 caracteres mínimo) + repuestos opcional. Motivos de pausa, rechazo y anulación: 10 caracteres mínimo.
8. **Reasignar técnico** permitido en Asignado y En pausa.
9. **Varios coordinadores por máquina y varias máquinas por coordinador** (ej. producción + mantenimiento). Se asignan en la ficha del usuario: "Máquinas que coordina".
10. **Notificaciones extra:** reporte anulado → operador; reasignado → técnico anterior. Además, la orden crítica asignada suena al técnico.
11. **Fusión de nodos** en el admin (acción "Fusionar nodos duplicados…").

## 2b. Mejoras pedidas por el cliente (30 nov – 1 dic 2026)

1. **Descripción del coordinador.** El coordinador amplía el reporte con su propio texto (`diagnostico_coordinador`),
   que se muestra **debajo** del texto del operador. El texto del operador nunca se modifica. Puede editarlo varias
   veces (queda en el historial) y corregir la criticidad (pasa también a las tareas abiertas). Evento `editar`.
2. **Tareas hijas** (`Ticket.padre`, un solo nivel). Cada tarea tiene especialidad (Mecánica, Electrónica, Neumática,
   Aplicación de goma, Eléctrica, Software), descripción y técnico, y sigue el ciclo normal (iniciar, pausar, cierre,
   validar). Hereda activo y criticidad; **su plazo es el del reporte madre** (dividir no reinicia el reloj).
   - Reporte sin asignar: "Opción 1 · un solo técnico" u "Opción 2 · Dividir en tareas" → estado **Con tareas**.
   - **Tareas de apoyo:** en un reporte ya asignado (asignado, en proceso, en pausa o resuelto) se puede agregar una
     tarea; el técnico principal sigue con su orden sin cambios. Pensado para el contra-reporte ("hace falta software").
   - **Cierre:** el reporte se cierra solo cuando terminan el técnico principal (si lo hay) y todas las tareas. Si se
     valida al principal con tareas abiertas, queda "Con tareas" y se cierra al terminar la última.
   - Una tarea se puede anular mientras no esté resuelta; si se anulan todas en un reporte sin técnico, vuelve a
     "Reportado". Un reporte solo se anula antes de asignarlo.
   - Avisos: el operador no recibe los pasos de cada tarea, solo "se dividió en tareas" y "quedó cerrado"; el técnico
     principal recibe "Tarea de apoyo agregada"; el plazo de una tarea solo se le avisa a su técnico.
3. **Turno (1, 2, 3) y grupo (1, 2, 3)** obligatorios en cada reporte nuevo, independientes entre sí. El grupo se
   recuerda en el equipo; el turno se elige cada vez. Los reportes anteriores quedan "sin turno".
4. **Bitácora** (pestaña en los cuatro perfiles): todo lo reportado en la planta, del más reciente al más antiguo,
   agrupado por día y turno. Filtros con botones: máquina (con conteo), periodo (24 h, 3, 7, 30 días), turno y
   "solo pendientes". Cada entrada: hora, turno, grupo, quién publicó, texto del operador, descripción del
   coordinador, técnico, tareas y "Qué se hizo / Causa" del cierre. No muestra anulados. Hasta 150 por página.
5. **Bandeja del coordinador rediseñada** para no saturar: filtro de máquina arriba (se recuerda en la sesión, con
   lo pendiente de cada máquina), atajos "vencidos" y "críticos", tres columnas de acción (por asignar,
   contra-reportes, por validar; **críticos primero y, dentro, el más vencido arriba**) y "En manos de técnicos"
   plegado en filas compactas. Las tareas en trabajo no ocupan tarjeta propia: se ven como avance de su reporte.
6. **Diseño limpio:** paleta de **4 colores con un solo significado** (azul = acción e información, rojo = crítico o
   vencido, ámbar = atención, verde = bien o terminado) más grises. El color va como acento pequeño (borde fino de
   criticidad, punto de columna, color del texto del plazo), no en bloques. "Importante" va en gris. Todos los
   niveles del mosaico usan el mismo azul.
7. **Sin emojis:** íconos SVG de línea, de un solo tono, que toman el color del texto (`{% icono "nombre" %}`,
   `apps/core/templatetags/iconos.py`).
8. **Paleta unificada en los tres perfiles (1 dic, tarde).** Dos colores base: gris pizarra (estructura) y azul
   (solo lo que se toca o está elegido). Rojo, ámbar y verde solo como semáforo, siempre con palabra o ícono. Los
   botones del técnico y del coordinador dejaron de ser verdes o ámbar: un botón principal azul por pantalla,
   secundario blanco y "Rechazar" con borde rojo. Estado y criticidad usan la misma pastilla (punto + palabra) en
   todas partes. Piezas comunes en `static/src/app.css` (`boton`, `pastilla`, `aviso`) y una prueba
   (`apps/core/tests_paleta.py`) que falla si aparece otro color u otro tono. Detalle en `CLAUDE.md`, "Diseño".
9. **Confirmar antes de asignar.** Al tocar un técnico (asignar o reasignar) o al crear una tarea, sale una ventana
   "¿Asignar el reporte #N a …?" con "Sí, asignar a …" y "Cancelar". Sirve para cualquier formulario con
   `data-confirmar` (`static/js/formularios.js`, ventana `#confirmar` en `base.html`).
10. **Pedidos del 1 dic (tarde, revisando la demo).** Criticidad Importante en verde (antes gris, no se veía); Resuelto
    y Cerrado con ✓. Cápsulas de la bitácora con cabecera del color de la criticidad: criticidad, número, fecha y hora
    grandes. Letra Roboto incluida en la app. Ficha del coordinador: descripción y criticidad siempre abierta con
    sombreado azul (arriba si el reporte espera asignación, después de las acciones en los demás estados); anular
    siempre abierto, al final, con sombreado rojo y confirmación.
    La misma cabecera de color (`tickets/_cabecera.html`) va en las tarjetas de la bandeja, mis órdenes y mis
    reportes, y en la ficha del reporte: criticidad, número, turno y grupo, fecha y hora.
    Tarjetas, ficha y bitácora: la **máquina** es el título y debajo va solo la pieza (último nivel), sin la cadena
    del árbol; "qué pasó" con aire y barra a la izquierda. En la ficha, "Qué pasó" va primero y grande, y "Dónde"
    en una línea (`tickets/_donde.html`, ruta completa plegada solo si hay niveles en medio).
    **Máquinas por operador:** campo «Máquinas» en la ficha del usuario (operadores y coordinadores; tabla nueva
    `OperadorMaquina`, migración `activos 0002`). El operador con una máquina entra directo a ella al reportar y no
    puede crear máquinas; con varias, solo ve las suyas. La bitácora de operadores y coordinadores muestra solo sus
    máquinas (sin botones si es una sola). Sin máquinas asignadas, todo sigue como antes (toda la planta).
    **Todo reporte llega al flujo:** el de un coordinador o técnico sigue el mismo camino que el de un operador
    (aviso y bandeja de los coordinadores de la máquina). Coordinador y administrador abren «Mis reportes (N)»
    desde Cuenta. El administrador ve en Cuenta un aviso rojo si hay máquinas sin coordinador (sus reportes no
    le llegarían a nadie), con enlace a los coordinadores.
    Además, el CSS y el JavaScript se enlazan con `?v=<fecha del archivo>` (`{% estatico %}`, `apps/core/templatetags/
    estaticos.py`): tras cada actualización el navegador descarga la versión nueva en vez de usar una copia vieja.

---

## 3. Qué hay construido (resumen)

**Apps** (`apps/`): `usuarios`, `activos`, `tickets`, `notificaciones`, `agente` (solo modelo), `operador`, `tecnico`, `coordinador`, `core`.

**Funciones de servicio clave:**
- `apps/tickets/servicios.py` → `crear_ticket()` (idempotente por UUID), `transicionar()` (única vía de cambio de
  estado), `crear_tarea()` (dividir o tarea de apoyo), `editar_reporte()` (descripción del coordinador y criticidad)
  y `_revisar_padre()` (cierre automático del reporte madre).
- `apps/core/bitacora.py` → la bitácora; `apps/tickets/consultas.py` → `RAIZ` (máquina de un ticket en una consulta).
- `apps/notificaciones/servicios.py` → `notificar()` (única función que crea avisos) y la matriz de quién recibe qué.
- `apps/activos/servicios.py` → sugerencias difusas, crear nodo de operador, `fusionar()`.
- `apps/tickets/sla.py` → semáforo de plazos (70 % / 100 %) y tiempo en pausa.

**Pantallas por rol** (menú fijo abajo en celular / arriba en PC):
- Operador: Reportar falla (mosaico; turno y grupo) · Bitácora · Mis reportes · Cuenta.
- Técnico: Mis órdenes (incluye tareas, con el reporte original como contexto) · Reportar falla · Bitácora · Mis reportes · Cuenta.
- Coordinador: Bandeja (filtro de máquina, 3 columnas de acción + "en manos de técnicos") · Bitácora · Máquinas (historial) · Plazos · Reportar · Cuenta.
- Administrador: Cuenta · Admin (importar Excel, árbol, fusión, usuarios, plazos) · Bitácora · Reportar falla.

**Comando programado:** `python manage.py revisar_sla` (en producción, cada 5 minutos con un timer de systemd; en local, `--repetir`).

---

## 4. Cómo correrlo en local (Windows)

```powershell
cd "C:\MV\I+D+I\tacora\tacora-mantenimiento"
.venv\Scripts\python manage.py runserver
```

En otra terminal, si se quieren avisos de plazos:

```powershell
.venv\Scripts\python manage.py revisar_sla --repetir
```

- Base de datos: `C:\MV\I+D+I\tacora\tacora-mantenimiento-data\mantenimiento.sqlite3` (fuera del código).
- Tailwind: `bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css --minify` (después de cambiar plantillas). El CSS compilado sí va en Git.
- Para probar varios roles a la vez: un navegador distinto por sesión (Chrome normal, Chrome incógnito, Edge). Las ventanas de incógnito comparten una sola sesión.
- **Base de demostración aparte** (no toca la local): la variable `DATA_DIR` manda sobre el `.env`. Ejemplo en Git Bash:
  `DATA_DIR=/ruta/a/demo .venv/Scripts/python manage.py migrate` y luego `runserver 127.0.0.1:8001`.

---

## 5. Fase 7 — Despliegue (estado al 19 de octubre, tarde)

La guía completa y al día está en `deploy/GUIA.md`.

### El servidor (contexto)
- VM de Google Cloud `tacora-tq-instance-01`, **Debian 13**, Python 3.13.5, IP pública **34.174.134.168**.
- Entra por SSH el usuario (`imrodriguez`). Ahí también corre **Tacora**, que **no se toca**:
  `tacora.service` (Gunicorn en `0.0.0.0:8000`, sin socket), `/etc/nginx/sites-available/tacora`, `~/tacora_django`,
  dominio `tecnosur.tacorapp.com`.
- Reglas del usuario para el servidor: todo lo nuevo se llama `tacora-mantenimiento`; mostrar y esperar aprobación
  antes de tocar archivos del sistema; `sudo nginx -t` antes de aplicar Nginx; respaldo previo en `~/backups/AAAA-MM-DD/`;
  avisar antes de cualquier `apt install`; si algo falla, mostrar el error completo y consultar antes de arreglar.

### Lo que ya quedó funcionando en la VM
| Pieza | Dónde | Comprobado |
| --- | --- | --- |
| Código | `~/tacora-mantenimiento` (clonado de GitHub) | ✅ |
| Entorno Python | `~/tacora-mantenimiento/.venv` | ✅ |
| `.env` de producción | `~/tacora-mantenimiento/.env` (600), `SECRET_KEY` y `CLAVE_INICIAL` nuevas | ✅ |
| Base de datos | `~/tacora-mantenimiento-data/mantenimiento.sqlite3` (migrada, superusuario creado) | ✅ |
| `check --deploy` | Solo W005 y W021 (se dejan así) | ✅ |
| Socket + servicio | `tacora-mantenimiento.socket` → `/run/tacora-mantenimiento.sock` (dueño `www-data`, 600) y `tacora-mantenimiento.service` | ✅ responde `301` |
| Nginx | `/etc/nginx/sites-available/tacora-mantenimiento` + enlace en `sites-enabled` (80 → 301 a https; 443 con certificado) | ✅ `nginx -t` ok; Tacora sigue en `302` |
| DNS | Registro A `tecnosur.mantenimiento` → `34.174.134.168` (Hostinger) | ✅ |
| HTTPS | Certificado Let's Encrypt propio `tecnosur.mantenimiento.tacorapp.com` (vence 2027-01-18, renovación automática). Respaldo previo: `~/backups/2026-10-19/tacora-mantenimiento.antes-certbot` | ✅ https `302` → `/ingresar/` |
| Plazos | `tacora-mantenimiento-sla.timer`, cada 5 min | ✅ |
| Respaldo | `tacora-mantenimiento-respaldo.timer`, 2:00 a. m. Bogotá, 30 días, en `~/tacora-mantenimiento-data/respaldos/` | ✅ probado a mano |
| Respaldo de Nginx previo | `~/backups/2026-10-19/` | ✅ |

### Cambios respecto a lo planeado (por lo que se encontró en el servidor)
1. **Nombres con prefijo `tacora-mantenimiento`** en servicio, socket, timers y Nginx (regla del usuario).
2. **Socket con unidad `.socket` de systemd**: Gunicorn corre como `imrodriguez` y no puede crear archivos en `/run`.
3. **Estáticos con WhiteNoise** (los sirve Django): la carpeta personal es `drwx------` y Nginx (`www-data`) no puede
   leerla. Se eligió esto en vez de abrir permisos del home. Tras cada `collectstatic` hay que reiniciar el servicio.
4. **Respaldo con la librería sqlite3 de Python**: el servidor no tiene el programa `sqlite3`.
5. **Errores al journal**: `journalctl -u tacora-mantenimiento`.

### Lo que falta
1. Probar en el navegador (celular y PC): ingreso con el superusuario, admin, pantallas.
2. Cargar el Excel del árbol, crear usuarios del piloto y coordinadores, revisar plazos.
3. Programar snapshot semanal del disco en Google Cloud.
4. Piloto con un grupo pequeño. **Cierre de la Fase 7:** una semana sin pérdida de reportes.

### Plan B si el DNS se demora (el usuario pidió no usarlo por ahora)
Nombre gratuito con HTTPS: `tecnosur-mantenimiento.34-174-134-168.sslip.io`. Requiere agregarlo en `ALLOWED_HOSTS` y
`CSRF_TRUSTED_ORIGINS` del `.env`, en el `server_name` de Nginx, y correr certbot para ese nombre. No toca Tacora.
Se descartó: entrar solo por IP (sin HTTPS, habría que apagar la seguridad) y colgarla de `tecnosur.tacorapp.com`
(obliga a editar el Nginx de Tacora y las cookies de sesión chocan).

---

## 5b. Arreglos después del despliegue

- **30 nov 2026 — Ciclo de redirecciones en `/admin/`.** Un operador, técnico o coordinador con sesión abierta que
  llegaba a `/admin/` (por ejemplo, entrando con otro usuario en `/ingresar/?next=/admin/` después de que se cerró
  la sesión del admin) caía en un ciclo `admin → admin/login → ingresar → admin` y el navegador mostraba
  "demasiadas redirecciones"; solo se salía borrando los datos de navegación. Ahora `/admin/login/` lleva a quien
  ya tiene sesión a su pantalla principal con el aviso "Su usuario no tiene acceso al panel de administración".

- **30 nov – 1 dic 2026 — Mejoras del cliente** (sección 2b), listas en local.

---

## 5c. Subir al servidor las mejoras del 30 nov – 1 dic (✅ hecho el 1 dic; sirve de guía para próximas subidas)

Cuatro migraciones nuevas, solo agregan columnas, opciones y una tabla (no borran datos): `tickets 0005` (tareas y descripción del
coordinador), `tickets 0006` (turno y grupo), `notificaciones 0004` (aviso de tarea de apoyo) y
`activos 0002` (máquinas por operador, tabla nueva). El respaldo diario
ya existe; igual conviene uno a mano antes.

```bash
cd ~/tacora-mantenimiento
sudo systemctl start tacora-mantenimiento-respaldo      # respaldo a mano antes de migrar
git pull
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart tacora-mantenimiento
```

Comprobar: entrar como coordinador (Bandeja con filtro de máquina), abrir **Bitácora**, y hacer un reporte de prueba
eligiendo turno y grupo. Si alguien tenía un reporte guardado sin conexión de la versión anterior, al reenviarse le
pedirá turno y grupo (no se pierde).

---

## 6. Pendientes que no son de la Fase 7

- Cargar el **Excel real** del árbol de Tecnosur (con la plantilla del admin) y ajustar la plantilla si hace falta.
- Revisión legal de los términos y la autorización de datos (Ley 1581).
- En los PC de planta compartidos: desactivar el gestor de contraseñas del navegador por política de Windows.
- **Repositorio público**: se puso público para clonar fácil. No tiene secretos, pero `docs/PROGRESO.md` menciona la clave inicial de local. Opción: volverlo privado y guardar un token de solo lectura en el servidor para los `git pull`.
- **Tacora expone el puerto 8000 a internet** (Gunicorn en `0.0.0.0:8000` y firewall abierto): se puede entrar saltando Nginx y HTTPS. Revisar aparte, sin mezclarlo con este despliegue.
- **Manual y presentación desactualizados** (`docs/Manual-CMMS-Tecnosur.*`, `docs/Presentacion-CMMS-Tecnosur.*`, sin
  subir a Git): no tienen tareas, bitácora, turno y grupo, máquinas por operador, ni el diseño nuevo. Actualizarlos
  y decidir si van al repo.
- **Base anterior del servidor**: al reiniciar desde cero quedó apartada en
  `~/tacora-mantenimiento-data/antes-de-reiniciar-2026-12-01/` (si se siguió el procedimiento). Borrarla cuando el
  piloto ande bien.
- **Snapshot semanal del disco** en Google Cloud: sigue pendiente (sección 5, «Lo que falta»).
- Máquinas sin coordinador: hoy solo hay un aviso rojo en la Cuenta del administrador. Si en el piloto se olvida
  asignar, la alternativa es que esos reportes les lleguen a todos los coordinadores (más trabajo: permisos de bandeja).
- El coordinador **no puede corregir turno y grupo** de un reporte (se puede agregar al panel de edición si hace falta).
- Después del piloto: observar a cada perfil usando la app y recortar pasos (agilidad) con base en eso.
- Ideas que quedaron mencionadas y no se hicieron: borrador en el equipo para el formulario de cierre del técnico; Web Push para avisar con la app cerrada; dividir con tareas que dependan unas de otras; tarea en un activo distinto al del reporte.
