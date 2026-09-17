# Nua · Bitácora de audio

Aplicación personal para Raspberry Pi 4: registra vocalizaciones durante sesiones de ausencia y permite revisar clips desde una web móvil en español. El audio se procesa localmente. El silencio no demuestra calma y el modelo no identifica a Nua.

## Uso

1. Abre la aplicación y entra a **Ajustes → Probar audio**.
2. Sin micrófono puedes ejecutar **Prueba de silencio** o cargar un WAV (PCM o un formato que FFmpeg pueda leer, hasta 40 MB y 20 minutos). Estas sesiones llevan la etiqueta **Prueba**.
3. Conecta el micrófono USB a la Raspberry. Pulsa **Buscar micrófono** y **Grabar prueba de 20 s**. La captura de calibración conserva una muestra aunque no haya eventos.
4. Escucha la muestra. Ajusta la posición y comprueba ruido, nivel y saturación. Si hay varios micrófonos, elige uno en **Ajustes**.
5. Usa **Salimos**, **Pausar** y **Regresamos**. Sin una sesión activa no se graba. La interfaz no necesita mantenerse abierta.
6. En **Ahora**, escucha y cataloga los sonidos pendientes de la sesión activa o la última salida. Al guardar una clasificación, el sonido se archiva y continúa disponible en **Historial**, donde también puedes corregirlo. Despliega **Notas**, **Revisar** u **Opciones de sesión** para anotar, corregir o exportar. **Conservar** excluye clips de la limpieza automática.
7. Para recibir avisos en un iPhone, abre Nua por su dirección HTTPS privada en Safari, añádela a la pantalla de inicio y vuelve a abrirla desde su icono. En **Ajustes → Avisos al iPhone**, pulsa **Activar en este iPhone** y envía una prueba. Después de validar el detector, activa también los avisos automáticos y guarda los ajustes. Repite la activación en cada teléfono.

El primer despliegue se liga a localhost del servidor. Desde esta Mac:

```sh
cd /Users/pablo/code/nuacita
./scripts/tunnel.sh
```

Abre http://127.0.0.1:8087. El túnel usa la identidad SSH fijada y Tailscale. La dirección localhost corresponde a la Mac; no funciona directamente desde el iPhone. Consulta `DEPLOY.md` para el acceso remoto vigente.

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
- Web Push opcional para iPhone (iOS 16.4 o posterior), con PWA instalada, suscripciones por dispositivo, caducidad y reintentos acotados. Nunca se envían clips a terceros.
- Compose ARM64 sin privilegios, usuario dedicado, persistencia, límites, healthcheck, reinicio y logs acotados.

## Desarrollo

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
- `app/store.py`: SQLite y cobertura temporal.
- `app/main.py`: API, importación, limpieza y ciclo de vida.
- `app/notifications.py`: claves VAPID, suscripciones Web Push y registro de envíos.
- `app/static/`: interfaz, estilos y tipografía autoalojada.
- `tests/`: pruebas con datos temporales. No contienen grabaciones privadas.
- `scripts/deploy.py`: despliegue que consulta la guía vigente por SSH.
- `docs/TESTING.md`: evidencia, muestras públicas y pruebas pendientes.

## Límites

La detección todavía no está calibrada para Nua, la habitación ni el micrófono. No identifica individuos ni ansiedad. El audio fuera de alcance y los quejidos suaves pueden pasar inadvertidos. Tras reiniciar el servicio se cierra cualquier sesión interrumpida y se requiere iniciar otra manualmente, para no grabar sin que lo sepas. Los parámetros cambian sólo sin sesión activa. Cambiar dispositivo, ubicación o sensibilidad desactiva la validación y los avisos.

La aceptación de un Web Push por el servicio de Apple no confirma que el iPhone lo mostró. Una conexión HTTP, una app no instalada, un navegador no compatible o un permiso denegado impiden activar el dispositivo; la propia sección **Avisos al iPhone** indica el paso que falta. Perder o reemplazar la clave VAPID exige volver a activar cada iPhone.

Retención de clips: 7 días / 512 MB inicialmente, contando originales y copias recortadas. Ambas versiones se conservan o eliminan juntas. El historial tiene retención manual; los clips conservados pueden exceder el límite y la captura de clips se interrumpe si quedan menos de 128 MiB libres. No existe respaldo externo. La app no escucha fuera de sesiones ni realiza diagnósticos, video, premios ni reproducción automática.

`GET /api/clips/{id}` ofrece el recorte cuando es posible; `?context=true` ofrece el original. Ambos admiten solicitudes HTTP Range para reproducción y búsqueda. `clips.seconds` en el historial/exportación sigue describiendo la duración original con contexto; el reproductor muestra la duración del archivo servido. Las copias `*.trim-v1.wav` son regenerables y no requieren migrar SQLite. El recorte detecta actividad acústica, no identifica a Nua ni aísla ladridos de otros sonidos o del ruido variable.
