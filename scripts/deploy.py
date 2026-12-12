#!/usr/bin/env python3
"""The Pi is the working copy; never overwrite it from this Mac."""
import sys

sys.exit(
    "Despliegue desde Mac deshabilitado: Nuacita se edita directamente en piserver.\n"
    "Abre ./scripts/pi-code.sh; en el Pi usa python3 scripts/apply_on_pi.py.\n"
    "Consulta docs/DIRECT_EDIT.md para trabajar, verificar y recuperar cambios."
)
