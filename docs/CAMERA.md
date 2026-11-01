# Cámara en Nua · fase 1

La Wyze Cam v4 entrega `stream1` por RTSP en la red local: H.264, 640 × 360, 20 fps. MediaMTX 1.21.1 la lee bajo demanda y entrega WebRTC sin recodificar video. El iPhone reprodujo bien WebRTC en la prueba aislada; HLS tuvo retraso perceptible.

En Monitor, los controles **Ver cámara** e **Iniciar Monitor** viven dentro de la tarjeta de estado, debajo del texto (commit `5e89a44`). Al abrir la cámara, la tarjeta muestra el video dentro, con una **X** para cerrarlo. Esta disposición reemplaza la anterior tarjeta separada pegada al tabbar. Al cerrar la cámara, salir de Monitor o dejar Nua en segundo plano, el iframe se desmonta y MediaMTX cierra la fuente tras 10 segundos sin lectores. Abrir la cámara no inicia una sesión de audio.

## Operación

El servicio `camera` se define en `compose.yaml` y usa la configuración privada `/etc/piserver/secrets/nuacita/camera-mediamtx.yml` (UID/GID 10001, modo 0600). La contraseña RTSP sólo vive allí. MediaMTX escucha HTTP de señalización en `127.0.0.1:8889` y el tráfico WebRTC UDP en `100.122.120.77:8189`. Tailscale Serve publica exclusivamente en la tailnet `https://piserver.tail7d4b54.ts.net:9444` hacia el puerto local 8889. No usar Funnel.

Para comprobar: `sudo -n docker compose ps camera`, `curl -fsS http://127.0.0.1:8889/nua-cam/`, `tailscale serve status` y luego abrir la portada HTTPS desde un iPhone con Tailscale. El enlace HTTP comprueba la página, no demuestra que WebRTC conectó; verificar imagen desde el navegador. MediaMTX no incluye shell en la imagen publicada, por lo que no se configuró un healthcheck dentro de ese contenedor. La política de reinicio es `unless-stopped`.

El flujo RTSP de cámara a Pi cruza la LAN sin cifrado por la configuración actual de la Wyze; el tramo al iPhone pasa por Tailscale y WebRTC. Si cambia la contraseña, actualizar sólo el archivo privado y recrear `camera`. El audio de la cámara en iPhone queda sin validar.

## Posibles pendientes, sin definir

- Marcas manuales vinculadas a una práctica.
- Clips cortos elegidos durante una práctica.
- Análisis ligero de imagen con ejemplos revisados.

Estas ideas no forman parte de la fase 1.
