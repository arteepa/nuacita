---
version: 1
slug: "camera-practices"
primary_target: "app/static/camera.js"
related_targets: ["app/static/index.html", "app/static/app.js", "app/static/style.css"]
---

# Cámara y revisión de prácticas

## Overview

Extensión local de la interfaz Operate de Nua: control de bolsillo para preparar una práctica, marcar la salida y el regreso, consultar la cámara y revisar lo observado. Hereda la implementación actual de fondo verde oscuro, superficies tonales, tipografía del sistema y acento verde. No establece una identidad nueva ni modifica tokens globales.

Este documento registra el comportamiento construido. `DESIGN.md`, `.impeccable/design.json` y el brief anterior se conservan; sus referencias preexistentes a un tema claro quedan fuera de esta extensión.

## Colors

La cámara, los formularios y la revisión reutilizan las variables de `app/static/style.css`: fondo `--paper`, controles `--white`, texto `--ink`, aclaraciones `--muted`, acciones `--forest` y separadores `--line`. Los errores y las acciones de eliminación usan los tratamientos existentes. Los estados se expresan también en texto.

## Typography

Se conserva la pila del sistema y la escala compacta existente. Los títulos de sección usan la jerarquía secundaria; las advertencias de tiempo y cobertura usan texto auxiliar. La posición de reproducción utiliza cifras tabulares. No se añade tipografía de marca.

## Layout

La cámara en vivo aparece en Ahora, antes del detalle de sesión. La revisión de video se inserta dentro del detalle, antes de los episodios de audio; no se monta para archivos WAV ni muestras de calibración. La comparación aparece como desplegable en Historial y la configuración como grupo «Cámara Wyze» en Ajustes.

Los reproductores ocupan el ancho disponible, con proporción 16:9, esquinas de 10 px y márgenes verticales de 12 px. Las secciones de cámara y revisión añaden 24 px superiores. Encabezados, controles de reproducción y botones de configuración permiten envolver elementos. Las notas largas rompen líneas; el listado de huecos tiene desplazamiento vertical a partir de 180 px. La tabla comparativa tiene desplazamiento horizontal propio y columnas de al menos 100 px.

Se hereda el contenedor de 760 px con 20 px laterales. Por debajo de 700 px, la navegación queda abajo y Historial alterna lista y detalle. Desde 700 px, Ahora y Ajustes se limitan a 540 px; Historial muestra lista y detalle en columnas. Los campos de configuración pasan de una a dos columnas. Durante la preparación, Salimos y Pausar comparten fila y Regresamos ocupa la siguiente fila completa.

## Elevation & Depth

La extensión usa separación tonal y líneas finas. No añade sombras, paneles flotantes ni capas decorativas.

## Components

