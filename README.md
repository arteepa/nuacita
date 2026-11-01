# Nua · Bitácora de audio

## Continuación con Claude Code

Las reglas compartidas están en [AGENTS.md](AGENTS.md) y el contexto actualizado
en [docs/CONTEXT.md](docs/CONTEXT.md). Inicia con `./scripts/claude-code.sh` para
cargar las reglas explícitamente, sin `CLAUDE.md`. La copia principal sigue en
el Pi; la Mac conserva trabajo anterior y no debe copiarse encima del servidor.

Aplicación personal para Raspberry Pi 4 que registra posibles vocalizaciones durante ausencias y permite revisar los clips desde una web móvil en español. El audio se procesa localmente: los avisos sólo contienen texto. El silencio no demuestra calma y el modelo no identifica a Nua.

## Estado actual

La versión desplegada es **0.3.0** (21 de septiembre de 2026 UTC) en una Raspberry Pi 4 ARM64 con Debian 13/Trixie. El contenedor, el modelo YAMNet, la persistencia, la captura con el micrófono iTalk-02, la reconexión USB, el acceso HTTPS privado mediante Tailscale y un aviso Web Push de prueba en iPhone ya fueron verificados.

La portada también ofrece la cámara Wyze en vivo, bajo demanda y por WebRTC privado. Ver `docs/CAMERA.md` para el uso y la operación. La detección aún no está calibrada con vocalizaciones reales de Nua. Siguen pendientes validar sensibilidad y falsos positivos, escuchar los recortes con ladridos/quejidos reales y comprobar los avisos automáticos de extremo a extremo. Consulta `docs/TESTING.md` para la evidencia y las pruebas pendientes, y `DEPLOY.md` para el estado exacto del servidor.

## Uso

1. Abre la aplicación y entra a **Ajustes → Probar audio**.
2. Sin micrófono puedes ejecutar **Prueba de silencio** o cargar un WAV (hasta 40 MB y 20 minutos; la entrada debe ser un WAV que FFmpeg pueda leer). Estas sesiones llevan la etiqueta **Prueba** y su detalle se abre al iniciarlas.
3. Conecta el micrófono USB a la Raspberry. Pulsa **Buscar micrófono** y **Grabar prueba de 20 s**. La captura de calibración conserva una muestra aunque no haya eventos.
4. Escucha la muestra. Ajusta la posición y comprueba ruido, nivel y saturación. Si hay varios micrófonos, elige uno en **Ajustes**.
5. Usa **Salimos**, **Pausar** y **Regresamos**. Sin una sesión activa no se graba. La interfaz no necesita mantenerse abierta.
6. En **Ahora**, consulta el **Historial de ausencias** debajo de los controles de sesión; las prácticas se consultan en **Entrenamiento → Historial de entrenamientos**. Abre una sesión para escuchar sus sonidos. Los pendientes de la sesión activa o la última salida están en **Ajustes → Calibración**. Al guardar una clasificación, el sonido sale de los pendientes y sigue disponible en el detalle de su sesión, donde también puedes corregirlo. Despliega **Notas**, **Revisar** u **Opciones de sesión** para anotar, corregir, descargar o exportar. **Conservar** excluye los clips de la limpieza automática.
7. En **Ausencias**, pulsa **Ver cámara** para abrir el video encima del historial y **Cerrar cámara** para dejar de verlo. Requiere Tailscale conectado; ver la cámara no inicia el monitor de audio.
8. Para recibir avisos en un iPhone, abre Nua por su dirección HTTPS privada en Safari, añádela a la pantalla de inicio y vuelve a abrirla desde su icono. En **Ajustes → Avisos al iPhone**, pulsa **Activar en este iPhone** y envía una prueba. Después de validar el detector, activa también los avisos automáticos y guarda los ajustes. Repite la activación en cada teléfono.

El servicio escucha sólo en localhost del servidor. Desde esta Mac:

