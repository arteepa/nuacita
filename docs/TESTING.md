# Pruebas de Nua

## Recorte de clips, 2026-09-16 UTC (validación local)

- 35 pruebas automatizadas pasan (`.venv/bin/python -m pytest -q`), con dos avisos de deprecación previos del cliente de pruebas. Los casos nuevos verifican fondo de distintas intensidades, un sonido suave anterior a otro fuerte, cola suave, pausas internas, silencio completo, audio continuo y límites de segmentos. La API comprueba clips existentes al reabrir la aplicación, original idéntico byte a byte, historial intacto, HTTP Range, caché concurrente, falta de disco/escritura, calibración sin recorte, retención de ambas versiones y borrado.
- Navegador local: un clip sintético de 12 s se sirve recortado a 0.9 s. **Escuchar con contexto** carga los 12 s y **Escuchar recorte** vuelve a 0.9 s; ambas transiciones quedan en pausa. Descargas de ambas versiones verificadas. Interfaz revisada a 390 × 844 y 1280 × 900, sin desbordamiento; `node --check` y detector de interfaz sin hallazgos.
- Validación numérica de cinco clips existentes, leídos del Pi sin modificar el servidor: 14.87 → 8.42 s, 14.87 → 12.73 s, 13.90 → 6.78 s, 11.95 → 9.34 s y 24.62 → 19.54 s. Copias y resultados locales en `artifacts/trim-validation/`, excluido del repositorio. Esto verifica reducción y preservación de muestras dentro del recorte; no sustituye la escucha de Nua ni demuestra que todos los sonidos suaves se conserven en cualquier entorno.
- La muestra pública de perro ESC-50 con 5 s de silencio añadidos a cada extremo pasa de 15 s a 0.94 s. Dos clips de una vista de prueba previa permanecen intactos cuando no hay contraste suficiente. Análisis de 61 s medido en la Mac: alrededor de 1.3 ms por ejecución; no es una medición en ARM64.
- Despliegue ARM64 verificado el 2026-09-17: contenedor saludable, modelo listo y datos persistentes. Un clip existente respondió con HTTP Range en ambas variantes; el recorte servido midió 589,484 bytes y el original 600,840 bytes. Sigue pendiente comprobar auditivamente el resultado con vocalizaciones reales de Nua, especialmente quejidos. La presencia de ruido variable puede conservar parte del contexto; el original siempre está accesible.

## Evidencia inicial, 2026-09-14 UTC

- Plataforma verificada por SSH: Raspberry Pi 4 ARM64, 7819 MiB RAM, Debian 13/Trixie, Docker 29.8.0 y Compose 5.5.1.
- Captura USB conectada: Audio-Technica/Clip-on USB microphone iTalk-02, identificador ALSA estable `iTalk02`.
- Modelo real cargado en el contenedor: YAMNet MediaPipe float32 v1 + TFLite runtime 2.14.0 / Python 3.11, con delegate XNNPACK CPU.
- Una prueba pública de perro de 5 s produjo un episodio etiquetado bark, puntuación 0.73828125; tres pruebas de 5 s (reloj, lluvia y llanto de bebé) produjeron cero episodios de vocalización canina. El resultado no identifica a Nua ni cuantifica la precisión del detector.
- Tiempo observado de inferencia en el último bloque: 12 ms por ventana de 0.975 s. Es una medición puntual; no una garantía de latencia del aviso ni una prueba de carga prolongada.
- Lectura térmica durante las pruebas: aproximadamente 38–41 °C.
- La prueba incorporada de silencio digital se ejecuta con el modelo real y genera una sesión WAV etiquetada como prueba.

## Muestras públicas

ESC-50 de Karol J. Piczak: https://github.com/karolpiczak/ESC-50 . Los cuatro archivos elegidos pertenecen al subconjunto ESC-10, que el repositorio distribuye bajo CC BY. Conservar atribución al reutilizar las muestras; el dataset completo tiene condiciones diferentes. Consultar README y metadatos originales.

| Categoría | Archivo ESC-50 | Source Freesound |
|---|---|---|
| dog | 1-100032-A-0.wav | 100032 |
| clock_tick | 1-21934-A-38.wav | 21934 |
| rain | 1-17367-A-10.wav | 17367 |
| crying_baby | 1-187207-A-20.wav | 187207 |

Los archivos descargados para pruebas viven en `artifacts/`, excluido del repositorio y de la imagen. Los clips y registros de estas sesiones quedan identificados como pruebas técnicas; las revisiones no los confirman como Nua. `scripts/smoke.py` importa esos archivos mediante la API real y comprueba resumen, reproducción y revisión. No reproduce sonidos por el altavoz de la casa.

## Pruebas automatizadas

Entrenamiento (2026-09-18): 45 pruebas de Python pasan, incluidas media por sesión, salidas sin ladrido, correcciones, aullidos anteriores, exclusión de huecos/pausas/cambios/interrupciones e identidad incierta anterior, arranque subsegundo, vocalización inmediata, objetivo persistido, alerta tras silencio, permiso de notificaciones, ausencia de agrupación durante prácticas y cancelación tras regresar. Dos advertencias preexistentes de deprecación de Starlette/AnyIO.

