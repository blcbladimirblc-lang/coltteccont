"""Reportes listos para pantalla y Excel: cada uno devuelve (título, columnas, filas)."""
from . import contabilidad as C
from . import tributos
from .calculos import r2

MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Setiembre", "Octubre", "Noviembre", "Diciembre"]


def registro_ventas(con, d=1, h=12):
    filas = [dict(r) for r in con.execute(
        "SELECT * FROM ventas WHERE mes BETWEEN ? AND ? ORDER BY mes, fecha_emision, serie, numero", (d, h))]
    cols = [("mes", "Mes"), ("correlativo", "N° Reg."), ("fecha_emision", "F. emisión"), ("tipo_cp", "Tipo"),
            ("serie", "Serie"), ("numero", "Número"), ("tipo_doc", "T. doc"), ("num_doc", "N° doc"),
            ("nombre", "Cliente"), ("exportacion", "Exportación"), ("base", "Base imponible"),
            ("exonerada", "Exonerada"), ("inafecta", "Inafecta"), ("igv", "IGV"), ("total", "Total"),
            ("tipo_cambio", "T/C"), ("detraccion", "Detracción"), ("retencion_igv", "Retención")]
    _totales(filas, ["exportacion", "base", "exonerada", "inafecta", "igv", "total", "detraccion"], "nombre")
    return "FORMATO 14.1: REGISTRO DE VENTAS E INGRESOS", cols, filas


def registro_compras(con, d=1, h=12):
    filas = [dict(r) | {"bancarizar": ""} for r in con.execute(
        "SELECT * FROM compras WHERE mes BETWEEN ? AND ? ORDER BY mes, fecha_emision, serie, numero", (d, h))]
    from . import db
    p = db.params(con)
    from .calculos import requiere_bancarizacion
    for f in filas:
        if requiere_bancarizacion(f["total_me"] if f["moneda"] == "USD" else f["total"], f["moneda"],
                                  p["BANCARIZACION_PEN"], p["BANCARIZACION_USD"]) and not f["medio_pago"]:
            f["bancarizar"] = "FALTA"
    cols = [("mes", "Mes"), ("correlativo", "N° Reg."), ("fecha_emision", "F. emisión"), ("tipo_cp", "Tipo"),
            ("serie", "Serie"), ("numero", "Número"), ("num_doc", "RUC"), ("nombre", "Proveedor"),
            ("cuenta", "Cuenta"), ("base", "Base imponible"), ("igv", "IGV"), ("no_gravada", "No gravada"),
            ("otros", "Otros"), ("total", "Total"), ("percepcion", "Percepción"), ("detraccion", "Detracción"),
            ("constancia", "Constancia"), ("bancarizar", "Bancarización")]
    _totales(filas, ["base", "igv", "no_gravada", "otros", "total", "percepcion", "detraccion"], "nombre")
    return "FORMATO 8.1: REGISTRO DE COMPRAS", cols, filas


def libro_diario(con, d=1, h=12):
    filas = [dict(r) for r in con.execute(
        """SELECT a.mes, a.numero, a.fecha, a.libro, l.glosa, l.cuenta, c.nombre, l.debe, l.haber
             FROM asientos a JOIN asiento_lineas l ON l.asiento_id=a.id
             LEFT JOIN cuentas c ON c.codigo=l.cuenta
            WHERE a.mes BETWEEN ? AND ? ORDER BY a.mes, a.numero, l.id""", (d, h))]
    cols = [("mes", "Mes"), ("numero", "Asiento"), ("fecha", "Fecha"), ("libro", "Libro"),
            ("glosa", "Glosa"), ("cuenta", "Cuenta"), ("nombre", "Denominación"),
            ("debe", "Debe"), ("haber", "Haber")]
    _totales(filas, ["debe", "haber"], "nombre")
    return "FORMATO 5.1: LIBRO DIARIO", cols, filas


