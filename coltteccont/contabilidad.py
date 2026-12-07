"""Libro diario, asientos automáticos y reportes (mayor, balance, EE.FF.).

Sustituye las hojas DIARIO, BC, EEGGPP, BHISTORICO, LIBRO CAJA y PLEPCGE,
que en el Excel dependían de SUMIF sobre rangos fijos (filas 8 a 6305).
"""
import sqlite3
from dataclasses import dataclass

from . import parametros as P
from .calculos import r2, desglosar_desde_total, igv_desde_base, detraccion

TOLERANCIA = 0.005


class ErrorContable(ValueError):
    pass


@dataclass
class Linea:
    cuenta: str
    debe: float = 0.0
    haber: float = 0.0
    glosa: str = ""
    tipo_doc: str = ""
    num_doc: str = ""
    tipo_cp: str = "00"
    serie: str = "0000"
    numero: str = "000"
    centro_costo: str = ""


# ------------------------------------------------------------------ asientos
def siguiente_numero(con: sqlite3.Connection, mes: int) -> int:
    r = con.execute("SELECT COALESCE(MAX(numero),0)+1 AS n FROM asientos WHERE mes=?", (mes,)).fetchone()
    return r["n"]


def validar_lineas(con: sqlite3.Connection, lineas: list[Linea]) -> None:
    if len(lineas) < 2:
        raise ErrorContable("Un asiento necesita al menos dos líneas.")
    td = r2(sum(l.debe for l in lineas))
    th = r2(sum(l.haber for l in lineas))
    if abs(td - th) > TOLERANCIA:
        raise ErrorContable(f"Asiento descuadrado: Debe {td:,.2f} ≠ Haber {th:,.2f}")
    for l in lineas:
        if l.debe < 0 or l.haber < 0:
            raise ErrorContable(f"Importes negativos en la cuenta {l.cuenta}.")
        if l.debe and l.haber:
            raise ErrorContable(f"La cuenta {l.cuenta} tiene Debe y Haber en la misma línea.")
        if not con.execute("SELECT 1 FROM cuentas WHERE codigo=?", (l.cuenta,)).fetchone():
            raise ErrorContable(f"La cuenta {l.cuenta} no existe en el plan de cuentas.")


