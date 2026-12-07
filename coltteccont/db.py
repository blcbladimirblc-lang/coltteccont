"""Base de datos SQLite: un archivo .ctx por empresa y ejercicio."""
import sqlite3
from pathlib import Path

from . import parametros as P
from .seguridad import hash_password

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS empresa (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ruc TEXT NOT NULL,
    razon_social TEXT NOT NULL,
    ejercicio INTEGER NOT NULL,
    sector TEXT DEFAULT '',
    regimen TEXT NOT NULL DEFAULT 'RMT',
    tasa_igv_especial INTEGER NOT NULL DEFAULT 0,
    coeficiente_renta REAL DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS parametros (
    anio INTEGER NOT NULL,
    clave TEXT NOT NULL,
    valor REAL NOT NULL,
    descripcion TEXT DEFAULT '',
    PRIMARY KEY (anio, clave)
);

CREATE TABLE IF NOT EXISTS detracciones (
    codigo TEXT PRIMARY KEY,
    descripcion TEXT NOT NULL,
    porcentaje REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario TEXT NOT NULL UNIQUE,
    hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    rol TEXT NOT NULL DEFAULT 'CONTADOR',
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS cuentas (
    codigo TEXT PRIMARY KEY,
    nombre TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tablas_sunat (
    tabla TEXT NOT NULL,
    codigo TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    PRIMARY KEY (tabla, codigo)
);

CREATE TABLE IF NOT EXISTS terceros (
    numero TEXT PRIMARY KEY,
    tipo_doc TEXT NOT NULL DEFAULT '6',
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'A'   -- C cliente, P proveedor, A ambos
);

CREATE TABLE IF NOT EXISTS ventas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes INTEGER NOT NULL,
    correlativo INTEGER,
    fecha_emision TEXT NOT NULL,
    fecha_vencimiento TEXT,
    tipo_cp TEXT NOT NULL DEFAULT '01',
    serie TEXT NOT NULL DEFAULT '',
    numero TEXT NOT NULL DEFAULT '',
    tipo_doc TEXT DEFAULT '6',
    num_doc TEXT DEFAULT '',
    nombre TEXT DEFAULT '',
    cuenta TEXT DEFAULT '70321',
    tasa_igv REAL NOT NULL DEFAULT 0.18,
    exportacion REAL NOT NULL DEFAULT 0,
    base REAL NOT NULL DEFAULT 0,
    exonerada REAL NOT NULL DEFAULT 0,
    inafecta REAL NOT NULL DEFAULT 0,
    igv REAL NOT NULL DEFAULT 0,
    total REAL NOT NULL DEFAULT 0,
    moneda TEXT NOT NULL DEFAULT 'PEN',
    tipo_cambio REAL NOT NULL DEFAULT 1,
    total_me REAL NOT NULL DEFAULT 0,
    retencion_igv REAL NOT NULL DEFAULT 0,
    cod_detraccion TEXT DEFAULT '',
    detraccion REAL NOT NULL DEFAULT 0,
    constancia TEXT DEFAULT '',
    fecha_constancia TEXT DEFAULT '',
    ref_fecha TEXT DEFAULT '',
    ref_tipo TEXT DEFAULT '',
    ref_serie TEXT DEFAULT '',
    ref_numero TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT '1',
    obs TEXT DEFAULT '',
    asiento_id INTEGER REFERENCES asientos(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes INTEGER NOT NULL,
    correlativo INTEGER,
    fecha_emision TEXT NOT NULL,
    fecha_vencimiento TEXT,
    tipo_cp TEXT NOT NULL DEFAULT '01',
    serie TEXT NOT NULL DEFAULT '',
    numero TEXT NOT NULL DEFAULT '',
    tipo_doc TEXT DEFAULT '6',
    num_doc TEXT DEFAULT '',
    nombre TEXT DEFAULT '',
    cuenta TEXT DEFAULT '6011',
    cuenta_destino TEXT DEFAULT '',
    tasa_igv REAL NOT NULL DEFAULT 0.18,
    base REAL NOT NULL DEFAULT 0,
    igv REAL NOT NULL DEFAULT 0,
    no_gravada REAL NOT NULL DEFAULT 0,
    otros REAL NOT NULL DEFAULT 0,
    total REAL NOT NULL DEFAULT 0,
    moneda TEXT NOT NULL DEFAULT 'PEN',
    tipo_cambio REAL NOT NULL DEFAULT 1,
    total_me REAL NOT NULL DEFAULT 0,
    percepcion REAL NOT NULL DEFAULT 0,
    cod_detraccion TEXT DEFAULT '',
    detraccion REAL NOT NULL DEFAULT 0,
    constancia TEXT DEFAULT '',
    fecha_constancia TEXT DEFAULT '',
    medio_pago TEXT DEFAULT '',
    fecha_pago TEXT DEFAULT '',
    ref_fecha TEXT DEFAULT '',
    ref_tipo TEXT DEFAULT '',
    ref_serie TEXT DEFAULT '',
    ref_numero TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT '1',
    obs TEXT DEFAULT '',
    asiento_id INTEGER REFERENCES asientos(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS asientos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes INTEGER NOT NULL,
    numero INTEGER NOT NULL,
    fecha TEXT NOT NULL,
    glosa TEXT NOT NULL DEFAULT '',
    libro TEXT NOT NULL DEFAULT '050100',
    origen TEXT NOT NULL DEFAULT 'MANUAL'
);

CREATE TABLE IF NOT EXISTS asiento_lineas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asiento_id INTEGER NOT NULL REFERENCES asientos(id) ON DELETE CASCADE,
    cuenta TEXT NOT NULL,
    debe REAL NOT NULL DEFAULT 0,
    haber REAL NOT NULL DEFAULT 0,
    glosa TEXT DEFAULT '',
    tipo_doc TEXT DEFAULT '',
    num_doc TEXT DEFAULT '',
    tipo_cp TEXT DEFAULT '00',
    serie TEXT DEFAULT '0000',
    numero TEXT DEFAULT '000',
    centro_costo TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_lineas_cuenta ON asiento_lineas(cuenta);
CREATE INDEX IF NOT EXISTS ix_lineas_asiento ON asiento_lineas(asiento_id);

-- Datos manuales de la declaración mensual (PDT 621) que no salen de los registros
CREATE TABLE IF NOT EXISTS pdt_mensual (
    mes INTEGER PRIMARY KEY,
    igv_pagado REAL NOT NULL DEFAULT 0,
    renta_pagada REAL NOT NULL DEFAULT 0,
    retenciones_mes REAL NOT NULL DEFAULT 0,  -- retenciones de IGV que nos efectuaron
    compensacion_itan REAL NOT NULL DEFAULT 0,
    compensacion_saldo_favor_renta REAL NOT NULL DEFAULT 0
);
-- v3.1: tipo de cambio diario (SBS/SUNAT)
CREATE TABLE IF NOT EXISTS tipo_cambio (
    fecha TEXT PRIMARY KEY,
    compra REAL NOT NULL,
    venta REAL NOT NULL
);

-- v3.1: tesorería (cobros y pagos que cancelan comprobantes)
CREATE TABLE IF NOT EXISTS tesoreria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mes INTEGER NOT NULL,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL,                 -- COBRO | PAGO | DETRACCION
    origen TEXT NOT NULL DEFAULT '',    -- ventas | compras
    documento_id INTEGER,
    cuenta_caja TEXT NOT NULL DEFAULT '1041',
    medio_pago TEXT NOT NULL DEFAULT '003',  -- Tabla 1 SUNAT
    num_operacion TEXT DEFAULT '',
    importe REAL NOT NULL,
    glosa TEXT DEFAULT '',
    asiento_id INTEGER REFERENCES asientos(id) ON DELETE SET NULL
);

-- v3.1: activos fijos (Formato 7.1)
CREATE TABLE IF NOT EXISTS activos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL UNIQUE,
    descripcion TEXT NOT NULL,
    marca TEXT DEFAULT '', modelo TEXT DEFAULT '', serie TEXT DEFAULT '',
    cuenta_activo TEXT NOT NULL DEFAULT '33611',
    cuenta_depreciacion TEXT NOT NULL DEFAULT '39527',
    cuenta_gasto TEXT NOT NULL DEFAULT '68415',
    cuenta_destino TEXT NOT NULL DEFAULT '94',
    fecha_adquisicion TEXT NOT NULL,
    fecha_inicio_uso TEXT NOT NULL,
    costo REAL NOT NULL,
    tasa REAL NOT NULL DEFAULT 0.10,
    depreciacion_inicial REAL NOT NULL DEFAULT 0,
    fecha_baja TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS depreciacion_asientos (
    mes INTEGER PRIMARY KEY,
    asiento_id INTEGER REFERENCES asientos(id) ON DELETE CASCADE
);
"""


def conectar(ruta: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(ruta))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def crear_empresa(ruta: str | Path, ruc: str, razon_social: str, ejercicio: int,
                  regimen: str, admin_usuario: str, admin_password: str,
                  sector: str = "") -> sqlite3.Connection:
    ruta = Path(ruta)
    if ruta.exists():
        raise FileExistsError(f"Ya existe {ruta}")
    con = conectar(ruta)
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO empresa(id, ruc, razon_social, ejercicio, sector, regimen) VALUES (1,?,?,?,?,?)",
        (ruc, razon_social, ejercicio, sector, regimen),
    )
    sembrar_parametros(con, ejercicio)
    h, s = hash_password(admin_password)
    con.execute("INSERT INTO usuarios(usuario, hash, salt, rol) VALUES (?,?,?,'ADMIN')",
                (admin_usuario, h, s))
    from .catalogos import sembrar_catalogos
    sembrar_catalogos(con)
    con.commit()
    return con


def abrir(ruta: str | Path) -> sqlite3.Connection:
    con = conectar(ruta)
    con.executescript(SCHEMA)  # migraciones simples (IF NOT EXISTS)
    return con


def sembrar_parametros(con: sqlite3.Connection, anio: int) -> None:
    for clave, (valor, desc) in P.DEFAULTS_2026.items():
        con.execute("INSERT OR IGNORE INTO parametros(anio, clave, valor, descripcion) VALUES (?,?,?,?)",
                    (anio, clave, valor, desc))
    for cod, (desc, pct) in P.DETRACCIONES_DEFAULT.items():
        con.execute("INSERT OR IGNORE INTO detracciones(codigo, descripcion, porcentaje) VALUES (?,?,?)",
                    (cod, desc, pct))


def empresa(con: sqlite3.Connection) -> sqlite3.Row:
    return con.execute("SELECT * FROM empresa WHERE id=1").fetchone()


def params(con: sqlite3.Connection, anio: int | None = None) -> dict[str, float]:
    anio = anio or empresa(con)["ejercicio"]
    filas = con.execute("SELECT clave, valor FROM parametros WHERE anio=?", (anio,)).fetchall()
    if not filas:
        sembrar_parametros(con, anio)
        filas = con.execute("SELECT clave, valor FROM parametros WHERE anio=?", (anio,)).fetchall()
    return {f["clave"]: f["valor"] for f in filas}


def nombre_cuenta(con: sqlite3.Connection, codigo: str) -> str:
    r = con.execute("SELECT nombre FROM cuentas WHERE codigo=?", (str(codigo),)).fetchone()
    return r["nombre"] if r else ""


def nombre_tercero(con: sqlite3.Connection, numero: str) -> str:
    r = con.execute("SELECT nombre FROM terceros WHERE numero=?", (str(numero),)).fetchone()
    return r["nombre"] if r else ""
