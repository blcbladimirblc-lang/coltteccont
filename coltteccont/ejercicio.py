"""Cierre de ejercicio: crea el archivo del año siguiente con el asiento de apertura.

Equivale a "Traslado de saldos" de los sistemas comerciales: lleva los saldos de
las cuentas de balance (elementos 1 a 5) y el resultado del ejercicio a
Resultados acumulados (5911 utilidad / 5921 pérdida).
"""
import sqlite3
from pathlib import Path

from . import contabilidad as C
from . import db
from .activos import cuadro
from .calculos import r2


def nuevo_ejercicio(con: sqlite3.Connection, destino: str | Path) -> sqlite3.Connection:
    emp = db.empresa(con)
    destino = Path(destino)
    if destino.exists():
        raise FileExistsError(f"Ya existe {destino}")
    nuevo = db.conectar(destino)
    nuevo.executescript(db.SCHEMA)
    anio = emp["ejercicio"] + 1
    nuevo.execute("INSERT INTO empresa(id, ruc, razon_social, ejercicio, sector, regimen, tasa_igv_especial, "
                  "coeficiente_renta) VALUES (1,?,?,?,?,?,?,?)",
                  (emp["ruc"], emp["razon_social"], anio, emp["sector"], emp["regimen"],
                   emp["tasa_igv_especial"], emp["coeficiente_renta"]))
    for tabla in ("cuentas", "tablas_sunat", "terceros", "usuarios", "detracciones", "tipo_cambio"):
        filas = con.execute(f"SELECT * FROM {tabla}").fetchall()
        if filas:
            cols = filas[0].keys()
            nuevo.executemany(f"INSERT OR IGNORE INTO {tabla}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              [tuple(f) for f in filas])
    # Parámetros: copia los del año actual como base del siguiente (revíselos)
    for f in con.execute("SELECT clave, valor, descripcion FROM parametros WHERE anio=?", (emp["ejercicio"],)):
        nuevo.execute("INSERT OR IGNORE INTO parametros(anio, clave, valor, descripcion) VALUES (?,?,?,?)",
                      (anio, f["clave"], f["valor"], f["descripcion"] + " (copiado: verificar)"))
    # Activos con depreciación acumulada al cierre
    for a in cuadro(con, 12):
        nuevo.execute("""INSERT INTO activos(codigo, descripcion, marca, modelo, serie, cuenta_activo,
                         cuenta_depreciacion, cuenta_gasto, cuenta_destino, fecha_adquisicion, fecha_inicio_uso,
                         costo, tasa, depreciacion_inicial, fecha_baja) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (a["codigo"], a["descripcion"], a["marca"], a["modelo"], a["serie"], a["cuenta_activo"],
                       a["cuenta_depreciacion"], a["cuenta_gasto"], a["cuenta_destino"], a["fecha_adquisicion"],
                       a["fecha_inicio_uso"], a["costo"], a["tasa"], a["depreciacion_acumulada"], a["fecha_baja"]))
    # Asiento de apertura
    lineas = []
    for f in C.balance_comprobacion(con, 12):
        if f["cuenta"][:2] >= "60":
            continue
        if f["deudor"]:
            lineas.append(C.Linea(f["cuenta"], debe=f["deudor"]))
        elif f["acreedor"]:
            lineas.append(C.Linea(f["cuenta"], haber=f["acreedor"]))
    resultado = C.totales_balance(C.balance_comprobacion(con, 12))["resultado_inventario"]
    if resultado > 0:
        lineas.append(C.Linea("5911", haber=r2(resultado)))
    elif resultado < 0:
        lineas.append(C.Linea("5921", debe=r2(-resultado)))
    if len(lineas) >= 2:
        C.registrar_asiento(nuevo, 1, f"{anio}-01-01", f"Asiento de apertura del ejercicio {anio}", lineas,
                            origen="APERTURA")
    nuevo.commit()
    return nuevo
