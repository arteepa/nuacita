---
name: Nua
description: Control de bolsillo para consultar la captura y escuchar los últimos sonidos.
colors:
  paper: "#0f1713"
  white: "#19231e"
  ink: "#edf5f0"
  muted: "#acbcb3"
  forest: "#6bc99c"
  monitor: "#85c6a4"
  tint: "#20362b"
  line: "#34483d"
  red: "#ff8981"
  quiet: "#4c5d54"
  detected: "#ff9a72"
  unknown: "#9aa59f"
  pause: "#c2a2f2"
  accent-ink: "#0d1912"
  control-line: "#5c7467"
  success-ink: "#baf1cf"
  selection: "#315944"
  badge-surface: "#493b20"
  badge-ink: "#ffe4a5"
  message-line: "#4e8065"
  error-surface: "#422725"
  error-line: "#a75b56"
  error-ink: "#ffc0b9"
  forest-hover: "#91dfb4"
  forest-hover-ink: "#a7edc3"
typography:
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "1.5rem"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "-.025em"
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "1rem"
    fontWeight: 650
    lineHeight: 1.35
  episode:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: ".9375rem"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "16px"
    lineHeight: 1.5
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: ".8125rem"
    fontWeight: 550
  metadata:
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: ".75rem"
    lineHeight: 1.5
rounded:
  panel: "14px"
  control: "8px"
  inset: "10px"
  badge: "4px"
spacing:
  compact: "8px"
  control-gap: "10px"
  row-gap: "12px"
  form-gap: "16px"
  page-gutter: "20px"
  section: "24px"
components:
  button-primary:
    backgroundColor: "{colors.forest}"
    textColor: "{colors.white}"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  button-secondary:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  button-danger:
    backgroundColor: "transparent"
    textColor: "{colors.red}"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  button-text:
    backgroundColor: "transparent"
    textColor: "{colors.forest}"
    padding: "8px 0"
  input:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
  session-panel:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "20px"
  badge:
    backgroundColor: "#f3e7cf"
    textColor: "#735419"
    rounded: "{rounded.badge}"
    padding: "3px 6px"
---

# Design System: Nua

## Overview

**Creative North Star: "Control de bolsillo"**

La prioridad confirmada es móvil: pocos elementos, poco texto y uso compacto del espacio. La interfaz permite consultar el estado actual y el historial de ausencias en Ahora; entrenamiento y ajustes tienen vistas propias. Los pendientes de catalogar viven en Ajustes → Calibración. La dirección se construyó directamente en código a partir de ese pedido, sin comp raster ni aprobación de una propuesta visual separada.

El sistema construido usa un fondo verde-negro suave, superficies carbón verdosas, tinta clara y acento verde menta. La tipografía del sistema, los divisores finos y las filas de registros mantienen una jerarquía práctica. Las dimensiones y los colores documentan la implementación; no son preferencias confirmadas individualmente por el usuario. Fuente: `app/static/index.html`, `app/static/style.css` y `app/static/app.js`. Este documento no constituye un veredicto de revisión ni valida el detector de audio.

**Key Characteristics:**
- Estado operativo discreto en la cabecera; acción y contexto concentrados en una superficie blanca.
- Tipografía del sistema y números tabulares para tiempos.
- Filas compactas y controles secundarios desplegables.
- Color acompañado por estados explícitos en español.

## Colors

El verde menta señala acciones y selección sobre una base nocturna de verdes profundos. Los valores normativos del frontmatter corresponden a las variables CSS del mismo nombre.

### Primary
- **Verde menta — forest:** botones primarios, enlaces, foco y destino actual.
- **Verde profundo — tint:** selección de filas, hover secundario y mensajes de resultado.

### Neutral
- **Verde-negro — paper:** fondo de la página.
- **Carbón verde — white:** panel de captura, campos y navegación móvil.
- **Tinta clara — ink:** títulos, controles y datos principales.
- **Verde grisáceo — muted:** ayudas, fechas, conexión y metadatos.
- **Divisor — line:** separación de filas, navegación y grupos.

