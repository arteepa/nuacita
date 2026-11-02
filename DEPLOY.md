# Despliegue de nuacita

Versión de aplicación: 0.3.0 (Entrenamiento). Último despliegue: 2026-09-24 UTC.

## Destino y acceso

- Host: piserver, Raspberry Pi 4 ARM64 de 8 GB. Debian Trixie.
- Aplicación: `/srv/apps/nuacita`, Compose project `nuacita`, servicio `app`.
- Imagen: `nuacita:0.3.0`, base `python:3.11.14-slim-bookworm`.
- Primer despliegue: puerto **127.0.0.1:8087** del Pi → 8080 del contenedor. No se publica en LAN ni en Internet.
- Acceso desde Mac: `scripts/tunnel.sh`, después `http://127.0.0.1:8087`.
- Autenticación: SSH con clave fijada sobre Tailscale para el túnel. No hay cuenta de aplicación independiente. Nunca expongas el puerto fuera de este transporte autenticado sin preparar autenticación.
- Acceso iPhone: Tailscale Serve ofrece `https://piserver.tail7d4b54.ts.net` sólo dentro de la tailnet y conserva el acceso HTTP privado en el puerto 8087. HTTPS, el certificado y la recepción Web Push de prueba se verificaron el 2026-09-15. No hay Funnel.

## Persistencia y secretos

- `/srv/apps/nuacita/data/nua.db` y WAL: historial, ajustes, episodios, revisiones, calidad y notificaciones.
- `/srv/apps/nuacita/data/clips`: clips WAV y partes mientras se escriben.
- `/srv/apps/nuacita/data/imports`: WAV temporales, eliminados tras procesarlos.
- Datos propiedad de UID/GID 10001. Contenedor sin privilegios, read-only, capacidades eliminadas, grupo audio GID 29 del host.
- `/dev/snd` se monta como directorio, con acceso a dispositivos de sonido major 116 para permitir reconexión USB. No se fija un device node que desaparezca al desenchufar.
- Secretos opcionales: `/etc/piserver/secrets/nuacita/app.env`, root:root, 0600. No incluirlos en el repositorio ni imprimir `docker compose config` sin `--quiet`. Web Push genera su clave VAPID privada en `/srv/apps/nuacita/data/webpush-vapid-private.pem`, con modo 0600; debe conservarse junto con la base si se migra el servicio.
- Recursos: 768 MB RAM, 2 CPU, 100 PID, logs 5 MB × 2, tmpfs de 64 MB.
- Reinicio `unless-stopped` y comprobación HTTP cada 30 s. La salud del servicio no implica un micrófono conectado: eso se ve por separado en la web.

## Respaldo diario a Dropbox

`respaldo-diario.sh` corre desde el crontab de pablo a las 06:15 (escalonado 15 minutos tras fitz, que corre a las 06:00). Crea un respaldo verificado de `data/nua.db` con la API de backup de SQLite y `PRAGMA integrity_check` en `/srv/apps/nuacita/backups/nua-<AAAAMMDD-HHMMSS>.db`, rota los respaldos locales a 30 días y sube con rclone al remote `dropbox` ya configurado en el usuario pablo:

- BD: `rclone copy /srv/apps/nuacita/backups dropbox:_backups/nuacita --include 'nua-*.db'` (Dropbox acumula; la rotación es sólo local).
- Clips: `rclone copy /srv/apps/nuacita/data/clips dropbox:_backups/nuacita/clips --include '*.wav'` (incremental, sólo copia los nuevos).

Log: `/srv/apps/nuacita/backups/respaldo-diario.log`. No se respaldan secretos: `webpush-vapid-private.pem` y `/etc/piserver/secrets/` quedan fuera. Verificar con `rclone ls dropbox:_backups/nuacita` y `rclone size dropbox:_backups/nuacita/clips`.

## Operación

**Desde 2026-09-21 UTC:** desarrollo directo en el Pi, con Git y montaje `./app:/app/app:ro`. Ejecuta `python3 scripts/apply_on_pi.py` para respaldar SQLite y aplicar cambios cuando no haya sesión activa; `--build` reconstruye dependencias. Acceso desde Mac: `./scripts/pi-code.sh`. Ver `docs/DIRECT_EDIT.md` para respaldo inicial, pruebas y recuperación.

