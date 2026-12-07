"""Catálogos base: PCGE (tomado de la hoja PCGE del Excel) y tablas SUNAT 2 y 10."""
import csv
import sqlite3
import sys
from pathlib import Path


def _data_dir() -> Path:
    # Compatible con PyInstaller (--add-data)
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    d = base / "coltteccont" / "data"
    return d if d.exists() else Path(__file__).resolve().parent / "data"


def sembrar_catalogos(con: sqlite3.Connection) -> None:
    d = _data_dir()
    with open(d / "pcge.csv", encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            con.execute("INSERT OR IGNORE INTO cuentas(codigo, nombre) VALUES (?,?)",
                        (fila["codigo"], fila["nombre"]))
    with open(d / "tablas_sunat.csv", encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            con.execute("INSERT OR IGNORE INTO tablas_sunat(tabla, codigo, descripcion) VALUES (?,?,?)",
                        (fila["tabla"], fila["codigo"], fila["descripcion"]))
    # Terceros genéricos usados por el Excel original
    for num, nom in (("00000000", "CLIENTES VARIOS"),):
        con.execute("INSERT OR IGNORE INTO terceros(numero, tipo_doc, nombre, tipo) VALUES (?,?,?,?)",
                    (num, "0", nom, "C"))
