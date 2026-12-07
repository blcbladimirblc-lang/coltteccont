"""Parámetros tributarios por ejercicio.

En el Excel original estos valores estaban "en duro" dentro de las fórmulas
(18 % de IGV, 1 % de pago a cuenta, 0.4 % de ITAN, S/ 700 de detracción,
S/ 2 000 de bancarización, 10 % / 29.5 % de renta MYPE). Aquí quedan en una
tabla editable por año, para actualizarlos sin tocar el código.

Valores 2026 revisados en diciembre de 2026 (ver README, sección Normativa).
"""

# clave: (valor, descripción)
DEFAULTS_2026: dict[str, tuple[float, str]] = {
    "UIT": (5500.0, "Unidad Impositiva Tributaria 2026 (D.S. 301-2025-EF)"),
    "IGV_TASA": (0.18, "IGV 16 % + IPM 2 %"),
    "IGV_TASA_RESTAURANTES": (0.105, "MYPE restaurantes/hoteles 2026: IGV 8 % + IPM 2.5 % (Ley 32219)"),
    "DETRACCION_MINIMO": (700.0, "Monto mínimo de la operación para detracción (SPOT)"),
    "BANCARIZACION_PEN": (2000.0, "Monto desde el cual se exige medio de pago (D.Leg. 1529)"),
    "BANCARIZACION_USD": (500.0, "Monto en dólares desde el cual se exige medio de pago"),
    "RMT_TASA_TRAMO1": (0.10, "RMT: tasa IR anual hasta 15 UIT de renta neta"),
    "RMT_TRAMO1_UIT": (15.0, "RMT: límite del primer tramo en UIT"),
    "RMT_TASA_TRAMO2": (0.295, "RMT: tasa IR anual sobre el exceso de 15 UIT"),
    "RMT_PAGO_CUENTA_TASA": (0.01, "RMT: pago a cuenta mensual si ingresos <= 300 UIT"),
    "RMT_PAGO_CUENTA_LIMITE_UIT": (300.0, "RMT: tope de ingresos para el 1 %"),
    "RMT_LIMITE_INGRESOS_UIT": (1700.0, "RMT: tope de ingresos netos anuales"),
    "RG_TASA_IR": (0.295, "Régimen General: tasa IR anual"),
    "RG_PAGO_CUENTA_MINIMO": (0.015, "Régimen General / RMT > 300 UIT: 1.5 % o coeficiente"),
    "RER_CUOTA": (0.015, "RER: cuota mensual sobre ingresos netos"),
    "ITAN_EXONERADO_HASTA": (1_000_000.0, "ITAN: tramo inafecto de activos netos"),
    "ITAN_TASA": (0.004, "ITAN: tasa sobre el exceso de S/ 1 000 000"),
    "ITF_TASA": (0.00005, "ITF 0.005 %"),
}

# Tabla de detracciones de uso frecuente (Anexo 3 R.S. 183-2004/SUNAT y modif.).
# código: (descripción, porcentaje). Revise la tabla vigente de SUNAT antes
# de cada cierre: SUNAT anunció en setiembre de 2026 que actualizará tasas.
DETRACCIONES_DEFAULT: dict[str, tuple[str, float]] = {
    "012": ("Intermediación laboral y tercerización", 0.12),
    "019": ("Arrendamiento de bienes", 0.10),
    "020": ("Mantenimiento y reparación de bienes muebles", 0.12),
    "021": ("Movimiento de carga", 0.10),
    "022": ("Otros servicios empresariales", 0.12),
    "024": ("Comisión mercantil", 0.10),
    "025": ("Fabricación de bienes por encargo", 0.10),
    "026": ("Servicio de transporte de personas", 0.10),
    "027": ("Servicio de transporte de bienes", 0.04),
    "030": ("Contratos de construcción", 0.04),
    "037": ("Demás servicios gravados con el IGV", 0.12),
    "004": ("Recursos hidrobiológicos", 0.04),
    "005": ("Maíz amarillo duro", 0.04),
}

REGIMENES = ("RMT", "GENERAL", "RER")

# Códigos de libros SUNAT (Tabla 8)
LIBRO_CAJA = "010100"
LIBRO_DIARIO = "050100"
LIBRO_COMPRAS = "080100"
LIBRO_VENTAS = "140100"

# Cuentas por defecto para los asientos automáticos (PCGE 2019)
CUENTAS_DEFAULT = {
    "CXC_FACTURAS": "1212",
    "CXP_FACTURAS": "4212",
    "IGV": "40111",
    "PERCEPCIONES": "40113",
    "RETENCIONES": "40114",
    "CARGAS_IMPUTABLES": "791",
}