def registrar_asiento(con: sqlite3.Connection, mes: int, fecha: str, glosa: str,
                      lineas: list[Linea], libro: str = P.LIBRO_DIARIO,
                      origen: str = "MANUAL", asiento_id: int | None = None) -> int:
    lineas = [l for l in lineas if r2(l.debe) or r2(l.haber)]
    validar_lineas(con, lineas)
    if asiento_id:
        con.execute("UPDATE asientos SET mes=?, fecha=?, glosa=?, libro=? WHERE id=?",
                    (mes, fecha, glosa, libro, asiento_id))
        con.execute("DELETE FROM asiento_lineas WHERE asiento_id=?", (asiento_id,))
    else:
        cur = con.execute(
            "INSERT INTO asientos(mes, numero, fecha, glosa, libro, origen) VALUES (?,?,?,?,?,?)",
            (mes, siguiente_numero(con, mes), fecha, glosa, libro, origen))
        asiento_id = cur.lastrowid
    for l in lineas:
        con.execute(
            """INSERT INTO asiento_lineas(asiento_id, cuenta, debe, haber, glosa, tipo_doc, num_doc,
               tipo_cp, serie, numero, centro_costo) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (asiento_id, l.cuenta, r2(l.debe), r2(l.haber), l.glosa or glosa, l.tipo_doc, l.num_doc,
             l.tipo_cp, l.serie, l.numero, l.centro_costo))
    return asiento_id


def eliminar_asiento(con: sqlite3.Connection, asiento_id: int) -> None:
    con.execute("DELETE FROM asientos WHERE id=?", (asiento_id,))


# ----------------------------------------------------- ventas y compras
def completar_venta(v: dict, p: dict, porcentaje_det: float = 0.0) -> dict:
    """Calcula los importes derivados de una venta (lógica de la hoja RVPLE)."""
    v = dict(v)
    tc = float(v.get("tipo_cambio") or 1)
    if v.get("moneda") == "USD" and float(v.get("total_me") or 0):
        v["total"] = r2(float(v["total_me"]) * tc)
    total = float(v.get("total") or 0)
    tasa = float(v.get("tasa_igv") if v.get("tasa_igv") not in (None, "") else p["IGV_TASA"])
    v["tasa_igv"] = tasa
    no_grav = sum(float(v.get(k) or 0) for k in ("exportacion", "exonerada", "inafecta"))
    if total and not float(v.get("base") or 0):
        v["base"], v["igv"] = desglosar_desde_total(total - no_grav, tasa)
    else:
        v["base"] = r2(float(v.get("base") or 0))
        v["igv"] = igv_desde_base(v["base"], tasa)
        v["total"] = r2(v["base"] + v["igv"] + no_grav)
    v["detraccion"] = detraccion(float(v["total"]), porcentaje_det, p["DETRACCION_MINIMO"]) if porcentaje_det else 0.0
    return v


def completar_compra(c: dict, p: dict, porcentaje_det: float = 0.0) -> dict:
    """Calcula los importes derivados de una compra (lógica de la hoja RCPLE)."""
    c = dict(c)
    tc = float(c.get("tipo_cambio") or 1)
    tasa = float(c.get("tasa_igv") if c.get("tasa_igv") not in (None, "") else p["IGV_TASA"])
    c["tasa_igv"] = tasa
    if c.get("moneda") == "USD" and float(c.get("total_me") or 0) and not float(c.get("base") or 0):
        total = r2(float(c["total_me"]) * tc)
        c["base"], c["igv"] = desglosar_desde_total(total - float(c.get("no_gravada") or 0), tasa)
    else:
        c["base"] = r2(float(c.get("base") or 0))
        c["igv"] = igv_desde_base(c["base"], tasa, float(c.get("otros") or 0))
    c["total"] = r2(c["base"] + c["igv"] + float(c.get("no_gravada") or 0) + float(c.get("otros") or 0))
    c["detraccion"] = detraccion(c["total"], porcentaje_det, p["DETRACCION_MINIMO"]) if porcentaje_det else 0.0
    return c


def asiento_venta(con: sqlite3.Connection, v: dict) -> int:
    """Debe 1212 total / Haber 40111 IGV / Haber 70xx valor de venta.

    Para notas de crédito (tipo 07) el asiento se invierte.
    """
    doc = dict(tipo_doc=v.get("tipo_doc") or "", num_doc=v.get("num_doc") or "",
               tipo_cp=v.get("tipo_cp") or "01", serie=v.get("serie") or "", numero=v.get("numero") or "")
    ingreso = r2(v["base"] + v["exportacion"] + v["exonerada"] + v["inafecta"])
    lineas = [
        Linea(P.CUENTAS_DEFAULT["CXC_FACTURAS"], debe=v["total"], **doc),
        Linea(P.CUENTAS_DEFAULT["IGV"], haber=v["igv"], **doc),
        Linea(v.get("cuenta") or "70321", haber=ingreso, **doc),
    ]
    if v.get("tipo_cp") == "07":
        lineas = [Linea(l.cuenta, debe=l.haber, haber=l.debe, **doc) for l in lineas]
    glosa = f"Venta {v.get('tipo_cp')}-{v.get('serie')}-{v.get('numero')} {v.get('nombre') or ''}".strip()
    return registrar_asiento(con, int(v["mes"]), v["fecha_emision"], glosa[:200], lineas,
                             libro=P.LIBRO_VENTAS, origen="VENTA", asiento_id=v.get("asiento_id"))


def asiento_compra(con: sqlite3.Connection, c: dict) -> int:
    """Debe 6x base / Debe 40111 IGV / Haber 4212 total, y el destino 9x / 791."""
    doc = dict(tipo_doc=c.get("tipo_doc") or "", num_doc=c.get("num_doc") or "",
               tipo_cp=c.get("tipo_cp") or "01", serie=c.get("serie") or "", numero=c.get("numero") or "")
    gasto = r2(c["base"] + c["no_gravada"] + c["otros"])
    lineas = [
        Linea(c.get("cuenta") or "6011", debe=gasto, **doc),
        Linea(P.CUENTAS_DEFAULT["IGV"], debe=c["igv"], **doc),
        Linea(P.CUENTAS_DEFAULT["CXP_FACTURAS"], haber=c["total"], **doc),
    ]
    destino = (c.get("cuenta_destino") or "").strip()
    cuenta = str(c.get("cuenta") or "")
    if cuenta[:2] in {"62", "63", "64", "65", "66", "67", "68"}:
        # Destino automático: 67 -> 97 gastos financieros, resto -> 94 administración
        if not destino:
            fin = "97" if con.execute("SELECT 1 FROM cuentas WHERE codigo='97'").fetchone() else "96"
            destino = fin if cuenta.startswith("67") else "94"
        lineas += [Linea(destino, debe=gasto, **doc),
                   Linea(P.CUENTAS_DEFAULT["CARGAS_IMPUTABLES"], haber=gasto, **doc)]
    if c.get("tipo_cp") == "07":
        lineas = [Linea(l.cuenta, debe=l.haber, haber=l.debe, **doc) for l in lineas]
    glosa = f"Compra {c.get('tipo_cp')}-{c.get('serie')}-{c.get('numero')} {c.get('nombre') or ''}".strip()
    return registrar_asiento(con, int(c["mes"]), c["fecha_emision"], glosa[:200], lineas,
                             libro=P.LIBRO_COMPRAS, origen="COMPRA", asiento_id=c.get("asiento_id"))


def comprobante_duplicado(con: sqlite3.Connection, tabla: str, v: dict) -> bool:
    """Equivale a la columna 'Doc' (COUNTIF) del Excel: RUC+tipo+serie+número repetido."""
    r = con.execute(
        f"SELECT 1 FROM {tabla} WHERE num_doc=? AND tipo_cp=? AND serie=? AND numero=? AND id<>?",
        (v.get("num_doc"), v.get("tipo_cp"), v.get("serie"), v.get("numero"), v.get("id") or 0)).fetchone()
    return r is not None


# ------------------------------------------------------------------ reportes
def movimientos(con: sqlite3.Connection, mes_desde: int = 1, mes_hasta: int = 12, prefijo: str = ""):
    return con.execute(
        """SELECT a.mes, a.numero, a.fecha, a.libro, l.cuenta, l.glosa, l.debe, l.haber,
                  l.tipo_cp, l.serie, l.numero AS num_cp, l.num_doc
             FROM asiento_lineas l JOIN asientos a ON a.id = l.asiento_id
            WHERE a.mes BETWEEN ? AND ? AND l.cuenta LIKE ?
            ORDER BY l.cuenta, a.fecha, a.mes, a.numero, l.id""",
        (mes_desde, mes_hasta, f"{prefijo}%")).fetchall()


def libro_mayor(con: sqlite3.Connection, mes_desde=1, mes_hasta=12, prefijo=""):
    """Lista de (cuenta, nombre, [filas con saldo acumulado])."""
    out, actual, filas, saldo = [], None, [], 0.0
    for m in movimientos(con, mes_desde, mes_hasta, prefijo):
        if m["cuenta"] != actual:
            if actual is not None:
                out.append((actual, nombre(con, actual), filas))
            actual, filas, saldo = m["cuenta"], [], 0.0
        saldo = r2(saldo + m["debe"] - m["haber"])
        filas.append(dict(m) | {"saldo": saldo})
    if actual is not None:
        out.append((actual, nombre(con, actual), filas))
    return out


def nombre(con, codigo):
    r = con.execute("SELECT nombre FROM cuentas WHERE codigo=?", (codigo,)).fetchone()
    return r["nombre"] if r else ""


# Clasificación de la hoja de trabajo (hoja BC del Excel)
# 69 se incluye también en naturaleza para que el costo de ventas no se pierda
# cuando el inventario se lleva en forma permanente (20 Dr / 61 Cr al ingreso).
NATURALEZA = {f"{i}" for i in range(60, 70)} | {f"{i}" for i in range(70, 79)}
FUNCION_PERDIDA = {"69"} | {f"{i}" for i in range(90, 98)}
FUNCION_GANANCIA = {"70", "73", "74", "75", "76", "77"}


def balance_comprobacion(con: sqlite3.Connection, mes_hasta: int = 12):
    filas = con.execute(
        """SELECT l.cuenta, SUM(l.debe) d, SUM(l.haber) h
             FROM asiento_lineas l JOIN asientos a ON a.id = l.asiento_id
            WHERE a.mes <= ? GROUP BY l.cuenta ORDER BY l.cuenta""", (mes_hasta,)).fetchall()
    out = []
    for f in filas:
        d, h = r2(f["d"]), r2(f["h"])
        sd, sa = (r2(d - h), 0.0) if d > h else (0.0, r2(h - d))
        el = f["cuenta"][:2]
        fila = dict(cuenta=f["cuenta"], nombre=nombre(con, f["cuenta"]), debe=d, haber=h,
                    deudor=sd, acreedor=sa, activo=0.0, pasivo=0.0,
                    perd_nat=0.0, gan_nat=0.0, perd_fun=0.0, gan_fun=0.0)
        if el < "60":
            fila["activo"], fila["pasivo"] = sd, sa
        if el in NATURALEZA:
            fila["perd_nat"], fila["gan_nat"] = sd, sa
        if el in FUNCION_PERDIDA or el in FUNCION_GANANCIA:
            fila["perd_fun"], fila["gan_fun"] = sd, sa
        out.append(fila)
    return out


def totales_balance(filas):
    claves = ("debe", "haber", "deudor", "acreedor", "activo", "pasivo",
              "perd_nat", "gan_nat", "perd_fun", "gan_fun")
    t = {k: r2(sum(f[k] for f in filas)) for k in claves}
    t["resultado_naturaleza"] = r2(t["gan_nat"] - t["perd_nat"])
    t["resultado_funcion"] = r2(t["gan_fun"] - t["perd_fun"])
    t["resultado_inventario"] = r2(t["activo"] - t["pasivo"])
    return t


def saldo_elemento(filas, prefijos, lado="acreedor"):
    s = 0.0
    for f in filas:
        if any(f["cuenta"].startswith(p) for p in prefijos):
            s += f["acreedor"] - f["deudor"] if lado == "acreedor" else f["deudor"] - f["acreedor"]
    return r2(s)


def estado_resultados_funcion(con: sqlite3.Connection, mes_hasta: int = 12, impuesto_renta: float = 0.0):
    """Hoja EEGGPP: estado de resultados por función."""
    bc = balance_comprobacion(con, mes_hasta)
    ventas = saldo_elemento(bc, ["70"])
    descuentos = -saldo_elemento(bc, ["74"], "deudor")
    costo = -saldo_elemento(bc, ["69"], "deudor")
    adm = -saldo_elemento(bc, ["94"], "deudor")
    vta = -saldo_elemento(bc, ["95"], "deudor")
    fin = -saldo_elemento(bc, ["96", "97"], "deudor")
    otros_ing = saldo_elemento(bc, ["73", "75", "76"])
    ing_fin = saldo_elemento(bc, ["77"])
    lineas = [
        ("Ventas netas", r2(ventas + descuentos)),
        ("Costo de ventas", costo),
    ]
    ub = r2(ventas + descuentos + costo)
    lineas.append(("UTILIDAD BRUTA", ub))
    lineas += [("Gastos de administración", adm), ("Gastos de ventas", vta)]
    uo = r2(ub + adm + vta)
    lineas.append(("UTILIDAD DE OPERACIÓN", uo))
    lineas += [("Gastos financieros", fin), ("Ingresos financieros", ing_fin), ("Otros ingresos", otros_ing)]
    uai = r2(uo + fin + ing_fin + otros_ing)
    lineas.append(("UTILIDAD ANTES DE IMPUESTOS", uai))
    lineas.append(("Impuesto a la renta", r2(-impuesto_renta)))
    lineas.append(("UTILIDAD (PÉRDIDA) DEL EJERCICIO", r2(uai - impuesto_renta)))
    return lineas, uai


def balance_general(con: sqlite3.Connection, mes_hasta: int = 12, resultado: float | None = None):
    """Hoja BHISTORICO: situación financiera agrupada por elemento de 2 dígitos."""
    bc = balance_comprobacion(con, mes_hasta)
    t = totales_balance(bc)
    if resultado is None:
        resultado = t["resultado_inventario"]
    grupos: dict[str, float] = {}
    for f in bc:
        el = f["cuenta"][:2]
        if el >= "60":
            continue
        grupos[el] = r2(grupos.get(el, 0) + f["deudor"] - f["acreedor"])
    activo, pasivo, patrimonio = [], [], []
    for el, saldo in sorted(grupos.items()):
        if el.startswith("5"):
            patrimonio.append((el, nombre(con, el), r2(-saldo)))
        elif el < "40" and (saldo >= 0 or el == "39"):
            activo.append((el, nombre(con, el), saldo))
        elif el < "40":
            pasivo.append((el, nombre(con, el), r2(-saldo)))
        elif saldo > 0:
            activo.append((el, nombre(con, el) + " (saldo deudor)", saldo))
        else:
            pasivo.append((el, nombre(con, el), r2(-saldo)))
    patrimonio.append(("RE", "Resultado del ejercicio", r2(resultado)))
    ta = r2(sum(x[2] for x in activo))
    tp = r2(sum(x[2] for x in pasivo))
    tpat = r2(sum(x[2] for x in patrimonio))
    return dict(activo=activo, pasivo=pasivo, patrimonio=patrimonio,
                total_activo=ta, total_pasivo=tp, total_patrimonio=tpat,
                cuadra=abs(ta - tp - tpat) < 0.05)
