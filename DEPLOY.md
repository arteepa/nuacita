# Despliegue de nuacita

Versión de aplicación: 0.1.0. Fecha: 2026-09-14 UTC.

## Destino y acceso

- Host: piserver, Raspberry Pi 4 ARM64 de 8 GB. Debian Trixie.
- Aplicación: `/srv/apps/nuacita`, Compose project `nuacita`, servicio `app`.
- Imagen: `nuacita:0.1.0`, base `python:3.11.14-slim-bookworm`.
- Primer despliegue: puerto **127.0.0.1:8087** del Pi → 8080 del contenedor. No se publica en LAN ni en Internet.
- Acceso desde Mac: `scripts/tunnel.sh`, después `http://127.0.0.1:8087`.
- Autenticación: SSH con clave fijada sobre Tailscale para el túnel. No hay cuenta de aplicación independiente. Nunca expongas el puerto fuera de este transporte autenticado sin preparar autenticación.
- Acceso iPhone: pendiente de elegir/habilitar el mecanismo privado y probar desde el teléfono.

## Persistencia y secretos

- `/srv/apps/nuacita/data/nua.db` y WAL: historial, ajustes, episodios, revisiones, calidad y notificaciones.
- `/srv/apps/nuacita/data/clips`: clips WAV y partes mientras se escriben.
- `/srv/apps/nuacita/data/imports`: WAV temporales, eliminados tras procesarlos.
- Datos propiedad de UID/GID 10001. Contenedor sin privilegios, read-only, capacidades eliminadas, grupo audio GID 29 del host.
- `/dev/snd` se monta como directorio, con acceso a dispositivos de sonido major 116 para permitir reconexión USB. No se fija un device node que desaparezca al desenchufar.
- Secretos opcionales: `/etc/piserver/secrets/nuacita/app.env`, root:root, 0600. No incluirlos en el repositorio ni imprimir `docker compose config` sin `--quiet`.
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

## Notificaciones opcionales

El adaptador está preparado pero desactivado. Antes de habilitarlo se necesita la cuenta/app de Pushover del usuario, su prueba de recepción y calibración. No se ha contratado ningún servicio ni enviado avisos reales.

Guardar `PUSHOVER_TOKEN` y `PUSHOVER_USER` en el archivo de secretos mediante edición segura; no enviar estas claves por el chat. Recrear el contenedor para leerlas. La app sólo muestra si están configuradas, nunca sus valores. En Ajustes se puede enviar un aviso de prueba. Documentación: https://pushover.net/api . Verificar los términos y precio del proveedor al elegirlo.

Las alertas automáticas expiran a los 60 s, con máximo 3 intentos. Modo ausencia agrupa durante 120 s; entrenamiento permite un aviso por episodio. Un envío aceptado no garantiza recepción. Un timeout puede causar duplicados al reintentar. La caducidad también se transmite al proveedor. Sin internet siguen captura y análisis; no existe un observador remoto que avise de la desconexión de la Pi.

## Actualizaciones y recuperación

`scripts/deploy.py` crea una copia consistente de SQLite en `data/backups/before-<timestamp>.db` antes de actualizar datos existentes y conserva la imagen anterior como `nuacita:previous`. Esta es una copia **local**, no un respaldo externo. No cubre clips eliminados por retención.

Si hace falta volver atrás: detener el servicio, guardar aparte el directorio de datos actual, retaggear `nuacita:previous` a `nuacita:0.1.0` y restaurar una copia compatible de SQLite (retirar los WAL/SHM sólo del directorio de recuperación con el servicio parado). Devolver propiedad UID/GID 10001 e iniciar con `docker compose up -d --no-build`. Volver a una imagen no revierte automáticamente la base. No borrar volúmenes ni limpiar Docker globalmente.

Al reiniciar una aplicación, la sesión se cierra y los huecos sin análisis permanecen desconocidos. No se reanuda el micrófono automáticamente. Los clips finalizados sobreviven; una parte abierta interrumpida puede perderse. No se reinició el host como parte de esta entrega.

## Validación

Ver `docs/TESTING.md` para resultados y limitaciones. Micrófono físico, reconexión USB real y recepción con iPhone bloqueado pendientes.
