# Nua · Plan del MVP de monitoreo por audio

> Nota de estado (2026-09-27): este es el plan original de audio. La fase 1 de cámara en vivo ya está implementada; ver `docs/CAMERA.md`. Las demás ideas de cámara son posibles pendientes sin definición.

Documento de arranque para un proyecto nuevo de Codex. Fecha: 14 de septiembre de 2026.

## 1. Objetivo y decisiones

Construir una aplicación personal que monitoree vocalizaciones durante las ausencias de Pablo y su esposa, usando una Raspberry Pi 4 y un micrófono USB. Consultar eventos, escuchar clips, recibir avisos en iPhone y revisar un resumen al regresar. Apoyar el entrenamiento de separación de Nua y reducir la necesidad de mirar continuamente la cámara.

Decisiones confirmadas por el usuario:

- Primera versión exclusivamente de audio. Video queda para una fase posterior.
- Micrófono comprado: Manricle OZRY, Amazon ASIN B085RKKRTF. El usuario informó que llega al día siguiente de su mensaje.
- Plataforma objetivo: Raspberry Pi 4. RAM, sistema instalado, almacenamiento y acceso remoto aún no comprobados.
- Existe una Wyze Cam V4 para observación manual. La primera versión no depende de integrarla.
- Presupuesto contenido y soluciones prácticas. El micrófono se eligió tras buscar opciones cercanas a menos de $200 MXN; no se conoce el precio final pagado.

La aplicación detecta sonidos, no diagnostica ansiedad. No debe declarar que Nua está tranquila sólo porque no escucha vocalizaciones.

## 2. Contexto de Nua

Información aportada en las conversaciones:

- Perra mestiza mediana de tres patas, vive dentro de casa con sus cuidadores.
- Están viviendo temporalmente, aproximadamente mes y medio, en otra ciudad y en una casa prestada de un familiar. No asumir la ciudad actual.
- Tiene antecedentes reportados de malestar al quedarse sola, reactividad a perros/gatos, ladridos a visitas y sensibilidad a acercamientos rápidos. Esto no constituye un diagnóstico veterinario confirmado.
- Puede acceder al patio o salir del encuadre de la cámara. Es capaz de abrir puertas y tirar la basura, según contexto previo.
- Pablo ya utiliza cámara y está practicando salidas graduales.
- En una salida de cinco minutos ladró y aulló. No se conoce el segundo exacto de inicio ni cuánto duraron las vocalizaciones.
- En una salida más breve no ladró, pero permaneció mirando la ventana. Esto no permite confirmar relajación.
- La familia busca métodos positivos, progresivos, sin miedo ni castigo físico.

No convertir el episodio de cinco minutos en un límite universal. Puede cambiar con el entorno, ruidos, compañía, descanso y experiencias recientes.

## 3. Qué significa cada estado

El concepto inicial del usuario era tranquila / ansiosa / sin información. Para audio únicamente, implementar etiquetas observables:

| Estado visible | Condición | Lo que NO demuestra |
| --- | --- | --- |
| Sin vocalizaciones detectadas | Captura y análisis recientes, sin detecciones relevantes | No demuestra calma, presencia, sueño ni seguridad |
| Vocalizaciones detectadas | Evidencia acústica suficiente según reglas calibradas | No demuestra ansiedad ni que el sonido sea de Nua |
| Sin información suficiente | Captura o análisis interrumpidos, datos vencidos o calidad inservible | No debe contabilizarse como silencio |

Separar además el modo de operación: sesión activa, pausado y sin sesión. Pausado no es una falla.

Mostrar el motivo, la hora del último análisis y la salud del micrófono. Si el frontend pierde contacto, debe pasar a datos desactualizados; nunca conservar un estado aparentemente vigente.

Limitaciones explícitas:

- No distinguir automáticamente a Nua de perros vecinos, televisión o grabaciones.
- No identificar caminar, huir, quedarse inmóvil o vigilar mediante ausencia de sonido.
- No inferir salida al patio a partir de silencio. El micrófono puede funcionar perfectamente mientras Nua está fuera de alcance.
- Los puntajes del modelo no son probabilidades clínicas ni porcentajes de ansiedad.
- Los quejidos suaves pueden no captarse; son una capacidad experimental hasta validación.

## 4. Alcance de la primera versión

Incluir:

1. Prueba y selección persistente del micrófono.
2. Inicio y fin manual de una sesión de ausencia.
3. Captura local, clasificación de ladridos y aullidos, y registro de calidad.
4. Agrupación de detecciones en episodios; clips breves reproducibles.
5. Interfaz móvil en español: estado, eventos, resumen y ajustes mínimos.
6. Revisión humana: Nua / otro sonido / incierto, y tipo de vocalización.
7. Notificaciones configurables después de validar el detector.
8. Manejo de desconexiones, reinicio, almacenamiento lleno y fallas de internet.

Excluir por ahora: video automático, identificación individual de perros, entrenamiento de un modelo desde cero, diagnóstico, medicación, reproducción automática de voces/sonidos, premios automáticos, localización, app nativa de App Store y servicios multiusuario comerciales.

## 5. Arquitectura propuesta, revisable

- Raspberry Pi OS de 64 bits y Python, tras comprobar versiones compatibles.
- Captura ALSA, mediante una biblioteca compatible o proceso de captura; usar una única ruta de captura para evitar disputar el dispositivo.
- Clasificador local ligero: evaluar YAMNet y una variante/runtime apto para ARM64. No prometer que un paquete específico de TensorFlow Lite está disponible para cualquier versión de Python.
- Servicio de captura con búfer circular en RAM, cola acotada de análisis y almacenamiento de episodios.
- Backend pequeño con FastAPI, SQLite y frontend sencillo renderizado por servidor; HTMX o JavaScript mínimo si aporta valor. No hace falta SPA para el MVP.
- Actualizaciones de estado mediante polling breve o SSE. El navegador no ejecuta la captura ni la inferencia: siguen funcionando con el iPhone bloqueado.
- Servicio systemd con reinicio automático, logs rotados y configuración fuera del código.
- Adaptador de notificaciones desacoplado. Evaluar proveedor con app de iPhone o Web Push antes de elegir; verificar costos, privacidad, HTTPS, permisos y recepción con pantalla bloqueada.

Frigate fue explorado y dispone de detección acústica local, pero no es requisito para este proyecto sólo de micrófono USB. Un servicio específico puede reducir dependencias y complejidad. No implementar ambos caminos en paralelo.

Procesamiento local por defecto. No se necesita una API generativa para producir resúmenes: calcularlos desde los eventos. Cualquier envío futuro de clips a servicios externos requiere una decisión explícita del usuario.

## 6. Primera tarea: verificar hardware

Antes de desarrollar toda la interfaz:

1. Consultar modelo, RAM, arquitectura, versión del sistema, Python, espacio y condiciones térmicas de la Pi.
2. Conectar el Manricle y ejecutar `lsusb` y `arecord -l`.
3. Identificar tarjeta/dispositivo reales y formatos soportados. No fijar un índice inventado ni asumir que se conservará tras reiniciar.
4. Grabar una muestra corta, escucharla y comprobar nivel, ruido, saturación y canales.
5. Reiniciar y reconectar el USB para validar recuperación.
6. Colocarlo inicialmente cerca de su zona habitual, fuera de su alcance y lejos del ventilador de la Pi y del aire acondicionado. Comparar posiciones reales de la habitación.

El estándar deseable es USB Audio Class (UAC). El Manricle se anuncia USB-A y compatible con audio USB, pero no se confirmó explícitamente Linux/UAC. La prueba pendiente es grabar en Raspberry Pi OS; aparecer en `lsusb` no basta. Si falla, diagnosticar formatos, permisos y dispositivo antes de concluir incompatibilidad.

YAMNet espera audio mono a 16 kHz. Capturar a una frecuencia realmente soportada por el micrófono y convertir correctamente si hace falta. No confundir respuesta de frecuencia anunciada con frecuencia de muestreo.

Se puede empezar antes de recibir el micrófono con una fuente de archivos WAV de prueba; nunca presentar esa simulación como captura real.

## 7. Detección, episodios y calidad

Propuesta inicial para experimentar, no umbrales validados:

- Analizar fragmentos cortos y mantener el orden temporal; respetar el preprocesamiento y las ventanas del modelo elegido.
- Búfer de aproximadamente 5 segundos anteriores y 5 posteriores para clips.
- Agrupar detecciones cercanas, con una separación inicial de unos 3 segundos para cerrar episodio; ajustar con ejemplos reales.
- Si un episodio es largo, dividir archivos con continuidad lógica para no consumir memoria sin límite.
- Usar umbrales diferentes para iniciar y cerrar eventos, y reglas configurables de persistencia. No exigir varias detecciones para todo: se podrían perder ladridos aislados o las primeras señales.
- Una medición de volumen puede ayudar a evaluar calidad, pero no reemplaza la clasificación. Evitar un filtro de volumen que descarte los quejidos antes de analizarlos.
- Registrar saturación, bloques perdidos, retraso del analizador y desconexiones. El silencio digital prolongado merece revisión, pero no demuestra por sí solo una avería.
- Comprobar las clases exactas del modelo. No usar una etiqueta de llanto humano como sustituto automático de quejido canino.

Separar tres duraciones: tiempo analizado, tiempo con detecciones y extensión del episodio incluyendo pausas. Un clip de 30 segundos no equivale a 30 segundos de ladridos. Las ventanas solapadas no deben contarse dos veces.

No mantener una cola creciente que produzca avisos de eventos viejos como si fueran actuales. Si se pierde procesamiento, registrar el intervalo desconocido.

## 8. Interfaz y resumen

Pantalla principal:

- Botones Salimos / Regresamos y opción Pausar.
- Estado observable, última actualización y salud de captura/análisis.
- Lista de episodios con hora, tipo estimado, duración y reproducir clip.
- Marcar falso positivo, confirmar Nua, incierto y anotar contexto.
- Configuración de avisos y prueba de notificación.

Resumen de sesión:

- Duración total y cobertura efectiva del análisis.
- Tiempo sin detecciones, con detecciones y sin información; categorías temporales sin solapamiento.
- Número de episodios; distinguir estimados de revisados.
- Tiempo hasta primera vocalización detectada. Si hubo huecos antes, indicarlo; no afirmar que fue la primera real.
- Episodio más largo y enlaces a clips.
- Notas de cámara: estaba descansando, mirando ventana, había un perro afuera, etc., añadidas por el usuario.

Ejemplo ilustrativo, no datos reales: ausencia de 20 min, 17 min sin vocalizaciones detectadas, 1 min con detecciones y 2 min sin información. No escribir 85% tranquila.

Comparar sesiones similares, mostrando cambios de ubicación, micrófono, modelo y umbrales. No interpretar una mejora de detección como empeoramiento conductual ni la falta de detecciones como curación.

## 9. Notificaciones y acceso remoto

- Frecuencia configurable: agrupar avisos durante N segundos para evitar uno por cada ladrido, o avisar por cada episodio cuando se priorice la alerta temprana.
- Mensajes descriptivos: Posible aullido detectado, con hora y acceso seguro al clip. No Nua está sufriendo como afirmación automática.
- Registrar evento, envío, reintentos y errores por separado. Envío aceptado por proveedor no garantiza lectura o entrega al teléfono.
- Desduplicar por episodio y usar caducidad. Tras recuperar internet, los eventos viejos van al resumen, no como alertas en vivo.
- Si internet falla, seguir capturando localmente. La Pi desconectada no puede avisar de su propia desconexión; para eso se necesita un observador remoto con heartbeat. Sin él, declarar esa limitación.
- Acceso mediante VPN o HTTPS autenticado, según elección posterior. No abrir un puerto público sin protección ni incluir credenciales en el repositorio.

## 10. Datos y privacidad

Modelo mínimo:

| Entidad | Campos principales |
| --- | --- |
| Sesión | id, inicio, fin, modo, notas, ubicación contextual, versión de configuración |
| Episodio | id, sesión, inicio/fin, etiquetas, puntajes, cobertura, clip, versión de modelo |
| Salud/intervalo | inicio/fin, captura disponible, análisis disponible, motivo de pérdida |
| Revisión | episodio o intervalo, autor, Nua/otro/incierto, etiqueta corregida, nota |
| Notificación | episodio, estado de envío, intentos, marcas de tiempo, caducidad |

Guardar timestamps UTC y presentar zona horaria configurable. Usar reloj monotónico para duraciones de captura cuando corresponda.

Grabar sólo en sesiones activas salvo modo explícito de calibración. Retener clips de eventos, no todas las conversaciones del hogar. Retención inicial propuesta: 7 días con límite de disco; preservar clips seleccionados para calibración y permitir borrado/exportación. Definir retención del historial por separado. No subir audio privado a Git.

