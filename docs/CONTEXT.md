# Contexto para continuar Nuacita

Actualizado el 2026-11-01 (America/Hermosillo). Leer primero `AGENTS.md`.
Este documento conserva decisiones y contexto del trabajo con Codex; sirve para
Claude Code y cualquier otro agente. Los hechos operativos deben comprobarse de
nuevo antes de actuar. No es una autorización para implementar los pendientes.

## Copia principal y punto de partida

- Principal: `pablo@100.122.120.77:/srv/apps/nuacita`, rama
  `codex/piserver-direct`. Al preparar este traspaso estaba limpia en `5e89a44`
  (`Move monitor controls into status card`), antes del commit de documentación.
- La Mac en `/Users/pablo/code/nuacita`, rama `main`, conserva muchos cambios
  anteriores sin commit. No es un espejo actualizado del Pi. No subirla encima,
  descartar sus cambios, mezclarla automáticamente ni usar `scripts/deploy.py`.
- No hay remoto Git configurado en el Pi. Los commits están allí; no asumir que
  existe una copia en GitHub. Revisar `git status --short --branch` al comenzar.
- El acceso HTTPS privado es `https://piserver.tail7d4b54.ts.net`. La app escucha
  en `127.0.0.1:8087` del Pi. No tiene login propio; depende de Tailscale.
- Esta entrega modifica documentación y el iniciador del agente. No aplica Python,
  reinicia servicios, inicia sesiones, abre la cámara ni envía avisos.

## Lectura por tarea

| Necesidad | Fuente |
|---|---|
| Reglas obligatorias | `AGENTS.md` |
| Editar, probar, aplicar y recuperar | `docs/DIRECT_EDIT.md` |
| Servicios, datos, secretos y respaldos | `DEPLOY.md` del Pi |
| Reglas de administración del host | `sudo -n cat /etc/piserver/DEPLOY.md` en el Pi |
| Evidencia y límites de pruebas anteriores | `docs/TESTING.md` |
| Cámara y puertos privados | `docs/CAMERA.md` del Pi |
| Producto, diseño y plan original | `PRODUCT.md`, `DESIGN.md`, `docs/NUA_AUDIO_PLAN.md` |

Las fechas, cantidades de sesiones y resultados de pruebas de esos documentos
son históricos. Algunos textos antiguos aún describen Entrenamiento visible,
la cámara en Ausencias o ausencia de respaldo externo. Para esas discrepancias,
usar este contexto y el código actual del Pi; para respaldos, su `DEPLOY.md`.

## Producto y decisiones que deben conservarse

Nua es una aplicación personal para Pablo y su esposa, usada principalmente
desde iPhone. Registra posibles vocalizaciones y permite revisar ausencias y
clips. Interfaz en español, compacta, con poco texto y prioridades claras.
El procesamiento de audio ocurre en el Pi. El modelo no identifica a Nua ni
diagnostica ansiedad: silencio no demuestra calma; huecos de análisis son
desconocidos. No se graba fuera de una sesión iniciada manualmente.

Estado de interfaz en `5e89a44`:

- La entrada es **Monitor** (`#monitor`), con estado, **Ver cámara** e
  **Iniciar Monitor** dentro de la misma tarjeta, debajo del texto. La cámara
  se expande dentro de esa tarjeta y se cierra con una X. Esta disposición
  de octubre reemplaza la anterior tarjeta separada pegada al tabbar.
- **Historial** (`#bitacora`) y **Ajustes** siguen en la navegación.
- **Entrenamiento** está oculto en el tabbar (`aa31f68`); su implementación,
  rutas y datos siguen presentes. No reactivar la pestaña por inferencia.
- En Ajustes, **Calibración** es un enlace con cantidad pendiente. Prioriza el
  primer episodio real de cada grupo; revisar uno no debe promover al siguiente
  a «primero de grupo». La revisión rápida reproduce el siguiente clip sin
  forzar scroll ni esconder **Es Nua**.
- Las vistas secundarias usan flecha atrás y título en la barra móvil; conservan
  separación bajo ella. **Consejos y guía** es una pantalla propia.

Pablo indicó que los sonidos que había revisado eran Nua. Es una observación del
usuario, no una medición independiente de sensibilidad ni una garantía futura.
Prefiere conservar la información de sesiones para estadísticas y tendencias;
los WAV pesados pueden ser temporales. Una conversación propuso 7 días/256 MB
y revisión por muestreo, pero no autorizó implementar esa política ni compresión.
Consultar los ajustes actuales antes de afirmar un límite o borrar audio.

## Arquitectura y comportamiento actual

- Python/FastAPI, SQLite y HTML/CSS/JavaScript; Docker Compose ARM64 en Raspberry
  Pi 4 de 8 GB. Inferencia YAMNet TFLite, audio ALSA USB iTalk-02, mono/16 kHz.
- `app/main.py`: API, ciclo de vida, importación, retención y correcciones.
  `app/audio.py`: captura, inferencia, episodios y clips.
  `app/store.py`: persistencia, cobertura y correcciones temporales.
  `app/clips.py`: recorte no destructivo y reproducción HTTP Range.
  `app/training.py`: referencias y progresión. `app/notifications.py`: Web Push.
  `app/static/`: interfaz. `tests/`: datos y detector temporales.
