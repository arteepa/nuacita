---
version: 1
slug: "app-static-index-html"
primary_target: "app/static/index.html"
related_targets: ["app/static/style.css","app/static/app.js","app/static/service-worker.js","app/static/manifest.webmanifest"]
---

# Interfaz móvil de Nua

Modo: Operate. Alcance: Ahora, Entrenamiento, Historial, Ajustes y Probar audio. Web Push es una extensión local de Ajustes, no una pantalla nueva.

Pablo consulta principalmente el estado actual y el historial de ausencias desde el teléfono. Pedido explícito: mínimo texto, mínimo número de elementos, menos espacio desperdiciado.

La cabecera muestra un único estado operativo discreto en el lugar del antiguo indicador de conexión; la tarjeta de Ahora concentra Salimos/Regresamos y conserva explicaciones sólo para sesiones o condiciones degradadas. Ahora conserva la tarjeta «Última ausencia» debajo de los controles y muestra el historial de ausencias a continuación. La tarjeta reutiliza la cobertura y el resumen del detalle, sin mostrar pendientes de catalogar. Cada fila abre su detalle, con regreso explícito a las ausencias en móvil y escritorio. Los sonidos pendientes de catalogar de la sesión activa o la última ausencia real viven en Ajustes → Calibración, un desplegable cerrado por defecto. Al guardar una clasificación, el sonido sale de los pendientes y permanece disponible en el detalle de la ausencia; guardar como «Sin revisar» lo conserva en Calibración. Probar audio continúa como vista secundaria de Ajustes. Los enlaces directos a sesiones y episodios se conservan.

Dirección: control de bolsillo con fondo verde-negro, superficies carbón verdosas, tipografía del sistema, un acento verde menta y navegación inferior de tres destinos: Ahora, Entrenamiento y Ajustes. Los resúmenes, notas, revisiones y opciones técnicas se expanden a petición. Los errores y la falta de información siguen visibles; los borradores y el audio se conservan durante el refresco.

En **Avisos al iPhone**, el estado del dispositivo precede a las acciones. La sección distingue conexión HTTP, PWA aún no instalada, navegador no compatible, permiso denegado, dispositivo no suscrito y dispositivo suscrito; en cada estado muestra sólo el paso siguiente posible. La instalación, activación, prueba y baja permanecen dentro del desplegable de Ajustes y cada iPhone se suscribe por separado. La frecuencia permite agrupar avisos durante un intervalo configurable o avisar por cada episodio.

Entrenamiento es una vista propia, en el mismo modo Operate y sistema visual existente; se conserva junto al historial de Ahora. Su panel presenta promedio hasta el primer ladrido, número de sesiones y primeros ladridos confirmados, con indicación provisional cuando hay revisiones pendientes. La propuesta de regreso precede al primer sonido histórico más temprano; sólo puede acortarse mediante **Acortar esta práctica**. La referencia y el objetivo se fijan al pulsar **Salimos**. Sin referencia se propone como máximo 10 segundos; una vocalización inmediata orienta a practicar los preparativos sin salir. Las salidas sin ladridos no se cuentan como cero ni aumentan el objetivo automáticamente.

Durante la práctica, un contador basado en el tiempo de reloj desde el inicio acompaña **Regresamos**. La pérdida de conexión muestra **Tiempo sin actualizar** y pide comprobar a Nua; la falta de análisis no se interpreta como calma. Una alerta global persistente sigue visible al cambiar de destino: ante vocalizaciones pide regresar con calma, al alcanzar el objetivo indica que es momento de volver y ante audio no confirmado pide comprobar a Nua. Las vocalizaciones tienen prioridad. El enlace **Ver entrenamiento** devuelve al panel; finalizar la práctica elimina la alerta.

El contador de regreso es sólo de pantalla y no genera una notificación por tiempo. Los avisos de vocalización al iPhone requieren avisos activados, calibración y suscripción; durante entrenamiento omiten el intervalo de agrupación y los envíos pendientes se cancelan al terminar. Los desplegables **Cómo elegimos el tiempo** y **Cómo aumentar su tolerancia** contienen la explicación y orientación; una ayuda visible recuerda que el promedio no es un tiempo seguro. La última práctica enlaza al detalle de Historial para revisar y anotar observaciones.

La revisión final de esta extensión dio disposición **ship**, sin correcciones materiales de interfaz; este registro completa el traspaso documental. Capturas de revisión: `.impeccable/review/mobile.png`, `.impeccable/review/desktop.png` y `.impeccable/review/training-alert-mobile.png`. Estas capturas documentan la UI y no validan el detector ni la recepción de avisos automáticos con vocalizaciones reales.

Construcción directa en HTML/CSS/JavaScript, sin comp raster. Revisión con datos sintéticos aislados del servidor y comprobación del estado real local sin modelo de inferencia. No se ha solicitado despliegue.


Reacomodo del 2026-09-20: portada y Calibración revisadas visualmente con datos sintéticos a 390 y 1280 px; comprobación de desbordamiento a 320, 700 y 1280 px. Navegación, enlaces directos, regreso, borradores, clasificación, sesión activa/finalizada y estados vacíos verificados en navegador. 45 pruebas Python pasan. Capturas en `artifacts/layout-home-mobile.png`, `artifacts/layout-home-desktop.png` y `artifacts/layout-calibration-mobile.png`. Detector en modo degradado, con avisos de tamaños tipográficos preexistentes; no se cambiaron fuentes ni colores. Cambios locales, sin despliegue.
