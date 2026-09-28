# Nua
<!-- impeccable:product-schema 1 -->
## Platform
web
## Stack
Python, FastAPI, SQLite y HTML/CSS/JavaScript; Docker Compose para ARM64. Propuesta de implementación aceptada en la conversación.
## Users
Pablo y su esposa, desde iPhone, durante ausencias de casa.
## Product Purpose
Registrar vocalizaciones, escuchar clips y revisar ausencias con evidencia observable.
## Operating Context
Raspberry Pi 4 de 8 GB, Raspberry Pi OS Lite, micrófono USB iTalk-02 conectado, SSH por Tailscale. La cámara Wyze se puede abrir manualmente en la portada mediante WebRTC privado.
## Capabilities and Constraints
Entrenamiento en una pestaña propia: promedio histórico hasta el primer ladrido, objetivo de regreso más breve ajustable hacia abajo, contador persistente y alerta de regresar ante vocalizaciones. La referencia distingue revisiones pendientes; el silencio no aumenta el objetivo automáticamente. Los avisos al iPhone conservan sus requisitos de activación y validación.
Sesiones manuales, pausa, eventos, correcciones, resumen determinista, archivos WAV de prueba y diagnóstico del micrófono. Procesamiento local. Web Push opcional por iPhone instalado, con suscripción independiente por dispositivo; los avisos automáticos permanecen desactivados hasta calibrar. Video en vivo bajo demanda, sin grabación ni análisis de imagen; sin inferencia clínica.
## Brand Commitments
Prioridad móvil confirmada: mínimo texto y elementos visibles, uso compacto del espacio. Al abrir la app, Pablo consulta primero el estado actual y el historial de ausencias. Los pendientes de catalogar son de uso ocasional y viven en Ajustes → Calibración.
Español claro. El usuario aceptó una bitácora sencilla con estado y Salimos arriba, episodios y sesiones debajo.
## Evidence on Hand
Plan en docs/NUA_AUDIO_PLAN.md. No existen grabaciones reales de Nua ni validación del detector. La recepción de un aviso Web Push de prueba en un iPhone real quedó confirmada el 2026-09-15; falta validar avisos automáticos con vocalizaciones reales.
## Product Principles
El silencio no demuestra calma. Los huecos no cuentan como silencio. Las pruebas se identifican. La captura depende de una sesión activa.