```sh
cd /Users/pablo/code/nuacita
./scripts/tunnel.sh
```

Abre http://127.0.0.1:8087. El túnel usa la identidad SSH fijada y Tailscale. Esa dirección localhost corresponde a la Mac; en el iPhone se usa la dirección HTTPS privada documentada en `DEPLOY.md`, con Tailscale conectado. No hay exposición pública mediante Funnel ni autenticación propia de la aplicación.

## Qué está implementado

- Captura ALSA por un solo proceso, conversión a mono/16 kHz y recuperación de desconexiones.
- Selección persistente por identificador ALSA, no por número de tarjeta. La primera selección automática requiere exactamente un dispositivo de captura. Dos micrófonos con identificadores indistinguibles requieren revisión manual.
- YAMNet TFLite fijado por SHA256, clases de ladrido/aullido y quejido canino opcional.
- Cola de 4 bloques; en directo descarta lo atrasado y registra cobertura desconocida. Las pruebas WAV esperan al analizador sin descartar bloques.
- Ventanas consecutivas de 15 600 muestras (0.975 s), sin solapamiento. Una ventana clasificada no equivale a la duración acústica exacta de un ladrido. La última ventana parcial se rellena para inferencia y cuenta sólo su duración real.
- Umbrales de inicio/continuación, separación configurable (3 s iniciales), contexto de hasta 5 s antes/después. Los clips largos se segmentan alrededor de 60 s. Un hueco de captura cierra el clip, para no unir silenciosamente audio separado por una interrupción.
- Reproducción con recorte adaptativo de silencios en los extremos, con 200 ms antes y 400 ms después del sonido; conserva las pausas internas. **Escuchar con contexto** carga el original intacto y **Revisar** permite descargar ambas versiones. Funciona también con clips anteriores: el recorte se prepara al solicitarlos y se reutiliza. Si no hay contraste suficiente o falla la preparación, se ofrece el original; las muestras de calibración conservan toda su duración. No modifica horas, detecciones ni estadísticas.
- Resumen de tiempo sin detecciones, con detecciones, desconocido y pausado; intervalos sin doble conteo. Duraciones independientes de clips y episodios.
- Historial SQLite, revisiones, notas, clips WAV, exportación JSON y descarga/borrado.
- Diagnóstico y muestras de calidad persistidas aproximadamente cada 10 s, incluidas en la exportación.
- Cámara Wyze de 360p visible bajo demanda mediante WebRTC, sin grabación de video.
- Web Push opcional para iPhone (iOS 16.4 o posterior), con PWA instalada, suscripciones por dispositivo, caducidad y reintentos acotados. Nunca se envían clips a terceros.
- Compose ARM64 sin privilegios, usuario dedicado, persistencia, límites, healthcheck, reinicio y logs acotados.

## Desarrollo

El código se edita directamente en piserver. Desde esta Mac ejecuta `./scripts/pi-code.sh` para abrir Codex en una sesión persistente de tmux. Consulta [el flujo de edición directa](docs/DIRECT_EDIT.md). El despliegue antiguo desde Mac está deshabilitado.

### Entrenamiento

La pestaña **Entrenamiento** propone **Fácil**, **Repetir** y **Siguiente paso**. Elige una propuesta o acorta los segundos, inicia la práctica y termina con **Regresamos**. El objetivo queda guardado al iniciar y la cuenta regresiva se muestra en la app. No se pausa una práctica: al volver, se termina y la siguiente salida empieza una sesión nueva.

El promedio usa el primer episodio etiquetado como ladrido de las últimas 20 sesiones reales terminadas (ausencias y prácticas), con el mismo micrófono, ubicación y sensibilidad. Respeta las correcciones y excluye pruebas, sesiones interrumpidas, pausas y huecos anteriores al primer ladrido; sólo tolera hasta un segundo de arranque sin análisis. Las detecciones pendientes se incluyen como provisionales y se muestra cuántas están confirmadas como Nua. Las salidas sin ladrido no cuentan como cero ni prueban calma.

