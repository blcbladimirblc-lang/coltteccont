"""Exportación de libros electrónicos en formato TXT del PLE (SUNAT).

Reemplaza las columnas CONCATENATE(...,"|",...) de las hojas DIARIO y PLEPCGE.
- 5.1 Libro Diario
- 5.3 Libro Diario - Detalle del Plan Contable utilizado
Los registros de ventas y compras se gestionan hoy en el SIRE (RVIE/RCE);
para ellos se exporta un Excel de control en vez de TXT PLE.
"""
import sqlite3
import calendar
from pathlib import Path

from . import db


def _fecha(iso: str) -> str:
    if not iso:
        return ""
    y, m, d = iso[:10].split("-")
    return f"{d}/{m}/{y}"


def _num(x: float) -> str:
    return f"{x:.2f}"


def _txt(s: str, n: int) -> str:
    return str(s or "").replace("|", "/").replace("\n", " ").strip()[:n]


def nombre_archivo(ruc: str, anio: int, mes: int, libro: str, con_info: bool, dia: str = "00") -> str:
    # LE + RUC + AAAA + MM + DD + LLLLLL + CC + O + I + M + G
    return f"LE{ruc}{anio:04d}{mes:02d}{dia}{libro}00{1}{1 if con_info else 0}11.txt"


def lineas_diario(con: sqlite3.Connection, mes: int) -> list[str]:
    emp = db.empresa(con)
    periodo = f"{emp['ejercicio']:04d}{mes:02d}00"
    filas = con.execute(
        """SELECT a.numero AS num_asiento, a.fecha, a.glosa AS glosa_a, a.origen, l.*
             FROM asientos a JOIN asiento_lineas l ON l.asiento_id = a.id
            WHERE a.mes = ? ORDER BY a.numero, l.id""", (mes,)).fetchall()
    out = []
    corr: dict[int, int] = {}
    for f in filas:
        corr[f["asiento_id"]] = corr.get(f["asiento_id"], 0) + 1
        prefijo = "A" if f["origen"] == "APERTURA" else "C" if f["origen"] == "CIERRE" else "M"
        campos = [
            periodo,
            _txt(f"{mes:02d}{f['num_asiento']:06d}", 40),              # 2 CUO
            f"{prefijo}{corr[f['asiento_id']]:03d}",                 # 3 correlativo
            _txt(f["cuenta"], 24),                                   # 4 cuenta
            "", _txt(f["centro_costo"], 24),                         # 5-6
            "PEN",                                                   # 7 moneda
            _txt(f["tipo_doc"], 1), _txt(f["num_doc"], 15),          # 8-9
            _txt(f["tipo_cp"] or "00", 2),                           # 10
            _txt(f["serie"] or "0000", 20), _txt(f["numero"] or "000", 20),  # 11-12
            _fecha(f["fecha"]), "", _fecha(f["fecha"]),              # 13-15
            _txt(f["glosa"] or f["glosa_a"], 200), "",               # 16-17
            _num(f["debe"]), _num(f["haber"]),                       # 18-19
            "",                                                      # 20 dato estructurado
            "1",                                                     # 21 estado
        ]
        out.append("|".join(campos) + "|")
    return out


def lineas_plan_cuentas(con: sqlite3.Connection, mes: int = 12) -> list[str]:
    """5.3: sólo las cuentas usadas en el diario y sus niveles superiores."""
    emp = db.empresa(con)
    dia = calendar.monthrange(emp["ejercicio"], mes)[1]
    periodo = f"{emp['ejercicio']:04d}{mes:02d}{dia:02d}"
    usadas = {r["cuenta"] for r in con.execute("SELECT DISTINCT cuenta FROM asiento_lineas")}
    codigos = set()
    for c in usadas:
        for n in range(2, len(c) + 1):
            codigos.add(c[:n])
    out = []
    for c in sorted(codigos):
        nom = db.nombre_cuenta(con, c)
        if not nom:
            continue
        out.append("|".join([periodo, c, _txt(nom, 100), "01", "", "", "", "1"]) + "|")
    return out


def exportar(con: sqlite3.Connection, carpeta: str | Path, mes: int) -> list[Path]:
    emp = db.empresa(con)
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    rutas = []
    for libro, lineas in (("050100", lineas_diario(con, mes)), ("050300", lineas_plan_cuentas(con, mes))):
        ruta = carpeta / nombre_archivo(emp["ruc"], emp["ejercicio"], mes, libro, bool(lineas))
        ruta.write_bytes(("\r\n".join(lineas) + ("\r\n" if lineas else "")).encode("utf-8"))  # sin traducir saltos en Windows
        rutas.append(ruta)
    return rutas
