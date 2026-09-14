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
Raspberry Pi 4 de 8 GB, Raspberry Pi OS Lite, micrófono USB pendiente, SSH por Tailscale. La cámara Wyze se consulta manualmente.
## Capabilities and Constraints
Sesiones manuales, pausa, eventos, correcciones, resumen determinista, archivos WAV de prueba y diagnóstico del micrófono. Procesamiento local. Sin video ni inferencia clínica. Notificaciones desactivadas hasta calibrar.
## Brand Commitments
Prioridad móvil confirmada: mínimo texto y elementos visibles, uso compacto del espacio. Al abrir la app, Pablo consulta primero el estado actual y los últimos sonidos; historial y ajustes van en vistas aparte.
Español claro. El usuario aceptó una bitácora sencilla con estado y Salimos arriba, episodios y sesiones debajo.
## Evidence on Hand
Plan en docs/NUA_AUDIO_PLAN.md. No existen grabaciones reales de Nua ni validación del detector.
## Product Principles
El silencio no demuestra calma. Los huecos no cuentan como silencio. Las pruebas se identifican. La captura depende de una sesión activa.
