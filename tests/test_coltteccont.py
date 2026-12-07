import sqlite3
from pathlib import Path

import pytest

from coltteccont import calculos as K
from coltteccont import contabilidad as C
from coltteccont import db, ple, reportes, tributos
from coltteccont.seguridad import hash_password, verificar_password

P = {k: v for k, (v, _) in __import__("coltteccont.parametros", fromlist=["x"]).DEFAULTS_2026.items()}


@pytest.fixture
def con(tmp_path):
    c = db.crear_empresa(tmp_path / "e.ctx", "20609953200", "EMPRESA DEMO SAC", 2026, "RMT", "admin", "Clave#2026")
    yield c
    c.close()


def test_password_hash():
    h, s = hash_password("secreto")
    assert verificar_password("secreto", h, s)
    assert not verificar_password("otro", h, s)


def test_desglose_igv():
    assert K.desglosar_desde_total(118.0, 0.18) == (100.0, 18.0)
    assert K.igv_desde_base(100.0, 0.18) == 18.0
    assert K.desglosar_desde_total(110.5, 0.105) == (100.0, 10.5)


def test_detraccion_redondeo_y_minimo():
    assert K.detraccion(700, 0.12) == 0
    assert K.detraccion(1180, 0.12) == 142  # 141.6 -> 142 (soles enteros)


def test_bancarizacion():
    assert K.requiere_bancarizacion(2000)
    assert not K.requiere_bancarizacion(1999.99)
    assert K.requiere_bancarizacion(500, "USD")


def test_liquidacion_igv_arrastre():
    meses = [K.MesIGV(1, igv_ventas=100, igv_compras=300),      # saldo a favor 200
             K.MesIGV(2, igv_ventas=500, igv_compras=100, percepciones_mes=50),  # 400-200=200-50=150
             K.MesIGV(3, igv_ventas=100, igv_compras=0, retenciones_mes=300)]    # 100-100 => 0, quedan 200
    K.liquidar_igv_anual(meses)
    assert meses[0].igv_a_pagar == 0 and meses[0].saldo_favor_siguiente == 200
    assert meses[1].igv_a_pagar == 150
    assert meses[2].igv_a_pagar == 0 and meses[2].reten_por_aplicar == 200


def test_pago_cuenta_rmt():
    assert K.tasa_pago_cuenta("RMT", P, 100_000) == 0.01
    assert K.tasa_pago_cuenta("RMT", P, 300 * 5500 + 1) == 0.015
    assert K.tasa_pago_cuenta("GENERAL", P, 0, 0.02) == 0.02
    assert K.pago_a_cuenta(123_456, 0.01) == 1235


def test_renta_rmt_tramos():
    d = K.impuesto_renta_anual(K.RentaAnual(utilidad_contable=100_000), "RMT", P)
    # 82,500 * 10% + 17,500 * 29.5% = 8,250 + 5,162.5
    assert d.impuesto == 13413
    g = K.impuesto_renta_anual(K.RentaAnual(utilidad_contable=100_000), "GENERAL", P)
    assert g.impuesto == 29500


def test_itan():
    r = K.itan(2_500_000, 0, P)
    assert r["itan"] == 6000
    assert round(sum(c[2] for c in r["cuotas"]), 2) == 6000