## 11. Validación y fases de implementación

### Fase A · Captura

Entregar diagnóstico del micrófono, grabación reproducible y manejo de desconexión. Criterio: grabación prolongada estable y recuperación tras reconectar/reiniciar. Duración inicial de ensayo: 30–60 minutos, ampliable si aparece un problema concreto.

### Fase B · Detector offline

Procesar grabaciones conocidas y mostrar eventos. Incluir ladridos/aullidos, quejidos si existen, voz humana, televisión, perros externos, ventilador, tráfico y silencio. Usar grabaciones existentes o capturadas durante la vida normal; no provocar angustia para crear datos.

Separar muestras de calibración de muestras de evaluación, preferiblemente de sesiones distintas. Revisar también intervalos sin alertas para encontrar falsos negativos. Medir precisión, vocalizaciones omitidas, falsos avisos por hora, demora y carga de la Pi. No anunciar exactitud sin una muestra revisada y su tamaño.

### Fase C · Sesiones y web local

Implementar almacenamiento, timeline, reproducción, revisión y resumen determinista. Pruebas relevantes: solapamiento de ventanas, huecos de captura, fin de sesión con episodio abierto, reinicio, disco lleno y resumen sin dobles conteos.

### Fase D · Operación remota

Elegir canal push y acceso seguro. Probar en iPhone con datos móviles y pantalla bloqueada, incluyendo internet interrumpido y alertas caducadas. Medir latencia real antes de usarlo para entrenamiento.

### Fase E · Piloto con Nua

Comparar audio con observación manual de la Wyze durante varias sesiones tolerables. Usar las correcciones para ajustar reglas y documentar limitaciones. Mantener revisión visual durante el entrenamiento: una señal de angustia puede aparecer antes de cualquier sonido.

No comprar acelerador inicialmente. Medir CPU, RAM, temperatura y retraso antes de ampliar hardware. No retrasar la captura real para construir primero una interfaz elaborada.

## 12. Contexto conductual y traducción a producto

Las siguientes son orientaciones de las fuentes consultadas; no un protocolo veterinario individual ni conclusiones producidas por el audio.

**Adaptación al lugar.** VCA recomienda exploración gradual, objetos familiares y una zona de descanso similar a la anterior. También propone idealmente evitar ausencias durante una o dos semanas al mudarse. Es una recomendación general, no una fecha que garantice tolerancia. Para Nua: conservar rutinas y evaluar su respuesta individual. [B1]

**Separaciones graduales.** Practicar ausencias muy breves, incluso de segundos, con la perra relajada; ampliar según respuesta. VCA recomienda video, despedidas/regresos calmados y registro de lo observado. Si hay angustia, aconseja apoyo veterinario y evitar dejarla sola mientras se organiza el abordaje. [B2]

**Señales y límites.** Ladrar o aullar puede acompañar malestar por separación, pero también otros motivos. Pacing, babeo e intentos de escape aportan contexto que el audio no cubre. La evaluación de conducta debe distinguir disparadores y necesidades individuales. Si Nua presenta angustia persistente o intenta lesionarse/escapar, buscar atención veterinaria con experiencia en conducta; un aviso de la app no sustituye esa ayuda. [B3]

**Entrenamiento en casa.** El enfoque previo fue regresar antes de que escale, acortar tras una práctica difícil y evitar castigar vocalizaciones o daños. VCA desaconseja castigos y describe exposiciones graduales a las señales de salida. No convertir en requisitos de la app otras recomendaciones del mismo artículo sobre ignorar demandas, dependencia o distancia física: requieren revisión crítica y no son condiciones para apoyar a Nua. [B4]

Correcciones a simplificaciones de la conversación:

- Mirar la ventana no prueba ansiedad; estar callada no prueba calma.
- No hay una secuencia universal obligatoria de 10, 20, 30 segundos ni un número fijo de prácticas diarias.
- No esperar a que deje de aullar para permitir el regreso si eso prolonga angustia.
- No aumentar automáticamente el tiempo de ausencia según audio silencioso.
- No usar sonidos de prueba junto a Nua si la alteran; evaluar archivos directamente en el software cuando sea posible.

La app debe facilitar observaciones, clips y decisiones humanas. No emitir un semáforo clínico, una puntuación de felicidad o recomendaciones automáticas para dejarla más tiempo.

## 13. Investigación pendiente