La cobertura distingue **quiet** (sin detecciones, verde grisáceo apagado), **detected** (con detecciones, coral luminoso), **unknown** (sin información, gris neutro) y **pause** (pausa, violeta). **red** identifica errores y acciones destructivas. Las pruebas utilizan una etiqueta ámbar. Estos tonos semánticos no son acentos decorativos alternativos.

**The Estado explícito Rule.** El color siempre acompaña un nombre o una leyenda accesible; verde y ausencia de detecciones nunca significan calma.

## Typography

Toda la interfaz usa la pila del sistema, sin fuente de display ni fuente externa. La jerarquía está definida en el frontmatter: encabezados de página, títulos de sección, títulos de episodio, cuerpo, etiquetas y metadatos. El estado operativo ocupa la cabecera a (.75rem) y peso normal para no competir con la marca, que usa (1.75rem), peso (750) y espaciado (-.04em).

La base es (16px). Los campos conservan (1rem), los botones comunes (.875rem) y los párrafos un máximo de (70ch). Navegación móvil y etiquetas de prueba usan (.6875rem); son elementos auxiliares, no el tamaño del texto de lectura. Duraciones y horas usan cifras tabulares. No se introduce una escala editorial de grandes titulares.

## Layout

El contenedor principal y la cabecera tienen un máximo de (760px), márgenes automáticos y (20px) de margen interior lateral. La cabecera móvil mide (64px). La captura usa (20px) de relleno; sus controles forman dos columnas de proporción (1fr / 1.2fr) y separación de (10px). El detalle empieza (24px) después del panel.

A partir de (700px), la cabecera mide (80px), la captura aumenta su relleno a (24px) y Ahora, Entrenamiento, el detalle de ausencia, Ajustes y Probar audio se limitan a (540px). La navegación pasa del pie fijo a una fila superior de máximo (720px). El historial se muestra como filas de ancho completo bajo el panel de Ahora, separado por (24px). Cada fila abre el detalle en una vista propia, con «Volver a ausencias» visible en móvil y escritorio.

Los formularios tienen separación de (16px) y una columna en móvil; Ajustes pasa a dos columnas en escritorio, mientras la revisión conserva una. La navegación móvil reserva su propia área segura inferior.

## Elevation & Depth

No hay sombras de caja. La superficie carbón separa la captura del fondo; los registros se ordenan con divisores de (1px) y selección tonal. El diálogo nativo usa un fondo superpuesto (`rgb(20 32 25 / .45)`). Los mensajes se mantienen visibles con posición sticky a (8px) del borde superior. El foco usa un contorno, sin sombra.

## Shapes

Los paneles y el diálogo comparten la curva panel; botones y campos comparten control. Enlaces a vistas secundarias y carga de archivos usan inset. Las etiquetas de prueba usan badge. La cobertura es una barra de (16px) de alto y radio de (4px): el tiempo sin detecciones retrocede en un verde grisáceo y las detecciones avanzan en coral, con gris para información faltante y violeta para pausas. Los iconos son SVG de trazo redondeado, normalmente (22px) y grosor (1.7).

## Components

### Buttons

Controles compactos y legibles: altura mínima (46px), tamaño (.875rem), peso (600). El primario usa verde menta con tinta verde-negro y se ilumina al hover (`#91dfb4`). El secundario usa carbón verde y borde divisor, con hover tonal. La acción destructiva usa rojo con borde y fondo transparente; el hover es (`#422725`). Los botones de texto y de icono reservan (44px).

El foco visible compartido es un contorno verde de (2px) con separación de (3px). Los desactivados usan opacidad (.5) y cursor de indisponibilidad. El cambio de fondo dura (160ms) con `ease-out`, sólo con hover disponible. `prefers-reduced-motion: reduce` elimina transiciones y animaciones.

### Inputs / Fields

Campos blancos con borde (`#aebbb3`), etiqueta visible encima y separación superior de (7px). Su altura mínima es (44px); los textarea parten de (88px) y crecen verticalmente. Las casillas miden (20px) y se acompañan de su etiqueta. El foco comparte el tratamiento de los botones.

### Avisos al iPhone

Web Push amplía el desplegable existente de Ajustes; no crea una vista ni un paso de navegación. La sección mantiene una composición compacta: una frase de estado con `role="status"`, una ayuda contextual y sólo las acciones pertinentes, dispuestas en una fila flexible con separación horizontal de (20px) y salto de línea cuando haga falta.

