"""Determinación mensual (hoja PDT) y anual (hojas IR e ITAN) desde la base de datos."""
import sqlite3

from . import db
from .calculos import (MesIGV, RentaAnual, impuesto_renta_anual, itan, liquidar_igv_anual,
                       pago_a_cuenta, r2, tasa_pago_cuenta)
from .contabilidad import estado_resultados_funcion


def _signo(tipo_cp_col: str) -> str:
    # Las notas de crédito (07) restan
    return f"(CASE WHEN {tipo_cp_col}='07' THEN -1 ELSE 1 END)"


def resumen_mensual(con: sqlite3.Connection) -> list[dict]:
    emp = db.empresa(con)
    p = db.params(con)
    s = _signo("tipo_cp")
    ventas = {r["mes"]: r for r in con.execute(
        f"""SELECT mes, SUM({s}*base) base, SUM({s}*igv) igv,
                   SUM({s}*(exportacion+exonerada+inafecta)) nograv, SUM({s}*retencion_igv) ret
              FROM ventas WHERE estado<>'2' GROUP BY mes""")}
    compras = {r["mes"]: r for r in con.execute(
        f"""SELECT mes, SUM({s}*base) base, SUM({s}*igv) igv, SUM(percepcion) percep
              FROM compras WHERE estado<>'2' GROUP BY mes""")}
    manual = {r["mes"]: r for r in con.execute("SELECT * FROM pdt_mensual")}

    meses = []
    for m in range(1, 13):
        v, c, x = ventas.get(m), compras.get(m), manual.get(m)
        meses.append(MesIGV(
            mes=m,
            ventas_gravadas=r2(v["base"]) if v else 0.0,
            ventas_no_gravadas=r2(v["nograv"]) if v else 0.0,
            igv_ventas=r2(v["igv"]) if v else 0.0,
            compras_gravadas=r2(c["base"]) if c else 0.0,
            igv_compras=r2(c["igv"]) if c else 0.0,
            percepciones_mes=r2(c["percep"]) if c else 0.0,
            retenciones_mes=r2((x["retenciones_mes"] if x else 0) + (v["ret"] if v else 0)),
        ))
    liquidar_igv_anual(meses)

    acumulado = 0.0
    salida = []
    for mi in meses:
        ingresos = r2(mi.ventas_gravadas + mi.ventas_no_gravadas)
        acumulado += ingresos
        tasa = tasa_pago_cuenta(emp["regimen"], p, acumulado, emp["coeficiente_renta"])
        pac = pago_a_cuenta(ingresos, tasa)
        x = manual.get(mi.mes)
        comp = (x["compensacion_itan"] + x["compensacion_saldo_favor_renta"]) if x else 0.0
        salida.append(dict(
            mes=mi.mes, ventas_gravadas=mi.ventas_gravadas, ventas_no_gravadas=mi.ventas_no_gravadas,
            igv_ventas=mi.igv_ventas, compras_gravadas=mi.compras_gravadas, igv_compras=mi.igv_compras,
            impuesto_resultante=mi.impuesto_resultante, saldo_favor_anterior=mi.saldo_favor_anterior,
            percepciones=mi.percep_aplicadas, retenciones=mi.reten_aplicadas,
            saldo_favor_siguiente=mi.saldo_favor_siguiente, igv_a_pagar=mi.igv_a_pagar,
            igv_pagado=x["igv_pagado"] if x else 0.0,
            ingresos_renta=ingresos, tasa_renta=tasa, renta_resultante=pac,
            renta_compensaciones=comp, renta_a_pagar=max(pac - comp, 0),
            renta_pagada=x["renta_pagada"] if x else 0.0,
            alerta=("Supera 300 UIT: revise coeficiente" if emp["regimen"] == "RMT"
                    and acumulado > p["RMT_PAGO_CUENTA_LIMITE_UIT"] * p["UIT"] else "")
                   + ("; supera 1 700 UIT: pasa al Régimen General" if emp["regimen"] == "RMT"
                      and acumulado > p["RMT_LIMITE_INGRESOS_UIT"] * p["UIT"] else ""),
        ))
    return salida


def renta_anual(con: sqlite3.Connection, adiciones=0.0, deducciones=0.0, perdidas=0.0,
                participacion=0.0, itan_aplicado=0.0, saldo_favor_anterior=0.0) -> RentaAnual:
    emp = db.empresa(con)
    p = db.params(con)
    _, utilidad = estado_resultados_funcion(con)
    # Adiciones automáticas: multas/sanciones (6592) igual que la hoja IR
    multas = con.execute("SELECT COALESCE(SUM(debe-haber),0) s FROM asiento_lineas WHERE cuenta LIKE '6592%'"
                         ).fetchone()["s"]
    pagos = sum(m["renta_pagada"] or m["renta_a_pagar"] for m in resumen_mensual(con))
    d = RentaAnual(utilidad_contable=utilidad, adiciones=adiciones + multas, deducciones=deducciones,
                   perdidas_compensables=perdidas, participacion_trabajadores=participacion,
                   pagos_a_cuenta=pagos, itan_aplicado=itan_aplicado,
                   saldo_favor_anterior=saldo_favor_anterior)
    return impuesto_renta_anual(d, emp["regimen"] if emp["regimen"] in ("RMT", "GENERAL") else "GENERAL", p)


def calcular_itan(con: sqlite3.Connection, activo_neto: float, deducciones: float = 0.0) -> dict:
    return itan(activo_neto, deducciones, db.params(con))
