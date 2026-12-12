# Nuacita: desarrollo directo en piserver

- La copia principal vive en `pablo@100.122.120.77:/srv/apps/nuacita`, rama `codex/piserver-direct`. Desde la Mac usa `scripts/pi-code.sh` o SSH con la identidad fijada en ese script. No copies el proyecto de la Mac encima del Pi ni ejecutes el despliegue antiguo.
- Lee `docs/DIRECT_EDIT.md`, `DEPLOY.md` y `/etc/piserver/DEPLOY.md` (en el Pi) antes de operar el servicio. El alcance de cada petición manda: acceso SSH no autoriza cambiar otras aplicaciones o reiniciar el host.
- Revisa `git status` y conserva cambios existentes. Haz commits de cambios terminados y verificados. Los archivos de `app/` se montan de sólo lectura en Docker; edítalos en el host como `pablo`, nunca dentro del contenedor.
- No uses autoreload: un reinicio termina la captura o práctica activa. Consulta `/api/status` y aplica cambios Python con `python3 scripts/apply_on_pi.py` cuando no haya sesión activa. No inicies sesiones durante la aplicación. Para dependencias o Dockerfile usa `--build`.
- Antes de migraciones o cambios de datos, crea y verifica una copia consistente mediante SQLite backup API. Volver de commit o imagen no revierte la base de datos. No borres volúmenes, no limpies Docker globalmente ni cambies la propiedad de `data/` (UID/GID 10001).
- `data/`, clips, archivos de credenciales y `/etc/piserver/secrets/nuacita/` quedan fuera de Git. No imprimas ni leas credenciales sin necesidad. No sobrescribas la clave VAPID.
- Ejecuta las pruebas en un contenedor aislado: `./scripts/test_on_pi.sh`. Nunca montes datos reales ni `/dev/snd` en pruebas, ni ejecutes `verify_deployment.py` contra producción sin que se hayan pedido pruebas que crean datos.
- Verifica salud, modelo listo y acceso privado después de aplicar. No envíes avisos Push ni empieces a grabar para probar un cambio salvo que se haya solicitado.
- Codex usa la suscripción de ChatGPT del usuario; no configures API keys ni permisos sin restricciones. No ejecutes el agente como root.

## Contexto compartido entre agentes

- Al comenzar, lee `docs/CONTEXT.md`; conserva allí las decisiones, preferencias,
  estado y pendientes que necesite el siguiente agente. Consulta la documentación
  de la copia principal del Pi: la documentación/código antiguos de la Mac pueden
  estar desactualizados.
- Las reglas de este archivo aplican a Codex, Claude Code y otros agentes.
  No crees `CLAUDE.md` ni dependas de memoria privada de una herramienta.
- Para iniciar Claude Code con estas reglas cargadas expresamente, ejecuta
  `./scripts/claude-code.sh` desde la copia donde vayas a trabajar. En la Mac,
  opera la copia principal por SSH con la identidad fijada; el iniciador no
  sincroniza código ni aplica cambios al servicio.