Navegador Chrome local con datos sintéticos aislados: verificados 390 × 844 y 1280 × 900, ausencia de desbordamiento a 320 px, promedio/sugerencia, inicio, vencimiento del contador, recuperación al recargar, alerta tras vocalización en distintas pestañas, controles deshabilitados sin conexión, regreso e historial. Capturas en `.impeccable/review/`. No se enviaron notificaciones reales ni se activó el micrófono físico. Sigue pendiente comprobar esta nueva alerta de entrenamiento en un iPhone real y con el detector de la Raspberry. El contador no envía Push al vencer; la pantalla lo explica.

Ejecutar `.venv/bin/python -m pytest -q`. Incluyen cobertura sin doble conteo, separación de huecos y pausas, recuperación de sesión interrumpida, primer evento y contexto de clips, división de episodios largos, falta de espacio, resampling WAV estéreo, reproducción/revisión/exportación/borrado, archivo inválido, CSRF, selección de ajustes, invalidación de calibración, retención, suscripciones Web Push, enlace al episodio y notificaciones vencidas. El detector determinista de estas pruebas sólo existe dentro de tests.

La prueba con timestamps UTC grandes evita que errores submicrosegundo de coma flotante se conviertan en huecos de captura. Se encontró y corrigió durante la primera prueba en ARM64.

## Verificación inicial del micrófono, 2026-09-14

- El kernel registró el iTalk-02 como dispositivo USB Audio y creó `pcmC3D0c`.
- ALSA dentro del contenedor enumeró `plughw:CARD=iTalk02,DEV=0` y una captura directa de 2 s a mono/16 kHz produjo 32,000 muestras, con RMS observado de -38.5 dBFS y pico de -27.9 dBFS. La medición sólo confirma señal de entrada en ese momento; no calibra alcance ni sensibilidad.
- Docker oculta `/proc/asound` por defecto. La enumeración de la aplicación se cambió para usar los nodos de captura de `/dev/snd` y los identificadores de `/sys/class/sound`, que sí están disponibles dentro del contenedor.
- Tras desplegar la corrección, `/api/devices` mostró `iTalk-02` y la selección automática persistió `plughw:CARD=iTalk02,DEV=0`. La prueba integrada de calibración terminó en 20.4 s, analizó 19.5 s, guardó un clip de 19.5 s y registró cero bloques descartados, 0 % de saturación y RMS final de -39.2 dBFS. No hubo vocalizaciones detectadas; ese resultado no demuestra calma ni valida todavía la sensibilidad para Nua.
- Una segunda calibración de 20.5 s conservó un clip audible que el usuario confirmó como claro; llegó a -24.1 dBFS sin saturación ni bloques descartados. Los ladridos humanos simulados no superaron el umbral del detector, por lo que aún hace falta probar vocalizaciones reales.
- Al desconectar el USB durante una sesión, ALSA informó `No such device`, la app mostró el reintento y recuperó la captura automáticamente tras reconectarlo. El hueco de 14.9 s quedó como desconocido y no como silencio; después continuó sin bloques descartados.
- Una sesión continua de 31 min 19 s alcanzó 99.95 % de cobertura, con 1.03 s desconocidos, cero errores, cero bloques descartados y 0 % de saturación. Al finalizar, la Raspberry estaba a 42.4 °C y el contenedor usaba aproximadamente 52 MiB de su límite de 768 MiB.
- Reiniciar sólo el contenedor durante una sesión cerró ésta con `service_stopped`, conservó historial y ajustes, no reactivó la grabación y volvió a estado saludable con el iTalk-02 disponible. Tailscale Serve continuó respondiendo en la misma dirección.
- Un reinicio controlado de la Raspberry produjo un identificador de arranque nuevo. Docker, containerd, Tailscale, Tailscale Serve y Nuacita regresaron automáticamente; el historial y la selección `plughw:CARD=iTalk02,DEV=0` persistieron y no se inició ninguna grabación. Una calibración posterior guardó 20.475 s mono/16 kHz con RMS global de -34.6 dBFS y 327,359 muestras no nulas, sin saturación, bloques descartados ni errores de captura.

## Pruebas pendientes con el micrófono

1. Comparar dos o tres posiciones razonables de la habitación con ventilador/aire acondicionado en su uso normal. No provocar malestar a Nua ni reproducir sonidos que la alteren.
2. Revisar grabaciones con y sin alertas de sesiones diferentes. Medir falsos avisos por hora, omisiones y demora. No calibrar y evaluar sobre los mismos ejemplos.
3. Probar acceso desde iPhone por datos móviles, con Wi-Fi desactivado y Tailscale conectado.
4. Confirmado el 2026-09-15: instalar Nua desde su dirección HTTPS en la pantalla de inicio del iPhone, activar Web Push y recibir un aviso de prueba. Falta comprobar la caducidad tras pérdida de internet.

La recepción real de un aviso de prueba quedó confirmada por el usuario y el servidor registra una suscripción activa. No se han comprobado todavía los avisos automáticos ni la sensibilidad con vocalizaciones reales de Nua.