El primer regreso propuesto es un 20% anterior al primer sonido elegible más temprano, incluidos aullidos y quejidos, hasta 3600 s. Sin datos se proponen 10 s; una vocalización inmediata remite a practicar preparativos. Al terminar se registra si Nua estuvo tranquila, inquieta o no pudo observarse. Dos prácticas completas, observadas y tranquilas al mismo nivel desbloquean un aumento de aproximadamente 10%, con máximo de 30 s. Una observación de inquietud reduce la duración; si no sabemos cuándo empezó, el siguiente objetivo se acorta a la mitad. Sonidos sin revisar, audio incompleto o ausencia de observación impiden aumentarla. Las prácticas fáciles pueden intercalarse. Estas cifras son reglas orientativas del producto, no umbrales clínicos. La respuesta se guarda en `training_feedback` y el objetivo y la referencia en `sessions.config.training_plan`.

Si una revisión marca como incierto un sonido anterior al primer ladrido, se excluye esa sesión de la referencia: no se usa un ladrido posterior para aparentar una mayor tolerancia.

Durante una práctica, la primera posible vocalización mantiene visible **Regresa con calma**, incluso al cambiar de pestaña o cuando deja de detectarse sonido. La cuenta regresiva se recupera tras recargar y muestra **Es momento de volver** al llegar al objetivo; este aviso de tiempo sólo aparece en la app. Las vocalizaciones sí generan Web Push si los avisos automáticos y la validación están activados y hay un iPhone suscrito. En entrenamiento se avisa por episodio sin la espera de agrupación de ausencias. Un envío pendiente se cancela si la práctica terminó. La entrega al teléfono y la latencia dependen del servicio Push; no esperar una alerta para volver si la cámara muestra malestar.

`GET /api/training` devuelve el historial y las tres propuestas con su motivo. `POST /api/sessions` acepta `mode: "training"` y `training_seconds` opcional (entero de 1 hasta la propuesta máxima vigente); los valores excesivos se rechazan. `PUT /api/training/{sid}/feedback` guarda o corrige la respuesta de una práctica terminada (`calm`, `distress`, `unobserved`). `GET /api/status` incluye el objetivo y la primera posible vocalización del entrenamiento activo.