def libro_mayor(con, d=1, h=12, prefijo=""):
    filas = []
    for cuenta, nombre, movs in C.libro_mayor(con, d, h, prefijo):
        filas.append(dict(cuenta=cuenta, glosa=nombre, _negrita=True))
        for m in movs:
            filas.append(dict(cuenta="", fecha=m["fecha"], mes=m["mes"], numero=m["numero"],
                              glosa=m["glosa"], debe=m["debe"], haber=m["haber"], saldo=m["saldo"]))
    cols = [("cuenta", "Cuenta"), ("mes", "Mes"), ("numero", "Asiento"), ("fecha", "Fecha"),
            ("glosa", "Descripción"), ("debe", "Debe"), ("haber", "Haber"), ("saldo", "Saldo")]
    return "FORMATO 6.1: LIBRO MAYOR", cols, filas


def caja_bancos(con, d=1, h=12):
    t, cols, filas = libro_mayor(con, d, h, "10")
    return "FORMATO 1.1/1.2: LIBRO CAJA Y BANCOS", cols, filas


def balance_comprobacion(con, d=1, h=12):
    filas = C.balance_comprobacion(con, h)
    t = C.totales_balance(filas)
    if filas:
        filas.append(dict(nombre="TOTALES", _negrita=True, **{k: t[k] for k in t if k in filas[0]}))
        filas.append(dict(nombre="Resultado (naturaleza / función / inventario)", _negrita=True,
                          gan_nat=t["resultado_naturaleza"], gan_fun=t["resultado_funcion"],
                          activo=t["resultado_inventario"]))
    cols = [("cuenta", "Cuenta"), ("nombre", "Denominación"), ("debe", "Debe"), ("haber", "Haber"),
            ("deudor", "Saldo deudor"), ("acreedor", "Saldo acreedor"), ("activo", "Activo"),
            ("pasivo", "Pasivo y patrim."), ("perd_nat", "Pérdida naturaleza"), ("gan_nat", "Ganancia naturaleza"),
            ("perd_fun", "Pérdida función"), ("gan_fun", "Ganancia función")]
    return f"BALANCE DE COMPROBACIÓN AL MES {h:02d}", cols, filas


def estado_resultados(con, d=1, h=12):
    lineas, _ = C.estado_resultados_funcion(con, h)
    filas = [dict(concepto=c, importe=v, _negrita=c.isupper()) for c, v in lineas]
    return "ESTADO DE RESULTADOS POR FUNCIÓN", [("concepto", "Concepto"), ("importe", "Importe S/")], filas


def situacion_financiera(con, d=1, h=12):
    bg = C.balance_general(con, h)
    filas = [dict(concepto="ACTIVO", _negrita=True)]
    filas += [dict(codigo=c, concepto=n, importe=v) for c, n, v in bg["activo"]]
    filas.append(dict(concepto="TOTAL ACTIVO", importe=bg["total_activo"], _negrita=True))
    filas.append(dict(concepto="PASIVO", _negrita=True))
    filas += [dict(codigo=c, concepto=n, importe=v) for c, n, v in bg["pasivo"]]
    filas.append(dict(concepto="TOTAL PASIVO", importe=bg["total_pasivo"], _negrita=True))
    filas.append(dict(concepto="PATRIMONIO", _negrita=True))
    filas += [dict(codigo=c, concepto=n, importe=v) for c, n, v in bg["patrimonio"]]
    filas.append(dict(concepto="TOTAL PATRIMONIO", importe=bg["total_patrimonio"], _negrita=True))
    filas.append(dict(concepto="TOTAL PASIVO Y PATRIMONIO",
                      importe=r2(bg["total_pasivo"] + bg["total_patrimonio"]), _negrita=True))
    if not bg["cuadra"]:
        filas.append(dict(concepto="⚠ El balance no cuadra: revise asientos descuadrados o cuentas 9x/79"))
    return "ESTADO DE SITUACIÓN FINANCIERA", [("codigo", "Elem."), ("concepto", "Concepto"),
                                              ("importe", "Importe S/")], filas


