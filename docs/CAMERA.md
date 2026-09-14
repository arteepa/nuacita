# Cámara y prácticas de Nua

Implementación local 0.2.0. La cámara real y el puente aún no se han conectado ni validado.
El micrófono USB conserva la captura e inferencia de audio. El video no clasifica ansiedad.

## Preparar IDisposable en la Raspberry

El archivo `compose.wyze.yaml` añade el puente a la red de Compose existente; no cambia el
firmware. Requiere Raspberry Pi OS de 64 bits, Docker y acceso a la cuenta de Wyze.
La imagen está fijada a `idisposablegithub365/wyze-bridge:4.5.0` según las etiquetas documentadas
por el proyecto. Su ejecución con esta Wyze y su firmware sigue pendiente.

Antes de desplegar en piserver, seguir `DEPLOY.md` y consultar la guía vigente del servidor.
Crear `/etc/piserver/secrets/nuacita/wyze.env`, permisos 0600, mediante un editor local seguro:

```dotenv
WYZE_EMAIL=cuenta-de-wyze
WYZE_PASSWORD=contraseña-de-wyze
WYZE_API_ID=id-de-desarrollador
WYZE_API_KEY=clave-de-desarrollador
BRIDGE_USERNAME=usuario-del-panel
BRIDGE_PASSWORD=contraseña-del-panel
STREAM_AUTH=usuario-del-stream:contraseña-del-stream
FILTER_NAMES=Nombre exacto de la cámara
```

Son tres pares distintos: cuenta Wyze, panel del puente y stream local. Las credenciales de
la cuenta se usan para iniciar sesión en Wyze. Obtener API ID/Key en
https://developer-api-console.wyze.com/. Si la cuenta exige 2FA, consultar la configuración
vigente del puente; no desactivar 2FA. Nunca pegar secretos en el chat, repositorio o logs.

Desde `/srv/apps/nuacita`, una vez actualizado el código y preparado el archivo:

```sh
sudo -n docker compose -f compose.yaml -f compose.wyze.yaml up -d --build
```

Para abrir el panel 5080 desde la Mac, añadir un túnel SSH `-L 5080:127.0.0.1:5080` con la
misma identidad y destino que `scripts/tunnel.sh`. Consultar el nombre normalizado de la
cámara en el panel. En Nua → Ajustes → Cámara Wyze, guardar:

```text
rtsp://USUARIO_STREAM:CONTRASEÑA_STREAM@wyze-bridge:8554/NOMBRE_NORMALIZADO
```

Codificar caracteres reservados del usuario/contraseña como componentes de URL (por ejemplo
`@` como `%40`). La app guarda la dirección en `data/camera.json`, permisos 0600; nunca la
retorna en API, exportaciones o HTML. Alternativamente acepta `NUA_CAMERA_URL` en el entorno
cuando no hay dirección guardada. El puente es opcional y no se inicia con el Compose base.

Pulsar **Comprobar acceso**: abre una conexión breve y comprueba H.264; no graba ni activa
una sesión. Después habilitar **Grabar video durante ausencias y prácticas**.
No se abre RTSP al host/LAN; el panel queda en localhost. La app publica el video a través
del mismo acceso privado de Nua. El puente usa servicios de Wyze para autenticación y
señalización WebRTC; no se garantiza operación sin internet. El puente puede mantener su
conexión a Wyze; Nua sólo consume/graba durante una sesión activa. La comprobación explícita
es la excepción de conexión breve. El puente se configura sin grabación ni snapshots.

Fuente de integración: https://github.com/IDisposable/docker-wyze-bridge (consultado 2026-09-14).

## Uso durante una práctica

1. Seleccionar **Entrenamiento → Preparar práctica**. Comienza la sesión de audio y, si
   está habilitada, la captura de video; incluye la preparación, sin automatizar la salida.