def test_flujo_contable_completo(con, tmp_path):
    p = db.params(con)
    # Apertura
    C.registrar_asiento(con, 1, "2026-01-02", "Apertura",
                        [C.Linea("1041", debe=10000), C.Linea("5011", haber=10000)], origen="APERTURA")
    v = C.completar_venta(dict(mes=1, fecha_emision="2026-01-15", tipo_cp="01", serie="F001", numero="1",
                               tipo_doc="6", num_doc="20100000001", nombre="CLIENTE SA", cuenta="70321",
                               total=11800, exportacion=0, exonerada=0, inafecta=0), p, 0.12)
    assert (v["base"], v["igv"], v["detraccion"]) == (10000, 1800, 1416)
    v["asiento_id"] = None
    aid = C.asiento_venta(con, v)
    c = C.completar_compra(dict(mes=1, fecha_emision="2026-01-20", tipo_cp="01", serie="E001", numero="9",
                                tipo_doc="6", num_doc="20100000002", nombre="PROVEEDOR SAC", cuenta="6361",
                                cuenta_destino="94", base=1000, no_gravada=0, otros=0), p)
    assert c["igv"] == 180 and c["total"] == 1180
    con.execute("INSERT INTO cuentas VALUES ('94','GASTOS ADMINISTRATIVOS')") if not db.nombre_cuenta(con, "94") else None
    C.asiento_compra(con, c)
    bc = C.balance_comprobacion(con)
    t = C.totales_balance(bc)
    assert t["debe"] == t["haber"]
    assert t["resultado_naturaleza"] == t["resultado_funcion"] == t["resultado_inventario"] == 9000
    lineas, uai = C.estado_resultados_funcion(con)
    assert uai == 9000
    bg = C.balance_general(con)
    assert bg["cuadra"]
    # Descuadre
    with pytest.raises(C.ErrorContable):
        C.registrar_asiento(con, 1, "2026-01-31", "malo", [C.Linea("1041", debe=1), C.Linea("5011", haber=2)])
    # PLE
    rutas = ple.exportar(con, tmp_path / "ple", 1)
    assert rutas[0].name == "LE2060995320020260100050100001111.txt"
    txt = rutas[0].read_text(encoding="utf-8").splitlines()
    assert txt[0].startswith("20260100|01000001|A001|1041|")
    assert all(l.count("|") == 21 for l in txt)
    # Reportes
    for nombre, fn in reportes.REPORTES.items():
        titulo, cols, filas = fn(con, 1, 12)
        assert cols and isinstance(filas, list), nombre


def test_pdt_desde_registros(con):
    p = db.params(con)
    for mes, total in ((1, 1180), (2, 2360)):
        v = C.completar_venta(dict(mes=mes, fecha_emision=f"2026-{mes:02d}-10", total=total, tipo_cp="01",
                                   serie="F001", numero=str(mes), exportacion=0, exonerada=0, inafecta=0), p)
        cols = ", ".join(k for k in v if k != "asiento_id")
        con.execute(f"INSERT INTO ventas({cols}) VALUES ({', '.join('?' for k in v if k != 'asiento_id')})",
                    tuple(v[k] for k in v if k != "asiento_id"))
    res = tributos.resumen_mensual(con)
    assert res[0]["igv_a_pagar"] == 180 and res[0]["renta_a_pagar"] == 10
    assert res[1]["igv_a_pagar"] == 360 and res[1]["renta_a_pagar"] == 20


def test_exportar_excel(con, tmp_path):
    from openpyxl import load_workbook
    from coltteccont import exportar
    t, cols, filas = reportes.pdt_621(con)
    ruta = exportar.escribir(tmp_path / "pdt.xlsx", con, t, cols, filas)
    ws = load_workbook(ruta).active
    assert ws["A3"].value == "RUC: 20609953200"
    assert ws.cell(row=6, column=1).value == "Mes"


