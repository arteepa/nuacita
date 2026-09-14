# Nua · Prácticas y bitácora

Aplicación personal para Raspberry Pi 4: registra vocalizaciones durante sesiones de ausencia y permite revisar clips desde una web móvil en español. El audio se procesa localmente. El silencio no demuestra calma y el modelo no identifica a Nua.

## Uso

1. Abre la aplicación y entra a **Ajustes → Probar audio**.
2. Sin micrófono puedes ejecutar **Prueba de silencio** o cargar un WAV (PCM o un formato que FFmpeg pueda leer, hasta 40 MB y 20 minutos). Estas sesiones llevan la etiqueta **Prueba**.
3. Conecta el micrófono USB a la Raspberry. Pulsa **Buscar micrófono** y **Grabar prueba de 20 s**. La captura de calibración conserva una muestra aunque no haya eventos.
4. Escucha la muestra. Ajusta la posición y comprueba ruido, nivel y saturación. Si hay varios micrófonos, elige uno en **Ajustes**.
5. Usa **Salimos**, **Pausar** y **Regresamos**. Sin una sesión activa no se graba. La interfaz no necesita mantenerse abierta.
6. En **Ahora**, escucha los últimos sonidos de la sesión activa o la última salida. En **Historial**, abre una sesión para revisarla; despliega **Notas**, **Revisar** u **Opciones de sesión** para anotar, corregir o exportar. **Conservar** excluye clips de la limpieza automática.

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
- Resumen de tiempo sin detecciones, con detecciones, desconocido y pausado; intervalos sin doble conteo. Duraciones independientes de clips y episodios.
- Historial SQLite, revisiones, notas, clips WAV, exportación JSON y descarga/borrado.
- Diagnóstico y muestras de calidad persistidas aproximadamente cada 10 s, incluidas en la exportación.
- Notificaciones opcionales vía Pushover, caducidad y reintentos acotados. Nunca se envían clips a terceros.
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
- `app/notifications.py`: adaptador Pushover y registro de envíos.
- `app/static/`: interfaz, estilos y tipografía autoalojada.
- `tests/`: pruebas con datos temporales. No contienen grabaciones privadas.
- `scripts/deploy.py`: despliegue que consulta la guía vigente por SSH.
- `docs/TESTING.md`: evidencia, muestras públicas y pruebas pendientes.

## Límites

La detección todavía no está calibrada para Nua, la habitación ni el micrófono. No identifica individuos ni ansiedad. El audio fuera de alcance y los quejidos suaves pueden pasar inadvertidos. Tras reiniciar el servicio se cierra cualquier sesión interrumpida y se requiere iniciar otra manualmente, para no grabar sin que lo sepas. Los parámetros cambian sólo sin sesión activa. Cambiar dispositivo, ubicación o sensibilidad desactiva la validación y los avisos.

Retención de clips: 7 días / 512 MB inicialmente. El historial tiene retención manual; los clips conservados pueden exceder el límite y la captura de clips se interrumpe si quedan menos de 128 MiB libres. No existe respaldo externo. La app no escucha fuera de sesiones ni realiza diagnósticos, premios o reproducción automática hacia Nua. El video opcional se captura sólo en sesiones activas.


## Cámara y entrenamiento (0.2.0)

Integración opcional con el stream H.264 de IDisposable Wyze Bridge: cámara en vivo, grabación
por sesión, observaciones con hora, revisión de video desde episodios, clips USB alineados
aproximadamente, comparación de prácticas y descarga ZIP. **La Wyze real aún no está conectada.**

En **Ajustes → Cámara Wyze**, guardar la dirección del puente, comprobar acceso y habilitar la
grabación. En **Ahora**, seleccionar **Entrenamiento → Preparar práctica**, después **Salimos**
y **Regresamos**. Audio y video se pausan juntos. La comparación aparece en Historial al tener
al menos dos prácticas terminadas. Las observaciones se pueden añadir incluso sin video.

Instrucciones del puente, credenciales, retención, sincronización y prueba con hardware:
[docs/CAMERA.md](docs/CAMERA.md). `compose.wyze.yaml` es un override opcional; el Compose base
sigue arrancando sólo Nua. No se instaló el puente ni se desplegó esta versión en el Pi.
