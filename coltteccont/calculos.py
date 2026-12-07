"""Cálculos tributarios puros (sin base de datos), probados en tests/.

Reproducen las fórmulas del Excel y corrigen los puntos desactualizados:
- IGV y tasas ya no están en duro: llegan como parámetros.
- La detracción se redondea a soles enteros (regla SPOT vigente).
- El pago a cuenta del RMT usa 1 % sólo hasta 300 UIT de ingresos.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal


def r2(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def r0(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- comprobantes
def desglosar_desde_total(total: float, tasa_igv: float) -> tuple[float, float]:
    """Hoja RVPLE: P = ROUND(T/(1+%IGV),2); S = T - P."""
    base = r2(total / (1 + tasa_igv)) if tasa_igv else r2(total)
    return base, r2(total - base)


def igv_desde_base(base: float, tasa_igv: float, descuentos: float = 0.0) -> float:
    """Hoja RCPLE: S = ROUND((R+U)*%IGV,2)."""
    return r2((base + descuentos) * tasa_igv)


def detraccion(total_pen: float, porcentaje: float, minimo: float = 700.0) -> float:
    """SPOT: aplica si el importe de la operación supera el mínimo; depósito en soles enteros."""
    if not porcentaje or total_pen <= minimo:
        return 0.0
    return r0(total_pen * porcentaje)


def requiere_bancarizacion(total: float, moneda: str = "PEN",
                           limite_pen: float = 2000.0, limite_usd: float = 500.0) -> bool:
    """Ley 28194 modificada por D.Leg. 1529: desde S/ 2 000 o US$ 500."""
    return total >= (limite_usd if moneda == "USD" else limite_pen)


# --------------------------------------------------------------- IGV mensual
@dataclass
class MesIGV:
    mes: int
    ventas_gravadas: float = 0.0
    ventas_no_gravadas: float = 0.0   # exportación + exonerada + inafecta
    igv_ventas: float = 0.0
    compras_gravadas: float = 0.0
    igv_compras: float = 0.0
    percepciones_mes: float = 0.0
    retenciones_mes: float = 0.0
    # resultados
    impuesto_resultante: float = 0.0
    saldo_favor_anterior: float = 0.0
    tributo_neto: float = 0.0
    percep_anteriores: float = 0.0
    percep_aplicadas: float = 0.0
    percep_por_aplicar: float = 0.0
    reten_anteriores: float = 0.0
    reten_aplicadas: float = 0.0
    reten_por_aplicar: float = 0.0
    saldo_favor_siguiente: float = 0.0
    igv_a_pagar: float = 0.0


def liquidar_igv_anual(meses: list[MesIGV]) -> list[MesIGV]:
    """Liquidación encadenada mes a mes (hoja PDT del Excel).

    Orden de aplicación: saldo a favor del mes anterior, luego percepciones
    (del mes y pendientes), luego retenciones (del mes y pendientes). Lo no
    aplicado se arrastra. El IGV a pagar se redondea a soles enteros.
    """
    saldo_favor = percep_pend = reten_pend = 0.0
    for m in sorted(meses, key=lambda x: x.mes):
        m.impuesto_resultante = r2(m.igv_ventas - m.igv_compras)
        m.saldo_favor_anterior = saldo_favor
        neto = r2(m.impuesto_resultante - saldo_favor)
        if neto < 0:
            saldo_favor, neto = -neto, 0.0
        else:
            saldo_favor = 0.0
        m.tributo_neto = neto
        m.percep_anteriores = percep_pend
        disp_p = percep_pend + m.percepciones_mes
        m.percep_aplicadas = min(disp_p, neto)
        neto = r2(neto - m.percep_aplicadas)
        percep_pend = m.percep_por_aplicar = r2(disp_p - m.percep_aplicadas)
        m.reten_anteriores = reten_pend
        disp_r = reten_pend + m.retenciones_mes
        m.reten_aplicadas = min(disp_r, neto)
        neto = r2(neto - m.reten_aplicadas)
        reten_pend = m.reten_por_aplicar = r2(disp_r - m.reten_aplicadas)
        m.saldo_favor_siguiente = r2(saldo_favor)
        m.igv_a_pagar = r0(neto)
    return meses


# ---------------------------------------------------------- renta: mensual
def tasa_pago_cuenta(regimen: str, p: dict, ingresos_acumulados_anio: float,
                     coeficiente: float | None = None) -> float:
    uit = p["UIT"]
    if regimen == "RER":
        return p["RER_CUOTA"]
    if regimen == "RMT" and ingresos_acumulados_anio <= p["RMT_PAGO_CUENTA_LIMITE_UIT"] * uit:
        return p["RMT_PAGO_CUENTA_TASA"]
    # Régimen General o RMT por encima de 300 UIT (art. 85 LIR): el mayor
    # entre el coeficiente y 1.5 %.
    minimo = p["RG_PAGO_CUENTA_MINIMO"]
    return max(coeficiente or 0.0, minimo)


def pago_a_cuenta(ingresos_netos_mes: float, tasa: float) -> float:
    """Hoja PDT: AG = ROUND(AE*AF,0)."""
    return r0(max(ingresos_netos_mes, 0) * tasa)


# ------------------------------------------------------------ renta: anual
@dataclass
class RentaAnual:
    utilidad_contable: float
    adiciones: float = 0.0
    deducciones: float = 0.0
    perdidas_compensables: float = 0.0
    participacion_trabajadores: float = 0.0
    pagos_a_cuenta: float = 0.0
    itan_aplicado: float = 0.0
    saldo_favor_anterior: float = 0.0
    renta_neta: float = 0.0
    renta_imponible: float = 0.0
    impuesto: float = 0.0
    detalle_tramos: list = field(default_factory=list)
    resultado: float = 0.0  # >0 por pagar, <0 saldo a favor


def impuesto_renta_anual(d: RentaAnual, regimen: str, p: dict) -> RentaAnual:
    d.renta_neta = r2(d.utilidad_contable - d.participacion_trabajadores + d.adiciones - d.deducciones)
    d.renta_imponible = r2(max(d.renta_neta - d.perdidas_compensables, 0)) if d.renta_neta > 0 else r2(d.renta_neta)
    base = max(d.renta_imponible, 0)
    if regimen == "RMT":
        limite = p["RMT_TRAMO1_UIT"] * p["UIT"]
        t1 = min(base, limite)
        t2 = max(base - limite, 0)
        d.detalle_tramos = [(t1, p["RMT_TASA_TRAMO1"]), (t2, p["RMT_TASA_TRAMO2"])]
    else:
        d.detalle_tramos = [(base, p["RG_TASA_IR"])]
    d.impuesto = r0(sum(b * t for b, t in d.detalle_tramos))
    d.resultado = r0(d.impuesto - d.pagos_a_cuenta - d.itan_aplicado - d.saldo_favor_anterior)
    return d


# -------------------------------------------------------------------- ITAN
def itan(activo_neto: float, deducciones: float, p: dict) -> dict:
    base = r2(activo_neto - deducciones)
    exceso = max(base - p["ITAN_EXONERADO_HASTA"], 0)
    total = r0(exceso * p["ITAN_TASA"])
    cuota = r2(total / 9)
    meses = ["Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Setiembre", "Octubre", "Noviembre"]
    cuotas = [(i + 1, mes, cuota) for i, mes in enumerate(meses)]
    if cuotas:  # ajuste de redondeo en la última cuota
        cuotas[-1] = (9, meses[-1], r2(total - cuota * 8))
    return {"base": base, "exceso": r2(exceso), "itan": total, "cuotas": cuotas}


def diferencia_cambio(importe_me: float, tc_registro: float, tc_pago: float, es_pasivo: bool = True) -> float:
    """Hojas Letras/Préstamos/Leasing: + ganancia / - pérdida (en soles)."""
    dif = r2(importe_me * tc_registro - importe_me * tc_pago)
    return dif if es_pasivo else -dif


def ruc_valido(ruc: str) -> bool:
    """Dígito verificador del RUC (módulo 11), como validan Concar o Contasis."""
    ruc = (ruc or "").strip()
    if len(ruc) != 11 or not ruc.isdigit() or ruc[:2] not in ("10", "15", "16", "17", "20"):
        return False
    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    resto = sum(int(d) * p for d, p in zip(ruc[:10], pesos)) % 11
    dv = 11 - resto
    dv = 0 if dv == 10 else 1 if dv == 11 else dv
    return dv == int(ruc[10])


def depreciacion_mensual(costo: float, tasa_anual: float, dep_acumulada: float) -> float:
    """Línea recta: costo x tasa / 12, sin pasar el costo total."""
    cuota = r2(costo * tasa_anual / 12)
    return r2(max(min(cuota, costo - dep_acumulada), 0))