Las orientaciones de salidas breves y regreso antes del malestar se apoyan en el [Manual veterinario Merck](https://www.merckvetmanual.com/behavior/behavior-of-dogs/behavior-problems-of-dogs), consultado el 18 de septiembre de 2026. El porcentaje del margen no proviene de esa guía.

Python 3.11 en Linux ARM64 es el entorno de inferencia verificado. La Mac puede ejecutar las pruebas de lógica con un detector determinista definido **sólo en tests**. La aplicación no sustituye automáticamente el modelo real por ese detector.

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest==8.3.5
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app --port 8087
```

En macOS, si no hay runtime TFLite, la web muestra el detector no disponible. La inferencia real se prueba en la Raspberry. `ffmpeg` y `ffprobe` deben estar en PATH para la importación WAV; se instalan en la imagen Docker.

## Estructura

- `app/audio.py`: selección ALSA, captura, inferencia, episodios y clips.
- `app/clips.py`: recorte no destructivo para reproducción, caché y rutas de los archivos de audio.
- `app/store.py`: SQLite y cobertura temporal.
- `app/main.py`: API, importación, limpieza y ciclo de vida.
- `app/notifications.py`: claves VAPID, suscripciones Web Push y registro de envíos.
- `app/static/`: interfaz, estilos y tipografía autoalojada.
- `tests/`: pruebas con datos temporales. No contienen grabaciones privadas.
- `scripts/pi-code.sh`: abre Codex en el Pi mediante SSH y tmux.
- `scripts/apply_on_pi.py`: respalda SQLite y aplica cambios cuando no hay sesión activa.
- `scripts/test_on_pi.sh`: pruebas aisladas en Docker sin datos reales.
- `scripts/deploy.py`: comando antiguo bloqueado para evitar sobrescribir el Pi.
- `scripts/smoke.py`: prueba de extremo a extremo con muestras públicas preparadas localmente.
- `scripts/verify_deployment.py`: pruebas históricas que crean sesiones en la app; requieren autorización para usar datos reales.
- `docs/TESTING.md`: evidencia, muestras públicas y pruebas pendientes.

## Límites

La detección todavía no está calibrada para Nua, la habitación ni el micrófono. No identifica individuos ni ansiedad. El audio fuera de alcance y los quejidos suaves pueden pasar inadvertidos. Tras reiniciar el servicio se cierra cualquier sesión interrumpida y se requiere iniciar otra manualmente, para no grabar sin que lo sepas. Los parámetros cambian sólo sin sesión activa. Cambiar dispositivo, ubicación o sensibilidad desactiva la validación y los avisos.

La aceptación de un Web Push por el servicio de Apple no confirma que el iPhone lo mostró. Una conexión HTTP, una app no instalada, un navegador no compatible o un permiso denegado impiden activar el dispositivo; la propia sección **Avisos al iPhone** indica el paso que falta. Los avisos caducan al minuto y tienen reintentos acotados. En salidas reales, el primer episodio genera un aviso inmediato; después sólo una nueva detección pasados 30 minutos genera otro. Ese aviso resume los episodios y el porcentaje de audio analizado durante los últimos 30 minutos, marcando si el audio fue incompleto. Las prácticas mantienen un aviso por episodio. Perder o reemplazar la clave VAPID exige volver a activar cada iPhone.

Retención de clips: 7 días / 512 MB inicialmente, contando originales y copias recortadas. Ambas versiones se conservan o eliminan juntas. El historial tiene retención manual; los clips conservados pueden exceder el límite y la captura de clips se interrumpe si quedan menos de 128 MiB libres. No existe respaldo externo. La app no escucha fuera de sesiones ni realiza diagnósticos, grabación o análisis de video, premios ni reproducción automática.

`GET /api/clips/{id}` ofrece el recorte cuando es posible; `?context=true` ofrece el original. Ambos admiten solicitudes HTTP Range para reproducción y búsqueda. `clips.seconds` en el historial/exportación sigue describiendo la duración original con contexto; el reproductor muestra la duración del archivo servido. Las copias `*.trim-v1.wav` son regenerables y no requieren migrar SQLite. El recorte detecta actividad acústica, no identifica a Nua ni aísla ladridos de otros sonidos o del ruido variable.

## Vista de diseño con datos reales

Copiar una instantánea consistente del Pi y abrirla con el frontend local:

```sh
.venv/bin/python scripts/sync_design_data.py
.venv/bin/python scripts/design_preview.py
```

Abrir `http://127.0.0.1:8093/#bitacora`. La copia incluye historial, revisiones, notas y los clips originales todavía disponibles. La transferencia usa SSH con la identidad fijada y SQLite Backup; no detiene ni modifica la aplicación del Pi. No copia la clave VAPID ni las suscripciones de los teléfonos. Si retención elimina un clip durante la transferencia, se registra como no disponible en la copia.

Cada instantánea se conserva en `data/design-snapshots/`; la vista usa una copia editable independiente en `data/design-preview/`. Ambas quedan fuera de Git. Las revisiones y notas que guardes aquí sólo cambian esa copia. El micrófono, el análisis de archivos, los avisos y los trabajos de fondo están desactivados. Para tomar otra instantánea, ejecutar de nuevo la sincronización y reiniciar la vista. Para volver a la copia base sin perder una iteración, detener la vista y mover su directorio editable a otro nombre antes de iniciarla otra vez.