Usar las opciones SSH de `scripts/pi-code.sh` o de la skill deploy-piserver. En el servidor:

```sh
cd /srv/apps/nuacita
sudo -n docker compose ps
sudo -n docker compose logs --tail 60 app
python3 scripts/apply_on_pi.py
sudo -n docker compose stop app
sudo -n docker compose up -d
curl -fsS http://127.0.0.1:8087/healthz
```

El antiguo `python3 scripts/deploy.py` está deshabilitado para evitar sobrescribir el trabajo del Pi. Consulta `/etc/piserver/DEPLOY.md` antes de operar el servicio.

## Cámara WebRTC (fase 1)

La portada abre bajo demanda un flujo Wyze de 360p mediante el servicio `camera` de Compose. Ver `docs/CAMERA.md` para arquitectura, secreto y comprobación. La señalización HTTPS privada usa Tailscale Serve :9444 y los medios UDP usan la IP Tailscale :8189. No se modificó el servicio de audio ni su base de datos.

## Web Push opcional

No requiere Pushover, una cuenta de desarrollador de Apple ni claves copiadas por el usuario. La aplicación genera una clave VAPID persistente. HTTPS de Tailscale Serve está autorizado y publica el proxy privado en el puerto 443. En cada iPhone: conectar Tailscale, abrir la dirección HTTPS, añadir Nua a la pantalla de inicio, abrirla desde su icono y pulsar **Activar en este iPhone**. Cada teléfono mantiene una suscripción independiente y puede retirarla desde Ajustes.

El endpoint y las claves públicas de cada suscripción se guardan en SQLite. El contenido textual de cada aviso se cifra para el dispositivo; nunca se envía audio. Una respuesta aceptada por el servicio push no demuestra que el teléfono mostró o leyó el aviso.

`WEBPUSH_SUBJECT` identifica al emisor VAPID y por defecto usa la dirección HTTPS privada vigente de Nua; si cambia el hostname, actualízalo en el archivo de entorno antes de crear nuevas suscripciones. No sustituyas ni elimines `webpush-vapid-private.pem`: al rotar esa clave, las instalaciones existentes deben activar los avisos de nuevo.

Las alertas automáticas expiran a los 60 s, con máximo 3 intentos por dispositivo. En salidas reales se avisa inmediatamente por el primer episodio y después sólo por una nueva detección pasados 30 minutos; los avisos posteriores resumen episodios y porcentaje del audio analizado en ese bloque. Las prácticas siguen avisando por episodio. Un timeout puede causar duplicados al reintentar. La caducidad también se transmite al servicio push. Sin internet siguen captura y análisis; no existe un observador remoto que avise de la desconexión de la Pi.

## Actualizaciones y recuperación

`scripts/apply_on_pi.py` crea y verifica una copia consistente de SQLite en `data/backups/before-apply-<timestamp>.db` antes de recrear la app. Con `--build`, conserva la imagen anterior como `nuacita:previous`. Estas copias futuras son **locales**, no respaldos externos automáticos, y no incluyen los WAV. La copia inicial de esta transición también se guardó en la Mac; ver `docs/DIRECT_EDIT.md`.

Para revertir código, conserva cambios pendientes, revierte el commit concreto y aplica con `scripts/apply_on_pi.py`. Cambiar sólo la imagen no revierte el código montado desde el host ni el esquema SQLite. Para volver al esquema previo sin montaje o restaurar datos, sigue la sección Recuperación de `docs/DIRECT_EDIT.md`; la imagen inicial está preservada como `nuacita:before-direct-edit`. No borres volúmenes ni limpies Docker globalmente.

Entrenamiento conserva objetivo y referencia en `sessions.config.training_plan` y registra la observación posterior en la nueva tabla `training_feedback` (creada al arrancar tras la copia de SQLite). Propone tiempos fáciles, repetidos y de avance; sólo sube tras dos prácticas completas y observadas como tranquilas. Su cuenta regresiva es visible en la app; las alertas de vocalización usan Web Push y conservan las condiciones de activación/validación. Las prácticas no se pausan. Reiniciar el servicio termina cualquier práctica activa y no la reanuda.