def pdt_621(con, d=1, h=12):
    filas = [dict(f, mes_nombre=MESES[f["mes"]]) for f in tributos.resumen_mensual(con) if d <= f["mes"] <= h]
    _totales(filas, ["ventas_gravadas", "ventas_no_gravadas", "igv_ventas", "compras_gravadas", "igv_compras",
                     "igv_a_pagar", "ingresos_renta", "renta_a_pagar"], "mes_nombre")
    cols = [("mes_nombre", "Mes"), ("ventas_gravadas", "Ventas gravadas"),
            ("ventas_no_gravadas", "Ventas no grav./export."), ("igv_ventas", "IGV ventas"),
            ("compras_gravadas", "Compras gravadas"), ("igv_compras", "IGV compras"),
            ("impuesto_resultante", "Impuesto resultante"), ("saldo_favor_anterior", "Saldo a favor ant."),
            ("percepciones", "Percepciones aplic."), ("retenciones", "Retenciones aplic."),
            ("saldo_favor_siguiente", "Saldo a favor sig."), ("igv_a_pagar", "IGV a pagar"),
            ("ingresos_renta", "Base renta"), ("tasa_renta", "Tasa/coef."), ("renta_a_pagar", "Renta a pagar"),
            ("alerta", "Alertas")]
    return "DETERMINACIÓN MENSUAL IGV - RENTA (PDT 621)", cols, filas


def _totales(filas, claves, etiqueta):
    if not filas:
        return
    tot = {k: r2(sum(float(f.get(k) or 0) for f in filas)) for k in claves}
    filas.append(dict(tot, **{etiqueta: "TOTALES", "_negrita": True}))


REPORTES = {
    "Registro de Ventas (14.1)": registro_ventas,
    "Registro de Compras (8.1)": registro_compras,
    "Libro Diario (5.1)": libro_diario,
    "Libro Mayor (6.1)": libro_mayor,
    "Caja y Bancos (1.1/1.2)": caja_bancos,
    "Balance de Comprobación": balance_comprobacion,
    "Estado de Resultados por Función": estado_resultados,
    "Estado de Situación Financiera": situacion_financiera,
    "IGV y Renta mensual (PDT 621)": pdt_621,
}


def cuentas_por_cobrar(con, d=1, h=12):
    from . import tesoreria
    filas = tesoreria.pendientes(con, "ventas")
    _totales(filas, ["total", "cancelado", "saldo"], "nombre")
    return "CUENTAS POR COBRAR (SALDOS POR DOCUMENTO)", _COLS_PEND, filas


def cuentas_por_pagar(con, d=1, h=12):
    from . import tesoreria
    filas = tesoreria.pendientes(con, "compras")
    _totales(filas, ["total", "cancelado", "saldo"], "nombre")
    return "CUENTAS POR PAGAR (SALDOS POR DOCUMENTO)", _COLS_PEND, filas


def activos_fijos(con, d=1, h=12):
    from . import activos
    filas = activos.cuadro(con, h)
    _totales(filas, ["costo", "depreciacion_inicial", "depreciacion_ejercicio", "depreciacion_acumulada",
                     "valor_neto"], "descripcion")
    cols = [("codigo", "Código"), ("descripcion", "Descripción"), ("cuenta_activo", "Cuenta"),
            ("fecha_adquisicion", "F. adquisición"), ("fecha_inicio_uso", "Inicio de uso"), ("costo", "Costo"),
            ("tasa_pct", "% dep."), ("depreciacion_inicial", "Dep. acum. inicial"),
            ("depreciacion_ejercicio", "Dep. del ejercicio"), ("depreciacion_acumulada", "Dep. acumulada"),
            ("valor_neto", "Valor neto")]
    return "FORMATO 7.1: REGISTRO DE ACTIVOS FIJOS", cols, filas


_COLS_PEND = [("fecha", "F. emisión"), ("documento", "Documento"), ("num_doc", "RUC/DNI"), ("nombre", "Nombre"),
              ("total", "Total"), ("detraccion", "Detracción"), ("cancelado", "Cobrado/pagado"), ("saldo", "Saldo")]

REPORTES.update({
    "Cuentas por cobrar": cuentas_por_cobrar,
    "Cuentas por pagar": cuentas_por_pagar,
    "Activos fijos (7.1)": activos_fijos,
})
