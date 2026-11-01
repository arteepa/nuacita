# Editar Nuacita directamente en el Pi

Desde el 2026-09-21 UTC, la copia principal es `/srv/apps/nuacita` en piserver, rama `codex/piserver-direct`. El historial original de Git se conservó y el commit `eac39ca` guarda el estado desplegado previo al cambio. El repositorio local de la Mac conserva su trabajo anterior; no se debe subir sobre el Pi. No hay remoto de GitHub configurado.

## Entrar desde la Mac

Con Tailscale conectado:

```sh
/Users/pablo/code/nuacita/scripts/pi-code.sh
```

El script usa la clave e identidad SSH existentes, abre Codex como `pablo` dentro del proyecto y recupera la sesión `nuacita` de tmux. Pulsa `Ctrl+B`, suelta y pulsa `D` para desconectarte sin detener el agente. Ejecuta el mismo script para volver. Si sales de Codex, el siguiente acceso crea otra sesión; usa `codex resume` para recuperar una conversación anterior.

En el Pi se instalaron Codex CLI 0.155.1, tmux 3.5a y ripgrep. El modelo se ejecuta en la nube y necesita internet. tmux sobrevive a desconexiones SSH, pero no a un apagado del Pi. Para iniciar sesión en tu suscripción, ejecuta `codex login --device-auth` y completa el código en el navegador; `codex login status` comprueba el acceso. No uses una API key para este flujo.

## Cambiar y aplicar

1. Revisa `git status` y pide los cambios desde Codex en el Pi.
2. `app/` se monta como `/app/app` de sólo lectura dentro del contenedor. Los archivos estáticos se sirven desde esa carpeta; recarga el navegador para verlos. Python conserva el código cargado hasta reiniciar. No hay autoreload.
3. Ejecuta `./scripts/test_on_pi.sh`: prueba el código del Pi en un contenedor temporal, sin base de producción, secretos, dispositivos de audio ni puertos publicados. Usa la imagen de ejecución existente y descarga pytest fijado en un tmpfs.
4. Cuando no haya captura/práctica activa, ejecuta `python3 scripts/apply_on_pi.py`. Comprueba las sesiones, valida Compose, crea una copia SQLite consistente, verifica su integridad, vuelve a comprobar la sesión y recrea sólo la app. Espera salud y verifica el modelo. No inicies una sesión mientras se aplica.
5. Para cambios de dependencias o Dockerfile: `python3 scripts/apply_on_pi.py --build`. Para archivos de modelos también hace falta reconstruir la imagen, porque `models/` permanece dentro de ella.
6. Revisa el resultado en `https://piserver.tail7d4b54.ts.net` y guarda un commit. Cambiar datos o esquema exige una copia previa y un plan de recuperación específico.

Los cambios estáticos pueden verse antes de aplicar Python. Para cambios relacionados, prepara los archivos fuera de `app/`, verifica y colócalos juntos durante una pausa de uso. Las pruebas no envían notificaciones ni abren el micrófono real.

`scripts/deploy.py` está deshabilitado: termina con un mensaje antes de conectarse o modificar nada. Docker conserva usuario 10001, datos persistentes, límites, aislamiento y acceso privado por Tailscale.

## Respaldo inicial

Antes de instalar herramientas o modificar el servicio se creó mediante SQLite backup API:

- Pi: `/srv/apps/nuacita/data/backups/before-direct-edit-20260921T023840Z.db`.
- Mac: `/Users/pablo/.local/share/nuacita/backups/before-direct-edit-20260921T023840Z.db` (fuera del repositorio y Dropbox, modo 0600).
- SHA256 de ambas copias: `722b5f8580c2eaecd6faaddcbe4cc6d990f9d43c131a66a31e4a61d83ae5ae28`.
- `PRAGMA integrity_check`: `ok`; 19 sesiones, 596 registros de clips, 598 episodios y 1 suscripción Push; ninguna sesión abierta.

Es un respaldo de la base de datos, no de los archivos WAV ni de la clave VAPID. También se guardaron el código/configuración anterior en `/srv/backups/nuacita/direct-edit-20260921T023840Z/source-before.tar.gz` y la imagen `nuacita:before-direct-edit`. Las copias previas de `apply_on_pi.py` son locales al Pi. Posteriormente se documentó un respaldo diario externo de SQLite y clips; ver `DEPLOY.md` actual del Pi. Ese respaldo no incluye VAPID ni secretos.

## Recuperación

Para revertir una edición de código: guarda aparte cambios pendientes, revisa `git diff`, revierte el commit concreto con Git y aplica con `scripts/apply_on_pi.py`. El montaje de `app/` significa que cambiar sólo la imagen no revierte el código del host.

Para volver al esquema anterior de imagen sin código montado: con la sesión terminada, conserva aparte el estado actual, retira únicamente el montaje `./app:/app/app:ro` de Compose y selecciona `image: nuacita:before-direct-edit`. Ejecuta `docker compose config --quiet` y `docker compose up -d --no-build --force-recreate --wait`, con `sudo -n`, desde `/srv/apps/nuacita`. No reconstruyas la imagen de recuperación.

Restaurar SQLite requiere parar la app, conservar la base actual y sus WAL/SHM, instalar la copia consistente como `data/nua.db` con UID/GID 10001 y apartar los WAL/SHM anteriores antes de arrancar. No lo hagas para una reversión de código que no cambió datos. No borres clips ni la clave VAPID. Comprueba integridad, salud y registros después de recuperar.

## Continuar con Claude Code (2026-11-01)

El contexto y las decisiones están en `docs/CONTEXT.md`; las reglas siguen en
`AGENTS.md`. No usar `CLAUDE.md`. Desde la Mac, donde Claude Code ya está instalado:

```sh
cd /Users/pablo/code/nuacita
./scripts/claude-code.sh
```

El iniciador añade el contenido de `AGENTS.md` al prompt del sistema y conserva
la autenticación y permisos normales de Claude Code. No instala herramientas,
inicia captura ni aplica cambios. Pasa opciones habituales como argumentos, por
ejemplo `./scripts/claude-code.sh --continue`. Las reglas indican leer el contexto.
Claude en la Mac debe editar la copia principal mediante SSH, no desarrollar
sobre la copia local antigua ni sincronizarla con el Pi. Conexión autorizada:

```sh
ssh -4 -o BatchMode=yes -o ConnectTimeout=10 \
  -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
  -o HostKeyAlias=piserver.local \
  -o UserKnownHostsFile="$HOME/.ssh/piserver_known_hosts" \
  -i "$HOME/.ssh/piserver_ed25519" pablo@100.122.120.77
cd /srv/apps/nuacita
git status --short --branch
sudo -n cat /etc/piserver/DEPLOY.md
```

El 2026-11-01 no se encontró Claude Code en el PATH SSH del Pi ni en
`~/.local/bin/claude`; no se instaló ni se cambió ninguna cuenta. Si se instala
allí en una tarea posterior, el mismo `./scripts/claude-code.sh` sirve dentro del
Pi como `pablo`. `scripts/pi-code.sh` sigue abriendo Codex; no abre Claude.
No asumir que ejecutar `claude` sin el iniciador cargará `AGENTS.md`.

Las menciones anteriores a versiones de Codex describen la instalación de
septiembre. La continuidad del proyecto depende de los Markdown y Git, no del
historial privado de ese agente.