La interfaz nombra el bloqueo y el siguiente paso: HTTP remite a la dirección HTTPS privada; Safari sin instalación explica cómo añadir Nua a la pantalla de inicio; un navegador sin Web Push indica el requisito de iOS 16.4 o posterior; el permiso denegado remite a Ajustes del iPhone. Sin suscripción muestra **Activar en este iPhone**. Con suscripción muestra el número de dispositivos, **Desactivar en este iPhone** y **Enviar aviso de prueba**. El interruptor de avisos automáticos queda deshabilitado hasta que exista al menos una suscripción, y la calibración continúa siendo una condición separada.

La frecuencia se configura en este mismo grupo: **Agrupar avisos** muestra un intervalo en segundos (120 por defecto), mientras **Avisar cada episodio** oculta ese campo. La política elegida se guarda con cada ausencia para que no cambie a mitad de una sesión.

**The Estado antes que acción Rule.** La sección explica primero la condición real de este dispositivo y después ofrece únicamente la acción que puede resolverla.

### Navigation

Tres destinos: Ahora, Entrenamiento y Ajustes. Ahora incluye el historial de ausencias y permanece activo al abrir un detalle. Los enlaces directos a sesiones y episodios conservan la ruta de Historial; la antigua ruta sin sesión lleva a Ahora. En móvil, icono y nombre se apilan en un pie carbón verde fijo, con altura mínima de opción (52px) y área segura inferior. `aria-current` cambia color, peso y grosor del SVG. En escritorio se disponen en línea, con altura mínima (48px) y subrayado activo de (2px). Probar audio se abre desde Ajustes y mantiene ese destino activo. El salto al contenido aparece al recibir foco.

### Entrenamiento

La práctica reutiliza el panel de sesión, las cifras tabulares y las acciones menta. El promedio hasta el primer ladrido se muestra en una fila de etiqueta y valor alineados por la base, con separación de (16px). Debajo, una ayuda declara cuántas sesiones aportan evidencia, cuántos primeros ladridos están confirmados como Nua y si el promedio es provisional. La falta de referencia se expresa con texto, sin convertirla en cero ni en un estado de éxito.

La propuesta de regreso ocupa una línea de (1rem) y peso (600); **Acortar esta práctica** despliega el campo de segundos. **Salimos** y **Regresamos** ocupan todo el ancho del panel. Al iniciar, la referencia y el objetivo quedan fijados para esa práctica. El contador reemplaza la preparación con cifras de (1.5rem), peso (650) y tiempo de reloj desde el inicio; no se pausa ni aumenta el objetivo por ausencia de detecciones. Sin conexión deja de presentar una cuenta fiable y muestra **Tiempo sin actualizar**, con ayuda explícita y controles de sesión deshabilitados.

La alerta de regreso vive antes de las vistas, con `role="alert"`, para conservarse al cambiar de destino mientras siga vigente la práctica. Usa superficie, borde y tinta de error, radio de (14px) y relleno de (16px); el enlace **Ver entrenamiento** devuelve al contexto. Distingue vocalización, tiempo planeado alcanzado y audio no confirmado. La vocalización tiene prioridad sobre los otros estados. La alerta desaparece cuando termina la práctica; no es un mensaje pasajero ni un modal.

La ayuda distingue el aviso visual del envío al iPhone: el contador de regreso sólo se muestra en pantalla y no envía una notificación por tiempo. Los avisos por vocalización requieren activación, detector validado y suscripción; durante entrenamiento omiten la agrupación y sus envíos pendientes se cancelan al finalizar. **Cómo elegimos el tiempo** y **Cómo aumentar su tolerancia** mantienen la explicación en desplegables. La última práctica enlaza a Historial para revisar sonidos y anotar observaciones. El promedio se presenta como evidencia orientativa, nunca como tiempo seguro; la cámara y las señales observables conservan su lugar en la ayuda.

### Cámara en vivo