2. Revisar la cámara y pulsar **Salimos** al salir. Se agrega una marca con hora del servidor.
3. **Pausar** detiene ambos capturadores. **Reanudar** abre una nueva conexión y conserva el hueco.
4. Al regresar, **Regresamos** agrega la marca y cierra ambos capturadores y los archivos.
5. En **Video y observaciones**, recorrer las partes o abrir **Ver qué pasó** desde un episodio.
   Activa **Escuchar clips USB** para alinear aproximadamente los clips disponibles con el video.
6. **Agregar observación** permite usar el momento del video, introducir segundos desde el inicio,
   o dejar el campo vacío para marcar ahora durante una sesión activa. Un momento guardado sigue
   siendo una observación humana, no una detección automática. Puede eliminarse.
7. En Historial, **Comparar últimas prácticas** muestra hasta cinco prácticas terminadas,
   duración entre salida/regreso, primera vocalización desde inicio, ubicación y número de
   observaciones. La ausencia de detección no se presenta como calma ni recomienda duraciones.
8. **Descargar práctica (ZIP)** entrega JSON, observaciones, MP4 y WAV conservados. Cada video
   es una parte; el JSON relaciona tiempos e IDs. No se exporta la contraseña del puente.

Los MP4 no contienen audio de la cámara. El audio USB sólo conserva episodios: fuera de
ellos no hay audio retrospectivo y la interfaz lo indica. Los clips previos a 0.2.0 no tienen
hora de inicio precisa y se escuchan por separado. No se inventa una sincronización histórica.

## Grabación, sincronización y límites

- FFmpeg consume una única conexión RTSP/TCP y copia H.264 a partes MP4 de unos 10 segundos,
  según fotogramas clave, y a HLS transitorio para Safari / HLS.js 1.6.13 autoalojado.
- No hay transcodificación de video ni inferencia visual. El audio USB tiene su propio proceso.
- El video usa una estimación basada en recepción y timestamps de medios. La latencia anterior
  al servidor no está medida y puede variar. El reproductor muestra cuánto queda detrás del
  último segmento disponible, no la latencia total de la cámara.
- Corrección configurable −60 a +60 segundos: si el video representa una acción 3 segundos
  después que el audio, probar −3. Sólo afecta conexiones/grabaciones futuras y cada conexión
  conserva la corrección usada. Comparar un gesto visible y audible cotidiano, lejos de Nua,
  para medirla; no provocar vocalizaciones para calibrar.
- Cada reconexión crea un tramo nuevo. Se muestran huecos, se pausa el salto automático cuando
  hay un intervalo ausente y se descarta la imagen en vivo al caducar la señal del servidor.
  La última parte abierta aparece pendiente hasta cerrarse; no cuenta como video conservado.
- Inactividad de progreso >8 s fuerza reconexión, con 2 s entre intentos. Un corte breve dentro
  de un tramo puede tener sincronización imprecisa: no usar los tiempos como medición exacta.
- Retención independiente: 7 días / 2048 MB por defecto (configurable). Se eliminan las partes
  más antiguas. El límite puede sobrepasarse temporalmente por partes abiertas y HLS.
  Con menos de 256 MiB libres se detiene el video; el audio tiene su propio umbral de 128 MiB.
- «Conservar» de un episodio protege sólo audio. Para preservar video, descargar ZIP. Las marcas
  e intervalos permanecen aunque venza la retención. Borrar la sesión elimina todo su video.
- Tras reinicio, recuperar sólo partes MP4 finalizadas; la sesión no se reanuda automáticamente.
- La interfaz sigue funcionando sin cámara configurada. El detector YAMNet debe estar listo
  para comenzar una sesión, igual que antes. La cámara no sustituye al micrófono.

## Verificación pendiente con hardware

Probar 30–60 minutos en la Pi con audio USB y Wyze reales, medir CPU/RAM/temperatura, latencia,
calidad, comportamiento con pantalla bloqueada y recuperación al interrumpir el puente/Wi-Fi.
La prueba sintética automatizada valida FFmpeg, pausa, reconexión y archivos; no confirma
compatibilidad de autenticación ni estabilidad con firmware 4.52.10.7103.