# ------------------------------------------------------------------ v3.1
def _venta_compra(con):
    p = db.params(con)
    C.registrar_asiento(con, 1, "2026-01-02", "Apertura",
                        [C.Linea("1041", debe=10000), C.Linea("5011", haber=10000)], origen="APERTURA")
    v = C.completar_venta(dict(mes=1, fecha_emision="2026-01-15", tipo_cp="01", serie="F001", numero="1",
                               tipo_doc="6", num_doc="20100070970", nombre="CLIENTE", total=11800,
                               exportacion=0, exonerada=0, inafecta=0), p, 0.12)
    cols = [k for k in v if k != "asiento_id"]
    vid = con.execute(f"INSERT INTO ventas({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                      [v[k] for k in cols]).lastrowid
    C.asiento_venta(con, dict(con.execute("SELECT * FROM ventas WHERE id=?", (vid,)).fetchone()))
    c = C.completar_compra(dict(mes=1, fecha_emision="2026-01-20", tipo_cp="01", serie="E001", numero="9",
                                tipo_doc="6", num_doc="20131312955", nombre="PROV", cuenta="6361",
                                cuenta_destino="", base=3000, no_gravada=0, otros=0), p)
    cols = list(c)
    cid = con.execute(f"INSERT INTO compras({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                      [c[k] for k in cols]).lastrowid
    C.asiento_compra(con, dict(con.execute("SELECT * FROM compras WHERE id=?", (cid,)).fetchone()))
    return vid, cid


def test_ruc():
    assert K.ruc_valido("20609953200") and K.ruc_valido("20100070970")
    assert not K.ruc_valido("20100000001") and not K.ruc_valido("123")


def test_tesoreria(con):
    from coltteccont import tesoreria as T
    vid, cid = _venta_compra(con)
    assert len(T.pendientes(con, "ventas")) == 1
    T.registrar(con, dict(fecha="2026-01-25", tipo="DETRACCION", origen="ventas", documento_id=vid,
                          importe=1416, num_operacion="123"))
    T.registrar(con, dict(fecha="2026-01-26", tipo="COBRO", origen="ventas", documento_id=vid,
                          cuenta_caja="1041", medio_pago="003", importe=10384))
    assert T.pendientes(con, "ventas") == []
    T.registrar(con, dict(fecha="2026-01-28", tipo="PAGO", origen="compras", documento_id=cid,
                          cuenta_caja="1041", medio_pago="003", num_operacion="TX1", importe=1000))
    pend = T.pendientes(con, "compras")
    assert pend[0]["saldo"] == 2540
    assert con.execute("SELECT medio_pago FROM compras WHERE id=?", (cid,)).fetchone()[0] == "003"
    t = C.totales_balance(C.balance_comprobacion(con))
    assert t["debe"] == t["haber"]
    with pytest.raises(C.ErrorContable):
        T.registrar(con, dict(fecha="2026-01-28", tipo="PAGO", origen="compras", documento_id=cid, importe=0))


def test_activos_y_nuevo_ejercicio(con, tmp_path):
    from coltteccont import activos, ejercicio
    _venta_compra(con)
    con.execute("""INSERT INTO activos(codigo, descripcion, fecha_adquisicion, fecha_inicio_uso, costo, tasa)
                   VALUES ('AF1','Laptop','2026-03-10','2026-03-15',4800,0.25)""")
    filas = activos.cuadro(con, 12)
    assert filas[0]["depreciacion_ejercicio"] == 1000  # 10 meses x 100
    for m in range(1, 13):
        activos.generar_asiento(con, m)
    activos.generar_asiento(con, 12)  # regenerar no duplica
    gasto = con.execute("SELECT SUM(debe) FROM asiento_lineas WHERE cuenta='68415'").fetchone()[0]
    assert gasto == 1000
    t = C.totales_balance(C.balance_comprobacion(con))
    assert t["resultado_naturaleza"] == t["resultado_funcion"] == t["resultado_inventario"]
    nuevo = ejercicio.nuevo_ejercicio(con, tmp_path / "2027.ctx")
    assert db.empresa(nuevo)["ejercicio"] == 2027
    t2 = C.totales_balance(C.balance_comprobacion(nuevo))
    assert t2["debe"] == t2["haber"] and t2["resultado_inventario"] == 0
    assert nuevo.execute("SELECT depreciacion_inicial FROM activos").fetchone()[0] == 1000


def test_tipo_cambio(con, tmp_path):
    from coltteccont import tipocambio
    f = tmp_path / "tc.csv"
    f.write_text("fecha;compra;venta\n02/01/2026;3,350;3,360\n05/01/2026;3.355;3.365\n", encoding="utf-8")
    assert tipocambio.importar(con, f) == 2
    assert tipocambio.obtener(con, "2026-01-04") == 3.36
    assert tipocambio.obtener(con, "2026-01-05", "compra") == 3.355