Al reiniciar una aplicación, la sesión se cierra y los huecos sin análisis permanecen desconocidos. No se reanuda el micrófono automáticamente. Los clips finalizados sobreviven; una parte abierta interrumpida puede perderse. No se reinició el host como parte de esta entrega.

## Validación

El 2026-09-28 UTC se añadió la corrección de la hora real de regreso con vista previa y resolución explícita del tramo posterior. Los episodios pueden conservarse fuera de los resúmenes o trasladarse, junto con intervalos, clips, calidad y estados históricos de aviso, a una ausencia siguiente cercana. Un inicio inferido desde la primera detección queda señalado en la interfaz y excluido del cálculo de entrenamiento hasta que se corrija manualmente.

Se corrigió la ausencia del 2026-09-25 a 15:59–18:20: conserva 36 episodios y dura 2 h 21 min. Dos episodios de las 20:18:48 y 20:19:17 pasaron a la ausencia siguiente, cuyo inicio quedó estimado a las 20:18:48; ambos clips y sus estados de aviso se conservaron. La recomendación de entrenamiento permaneció en 58 s. Pasaron 59 pruebas aisladas; SQLite devolvió `quick_check: ok` y ninguna violación de claves foráneas. La app quedó saludable, con el modelo listo, sin sesión activa y con HTTP local y HTTPS privado respondiendo correctamente. La interfaz se revisó en escritorio y en 390×844. Copia consistente previa: `data/backups/before-apply-20260928T011800026190Z.db`, SHA256 `7d9ca5f893a498d743a6623c6ccb1a5d72362a2de17efa7ca831f61451af1104`. No se inició captura ni se enviaron avisos de prueba.

El 2026-09-21 se desplegó el estado local de la aplicación, incluida la interfaz actualizada, sobre la imagen ARM64 `nuacita:0.3.0`. Pasaron 46 pruebas locales; el contenedor quedó saludable con el modelo listo. `/healthz`, `/api/training` y la portada respondieron 200 por HTTPS privado. La base actual y la copia SQLite previa pasaron `PRAGMA quick_check` y conservaron 19 sesiones, 596 clips y una suscripción activa. La clave VAPID permaneció presente; la imagen anterior quedó etiquetada `nuacita:previous`. Copia local: `data/backups/before-1789957871.db`. No había sesión activa antes del reinicio. No se probó la recepción de un aviso en iPhone durante este despliegue.

El 2026-09-18 se desplegó 0.3.0 con Entrenamiento. Imagen ARM64 construida en el Pi, contenedor saludable y modelo listo; salud 200 en localhost y HTTPS privado. Se verificaron la vista y `/api/training` con datos reales: 4 sesiones elegibles, promedio de 399.795 s y sugerencia de 58 s. Permanecieron iguales las 15 sesiones, los ajustes y la configuración pública de Web Push; los avisos automáticos siguen habilitados. Un clip existente respondió 206 con cabecera WAV tanto en recorte como en original. Copia local consistente: `data/backups/before-1789768300.db`; imagen anterior conservada en `nuacita:previous`. No había sesión activa, no se inició captura, no se enviaron avisos de prueba ni se reinició el host. Pendiente comprobar la nueva alerta de entrenamiento en un iPhone durante una práctica real.

El 2026-09-17 se reconstruyó la imagen ARM64 y se recreó el servicio. Compose quedó válido, el contenedor saludable, el modelo listo y la versión 0.2.0 accesible tanto por localhost como por HTTPS privado. Persistieron la base, los clips, la clave VAPID y la suscripción activa; se creó una copia SQLite previa y se conservó la imagen anterior como `nuacita:previous`. Un clip existente respondió con HTTP Range tanto en recorte como en original. No se reinició el host ni se envió un aviso de prueba durante este despliegue.

