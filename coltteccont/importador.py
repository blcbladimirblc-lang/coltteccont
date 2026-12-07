"""Importa datos desde el libro Excel original (Sistema Contex *.xlsm).

Se leen los valores ya calculados por Excel (data_only=True); no se ejecuta
ninguna macro. Hojas leídas: INDICE, USUARIO, PCGE, RUC, RVPLE, RCPLE, DIARIO.
"""
import sqlite3
from collections import OrderedDict
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string as ci

from . import db
from .calculos import r2
from .contabilidad import ErrorContable, Linea, registrar_asiento
from .seguridad import hash_password


def _iso(v) -> str:
    if v in (None, "", 0):
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


class Lector:
    def __init__(self, ws):
        self.ws = ws

    def filas(self, desde: int, hasta: int | None = None, max_col: str = "BZ"):
        for row in self.ws.iter_rows(min_row=desde, max_row=hasta, max_col=ci(max_col), values_only=True):
            yield _Fila(row)


class _Fila:
    def __init__(self, row):
        self.row = row

    def __getitem__(self, col: str):
        i = ci(col) - 1
        return self.row[i] if i < len(self.row) else None


def leer_empresa(ruta: str | Path) -> dict:
    wb = load_workbook(ruta, read_only=True, data_only=True)
    ws = wb["INDICE"]
    out = dict(ruc=_s(ws["E12"].value), razon_social=_s(ws["E14"].value),
               ejercicio=int(_f(ws["E16"].value) or date.today().year), sector=_s(ws["E17"].value))
    wb.close()
    return out


