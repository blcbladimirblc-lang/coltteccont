"""Tesorería: cobros, pagos y depósitos de detracción con asiento automático.

Inspirado en los módulos de Caja/Bancos y Cuentas Corrientes de Concar y Contasis:
cada movimiento cancela un comprobante y el saldo pendiente se ve por documento.
"""
import sqlite3

from . import contabilidad as C
from . import parametros as P
from .calculos import r2

MEDIOS_PAGO = {
    "001": "Depósito en cuenta", "002": "Giro", "003": "Transferencia de fondos",
    "004": "Orden de pago", "005": "Tarjeta de débito", "006": "Tarjeta de crédito",
    "007": "Cheques no negociables", "008": "Efectivo (sin obligación de bancarizar)",
    "009": "Efectivo (demás casos)", "999": "Otros medios de pago",
}


def pagado(con: sqlite3.Connection, origen: str, documento_id: int) -> float:
    r = con.execute("SELECT COALESCE(SUM(importe),0) s FROM tesoreria WHERE origen=? AND documento_id=?",
                    (origen, documento_id)).fetchone()
    return r2(r["s"])


def pendientes(con: sqlite3.Connection, origen: str) -> list[dict]:
    """Cuentas por cobrar (ventas) o por pagar (compras) con saldo > 0."""
    filas = []
    for d in con.execute(f"SELECT * FROM {origen} WHERE estado<>'2' ORDER BY fecha_emision, serie, numero"):
        d = dict(d)
        signo = -1 if d["tipo_cp"] == "07" else 1
        cancelado = pagado(con, origen, d["id"])
        saldo = r2(signo * d["total"] - cancelado)
        if abs(saldo) >= 0.01:
            filas.append(dict(id=d["id"], fecha=d["fecha_emision"], documento=f"{d['tipo_cp']}-{d['serie']}-{d['numero']}",
                              num_doc=d["num_doc"], nombre=d["nombre"], total=r2(signo * d["total"]),
                              detraccion=d["detraccion"], cancelado=cancelado, saldo=saldo))
    return filas


def registrar(con: sqlite3.Connection, mov: dict) -> int:
    """mov: fecha, tipo (COBRO/PAGO/DETRACCION), origen, documento_id, cuenta_caja, medio_pago, num_operacion, importe."""
    if mov["importe"] <= 0:
        raise C.ErrorContable("El importe debe ser mayor que cero.")
    doc = con.execute(f"SELECT * FROM {mov['origen']} WHERE id=?", (mov["documento_id"],)).fetchone()
    if not doc:
        raise C.ErrorContable("Comprobante no encontrado.")
    mov = dict(mov)
    mov["mes"] = int(mov["fecha"][5:7])
    ref = dict(tipo_doc=doc["tipo_doc"] or "", num_doc=doc["num_doc"] or "", tipo_cp=doc["tipo_cp"],
               serie=doc["serie"], numero=doc["numero"])
    caja = mov.get("cuenta_caja") or "1041"
    imp = r2(mov["importe"])
    if mov["origen"] == "ventas":
        # Cobro: Debe caja/banco (o 1071 si es detracción depositada en Banco de la Nación) / Haber 1212
        cta_caja = "1071" if mov["tipo"] == "DETRACCION" else caja
        lineas = [C.Linea(cta_caja, debe=imp, **ref), C.Linea(P.CUENTAS_DEFAULT["CXC_FACTURAS"], haber=imp, **ref)]
        glosa = f"Cobro {doc['serie']}-{doc['numero']} {doc['nombre']}"
    else:
        lineas = [C.Linea(P.CUENTAS_DEFAULT["CXP_FACTURAS"], debe=imp, **ref), C.Linea(caja, haber=imp, **ref)]
        glosa = (f"Depósito detracción {doc['serie']}-{doc['numero']}" if mov["tipo"] == "DETRACCION"
                 else f"Pago {doc['serie']}-{doc['numero']} {doc['nombre']}")
    aid = C.registrar_asiento(con, mov["mes"], mov["fecha"], glosa[:200], lineas,
                              libro=P.LIBRO_CAJA, origen="TESORERIA")
    cur = con.execute(
        """INSERT INTO tesoreria(mes, fecha, tipo, origen, documento_id, cuenta_caja, medio_pago, num_operacion,
                                 importe, glosa, asiento_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (mov["mes"], mov["fecha"], mov["tipo"], mov["origen"], mov["documento_id"], caja,
         mov.get("medio_pago") or "003", mov.get("num_operacion") or "", imp, glosa[:200], aid))
    # El pago con medio bancarizado completa la bancarización de la compra
    if mov["origen"] == "compras" and mov.get("medio_pago") not in ("008", "009"):
        con.execute("UPDATE compras SET medio_pago=?, fecha_pago=? WHERE id=? AND COALESCE(medio_pago,'')=''",
                    (mov.get("medio_pago") or "003", mov["fecha"], mov["documento_id"]))
    if mov["tipo"] == "DETRACCION" and mov.get("num_operacion"):
        con.execute(f"UPDATE {mov['origen']} SET constancia=?, fecha_constancia=? WHERE id=?",
                    (mov["num_operacion"], mov["fecha"], mov["documento_id"]))
    return cur.lastrowid


def eliminar(con: sqlite3.Connection, mov_id: int) -> None:
    r = con.execute("SELECT asiento_id FROM tesoreria WHERE id=?", (mov_id,)).fetchone()
    if r and r["asiento_id"]:
        C.eliminar_asiento(con, r["asiento_id"])
    con.execute("DELETE FROM tesoreria WHERE id=?", (mov_id,))
