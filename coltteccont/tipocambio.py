"""Tipo de cambio diario (compra/venta) publicado por SUNAT/SBS.

Se carga a mano o importando un CSV/Excel con columnas: fecha, compra, venta.
Para IGV e IR de operaciones en dólares se usa el tipo de cambio venta de la
fecha de la operación; si ese día no hay publicación, el último anterior.
"""
import csv
import sqlite3
from pathlib import Path

from openpyxl import load_workbook

from .importador import _f, _iso


def obtener(con: sqlite3.Connection, fecha_iso: str, lado: str = "venta") -> float | None:
    r = con.execute(f"SELECT {lado} FROM tipo_cambio WHERE fecha<=? ORDER BY fecha DESC LIMIT 1",
                    (fecha_iso,)).fetchone()
    return r[lado] if r else None


def importar(con: sqlite3.Connection, ruta: str | Path) -> int:
    ruta = Path(ruta)
    filas = []
    if ruta.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(ruta, read_only=True, data_only=True)
        filas = [list(r[:3]) for r in wb.active.iter_rows(values_only=True)]
        wb.close()
    else:
        texto = ruta.read_text(encoding="utf-8-sig", errors="replace")
        dialecto = csv.Sniffer().sniff(texto[:2000], delimiters=",;\t|")
        filas = [r[:3] for r in csv.reader(texto.splitlines(), dialecto)]
    n = 0
    for f in filas:
        if len(f) < 3:
            continue
        fecha = _iso(f[0])
        compra, venta = _f(str(f[1]).replace(",", ".")), _f(str(f[2]).replace(",", "."))
        if fecha and compra and venta:
            con.execute("INSERT OR REPLACE INTO tipo_cambio(fecha, compra, venta) VALUES (?,?,?)",
                        (fecha, compra, venta))
            n += 1
    con.commit()
    return n
