"""Exportación de reportes a Excel (.xlsx) con encabezado de libro SUNAT."""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import db

AZUL = PatternFill("solid", fgColor="1F4E78")
BLANCO = Font(color="FFFFFF", bold=True)
FINO = Side(style="thin", color="999999")


def escribir(ruta: str | Path, con, titulo: str, columnas: list[tuple[str, str]],
             filas: list[dict], periodo: str = "") -> Path:
    """columnas: [(clave, encabezado)]. Números con formato #,##0.00."""
    emp = db.empresa(con)
    wb = Workbook()
    ws = wb.active
    ws.title = titulo[:31]
    ws["A1"] = titulo
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = f"PERÍODO: {periodo or emp['ejercicio']}"
    ws["A3"] = f"RUC: {emp['ruc']}"
    ws["A4"] = f"APELLIDOS Y NOMBRES, DENOMINACIÓN O RAZÓN SOCIAL: {emp['razon_social']}"
    fila0 = 6
    for j, (_, enc) in enumerate(columnas, start=1):
        c = ws.cell(row=fila0, column=j, value=enc)
        c.fill, c.font = AZUL, BLANCO
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
    for i, f in enumerate(filas, start=fila0 + 1):
        for j, (clave, _) in enumerate(columnas, start=1):
            v = f.get(clave, "")
            c = ws.cell(row=i, column=j, value=v)
            c.border = Border(bottom=FINO)
            if isinstance(v, float):
                c.number_format = "#,##0.00"
            if f.get("_negrita"):
                c.font = Font(bold=True)
    for j, (clave, enc) in enumerate(columnas, start=1):
        ancho = max([len(str(enc))] + [len(str(f.get(clave, ""))) for f in filas[:500]])
        ws.column_dimensions[get_column_letter(j)].width = min(max(ancho + 2, 9), 60)
    ws.freeze_panes = ws.cell(row=fila0 + 1, column=1)
    ruta = Path(ruta)
    wb.save(ruta)
    return ruta