## Verificación restante de Web Push

Comprobar la sección **Ajustes → Avisos al iPhone** en estos estados, sin confundir mensajes de interfaz con recepción real:

1. Desde HTTP, debe explicar que la activación requiere la dirección HTTPS privada y no ofrecer **Activar**.
2. En Safari del iPhone por HTTPS, antes de instalar, debe indicar **Añadir a pantalla de inicio** y no pedir permiso todavía.
3. En una instalación sin las API de Web Push, debe mostrar el requisito de iOS 16.4 o posterior. Con el permiso denegado, debe remitir a **Ajustes del iPhone → Notificaciones → Nua**.
4. En la PWA compatible y aún no suscrita, debe ofrecer **Activar en este iPhone**. Tras conceder permiso, debe mostrar el dispositivo como suscrito, el total registrado y las acciones **Enviar aviso de prueba** y **Desactivar en este iPhone**.
5. La entrega real de la prueba ya está confirmada. Falta generar un episodio elegible, comprobar que tocar el aviso abre esa sesión y episodio en Historial, y verificar caducidad, resumen de ausencia tras 30 minutos y estado aceptado/parcial/fallido en la bitácora.
6. Desactivar el dispositivo y confirmar que deja de contar como suscripción activa y de recibir pruebas. Repetir activación y baja en un segundo iPhone para verificar independencia por dispositivo.

## Verificación adicional de despliegue

- 20 minutos de silencio digital WAV procesados offline en 27.13 s, incluidos carga, conversión y consultas HTTP: 1200 s analizados, cero huecos y cero bloques descartados. No equivale a 20 minutos de captura USB.
- Memoria observada durante esa prueba: aproximadamente 49 MiB de 768 MiB asignados; temperatura posterior 43.3 °C.
- Servicio saludable, UID 10001, filesystem de contenedor de sólo lectura y restart unless-stopped comprobados por Docker.
- Se recreó el contenedor durante una actualización y persistieron las sesiones y el clip público previamente guardados. No se reinició la Raspberry.
- 18 pruebas automatizadas pasan en la Mac con las mismas versiones de FastAPI/Starlette usadas en el contenedor; dos advertencias de deprecación del cliente de tests, sin fallos.

## Interfaz y borradores

Se revisaron portada y detalle en escritorio y a 390 × 844 px, incluyendo reproducción visible, corrección, notas y estados. La revisión independiente encontró y cerró un fallo de pérdida de borradores al terminar/refrescar sesiones. Prueba real en navegador: escribir nota sin guardar en una calibración, terminarla y comprobar texto intacto + «Sin guardar»; después cambiar entre sesiones con una revisión pendiente y comprobar su conservación. Se guardaron los textos de prueba para no dejar borradores pendientes en el navegador.

Los borradores viven sólo en memoria de la página. Las actualizaciones de datos y cambios de sesión los conservan. Recargar o cerrar muestra el aviso del navegador; para persistir hay que pulsar Guardar. La revisión fue limitada a las capturas y código inspeccionados, no una auditoría de VoiceOver ni de captura USB.

## Edición directa, 2026-09-21 UTC

Codex CLI 0.155.1 y tmux 3.5a instalados como herramientas del host; repositorio Git en `codex/piserver-direct` con historial previo conservado. Código `app/` montado de sólo lectura, contenedor recreado sin reconstruir la imagen ni reiniciar el host. 46 pruebas pasan en un contenedor temporal sin datos, secretos ni audio reales; dos avisos de deprecación previos. Las guardas del comando de aplicación bloquean una sesión activa y una iniciada durante la preparación.

Salud Docker `healthy`, modelo listo y HTTP 200 para portada, `/healthz`, `/api/training` y archivos estáticos. Acceso HTTPS privado verificado desde Mac. Todas las filas de todas las tablas SQLite coinciden con la copia previa; clips y clave VAPID conservados. La copia consistente inicial quedó en Pi y Mac con el mismo SHA256 e integridad `ok`. No se inició captura ni se enviaron notificaciones. Ver `docs/DIRECT_EDIT.md` para operación y recuperación.

## Avisos de ausencia, 2026-09-24

47 pruebas en el contenedor aislado: primer aviso, espera de 30 minutos basada en el envío aceptado, nueva detección como condición para avisar otra vez, porcentaje del audio analizado, aviso de audio incompleto y política independiente para entrenamientos. JavaScript pasa la revisión sintáctica. Servicio saludable y modelo listo tras aplicar; HTTPS privado responde 200. No se enviaron avisos reales ni se grabó audio durante la verificación.

## Progresión de entrenamiento, 2026-09-24

52 pruebas pasan en `./scripts/test_on_pi.sh`, incluidas progresión tras dos prácticas tranquilas, bloqueo por sonido sin revisar o retorno temprano, reducción por inquietud, corrección de respuesta y validación del endpoint. JavaScript pasó `node --check`. La vista se comprobó en navegador de escritorio y tamaño de iPhone; selección de Fácil y Repetir, Siguiente paso bloqueado. No se inició una práctica real ni se probó la progresión con observaciones nuevas de Nua.