Ver `docs/TESTING.md` para resultados y limitaciones. El iTalk-02 ya pasó calibración audible, reconexión USB, captura continua de 31 minutos, reinicio del contenedor y reinicio completo de la Raspberry. La recepción Web Push de prueba en un iPhone real está confirmada; siguen pendientes la sensibilidad, la escucha del recorte con vocalizaciones reales y los avisos automáticos.

## Edición directa, 2026-09-21 UTC

Codex CLI 0.155.1 y tmux 3.5a instalados como herramientas del host; repositorio Git en `codex/piserver-direct` con historial previo conservado. Código `app/` montado de sólo lectura, contenedor recreado sin reconstruir la imagen ni reiniciar el host. 46 pruebas pasan en un contenedor temporal sin datos, secretos ni audio reales; dos avisos de deprecación previos. Las guardas del comando de aplicación bloquean una sesión activa y una iniciada durante la preparación.

Salud Docker `healthy`, modelo listo y HTTP 200 para portada, `/healthz`, `/api/training` y archivos estáticos. Acceso HTTPS privado verificado desde Mac. Todas las filas de todas las tablas SQLite coinciden con la copia previa; clips y clave VAPID conservados. La copia consistente inicial quedó en Pi y Mac con el mismo SHA256 e integridad `ok`. No se inició captura ni se enviaron notificaciones. Ver `docs/DIRECT_EDIT.md` para operación y recuperación.

## Avisos de ausencia, 2026-09-24 UTC

Primer episodio con aviso inmediato. Los siguientes sólo generan uno cuando hay un episodio nuevo y han pasado al menos 30 minutos desde el último envío aceptado (o creado si aún está pendiente). El aviso resume el número de episodios de los últimos 30 minutos y el porcentaje de tiempo con detección entre el audio analizado; marca los bloques incompletos. Las prácticas conservan un aviso por episodio. Los controles antiguos de frecuencia se retiraron de Ajustes; las sesiones anteriores conservan su política histórica en el detalle.

Se ejecutaron 47 pruebas en el contenedor aislado y la verificación sintáctica de JavaScript. Antes de recrear la app, apply_on_pi.py creó y verificó la copia SQLite `data/backups/before-apply-20260924T163655413367Z.db` (integridad ok). Docker quedó healthy, el modelo listo y HTTPS privado respondió 200. No se inició captura ni se envió un Push real; queda pendiente confirmar la entrega y el texto en un iPhone durante una salida real.

## Progresión de entrenamiento, 2026-09-24 UTC

Aplicada directamente en el Pi con `python3 scripts/apply_on_pi.py` tras comprobar que no había práctica activa. Copia SQLite consistente previa a la migración `data/backups/before-apply-20260924T165517865091Z.db`; copia de la aplicación final `data/backups/before-apply-20260924T165944274841Z.db`. Ambas verificadas con integridad `ok`. La tabla `training_feedback` se creó al arrancar; no se iniciaron sesiones reales ni se enviaron avisos para probar. Pasaron 52 pruebas aisladas; Docker quedó saludable, modelo listo, `/api/training` respondió por localhost y la interfaz nueva por HTTPS privado.


## Respaldo verificado y timer persistente — 2026-11-01

El trabajo diario pasó del crontab de pablo a `piserver-backup-nuacita.timer` (06:15 America/Hermosillo, Persistent=true; reintentos a los 15 minutos, hasta cuatro por dos horas). `respaldo-diario.sh` ejecuta `scripts/respaldo_verificado.py`: bloqueo exclusivo, copia SQLite consistente e íntegra, envío a la ruta Dropbox existente, descarga y SHA256, copia y comprobación de WAV con rclone, recibo atómico `backups/backup-status.json` y solo entonces poda local de más de 30 días. No borra copias externas ni incluye VAPID o secretos. Logs en `journalctl -u piserver-backup-nuacita`.

Verificación: copia real externa y clips comprobados; 59 pruebas aisladas aprobadas. No se cambió el servicio de audio, iniciaron sesiones ni enviaron Push. Una copia privada local de código/modelo y VAPID se guarda en el checkpoint del host; no es respaldo externo ni demuestra reconstrucción completa.