Antes de convertir eventos en inferencias de posible ansiedad:

1. Revisar literatura veterinaria y guías actuales sobre problemas relacionados con separación, frustración, vigilancia y respuesta a sonidos externos.
2. Investigar qué aportan frecuencia, duración, agrupación y momento de las vocalizaciones, y qué no permiten concluir.
3. Medir detección de quejidos caninos reales y confusión con voz/ruidos; verificar clases del modelo.
4. Evaluar sensibilidad del micrófono en cama, ventana, puerta y patio, con aire acondicionado funcionando.
5. Estudiar cómo combinar anotaciones visuales humanas con audio sin fabricar certeza causal.
6. Si se cambia casa, ubicación o dispositivo, repetir calibración. No reutilizar umbrales como si fueran universales.

Para cada conclusión nueva: guardar fuente, fecha, evidencia, limitaciones y decisión de producto. Preferir fuentes primarias/veterinarias sobre textos comerciales. No provocar episodios de ansiedad para validar.

## 14. Video futuro

Preparar un campo de origen/modalidad para observaciones, pero no implementar video ahora. A futuro puede aportar presencia, postura, trayectorias y contexto de puerta/ventana. La identidad de Nua y la interpretación emocional seguirán requiriendo validación. Una falla de video no debe borrar evidencia de audio, ni una señal de audio demostrar presencia visual.

## 15. Fuentes y alcance de lo verificado

Fuentes consultadas en esta conversación; las páginas B1, B2, T1 y T2 se revisaron nuevamente el 14 de septiembre de 2026. Revalidar dependencias técnicas antes de instalar.

- **B1 — VCA: Moving with Your Dog.** Adaptación, objetos familiares y ausencias en una casa nueva. https://vcahospitals.com/know-your-pet/moving-with-your-dog
- **B2 — VCA: Preventing Separation Distress During and After the COVID-19 Pandemic.** Separaciones graduales, observación por cámara y apoyo profesional. https://vcahospitals.com/know-your-pet/preventing-separation-distress-during-and-after-the-covid-19-pandemic
- **B3 — VCA: Separation Anxiety in Dogs, synopsis.** Evaluación de disparadores, cámara y tratamiento individualizado. https://vcahospitals.com/know-your-pet/dog-behavior-problems---separation-anxiety-in-dogs---synopsis
- **B4 — VCA: Separation Anxiety in Dogs.** Castigo, señales de salida y exposiciones graduales. No adoptar sin revisión todos los consejos de este artículo. https://vcahospitals.com/know-your-pet/separation-anxiety-in-dogs
- **T1 — TensorFlow: Sound classification with YAMNet.** Modelo de 521 clases y entrada mono a 16 kHz. No valida ansiedad ni rendimiento específico en esta Pi. https://www.tensorflow.org/hub/tutorials/yamnet
- **T2 — Frigate: Audio Detectors.** Detección local en CPU, eventos y clases como bark/howl. No confirma que nuestro micrófono o detector tengan la misma precisión. https://docs.frigate.video/configuration/audio_detectors/
- **T3 — Amazon: Manricle OZRY, B085RKKRTF.** Ficha comercial USB-A/omnidireccional consultada anteriormente; compatibilidad Linux no confirmada. https://www.amazon.com.mx/dp/B085RKKRTF
- **T4 — OpenWrt: USB audio support.** Contexto de USB Audio Class y controlador Linux genérico. https://openwrt.org/docs/guide-user/hardware/audio/usb.audio
- **T5 — Frigate: Notifications.** Referencia sobre HTTPS e instalación en pantalla de inicio para notificaciones iOS; verificar solución concreta al implementarla. https://docs.frigate.video/configuration/notifications/

## 16. Instrucción de arranque para Codex

Leer este documento y el repositorio disponible. Identificar qué decisiones están confirmadas y cuáles son propuestas. Empezar por hardware/captura y una fuente WAV para desarrollo offline si el micrófono aún no está disponible. Implementar incrementalmente con pruebas del flujo real y documentar comandos de instalación reproducibles para la Pi identificada. No asumir acceso SSH, RAM, versiones ni credenciales. No fabricar resultados de hardware sin ejecutarlos en el equipo. No integrar video ni añadir una interpretación clínica en esta fase. Mantener el proyecto útil para Nua, pequeño y fácil de operar desde el iPhone.