En Ausencias, **Ver cámara** es un botón de texto encima de **Iniciar Monitor**. En móvil ambos controles conservan su posición fija sobre el navbar. El cuadro WebRTC aparece después del panel de estado y antes del historial; el botón cambia a **Cerrar cámara**. El video se carga sólo al abrir y se desmonta al cerrar, cambiar de vista o dejar la app en segundo plano. La vista mantiene la proporción 16:9 y no altera la captura de audio.

### Cards / Containers

La cabecera reúne en un solo punto el estado operativo y sustituye el indicador independiente de conexión. La captura conserva la explicación sólo cuando corresponde, sesión y duración, acciones y detalles desplegables; en el estado sano empieza directamente por los controles. En Ahora se conserva la tarjeta «Última ausencia» con fecha, duración, cobertura y resumen de la última ausencia terminada; el historial aparece debajo. Los pendientes permanecen en Ajustes → Calibración. Cada detalle conserva su título, fecha, duración, cobertura, sonidos y notas. Los registros son filas con separadores; la selección usa fondo tonal en escritorio.

### Disclosure and audio

Cobertura, revisiones, notas y opciones de sesión utilizan `details/summary`; los ajustes técnicos se agrupan del mismo modo. El resumen ocupa al menos (44px), con flecha CSS que gira al abrir. La revisión contiene la duración completa del episodio, el formulario y las descargas «Descargar audio» (recorte adaptativo) y «Descargar original» (con la duración original con contexto). El reproductor carga el recorte adaptativo por defecto; «Escuchar con contexto» / «Escuchar recorte» cambia la versión y deja el audio pausado. Las muestras de calibración se escuchan completas, sin selector de recorte y con sólo «Descargar original». Los episodios con varios clips conservan la identificación de cada parte junto al reproductor.

Los sonidos se ordenan del más reciente al más antiguo. Ajustes → Calibración contiene la bandeja de catalogación de la sesión activa o la última salida, cerrada por defecto. Sólo muestra sonidos con revisión pendiente; al guardar una clasificación confirmada por el servidor, el sonido desaparece de la bandeja y permanece disponible en el historial de ausencias. Guardar como «Sin revisar» conserva el sonido en la bandeja. Sin pendientes se muestra un estado vacío explícito. Los formularios de revisión permanecen fuera del formulario de ajustes. Cada episodio mantiene título, hora, tiempo con detecciones y audio nativo visible, de (40px) de alto y ancho completo. Los fallos de captura o de clip siguen explícitos. El refresco conserva audio, foco y borradores; las notas y revisiones pendientes viven en memoria, no persisten después de recargar.

**The Detalle a petición Rule.** La información secundaria se abre junto a su contexto; el estado actual, la acción y la escucha permanecen visibles.

### Coverage and feedback

La barra representa intervalos reales a escala temporal y aporta un nombre accesible. El fondo corresponde al tiempo sin detecciones; detecciones, huecos y pausas se posicionan sobre él según su inicio y duración exactos, sin ancho mínimo ni separadores que exageren intervalos breves. Debajo mantiene visible su clave de cuatro colores, la primera detección y la proporción con/sin detecciones calculada únicamente sobre tiempo analizado. El desplegable conserva duraciones, porcentaje de cobertura, revisiones y aclaraciones para distinguir huecos, pausas y análisis. Las pruebas están identificadas. Los mensajes usan `role="status"`; el borrado requiere un diálogo que nombra lo que se elimina. La incertidumbre y la desconexión sustituyen datos obsoletos y desactivan controles de sesión cuando corresponde.

## Do's and Don'ts

### Do:
- **Do** conservar los estados explícitos en español y acompañar el color con texto.
- **Do** reutilizar superficies blancas, filas y divisores para mantener la densidad compacta.
- **Do** distinguir pruebas, periodos sin información y pausas en la cobertura.
- **Do** preservar foco, audio en reproducción y borradores durante las actualizaciones de datos.

### Don't:
- **Don't** presentar ausencia de detecciones o color verde como prueba de calma.
- **Don't** representar huecos sin información como silencio analizado.
- **Don't** repetir el título y los metadatos de la sesión activa antes de los sonidos en Ahora.
- **Don't** presentar esta documentación como aprobación independiente de todos los flujos o validación del detector de audio.