- **Preparación y salida.** Seleccionar Entrenamiento cambia la acción inicial a «Preparar práctica». Una práctica activa sin observación de salida muestra «Preparación de la práctica» y la acción «Salimos». El cronómetro incluye la preparación. «Regresamos» sigue siendo la acción de cierre de una sesión real. Los controles respetan el estado de conexión y pausa.
- **Cámara en vivo.** Se muestra en Ahora cuando la cámara está habilitada o configurada y el documento está visible. Reproduce HLS mediante la biblioteca incluida o soporte nativo. El reproductor tiene controles nativos, reproducción en línea y sonido silenciado inicialmente. La interfaz distingue recepción de video, espera, pausa, falta de conexión y error de reproducción. Al salir de Ahora o esconder el documento se detiene la reproducción en vivo.
- **Tiempo de cámara.** Una imagen reciente se presenta como transmisión con retraso y hora aproximada. La cifra del reproductor mide su distancia al último segmento disponible; el retraso propio de la cámara queda explícitamente sin medir. La interfaz puede advertir que la reproducción parece detenida. Ninguna de estas cifras certifica sincronización con el micrófono.
- **Grabación conservada.** El detalle informa cuánto video permanece disponible y si la última parte se está guardando. Permite elegir parte, avanzar y descargar el archivo MP4 de esa parte. La posición muestra tiempo desde el inicio y hora. Sin partes disponibles, conserva la posibilidad de añadir observaciones. Se distinguen preparación de partes, retención vencida y error de lectura.
- **Huecos.** «Sincronización y huecos» muestra intervalos sin video y explica que los horarios son aproximados de recepción en la Raspberry. El avance automático sólo continúa reproduciendo cuando la separación entre partes es menor de 0,75 s; al encontrar un hueco mayor o igual, carga la parte siguiente en pausa y avisa. Los saltos no representan tiempo observado.
- **Revisión de episodios.** «Ver qué pasó» abre el video cinco segundos antes del episodio cuando ese momento está conservado; en otro caso intenta el comienzo del episodio. El botón queda deshabilitado si no existe video disponible en el inicio del episodio, con texto que distingue video pendiente o no disponible.
- **Audio USB.** «Escuchar clips USB» es una opción explícita. Reproduce el clip disponible que coincide con la posición del video y pausa el audio al pausar el video. Cuando no hay clip, la interfaz declara «no demuestra silencio». La ausencia de detecciones tampoco se presenta como calma ni como identificación de Nua. La sincronización implementada sigue siendo aproximada.
- **Observaciones manuales.** Un desplegable permite registrar Salimos, Regresamos, acostarse, mirar o rascar la puerta, caminar repetidamente, quedar fuera del encuadre u observación libre. El formulario admite segundos desde el inicio, tomar el momento del video y una nota de hasta 2.000 caracteres. Una sesión terminada exige indicar el momento; durante una sesión se puede dejar vacío para usar el momento actual. La lista permite eliminar observaciones y saltar a su video cuando está disponible.
- **Comparación.** «Comparar últimas prácticas» aparece con al menos dos prácticas terminadas y muestra hasta cinco en el orden de la lista de sesiones. Compara ausencia marcada, primera vocalización desde el inicio y cantidad de observaciones distintas de salida/regreso. Expone salida no marcada, falta de detección y huecos previos. El texto pide contextos similares y aclara que son observaciones, no puntuaciones de ansiedad.
- **Configuración.** La dirección RTSP usa un campo de contraseña que vuelve vacío al cargar o guardar; vacío conserva la dirección existente. La pantalla permite habilitar grabación, fijar retención por días y tamaño, probar acceso y ajustar el desfase para grabaciones nuevas. Guardar y comprobar acceso se deshabilitan durante una sesión activa. El texto distingue la retención del video de la conservación de clips de audio.
- **Exportación.** Las opciones de una sesión terminada ofrecen «Descargar práctica (ZIP)» junto a la exportación JSON. La interfaz recuerda descargar el ZIP para conservar video: marcar un episodio como conservado protege sólo audio.

Se conservan controles nativos etiquetados, áreas de acción existentes de 44–46 px, contorno de foco visible y mensajes con `role="status"`. La extensión hereda la regla global de movimiento reducido.

## Do's and Don'ts

- Mantener la preparación, la ausencia marcada y el tiempo total como conceptos distintos.
- Conservar las advertencias de retraso, huecos y ausencia de evidencia junto a los datos correspondientes.
- Mantener las opciones técnicas y la edición manual en desplegables dentro del flujo compacto existente.
- No convertir una falta de clip, video o detección en evidencia de silencio o calma.
- No presentar la comparación como diagnóstico ni la sincronización como validada con hardware.

Evidencia de esta documentación: lectura del HTML, CSS y JavaScript construidos. El handoff informa 25 pruebas aprobadas; no se ejecutaron de nuevo para este cambio documental. La cámara Wyze real, la Raspberry Pi y la sincronización con audio de hardware siguen sin verificarse. Este archivo no constituye un dictamen de revisión visual ni una validación de despliegue.
