# Pruebas de Nua

## Evidencia inicial, 2026-09-14 UTC

- Plataforma verificada por SSH: Raspberry Pi 4 ARM64, 7819 MiB RAM, Debian 13/Trixie, Docker 29.8.0 y Compose 5.5.1.
- Capturas de entrada disponibles: ninguna. No se ha probado el Manricle físicamente.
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

Ejecutar `.venv/bin/python -m pytest -q`. Incluyen cobertura sin doble conteo, separación de huecos y pausas, recuperación de sesión interrumpida, primer evento y contexto de clips, división de episodios largos, falta de espacio, resampling WAV estéreo, reproducción/revisión/exportación/borrado, archivo inválido, CSRF, selección de ajustes, invalidación de calibración, retención y notificaciones vencidas. El detector determinista de estas pruebas sólo existe dentro de tests.

La prueba con timestamps UTC grandes evita que errores submicrosegundo de coma flotante se conviertan en huecos de captura. Se encontró y corrigió durante la primera prueba en ARM64.

## Al conectar el micrófono

1. En Probar audio, buscar el dispositivo y grabar 20 s. Verificar que haya un clip reproducible, volumen suficiente y poca saturación.
2. Comparar dos o tres posiciones razonables de la habitación con ventilador/aire acondicionado en su uso normal. No provocar malestar a Nua ni reproducir sonidos que la alteren.
3. Mantener una sesión de 30–60 min. Revisar temperatura, cola de análisis, bloques perdidos y cobertura.
4. Desconectar y reconectar el USB durante una prueba: debe pasar a sin información, recuperar captura y mantener el intervalo desconocido.
5. Reiniciar sólo el contenedor durante una prueba: la sesión debe cerrarse, mantener registros y no reactivar la grabación hasta iniciar otra.
6. Revisar grabaciones con y sin alertas de sesiones diferentes. Medir falsos avisos por hora, omisiones y demora. No calibrar y evaluar sobre los mismos ejemplos.
7. Probar acceso desde iPhone por datos móviles y Tailscale. Cuando se configure el proveedor, comprobar aviso con pantalla bloqueada y caducidad tras pérdida de internet.

No se ha comprobado recuperación tras reinicio completo de la Pi, recepción real de notificaciones ni captura USB estable. No hay hardware de audio conectado y no se fabrican resultados de esa etapa.

## Verificación adicional de despliegue

- 20 minutos de silencio digital WAV procesados offline en 27.13 s, incluidos carga, conversión y consultas HTTP: 1200 s analizados, cero huecos y cero bloques descartados. No equivale a 20 minutos de captura USB.
- Memoria observada durante esa prueba: aproximadamente 49 MiB de 768 MiB asignados; temperatura posterior 43.3 °C.
- Servicio saludable, UID 10001, filesystem de contenedor de sólo lectura y restart unless-stopped comprobados por Docker.
- Se recreó el contenedor durante una actualización y persistieron las sesiones y el clip público previamente guardados. No se reinició la Raspberry.
- 15 pruebas automatizadas pasan en la Mac con las mismas versiones de FastAPI/Starlette usadas en el contenedor; dos advertencias de deprecación del cliente de tests, sin fallos.

## Interfaz y borradores

Se revisaron portada y detalle en escritorio y a 390 × 844 px, incluyendo reproducción visible, corrección, notas y estados. La revisión independiente encontró y cerró un fallo de pérdida de borradores al terminar/refrescar sesiones. Prueba real en navegador: escribir nota sin guardar en una calibración, terminarla y comprobar texto intacto + «Sin guardar»; después cambiar entre sesiones con una revisión pendiente y comprobar su conservación. Se guardaron los textos de prueba para no dejar borradores pendientes en el navegador.

Los borradores viven sólo en memoria de la página. Las actualizaciones de datos y cambios de sesión los conservan. Recargar o cerrar muestra el aviso del navegador; para persistir hay que pulsar Guardar. La revisión fue limitada a las capturas y código inspeccionados, no una auditoría de VoiceOver ni de captura USB.


## Ampliación de cámara y prácticas · 2026-09-14

Pruebas en `tests/test_video.py`: credenciales fuera de API/exportaciones, permisos del secreto,
observaciones fuera de rango, ZIP con medios, borrado, huecos/retención, marcas de salida y
regreso, timestamps de clips USB con contexto y cortes, recuperación de MP4 incompleto.
La prueba de integración usa FFmpeg real y un patrón sintético H.264: valida HLS en vivo,
cierre de una práctica menor de 10 segundos, pausa, reanudación y dos tramos independientes.
No contacta a Wyze ni graba un micrófono real. Suite previa de audio conservada.

Resultado local: **25 pruebas pasan**, con dos advertencias de deprecación del cliente de
tests. También se comprueba que un puente inaccesible no cierra la sesión de audio ni impide
guardar sus episodios y que la ruta HLS sólo sirve archivos permitidos del tramo vigente.
Se verificaron en navegador reproducción HLS, preparación, salida, pausa, reanudación,
regreso, salto desde episodio a video, huecos y guardado de una observación. La revisión
independiente de capturas móvil/escritorio y código terminó con disposición `ship` para
esta ampliación; no sustituye las pruebas con hardware.

Vista aislada con datos sintéticos en `artifacts/camera_preview.py` (fuera del producto) para
revisión móvil/escritorio y flujos. La compatibilidad con firmware 4.52.10.7103, autenticación
de Wyze y prueba de estabilidad de 30–60 min en Pi siguen pendientes. Esta ampliación no se
ha desplegado al servidor.
