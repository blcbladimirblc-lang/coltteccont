"""Punto de entrada de COLTTECCONT (también usado por PyInstaller)."""
import os
import sys
from pathlib import Path

# Versión portátil: Tcl/Tk viene dentro de la carpeta runtime\tcl
_tcl = Path(sys.base_prefix) / "tcl"
if (_tcl / "tcl8.6").exists():
    os.environ.setdefault("TCL_LIBRARY", str(_tcl / "tcl8.6"))
    os.environ.setdefault("TK_LIBRARY", str(_tcl / "tk8.6"))

from coltteccont.ui.app import main  # noqa: E402

if __name__ == "__main__":
    main()
