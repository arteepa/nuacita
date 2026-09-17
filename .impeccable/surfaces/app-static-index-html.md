---
version: 1
slug: "app-static-index-html"
primary_target: "app/static/index.html"
related_targets: ["app/static/style.css","app/static/app.js","app/static/service-worker.js","app/static/manifest.webmanifest"]
---

# Interfaz móvil de Nua

Modo: Operate. Alcance: Ahora, Historial, Ajustes y Probar audio. Web Push es una extensión local de Ajustes, no una pantalla nueva.

Pablo consulta principalmente el estado actual y los últimos sonidos desde el teléfono. Pedido explícito: mínimo texto, mínimo número de elementos, menos espacio desperdiciado.

La cabecera muestra un único estado operativo discreto en el lugar del antiguo indicador de conexión; la tarjeta de Ahora concentra Salimos/Regresamos y conserva explicaciones sólo para sesiones o condiciones degradadas. Ahora también muestra los sonidos pendientes de catalogar de la sesión activa o la última ausencia real. Al guardar una clasificación, el sonido se archiva y permanece disponible en Historial; guardar como «Sin revisar» lo conserva en Ahora. Historial separa lista y detalle en móvil; en escritorio permite ver ambos. Probar audio es una vista secundaria de Ajustes y las pruebas se identifican en el historial.

Dirección: control de bolsillo con fondo verde-negro, superficies carbón verdosas, tipografía del sistema, un acento verde menta y navegación inferior de tres destinos. Los resúmenes, notas, revisiones y opciones técnicas se expanden a petición. Los errores y la falta de información siguen visibles; los borradores y el audio se conservan durante el refresco.

En **Avisos al iPhone**, el estado del dispositivo precede a las acciones. La sección distingue conexión HTTP, PWA aún no instalada, navegador no compatible, permiso denegado, dispositivo no suscrito y dispositivo suscrito; en cada estado muestra sólo el paso siguiente posible. La instalación, activación, prueba y baja permanecen dentro del desplegable de Ajustes y cada iPhone se suscribe por separado.

Construcción directa en HTML/CSS/JavaScript, sin comp raster. Revisión con datos sintéticos aislados del servidor y comprobación del estado real local sin modelo de inferencia. No se ha solicitado despliegue.
