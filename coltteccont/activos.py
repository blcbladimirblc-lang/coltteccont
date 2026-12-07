"""Activos fijos (Formato 7.1) y asiento mensual de depreciación.

Depreciación lineal mensual desde el mes de inicio de uso (art. 22 del
Reglamento de la LIR: se deprecia desde el mes en que el bien se utiliza).
Tasas máximas tributarias de referencia: edificios 5 %, vehículos 20 %,
maquinaria 10 %, equipos de procesamiento de datos 25 %, otros 10 %.
"""
import sqlite3

from . import contabilidad as C
from .calculos import depreciacion_mensual, r2

TASAS_REFERENCIA = {
    "Edificaciones": 0.05, "Vehículos de transporte terrestre": 0.20, "Maquinaria y equipo": 0.10,
    "Equipos de procesamiento de datos": 0.25, "Muebles y enseres / otros": 0.10,
}


def _meses_entre(desde_iso: str, anio: int, mes: int) -> int:
    y, m = int(desde_iso[:4]), int(desde_iso[5:7])
    return (anio - y) * 12 + (mes - m) + 1


def cuadro(con: sqlite3.Connection, mes: int = 12) -> list[dict]:
    """Depreciación del ejercicio hasta 'mes' y acumulada, por activo."""
    anio = con.execute("SELECT ejercicio FROM empresa").fetchone()["ejercicio"]
    filas = []
    for a in con.execute("SELECT * FROM activos ORDER BY codigo"):
        a = dict(a)
        acum = a["depreciacion_inicial"]
        del_ejercicio = 0.0
        for m in range(1, mes + 1):
            if _meses_entre(a["fecha_inicio_uso"], anio, m) < 1:
                continue
            if a["fecha_baja"] and a["fecha_baja"][:7] < f"{anio:04d}-{m:02d}":
                continue
            d = depreciacion_mensual(a["costo"], a["tasa"], acum)
            acum = r2(acum + d)
            del_ejercicio = r2(del_ejercicio + d)
        a.update(depreciacion_ejercicio=del_ejercicio, depreciacion_acumulada=acum,
                 valor_neto=r2(a["costo"] - acum), tasa_pct=a["tasa"] * 100)
        filas.append(a)
    return filas


def depreciacion_del_mes(con: sqlite3.Connection, mes: int) -> list[dict]:
    hasta = {a["id"]: a for a in cuadro(con, mes)}
    antes = {a["id"]: a for a in cuadro(con, mes - 1)} if mes > 1 else {}
    out = []
    for i, a in hasta.items():
        d = r2(a["depreciacion_acumulada"] - (antes[i]["depreciacion_acumulada"] if i in antes else a["depreciacion_inicial"]))
        if d > 0:
            out.append(dict(a, importe=d))
    return out


def generar_asiento(con: sqlite3.Connection, mes: int) -> int | None:
    """Debe 68x y 9x / Haber 39x y 791. Reemplaza el asiento del mes si ya existía."""
    anio = con.execute("SELECT ejercicio FROM empresa").fetchone()["ejercicio"]
    filas = depreciacion_del_mes(con, mes)
    previo = con.execute("SELECT asiento_id FROM depreciacion_asientos WHERE mes=?", (mes,)).fetchone()
    if not filas:
        return None
    agrupado: dict[tuple, float] = {}
    for f in filas:
        for clave in (("D", f["cuenta_gasto"]), ("H", f["cuenta_depreciacion"]),
                      ("D", f["cuenta_destino"]), ("H", "791")):
            agrupado[clave] = r2(agrupado.get(clave, 0) + f["importe"])
    lineas = [C.Linea(cta, debe=v) if lado == "D" else C.Linea(cta, haber=v) for (lado, cta), v in agrupado.items()]
    import calendar
    fecha = f"{anio:04d}-{mes:02d}-{calendar.monthrange(anio, mes)[1]:02d}"
    aid = C.registrar_asiento(con, mes, fecha, f"Depreciación del mes {mes:02d}/{anio}", lineas,
                              origen="DEPRECIACION", asiento_id=previo["asiento_id"] if previo else None)
    con.execute("INSERT OR REPLACE INTO depreciacion_asientos(mes, asiento_id) VALUES (?,?)", (mes, aid))
    return aid