- Los avisos de ausencias son inmediatos para el primer episodio. Después sólo
  una detección nueva, tras al menos 30 minutos, genera otro resumen con episodios
  y porcentaje sobre audio analizado; los bloques incompletos se señalan.
  Las prácticas conservan aviso por episodio. No volver a la agrupación antigua
  de 120 segundos por seguir documentación de la Mac.
- Entrenamiento ofrece Fácil/Repetir/Siguiente paso. Aumenta sólo tras dos
  prácticas completas observadas como tranquilas; dudas, sonidos pendientes o
  audio incompleto impiden aumentar. `training_feedback` guarda las observaciones;
  `sessions.config.training_plan` conserva objetivo y referencia.
- La corrección de salida/regreso tiene vista previa y tratamiento explícito
  del tramo excedente: excluir o trasladar a una ausencia próxima, conservando
  clips y estados históricos de aviso. Un inicio inferido queda señalado y se
  excluye de entrenamiento hasta corregirse manualmente. No repetir la reparación
  de la ausencia del 25 de septiembre: ya se hizo (`1ea0dcb`).
- Cámara fase 1: Wyze Cam v4, MediaMTX, WebRTC bajo demanda, sin grabación ni
  análisis de imagen. Servicio `camera` separado; señalización HTTPS Tailscale
  :9444, UDP :8189. Su contraseña sólo está en el archivo privado documentado
  en `docs/CAMERA.md`. Abrir cámara no inicia audio. Al ocultarse la vista se
  desmonta el iframe; sin lectores la fuente se cierra tras 10 segundos.

## Operación, pruebas y respaldos

Los estáticos se sirven desde `app/` montado de sólo lectura en Docker y pueden
verse inmediatamente al editar el host. Python requiere aplicar cambios; no
usar autoreload. Leer `/api/status`, ejecutar `./scripts/test_on_pi.sh` y usar
`python3 scripts/apply_on_pi.py` sólo sin sesión activa. Dependencias, Dockerfile
o modelos requieren `--build`. No arrancar sesiones durante la aplicación.

El script de pruebas usa un contenedor aislado, sin datos reales, secretos,
`/dev/snd` ni puertos publicados. El último trabajo de interfaz reportó 59
pruebas aprobadas; eso es evidencia histórica, no una ejecución en este traspaso.
No usar `verify_deployment.py` sobre producción sin autorización para crear datos.

Hay dos mecanismos distintos de respaldo:

- `apply_on_pi.py` crea/verifica SQLite antes de recrear la app. Es copia local,
  sin WAV; volver de imagen o commit no revierte el esquema ni los datos.
- El `DEPLOY.md` actual del Pi documenta `respaldo-diario.sh`, a las 06:15 del
  crontab de pablo, con SQLite verificado y clips hacia `dropbox:_backups/nuacita`.
  No incluye VAPID ni secretos. Su existencia documental no demuestra que la
  última ejecución haya terminado bien; comprobar el log si la tarea lo necesita.

Nunca borrar volúmenes, limpiar Docker globalmente, cambiar UID/GID 10001 de
`data/`, reemplazar la clave VAPID o copiar secretos a Git. La guía del host se
lee con sudo; el agente y las ediciones del proyecto siguen ejecutándose como
`pablo`. La autorización para Nuacita no incluye otras aplicaciones ni el host.

## Pendientes y alcance sin aprobar

- Verificar en uso real los avisos automáticos, texto y latencia de iPhone, y la
  sensibilidad/falsos positivos y recortes con sonidos reales. No iniciar pruebas
  de captura ni enviar Push por el mero hecho de preparar el siguiente cambio.
- El audio de la cámara en iPhone no está validado.
- Futuras fases de cámara: marcas manuales durante prácticas, clips breves de
  momentos elegidos y análisis ligero de imagen. Son posibilidades sin alcance
  ni fecha; el usuario aprobó sólo fase 1. No implementarlas automáticamente.
- Acceso de la esposa: no se verificó la política Tailscale. Un rol Member no
  demuestra restricción a Nuacita. Limitar a puertos concretos requeriría una
  tarea de acceso explícita, incluida la cámara si se quiere habilitarla.
- No hay una siguiente funcionalidad autorizada por esta transferencia.

## Procedencia y mantenimiento

Se revisaron las reglas del repositorio, documentación/código e historial Git
del Pi, y las conversaciones previas de Nuacita disponibles en Codex en la Mac.
No se encontraron memorias de Nuacita en las tablas `stage1_outputs` de Codex
de la Mac ni del Pi, ni archivos Markdown de memoria que migrar. Se conserva
aquí el contexto útil de las conversaciones; no se exportan transcripciones,
credenciales ni memorias de otros proyectos. No se borró historial de Codex.

Actualizar este documento y la guía correspondiente al cambiar una decisión.
Mantener las reglas en `AGENTS.md`; no crear `CLAUDE.md`. El iniciador
`scripts/claude-code.sh` carga las reglas expresamente y no depende de que el
agente descubra archivos de instrucciones por nombre.

## Mantenimiento del host y backups — 2026-11-01

Respaldo consistente y verificación externa antes de poda instalados; timer persistente diario 06:15 reemplaza cron. Ver DEPLOY.md. Se comprobaron DB remota y WAV, y pasaron 59 pruebas aisladas. El firewall del host admite SSH solo por Tailscale; conserva audio/cámara privados. No cambiar datos UID/GID 10001 ni VAPID.