def importar(con: sqlite3.Connection, ruta: str | Path, importar_diario: bool = True,
             generar_asientos: bool = False) -> dict:
    """Devuelve un resumen con cantidades importadas y advertencias."""
    wb = load_workbook(ruta, read_only=True, data_only=True)
    res = OrderedDict(cuentas=0, terceros=0, usuarios=0, ventas=0, compras=0, asientos=0, advertencias=[])

    if "PCGE" in wb.sheetnames:
        for f in Lector(wb["PCGE"]).filas(3, max_col="B"):
            if f["A"] is not None and f["B"]:
                con.execute("INSERT OR REPLACE INTO cuentas(codigo, nombre) VALUES (?,?)",
                            (_s(f["A"]), " ".join(_s(f["B"]).split())))
                res["cuentas"] += 1

    if "RUC" in wb.sheetnames:
        for i, f in enumerate(Lector(wb["RUC"]).filas(5, 1837, max_col="C"), start=5):
            num, nom = _s(f["B"]), _s(f["C"])
            if not num or not nom or num in ("RUC",):
                continue
            tipo = "P" if i <= 1008 else "C"
            tipo_doc = "6" if len(num) == 11 else "1" if len(num) == 8 else "0"
            prev = con.execute("SELECT tipo FROM terceros WHERE numero=?", (num,)).fetchone()
            if prev and prev["tipo"] != tipo:
                tipo = "A"
            con.execute("INSERT OR REPLACE INTO terceros(numero, tipo_doc, nombre, tipo) VALUES (?,?,?,?)",
                        (num, tipo_doc, nom, tipo))
            res["terceros"] += 1

    if "USUARIO" in wb.sheetnames:
        for f in Lector(wb["USUARIO"]).filas(3, 17, max_col="C"):
            u, pw = _s(f["B"]), _s(f["C"])
            if u and pw and not con.execute("SELECT 1 FROM usuarios WHERE usuario=?", (u,)).fetchone():
                h, s = hash_password(pw)
                con.execute("INSERT INTO usuarios(usuario, hash, salt, rol) VALUES (?,?,?,'CONTADOR')", (u, h, s))
                res["usuarios"] += 1
        if res["usuarios"]:
            res["advertencias"].append(
                f"Se importaron {res['usuarios']} usuarios con sus contraseñas del Excel; cámbielas.")

    if "RVPLE" in wb.sheetnames:
        for f in Lector(wb["RVPLE"]).filas(8, max_col="AJ"):
            total = _f(f["T"])
            if not total or not _iso(f["D"]):
                continue
            v = dict(mes=int(_f(f["B"]) or 1), correlativo=int(_f(f["C"])), fecha_emision=_iso(f["D"]),
                     fecha_vencimiento=_iso(f["E"]), tipo_cp=_s(f["F"]).zfill(2), serie=_s(f["G"]),
                     numero=_s(f["H"]), tipo_doc=_s(f["I"]), num_doc=_s(f["J"]), nombre=_s(f["K"]),
                     cuenta=_s(f["L"]) or "70321", tasa_igv=_f(f["N"]), exportacion=_f(f["O"]),
                     base=_f(f["P"]), exonerada=_f(f["Q"]), inafecta=_f(f["R"]), igv=_f(f["S"]),
                     total=total, tipo_cambio=_f(f["U"]) or 1, total_me=0.0, retencion_igv=abs(_f(f["W"])),
                     cod_detraccion=_s(f["AD"]), constancia=_s(f["AE"]), fecha_constancia=_iso(f["AF"]),
                     detraccion=_f(f["AG"]), ref_fecha=_iso(f["Z"]), ref_tipo=_s(f["AA"]),
                     ref_serie=_s(f["AB"]), ref_numero=_s(f["AC"]), obs=_s(f["AI"]))
            vid = _insert(con, "ventas", v)
            res["ventas"] += 1
            if generar_asientos:
                _asiento_seguro(con, "VENTA", vid, res)

    if "RCPLE" in wb.sheetnames:
        for f in Lector(wb["RCPLE"]).filas(8, max_col="AS"):
            total = _f(f["V"])
            if not total or not _iso(f["E"]):
                continue
            c = dict(mes=int(_f(f["B"]) or 1), correlativo=int(_f(f["C"])), fecha_emision=_iso(f["E"]),
                     fecha_vencimiento=_iso(f["F"]), tipo_cp=_s(f["G"]).zfill(2), serie=_s(f["H"]),
                     numero=_s(f["I"]), tipo_doc=_s(f["J"]), num_doc=_s(f["K"]), nombre=_s(f["N"]),
                     cuenta=_s(f["O"]) or "6011", cuenta_destino=_s(f["Z"]), tasa_igv=_f(f["Q"]),
                     base=_f(f["R"]), igv=_f(f["S"]), no_gravada=_f(f["T"]), otros=_f(f["U"]),
                     total=total, total_me=_f(f["W"]), tipo_cambio=_f(f["X"]) or 1,
                     moneda="USD" if _f(f["W"]) else "PEN", percepcion=_f(f["Y"]),
                     cod_detraccion=_s(f["AD"]), constancia=_s(f["AE"]), fecha_constancia=_iso(f["AF"]),
                     detraccion=_f(f["AG"]), ref_fecha=_iso(f["AI"]), ref_tipo=_s(f["AJ"]),
                     ref_serie=_s(f["AK"]), ref_numero=_s(f["AL"]), fecha_pago=_iso(f["AN"]),
                     medio_pago="001" if _iso(f["AN"]) else "")
            cid = _insert(con, "compras", c)
            res["compras"] += 1
            if generar_asientos:
                _asiento_seguro(con, "COMPRA", cid, res)

    if importar_diario and "DIARIO" in wb.sheetnames:
        grupos: "OrderedDict[tuple, dict]" = OrderedDict()
        for f in Lector(wb["DIARIO"]).filas(8, max_col="P"):
            d, h = _f(f["O"]), _f(f["P"])
            if not (d or h) or f["K"] is None:
                continue
            fecha = _iso(f["E"])
            mes = int(_f(f["A"])) or (int(fecha[5:7]) if fecha else 1)
            clave = (mes, int(_f(f["D"])))
            g = grupos.setdefault(clave, dict(fecha=fecha, glosa=_s(f["F"]), lineas=[]))
            g["lineas"].append(Linea(_s(f["K"]), debe=d, haber=h, glosa=_s(f["F"]),
                                     num_doc=_s(f["I"]), centro_costo=_s(f["J"])))
        for (mes, num), g in grupos.items():
            for l in g["lineas"]:
                if not con.execute("SELECT 1 FROM cuentas WHERE codigo=?", (l.cuenta,)).fetchone():
                    con.execute("INSERT INTO cuentas(codigo, nombre) VALUES (?,?)",
                                (l.cuenta, "(importada sin nombre)"))
                    res["advertencias"].append(f"Cuenta {l.cuenta} creada sin nombre (asiento {mes}-{num}).")
            try:
                origen = "APERTURA" if mes == 1 and num == 1 else "IMPORT"
                registrar_asiento(con, mes, g["fecha"] or f"{db.empresa(con)['ejercicio']}-{mes:02d}-01",
                                  g["glosa"][:200], g["lineas"], origen=origen)
                res["asientos"] += 1
            except ErrorContable as e:
                res["advertencias"].append(f"Asiento {mes}-{num} no importado: {e}")
    wb.close()
    con.commit()
    return res


def _insert(con, tabla, datos: dict) -> int:
    cols = ", ".join(datos)
    marcas = ", ".join("?" for _ in datos)
    return con.execute(f"INSERT INTO {tabla}({cols}) VALUES ({marcas})", tuple(datos.values())).lastrowid


def _asiento_seguro(con, tipo, rid, res):
    from .contabilidad import asiento_compra, asiento_venta
    tabla = "ventas" if tipo == "VENTA" else "compras"
    fila = dict(con.execute(f"SELECT * FROM {tabla} WHERE id=?", (rid,)).fetchone())
    try:
        aid = asiento_venta(con, fila) if tipo == "VENTA" else asiento_compra(con, fila)
        con.execute(f"UPDATE {tabla} SET asiento_id=? WHERE id=?", (aid, rid))
        res["asientos"] += 1
    except ErrorContable as e:
        res["advertencias"].append(f"{tipo} {fila['serie']}-{fila['numero']}: {e}")
