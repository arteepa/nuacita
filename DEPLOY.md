# Despliegue de nuacita

Versión de aplicación: 0.3.0 (Entrenamiento). Último despliegue: 2026-09-21 UTC.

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

## Operación

Usar las opciones SSH de `scripts/deploy.py` o de la skill deploy-piserver. En el servidor:

```sh
cd /srv/apps/nuacita
sudo -n docker compose ps
sudo -n docker compose logs --tail 60 app
sudo -n docker compose restart app
sudo -n docker compose stop app
sudo -n docker compose up -d
curl -fsS http://127.0.0.1:8087/healthz
```

Para desplegar desde Mac: `python3 scripts/deploy.py`. Consulta `/etc/piserver/DEPLOY.md` en cada ejecución. El Docker local de la Mac no estaba activo; se construyó en el Pi después de comprobar recursos libres.

## Web Push opcional

No requiere Pushover, una cuenta de desarrollador de Apple ni claves copiadas por el usuario. La aplicación genera una clave VAPID persistente. HTTPS de Tailscale Serve está autorizado y publica el proxy privado en el puerto 443. En cada iPhone: conectar Tailscale, abrir la dirección HTTPS, añadir Nua a la pantalla de inicio, abrirla desde su icono y pulsar **Activar en este iPhone**. Cada teléfono mantiene una suscripción independiente y puede retirarla desde Ajustes.

El endpoint y las claves públicas de cada suscripción se guardan en SQLite. El contenido textual de cada aviso se cifra para el dispositivo; nunca se envía audio. Una respuesta aceptada por el servicio push no demuestra que el teléfono mostró o leyó el aviso.

`WEBPUSH_SUBJECT` identifica al emisor VAPID y por defecto usa la dirección HTTPS privada vigente de Nua; si cambia el hostname, actualízalo en el archivo de entorno antes de crear nuevas suscripciones. No sustituyas ni elimines `webpush-vapid-private.pem`: al rotar esa clave, las instalaciones existentes deben activar los avisos de nuevo.

Las alertas automáticas expiran a los 60 s, con máximo 3 intentos por dispositivo. En Ajustes se puede agrupar avisos durante un intervalo configurable (120 s por defecto) o recibir uno por cada episodio. Un timeout puede causar duplicados al reintentar. La caducidad también se transmite al servicio push. Sin internet siguen captura y análisis; no existe un observador remoto que avise de la desconexión de la Pi.

## Actualizaciones y recuperación

`scripts/deploy.py` crea una copia consistente de SQLite en `data/backups/before-<timestamp>.db` antes de actualizar datos existentes y conserva la imagen anterior como `nuacita:previous`. Esta es una copia **local**, no un respaldo externo. No cubre clips eliminados por retención.

Si hace falta volver atrás: detener el servicio, guardar aparte el directorio de datos actual, retaggear `nuacita:previous` a `nuacita:0.3.0` y restaurar una copia compatible de SQLite (retirar los WAL/SHM sólo del directorio de recuperación con el servicio parado). Devolver propiedad UID/GID 10001 e iniciar con `docker compose up -d --no-build`. Volver a una imagen no revierte automáticamente la base. No borrar volúmenes ni limpiar Docker globalmente.

Entrenamiento no migra el esquema: conserva objetivo y referencia en `sessions.config.training_plan`. Su cuenta regresiva es visible en la app; las alertas de vocalización usan Web Push y conservan las condiciones de activación/validación. Las prácticas no se pausan. Reiniciar el servicio termina cualquier práctica activa y no la reanuda.

Al reiniciar una aplicación, la sesión se cierra y los huecos sin análisis permanecen desconocidos. No se reanuda el micrófono automáticamente. Los clips finalizados sobreviven; una parte abierta interrumpida puede perderse. No se reinició el host como parte de esta entrega.

## Validación

El 2026-09-21 se desplegó el estado local de la aplicación, incluida la interfaz actualizada, sobre la imagen ARM64 `nuacita:0.3.0`. Pasaron 46 pruebas locales; el contenedor quedó saludable con el modelo listo. `/healthz`, `/api/training` y la portada respondieron 200 por HTTPS privado. La base actual y la copia SQLite previa pasaron `PRAGMA quick_check` y conservaron 19 sesiones, 596 clips y una suscripción activa. La clave VAPID permaneció presente; la imagen anterior quedó etiquetada `nuacita:previous`. Copia local: `data/backups/before-1789957871.db`. No había sesión activa antes del reinicio. No se probó la recepción de un aviso en iPhone durante este despliegue.

El 2026-09-18 se desplegó 0.3.0 con Entrenamiento. Imagen ARM64 construida en el Pi, contenedor saludable y modelo listo; salud 200 en localhost y HTTPS privado. Se verificaron la vista y `/api/training` con datos reales: 4 sesiones elegibles, promedio de 399.795 s y sugerencia de 58 s. Permanecieron iguales las 15 sesiones, los ajustes y la configuración pública de Web Push; los avisos automáticos siguen habilitados. Un clip existente respondió 206 con cabecera WAV tanto en recorte como en original. Copia local consistente: `data/backups/before-1789768300.db`; imagen anterior conservada en `nuacita:previous`. No había sesión activa, no se inició captura, no se enviaron avisos de prueba ni se reinició el host. Pendiente comprobar la nueva alerta de entrenamiento en un iPhone durante una práctica real.

El 2026-09-17 se reconstruyó la imagen ARM64 y se recreó el servicio. Compose quedó válido, el contenedor saludable, el modelo listo y la versión 0.2.0 accesible tanto por localhost como por HTTPS privado. Persistieron la base, los clips, la clave VAPID y la suscripción activa; se creó una copia SQLite previa y se conservó la imagen anterior como `nuacita:previous`. Un clip existente respondió con HTTP Range tanto en recorte como en original. No se reinició el host ni se envió un aviso de prueba durante este despliegue.

Ver `docs/TESTING.md` para resultados y limitaciones. El iTalk-02 ya pasó calibración audible, reconexión USB, captura continua de 31 minutos, reinicio del contenedor y reinicio completo de la Raspberry. La recepción Web Push de prueba en un iPhone real está confirmada; siguen pendientes la sensibilidad, la escucha del recorte con vocalizaciones reales y los avisos automáticos.
