"""Ventana principal de COLTTECCONT."""
import json
import os
import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .. import APP_NAME, __version__
from .. import contabilidad as C
from .. import activos, db, ejercicio, exportar, importador, ple, reportes, tesoreria, tipocambio, tributos
from ..calculos import ruc_valido
from ..parametros import REGIMENES
from ..seguridad import hash_password, verificar_password
from .widgets import Campo, Crud, Grilla, fmt_num, iso_a_pe, pe_a_iso

TIPOS_CP = ["01", "03", "07", "08", "02", "12", "14", "00"]
TIPOS_DOC = ["6", "1", "4", "7", "0", "A"]


def dir_config() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "COLTTECCONT"
    base.mkdir(parents=True, exist_ok=True)
    return base


def leer_config() -> dict:
    f = dir_config() / "config.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_config(cfg: dict) -> None:
    (dir_config() / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


# ======================================================================= inicio
class Inicio(tk.Tk):
    """Selecciona empresa (archivo .ctx), crea una nueva o importa desde Excel; luego pide login."""

    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {__version__}")
        self.geometry("480x300")
        self.resizable(False, False)
        self.con: sqlite3.Connection | None = None
        self.usuario = None
        estilo = ttk.Style(self)
        if "vista" in estilo.theme_names():
            estilo.theme_use("vista")
        frm = ttk.Frame(self, padding=20)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="COLTTECCONT", font=("Segoe UI", 22, "bold")).pack()
        ttk.Label(frm, text="Sistema contable y tributario - Perú").pack(pady=(0, 16))
        ultimo = leer_config().get("ultimo")
        if ultimo and Path(ultimo).exists():
            ttk.Button(frm, text=f"Abrir última: {Path(ultimo).name}", width=45,
                       command=lambda: self.abrir(ultimo)).pack(pady=3)
        ttk.Button(frm, text="Abrir empresa (.ctx)…", width=45, command=self.abrir_dialogo).pack(pady=3)
        ttk.Button(frm, text="Nueva empresa…", width=45, command=self.nueva).pack(pady=3)
        ttk.Button(frm, text="Nueva empresa importando el Excel (.xlsm)…", width=45,
                   command=self.importar_excel).pack(pady=3)

    def abrir_dialogo(self):
        ruta = filedialog.askopenfilename(parent=self, filetypes=[("Empresa COLTTECCONT", "*.ctx")])
        if ruta:
            self.abrir(ruta)

    def abrir(self, ruta):
        con = db.abrir(ruta)
        if not db.empresa(con):
            messagebox.showerror(APP_NAME, "El archivo no es una empresa COLTTECCONT válida.")
            return
        usuario = Login(self, con).resultado
        if not usuario:
            con.close()
            return
        cfg = leer_config()
        cfg["ultimo"] = str(ruta)
        guardar_config(cfg)
        self.withdraw()
        Principal(self, con, ruta, usuario)

    def _pedir_datos(self, defecto: dict | None = None):
        d = DialogoEmpresa(self, defecto or {}).resultado
        if not d:
            return None
        ruta = filedialog.asksaveasfilename(parent=self, defaultextension=".ctx",
                                            initialfile=f"{d['ruc']}_{d['ejercicio']}.ctx",
                                            filetypes=[("Empresa COLTTECCONT", "*.ctx")])
        if not ruta:
            return None
        if Path(ruta).exists():
            messagebox.showerror(APP_NAME, "Ese archivo ya existe; elija otro nombre.")
            return None
        return d, ruta

    def nueva(self):
        r = self._pedir_datos()
        if not r:
            return
        d, ruta = r
        con = db.crear_empresa(ruta, d["ruc"], d["razon_social"], d["ejercicio"], d["regimen"],
                               d["usuario"], d["password"], d["sector"])
        con.close()
        self.abrir(ruta)

    def importar_excel(self):
        xls = filedialog.askopenfilename(parent=self, title="Libro Excel original",
                                         filetypes=[("Excel con macros", "*.xlsm *.xlsx")])
        if not xls:
            return
        self.config(cursor="watch")
        self.update()
        try:
            datos = importador.leer_empresa(xls)
        finally:
            self.config(cursor="")
        r = self._pedir_datos(datos)
        if not r:
            return
        d, ruta = r
        con = db.crear_empresa(ruta, d["ruc"], d["razon_social"], d["ejercicio"], d["regimen"],
                               d["usuario"], d["password"], d["sector"])
        self.config(cursor="watch")
        self.update()
        try:
            res = importador.importar(con, xls, importar_diario=True, generar_asientos=False)
        finally:
            self.config(cursor="")
        con.close()
        adv = "\n".join(res["advertencias"][:15])
        messagebox.showinfo(APP_NAME, f"Importación terminada:\n"
                            f"Cuentas: {res['cuentas']}  Terceros: {res['terceros']}  Usuarios: {res['usuarios']}\n"
                            f"Ventas: {res['ventas']}  Compras: {res['compras']}  Asientos: {res['asientos']}\n\n{adv}")
        self.abrir(ruta)


class DialogoEmpresa(simpledialog.Dialog):
    def __init__(self, parent, defecto: dict):
        self.defecto = defecto
        self.resultado = None
        super().__init__(parent, "Datos de la empresa")

    def body(self, m):
        self.v = {}
        filas = [("ruc", "RUC"), ("razon_social", "Razón social"), ("ejercicio", "Ejercicio"),
                 ("sector", "Sector"), ("regimen", "Régimen"), ("usuario", "Usuario administrador"),
                 ("password", "Contraseña")]
        for i, (k, et) in enumerate(filas):
            ttk.Label(m, text=et).grid(row=i, column=0, sticky="e", padx=4, pady=3)
            var = tk.StringVar(value=str(self.defecto.get(k, {"regimen": "RMT", "ejercicio": 2026,
                                                               "usuario": "admin"}.get(k, ""))))
            self.v[k] = var
            if k == "regimen":
                w = ttk.Combobox(m, textvariable=var, values=REGIMENES, state="readonly", width=40)
            else:
                w = ttk.Entry(m, textvariable=var, width=43, show="*" if k == "password" else "")
            w.grid(row=i, column=1, padx=4, pady=3)
        return None

    def validate(self):
        d = {k: v.get().strip() for k, v in self.v.items()}
        if not (d["ruc"].isdigit() and len(d["ruc"]) == 11):
            messagebox.showerror(APP_NAME, "El RUC debe tener 11 dígitos.", parent=self)
            return False
        if not d["razon_social"] or not d["usuario"] or len(d["password"]) < 6:
            messagebox.showerror(APP_NAME, "Complete razón social, usuario y una contraseña de 6+ caracteres.",
                                 parent=self)
            return False
        try:
            d["ejercicio"] = int(d["ejercicio"])
        except ValueError:
            return False
        self.resultado = d
        return True


class Login(simpledialog.Dialog):
    """Equivale al formulario 'logind' del Excel, pero con contraseñas cifradas."""

    def __init__(self, parent, con):
        self.con, self.resultado, self.intentos = con, None, 0
        super().__init__(parent, "COLTTECCONT - Ingresar")

    def body(self, m):
        emp = db.empresa(self.con)
        ttk.Label(m, text=f"{emp['razon_social']}\nRUC {emp['ruc']} - Ejercicio {emp['ejercicio']}",
                  justify="center").grid(row=0, column=0, columnspan=2, pady=(0, 8))
        ttk.Label(m, text="Usuario").grid(row=1, column=0, sticky="e")
        ttk.Label(m, text="Contraseña").grid(row=2, column=0, sticky="e")
        self.u, self.p = tk.StringVar(), tk.StringVar()
        e = ttk.Entry(m, textvariable=self.u, width=28)
        e.grid(row=1, column=1, pady=3)
        ttk.Entry(m, textvariable=self.p, show="*", width=28).grid(row=2, column=1, pady=3)
        return e

    def validate(self):
        r = self.con.execute("SELECT * FROM usuarios WHERE usuario=? AND activo=1", (self.u.get().strip(),)).fetchone()
        if r and verificar_password(self.p.get(), r["hash"], r["salt"]):
            self.resultado = dict(r)
            return True
        self.intentos += 1
        messagebox.showerror(APP_NAME, "Usuario o contraseña incorrectos.", parent=self)
        if self.intentos >= 3:
            self.cancel()
        return False


# ==================================================================== principal
class Principal(tk.Toplevel):
    def __init__(self, raiz, con, ruta, usuario):
        super().__init__(raiz)
        self.raiz, self.con, self.ruta, self.usuario = raiz, con, ruta, usuario
        emp = db.empresa(con)
        self.title(f"{APP_NAME} - {emp['razon_social']} - RUC {emp['ruc']} - {emp['ejercicio']} "
                   f"[{usuario['usuario']}]")
        self.geometry("1280x780")
        self.protocol("WM_DELETE_WINDOW", self.salir)
        self._menu()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        self.nb = nb
        nb.add(self._tab_ventas(nb), text="Ventas")
        nb.add(self._tab_compras(nb), text="Compras")
        nb.add(Diario(nb, con), text="Libro Diario")
        nb.add(Tesoreria(nb, con), text="Tesorería")
        nb.add(self._tab_activos(nb), text="Activos fijos")
        nb.add(Reportes(nb, con), text="Reportes")
        nb.add(Tributos(nb, con), text="Tributos")
        nb.add(self._tab_terceros(nb), text="Clientes / Proveedores")
        nb.add(self._tab_cuentas(nb), text="Plan de cuentas")
        nb.add(self._tab_tc(nb), text="Tipo de cambio")
        nb.add(self._tab_parametros(nb), text="Parámetros")
        nb.add(self._tab_empresa(nb), text="Empresa")
        if usuario["rol"] == "ADMIN":
            nb.add(Usuarios(nb, con), text="Usuarios")

    def _menu(self):
        m = tk.Menu(self)
        a = tk.Menu(m, tearoff=0)
        a.add_command(label="Exportar PLE (Diario 5.1 y Plan 5.3)…", command=self.exportar_ple)
        a.add_command(label="Copia de seguridad…", command=self.respaldo)
        a.add_command(label="Importar tipo de cambio (CSV/Excel)…", command=self.importar_tc)
        a.add_command(label="Cerrar ejercicio y crear el siguiente…", command=self.nuevo_ejercicio)
        a.add_separator()
        a.add_command(label="Salir", command=self.salir)
        m.add_cascade(label="Archivo", menu=a)
        ay = tk.Menu(m, tearoff=0)
        ay.add_command(label="Acerca de", command=lambda: messagebox.showinfo(
            APP_NAME, f"{APP_NAME} {__version__}\nMigración del libro 'Sistema Contex 2026 2.2'.\n"
                      "Parámetros tributarios 2026 editables en la pestaña Parámetros."))
        m.add_cascade(label="Ayuda", menu=ay)
        self.config(menu=m)

    def salir(self):
        self.con.commit()
        try:
            self._respaldo_automatico()
        except OSError:
            pass
        self.con.close()
        self.raiz.destroy()

    def exportar_ple(self):
        mes = simpledialog.askinteger(APP_NAME, "Mes a exportar (1-12):", minvalue=1, maxvalue=12, parent=self)
        if not mes:
            return
        carpeta = filedialog.askdirectory(parent=self, title="Carpeta destino")
        if carpeta:
            rutas = ple.exportar(self.con, carpeta, mes)
            messagebox.showinfo(APP_NAME, "Archivos generados:\n" + "\n".join(r.name for r in rutas), parent=self)

    def _respaldo_automatico(self):
        """Guarda una copia al salir y conserva las 10 más recientes por empresa."""
        import time
        carpeta = dir_config() / "respaldos"
        carpeta.mkdir(exist_ok=True)
        base = Path(self.ruta).stem
        with sqlite3.connect(carpeta / f"{base}_{time.strftime('%Y%m%d_%H%M%S')}.ctx") as d:
            self.con.backup(d)
        copias = sorted(carpeta.glob(f"{base}_*.ctx"))
        for viejo in copias[:-10]:
            viejo.unlink(missing_ok=True)

    def importar_tc(self):
        ruta = filedialog.askopenfilename(parent=self, filetypes=[("CSV o Excel", "*.csv *.txt *.xlsx")])
        if ruta:
            n = tipocambio.importar(self.con, ruta)
            messagebox.showinfo(APP_NAME, f"Se cargaron {n} días de tipo de cambio.", parent=self)

    def nuevo_ejercicio(self):
        emp = db.empresa(self.con)
        if not messagebox.askyesno(APP_NAME, f"Se creará el archivo del ejercicio {emp['ejercicio'] + 1} con el "
                                   "asiento de apertura (saldos de balance y resultado a 59). ¿Continuar?", parent=self):
            return
        destino = filedialog.asksaveasfilename(parent=self, defaultextension=".ctx",
                                               initialfile=f"{emp['ruc']}_{emp['ejercicio'] + 1}.ctx")
        if not destino:
            return
        try:
            ejercicio.nuevo_ejercicio(self.con, destino).close()
            messagebox.showinfo(APP_NAME, f"Ejercicio creado: {destino}\nÁbralo desde la pantalla de inicio y "
                                "revise los parámetros del nuevo año.", parent=self)
        except (OSError, C.ErrorContable) as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)

    def respaldo(self):
        destino = filedialog.asksaveasfilename(parent=self, defaultextension=".ctx",
                                               initialfile=Path(self.ruta).stem + "_respaldo.ctx")
        if destino:
            self.con.commit()
            with sqlite3.connect(destino) as d:
                self.con.backup(d)
            messagebox.showinfo(APP_NAME, "Copia guardada.", parent=self)

    # ------------------------------------------------------------- ventas
    def _det_pct(self, cod):
        if not cod:
            return 0.0
        r = self.con.execute("SELECT porcentaje FROM detracciones WHERE codigo=?", (cod,)).fetchone()
        if not r:
            raise ValueError(f"Código de detracción {cod} no existe en Parámetros.")
        return r["porcentaje"]

    def _comun_antes(self, tabla, d, completar):
        if not d["fecha_emision"]:
            raise ValueError("La fecha de emisión es obligatoria.")
        anio = db.empresa(self.con)["ejercicio"]
        if not d.get("mes"):
            d["mes"] = int(d["fecha_emision"][5:7])
        if not 1 <= int(d["mes"]) <= 12:
            raise ValueError("Mes fuera de rango.")
        if int(d["fecha_emision"][:4]) > anio:
            raise ValueError("La fecha de emisión es posterior al ejercicio.")
        if d.get("tipo_doc") == "6" and d.get("num_doc") and not ruc_valido(d["num_doc"]):
            if not messagebox.askyesno(APP_NAME, f"El RUC {d['num_doc']} no pasa la validación del dígito "
                                                 "verificador. ¿Guardar de todos modos?", parent=self):
                return None
        if d.get("moneda") == "USD" and float(d.get("tipo_cambio") or 0) in (0.0, 1.0):
            tc = tipocambio.obtener(self.con, d["fecha_emision"], "venta")
            if not tc:
                raise ValueError("Falta el tipo de cambio de esa fecha (pestaña Tipo de cambio).")
            d["tipo_cambio"] = tc
        if d.get("num_doc") and not d.get("nombre"):
            d["nombre"] = db.nombre_tercero(self.con, d["num_doc"])
        if tabla == "compras" and d.get("tipo_doc") == "6" and d.get("num_doc") and len(d["num_doc"]) != 11:
            raise ValueError("El RUC del proveedor debe tener 11 dígitos.")
        p = db.params(self.con)
        if not d.get("tasa_igv") and d.get("tasa_igv") != 0:
            emp = db.empresa(self.con)
            d["tasa_igv"] = p["IGV_TASA_RESTAURANTES"] if emp["tasa_igv_especial"] else p["IGV_TASA"]
        d = completar(d, p, self._det_pct(d.get("cod_detraccion")))
        if C.comprobante_duplicado(self.con, tabla, d):
            if not messagebox.askyesno(APP_NAME, "Comprobante repetido (mismo RUC, tipo, serie y número). "
                                                 "¿Guardar de todos modos?", parent=self):
                return None
        if not d.get("correlativo"):
            d["correlativo"] = self.con.execute(f"SELECT COALESCE(MAX(correlativo),0)+1 n FROM {tabla} WHERE mes=?",
                                                (d["mes"],)).fetchone()["n"]
        return d

    def _asiento(self, tabla, fn):
        def despues(rid, d):
            fila = dict(self.con.execute(f"SELECT * FROM {tabla} WHERE id=?", (rid,)).fetchone())
            aid = fn(self.con, fila)
            self.con.execute(f"UPDATE {tabla} SET asiento_id=? WHERE id=?", (aid, rid))
        return despues

    def _borrar_asiento(self, tabla):
        def antes(rid):
            r = self.con.execute(f"SELECT asiento_id FROM {tabla} WHERE id=?", (rid,)).fetchone()
            if r and r["asiento_id"]:
                C.eliminar_asiento(self.con, r["asiento_id"])
        return antes

    def _tab_ventas(self, nb):
        campos = [
            Campo("mes", "Mes", "int", ancho=5), Campo("correlativo", "N° reg.", "int", ancho=6),
            Campo("fecha_emision", "F. emisión", "date", ancho=11),
            Campo("fecha_vencimiento", "F. venc./pago", "date", ancho=11, en_lista=False),
            Campo("tipo_cp", "Tipo CP", "combo", TIPOS_CP, 5, defecto="01"),
            Campo("serie", "Serie", ancho=7), Campo("numero", "Número", ancho=10),
            Campo("tipo_doc", "T. doc", "combo", TIPOS_DOC, 4, en_lista=False, defecto="6"),
            Campo("num_doc", "RUC/DNI cliente", ancho=13), Campo("nombre", "Cliente", ancho=34),
            Campo("cuenta", "Cuenta ingreso", ancho=8, defecto="70321", en_lista=False),
            Campo("tasa_igv", "% IGV", "num", ancho=6, defecto="", en_lista=False),
            Campo("total", "Importe total", "num", ancho=12),
            Campo("base", "Base (vacío = calcular)", "num", ancho=12),
            Campo("exportacion", "Exportación", "num", ancho=10, en_lista=False),
            Campo("exonerada", "Exonerada", "num", ancho=10, en_lista=False),
            Campo("inafecta", "Inafecta", "num", ancho=10, en_lista=False),
            Campo("igv", "IGV", "readonly", ancho=10),
            Campo("moneda", "Moneda", "combo", ["PEN", "USD"], 5, defecto="PEN", en_lista=False),
            Campo("total_me", "Total US$", "num", ancho=10, en_lista=False),
            Campo("tipo_cambio", "T/C", "num", ancho=7, defecto="1", en_lista=False),
            Campo("retencion_igv", "Retención IGV sufrida", "num", ancho=10, en_lista=False),
            Campo("cod_detraccion", "Cód. detracción", ancho=5, en_lista=False),
            Campo("detraccion", "Detracción", "readonly", ancho=10),
            Campo("constancia", "N° constancia", ancho=12, en_lista=False),
            Campo("fecha_constancia", "F. constancia", "date", ancho=11, en_lista=False),
            Campo("ref_fecha", "Ref. fecha (NC/ND)", "date", ancho=11, en_lista=False),
            Campo("ref_serie", "Ref. serie", ancho=7, en_lista=False),
            Campo("ref_numero", "Ref. número", ancho=10, en_lista=False),
            Campo("obs", "Observación", ancho=30, en_lista=False),
        ]

        def antes(d):
            if not d.get("base"):
                d["base"] = 0
            if d.get("tasa_igv") == 0.0 and self._crud_v.vars["tasa_igv"].get().strip() == "":
                d["tasa_igv"] = None
            return self._comun_antes("ventas", d, C.completar_venta)

        self._crud_v = Crud(nb, self.con, "ventas", campos, filtro_mes=True, orden="mes, correlativo",
                            antes_guardar=antes, despues_guardar=self._asiento("ventas", C.asiento_venta),
                            antes_eliminar=self._borrar_asiento("ventas"), columnas_form=5)
        return self._crud_v

    def _tab_compras(self, nb):
        campos = [
            Campo("mes", "Mes", "int", ancho=5), Campo("correlativo", "N° reg.", "int", ancho=6),
            Campo("fecha_emision", "F. emisión", "date", ancho=11),
            Campo("fecha_vencimiento", "F. venc./pago", "date", ancho=11, en_lista=False),
            Campo("tipo_cp", "Tipo CP", "combo", TIPOS_CP, 5, defecto="01"),
            Campo("serie", "Serie", ancho=7), Campo("numero", "Número", ancho=10),
            Campo("tipo_doc", "T. doc", "combo", TIPOS_DOC, 4, en_lista=False, defecto="6"),
            Campo("num_doc", "RUC proveedor", ancho=13), Campo("nombre", "Proveedor", ancho=34),
            Campo("cuenta", "Cuenta (naturaleza)", ancho=8, defecto="6011"),
            Campo("cuenta_destino", "Destino 9x", ancho=6, en_lista=False),
            Campo("tasa_igv", "% IGV", "num", ancho=6, defecto="", en_lista=False),
            Campo("base", "Base imponible", "num", ancho=12),
            Campo("igv", "IGV", "readonly", ancho=10),
            Campo("no_gravada", "No gravada", "num", ancho=10, en_lista=False),
            Campo("otros", "Otros / ICBPER", "num", ancho=10, en_lista=False),
            Campo("total", "Total", "readonly", ancho=12),
            Campo("moneda", "Moneda", "combo", ["PEN", "USD"], 5, defecto="PEN", en_lista=False),
            Campo("total_me", "Total US$", "num", ancho=10, en_lista=False),
            Campo("tipo_cambio", "T/C", "num", ancho=7, defecto="1", en_lista=False),
            Campo("percepcion", "Percepción", "num", ancho=10, en_lista=False),
            Campo("cod_detraccion", "Cód. detracción", ancho=5, en_lista=False),
            Campo("detraccion", "Detracción", "readonly", ancho=10),
            Campo("constancia", "N° constancia", ancho=12, en_lista=False),
            Campo("fecha_constancia", "F. constancia", "date", ancho=11, en_lista=False),
            Campo("medio_pago", "Medio pago (Tabla 1)", ancho=5, en_lista=False),
            Campo("fecha_pago", "F. pago bancarizado", "date", ancho=11, en_lista=False),
            Campo("ref_fecha", "Ref. fecha (NC/ND)", "date", ancho=11, en_lista=False),
            Campo("ref_serie", "Ref. serie", ancho=7, en_lista=False),
            Campo("ref_numero", "Ref. número", ancho=10, en_lista=False),
            Campo("obs", "Observación", ancho=30, en_lista=False),
        ]

        def antes(d):
            if d.get("tasa_igv") == 0.0 and self._crud_c.vars["tasa_igv"].get().strip() == "":
                d["tasa_igv"] = None
            d = self._comun_antes("compras", d, C.completar_compra)
            if d is None:
                return None
            p = db.params(self.con)
            from ..calculos import requiere_bancarizacion
            monto = d["total_me"] if d.get("moneda") == "USD" else d["total"]
            if requiere_bancarizacion(monto, d.get("moneda", "PEN"), p["BANCARIZACION_PEN"],
                                      p["BANCARIZACION_USD"]) and not d.get("medio_pago"):
                messagebox.showwarning(APP_NAME, "Operación sujeta a bancarización: registre el medio de pago "
                                                 "para no perder el crédito fiscal ni el gasto.", parent=self)
            return d

        self._crud_c = Crud(nb, self.con, "compras", campos, filtro_mes=True, orden="mes, correlativo",
                            antes_guardar=antes, despues_guardar=self._asiento("compras", C.asiento_compra),
                            antes_eliminar=self._borrar_asiento("compras"), columnas_form=5)
        return self._crud_c

    def _tab_terceros(self, nb):
        def antes(d):
            if d["tipo_doc"] == "6" and not ruc_valido(d["numero"]):
                if not messagebox.askyesno(APP_NAME, "El RUC no es válido (dígito verificador). ¿Guardar igual?",
                                           parent=self):
                    return None
            if d["tipo_doc"] == "1" and not (d["numero"].isdigit() and len(d["numero"]) == 8):
                raise ValueError("El DNI debe tener 8 dígitos.")
            return d
        return Crud(nb, self.con, "terceros", antes_guardar=antes, campos=[
            Campo("numero", "N° documento", ancho=14), Campo("tipo_doc", "Tipo doc", "combo", TIPOS_DOC, 4,
                                                             defecto="6"),
            Campo("nombre", "Razón social / nombres", ancho=50),
            Campo("tipo", "C/P/A", "combo", ["C", "P", "A"], 3, defecto="A")], pk="numero", orden="nombre")

    def _tab_cuentas(self, nb):
        return Crud(nb, self.con, "cuentas", [Campo("codigo", "Código", ancho=10),
                                              Campo("nombre", "Denominación", ancho=70)],
                    pk="codigo", orden="codigo")

    def _tab_parametros(self, nb):
        f = ttk.Frame(nb)
        anio = db.empresa(self.con)["ejercicio"]
        db.params(self.con, anio)
        ttk.Label(f, text=f"Parámetros tributarios {anio} (verifique cada año: UIT, tasas, límites)",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=6, pady=4)
        Crud(f, self.con, "parametros", [Campo("clave", "Clave", ancho=28), Campo("valor", "Valor", "num", ancho=14),
                                         Campo("descripcion", "Descripción", ancho=70)],
             pk="clave", orden="clave", alcance=("anio=?", [anio]),
             antes_guardar=lambda d: d | {"anio": anio}, columnas_form=3).pack(fill="both", expand=True)
        ttk.Label(f, text="Tabla de detracciones (porcentaje en decimal: 0.12 = 12 %)",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=6, pady=4)
        Crud(f, self.con, "detracciones", [Campo("codigo", "Código", ancho=6),
                                           Campo("descripcion", "Descripción", ancho=50),
                                           Campo("porcentaje", "Porcentaje", "num", ancho=8)],
             pk="codigo", orden="codigo", columnas_form=3).pack(fill="both", expand=True)
        return f

    def _tab_empresa(self, nb):
        f = ttk.Frame(nb, padding=12)
        emp = dict(db.empresa(self.con))
        vars_ = {}
        filas = [("ruc", "RUC"), ("razon_social", "Razón social"), ("ejercicio", "Ejercicio"), ("sector", "Sector"),
                 ("regimen", "Régimen tributario"), ("tasa_igv_especial", "IGV especial restaurantes/hoteles (0/1)"),
                 ("coeficiente_renta", "Coeficiente pagos a cuenta (vacío = 1.5 %)")]
        for i, (k, et) in enumerate(filas):
            ttk.Label(f, text=et).grid(row=i, column=0, sticky="e", padx=4, pady=4)
            v = tk.StringVar(value="" if emp[k] is None else str(emp[k]))
            vars_[k] = v
            if k == "regimen":
                ttk.Combobox(f, textvariable=v, values=REGIMENES, state="readonly", width=20).grid(
                    row=i, column=1, sticky="w")
            else:
                ttk.Entry(f, textvariable=v, width=60, state="readonly" if k == "ejercicio" else "normal").grid(
                    row=i, column=1, sticky="w")

        def guardar():
            d = {k: v.get().strip() for k, v in vars_.items()}
            coef = float(d["coeficiente_renta"]) if d["coeficiente_renta"] else None
            self.con.execute("UPDATE empresa SET ruc=?, razon_social=?, sector=?, regimen=?, tasa_igv_especial=?, "
                             "coeficiente_renta=? WHERE id=1",
                             (d["ruc"], d["razon_social"], d["sector"], d["regimen"],
                              int(d["tasa_igv_especial"] or 0), coef))
            self.con.commit()
            messagebox.showinfo(APP_NAME, "Datos de la empresa actualizados.", parent=self)

        ttk.Button(f, text="Guardar", command=guardar).grid(row=len(filas), column=1, sticky="w", pady=10)
        ttk.Label(f, text="Para otro ejercicio cree un archivo nuevo (Archivo de inicio > Nueva empresa) y "
                          "registre el asiento de apertura.", foreground="#555").grid(
            row=len(filas) + 1, column=0, columnspan=2, sticky="w")
        return f


    def _tab_tc(self, nb):
        f = ttk.Frame(nb)
        ttk.Label(f, text="Tipo de cambio diario SBS/SUNAT. Se usa el de venta para las operaciones en US$. "
                          "Archivo > Importar tipo de cambio carga un CSV (fecha;compra;venta).",
                  foreground="#555").pack(anchor="w", padx=6, pady=4)
        Crud(f, self.con, "tipo_cambio", [Campo("fecha", "Fecha", "date", ancho=11),
                                          Campo("compra", "Compra", "num", ancho=8),
                                          Campo("venta", "Venta", "num", ancho=8)],
             pk="fecha", orden="fecha DESC", columnas_form=3).pack(fill="both", expand=True)
        return f

    def _tab_activos(self, nb):
        f = ttk.Frame(nb)
        campos = [
            Campo("codigo", "Código", ancho=10), Campo("descripcion", "Descripción", ancho=34),
            Campo("marca", "Marca", ancho=12, en_lista=False), Campo("modelo", "Modelo", ancho=12, en_lista=False),
            Campo("serie", "Serie/placa", ancho=12, en_lista=False),
            Campo("cuenta_activo", "Cuenta activo", ancho=8, defecto="33611"),
            Campo("cuenta_depreciacion", "Cuenta dep. acumulada", ancho=8, defecto="39527", en_lista=False),
            Campo("cuenta_gasto", "Cuenta gasto 68", ancho=8, defecto="68415", en_lista=False),
            Campo("cuenta_destino", "Destino 9x", ancho=5, defecto="94", en_lista=False),
            Campo("fecha_adquisicion", "F. adquisición", "date", ancho=11),
            Campo("fecha_inicio_uso", "Inicio de uso", "date", ancho=11),
            Campo("costo", "Costo", "num", ancho=12), Campo("tasa", "Tasa anual (0.25 = 25 %)", "num", ancho=6,
                                                            defecto="0.10"),
            Campo("depreciacion_inicial", "Dep. acumulada al inicio del año", "num", ancho=12, en_lista=False),
            Campo("fecha_baja", "Fecha de baja", "date", ancho=11, en_lista=False),
        ]

        def antes(d):
            if not d["fecha_inicio_uso"]:
                d["fecha_inicio_uso"] = d["fecha_adquisicion"]
            if not d["fecha_adquisicion"] or d["costo"] <= 0:
                raise ValueError("Ingrese fecha de adquisición y costo.")
            for k in ("cuenta_activo", "cuenta_depreciacion", "cuenta_gasto", "cuenta_destino"):
                if not db.nombre_cuenta(self.con, d[k]):
                    raise ValueError(f"La cuenta {d[k]} no existe en el plan de cuentas.")
            return d

        def generar():
            mes = simpledialog.askinteger(APP_NAME, "Generar el asiento de depreciación del mes (1-12):",
                                          minvalue=1, maxvalue=12, parent=self)
            if not mes:
                return
            try:
                aid = activos.generar_asiento(self.con, mes)
                self.con.commit()
                messagebox.showinfo(APP_NAME, "Asiento generado." if aid else "No hay depreciación en ese mes.",
                                    parent=self)
            except C.ErrorContable as e:
                self.con.rollback()
                messagebox.showerror(APP_NAME, str(e), parent=self)

        ttk.Label(f, text="Tasas tributarias máximas de referencia: " + ", ".join(
            f"{k} {v * 100:.0f} %" for k, v in activos.TASAS_REFERENCIA.items()), foreground="#555",
            wraplength=1200).pack(anchor="w", padx=6, pady=4)
        Crud(f, self.con, "activos", campos, orden="codigo", antes_guardar=antes, columnas_form=3,
             botones_extra=[("Generar depreciación del mes…", generar)]).pack(fill="both", expand=True)
        return f


# ======================================================================= diario
class Diario(ttk.Frame):
    """Asientos manuales con validación de partida doble (hoja DIARIO)."""

    def __init__(self, parent, con):
        super().__init__(parent, padding=6)
        self.con = con
        self.actual = None
        izq = ttk.Frame(self)
        izq.pack(side="left", fill="both", expand=True)
        barra = ttk.Frame(izq)
        barra.pack(fill="x")
        ttk.Label(barra, text="Mes:").pack(side="left")
        self.mes = tk.StringVar(value="1")
        cb = ttk.Combobox(barra, textvariable=self.mes, values=[str(i) for i in range(1, 13)], width=5,
                          state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.refrescar())
        self.lista = Grilla(izq, [("numero", "N°"), ("fecha", "Fecha"), ("glosa", "Glosa"), ("origen", "Origen"),
                                  ("total", "Importe")], alto=25)
        self.lista.pack(fill="both", expand=True, pady=4)
        self.lista.tree.bind("<<TreeviewSelect>>", self.cargar)

        der = ttk.LabelFrame(self, text="Asiento", padding=6)
        der.pack(side="left", fill="both", expand=True, padx=6)
        cab = ttk.Frame(der)
        cab.pack(fill="x")
        self.fecha, self.glosa = tk.StringVar(), tk.StringVar()
        ttk.Label(cab, text="Fecha").grid(row=0, column=0)
        ttk.Entry(cab, textvariable=self.fecha, width=12).grid(row=0, column=1, padx=4)
        ttk.Label(cab, text="Glosa").grid(row=0, column=2)
        ttk.Entry(cab, textvariable=self.glosa, width=50).grid(row=0, column=3, padx=4)
        self.lineas = Grilla(der, [("cuenta", "Cuenta"), ("nombre", "Denominación"), ("debe", "Debe"),
                                   ("haber", "Haber"), ("glosa", "Glosa línea")], alto=14)
        self.lineas.pack(fill="both", expand=True, pady=4)
        ed = ttk.Frame(der)
        ed.pack(fill="x")
        self.l_cta, self.l_debe, self.l_haber, self.l_glosa = (tk.StringVar() for _ in range(4))
        for i, (t, v, w) in enumerate((("Cuenta", self.l_cta, 10), ("Debe", self.l_debe, 12),
                                       ("Haber", self.l_haber, 12), ("Glosa", self.l_glosa, 30))):
            ttk.Label(ed, text=t).grid(row=0, column=i * 2)
            ttk.Entry(ed, textvariable=v, width=w).grid(row=0, column=i * 2 + 1, padx=3)
        ttk.Button(ed, text="Agregar línea", command=self.agregar_linea).grid(row=0, column=8, padx=3)
        ttk.Button(ed, text="Quitar línea", command=self.quitar_linea).grid(row=0, column=9)
        self.totales = ttk.Label(der, text="")
        self.totales.pack(anchor="e")
        bot = ttk.Frame(der)
        bot.pack(fill="x", pady=4)
        ttk.Button(bot, text="Nuevo asiento", command=self.nuevo).pack(side="left", padx=2)
        ttk.Button(bot, text="Guardar asiento", command=self.guardar).pack(side="left", padx=2)
        ttk.Button(bot, text="Eliminar asiento", command=self.eliminar).pack(side="left", padx=2)
        self.buffer: list[C.Linea] = []
        self.refrescar()

    def refrescar(self):
        filas = [dict(r) for r in self.con.execute(
            """SELECT a.id, a.numero, a.fecha, a.glosa, a.origen, SUM(l.debe) total FROM asientos a
               LEFT JOIN asiento_lineas l ON l.asiento_id=a.id WHERE a.mes=? GROUP BY a.id ORDER BY a.numero""",
            (int(self.mes.get()),))]
        for f in filas:
            f["fecha"] = iso_a_pe(f["fecha"])
        self.lista.cargar(filas, "id")

    def cargar(self, _e=None):
        iid = self.lista.seleccion()
        if not iid:
            return
        a = self.con.execute("SELECT * FROM asientos WHERE id=?", (iid,)).fetchone()
        self.actual = a["id"]
        self.fecha.set(iso_a_pe(a["fecha"]))
        self.glosa.set(a["glosa"])
        self.buffer = [C.Linea(r["cuenta"], r["debe"], r["haber"], r["glosa"], r["tipo_doc"], r["num_doc"],
                               r["tipo_cp"], r["serie"], r["numero"], r["centro_costo"])
                       for r in self.con.execute("SELECT * FROM asiento_lineas WHERE asiento_id=? ORDER BY id", (iid,))]
        self._pintar()

    def _pintar(self):
        filas = [dict(cuenta=l.cuenta, nombre=db.nombre_cuenta(self.con, l.cuenta), debe=l.debe, haber=l.haber,
                      glosa=l.glosa) for l in self.buffer]
        self.lineas.cargar(filas)
        d = sum(l.debe for l in self.buffer)
        h = sum(l.haber for l in self.buffer)
        self.totales.config(text=f"Debe {d:,.2f}   Haber {h:,.2f}   Diferencia {d - h:,.2f}",
                            foreground="green" if abs(d - h) < 0.005 else "red")

    def agregar_linea(self):
        cta = self.l_cta.get().strip()
        if not db.nombre_cuenta(self.con, cta):
            messagebox.showerror(APP_NAME, f"La cuenta {cta} no existe.", parent=self)
            return
        try:
            d = float(self.l_debe.get().replace(",", "") or 0)
            h = float(self.l_haber.get().replace(",", "") or 0)
        except ValueError:
            messagebox.showerror(APP_NAME, "Importe inválido.", parent=self)
            return
        self.buffer.append(C.Linea(cta, d, h, self.l_glosa.get().strip()))
        for v in (self.l_cta, self.l_debe, self.l_haber):
            v.set("")
        self._pintar()

    def quitar_linea(self):
        iid = self.lineas.seleccion()
        if iid:
            idx = self.lineas.tree.index(iid)
            del self.buffer[idx]
            self._pintar()

    def nuevo(self):
        self.actual, self.buffer = None, []
        self.fecha.set("")
        self.glosa.set("")
        self._pintar()

    def guardar(self):
        try:
            fecha = pe_a_iso(self.fecha.get())
            if not fecha:
                raise ValueError("Ingrese la fecha.")
            mes = int(fecha[5:7])
            if self.actual:
                o = self.con.execute("SELECT origen FROM asientos WHERE id=?", (self.actual,)).fetchone()["origen"]
                if o in ("VENTA", "COMPRA"):
                    raise ValueError("Este asiento proviene de un registro de ventas/compras: modifique el comprobante.")
            self.actual = C.registrar_asiento(self.con, mes, fecha, self.glosa.get().strip(), self.buffer,
                                              asiento_id=self.actual)
            self.con.commit()
            self.mes.set(str(mes))
            self.refrescar()
        except (ValueError, C.ErrorContable) as e:
            self.con.rollback()
            messagebox.showerror(APP_NAME, str(e), parent=self)

    def eliminar(self):
        if self.actual and messagebox.askyesno(APP_NAME, "¿Eliminar el asiento?", parent=self):
            self.con.execute("UPDATE ventas SET asiento_id=NULL WHERE asiento_id=?", (self.actual,))
            self.con.execute("UPDATE compras SET asiento_id=NULL WHERE asiento_id=?", (self.actual,))
            C.eliminar_asiento(self.con, self.actual)
            self.con.commit()
            self.nuevo()
            self.refrescar()


# ==================================================================== tesorería
class Tesoreria(ttk.Frame):
    """Cobros, pagos y depósitos de detracción sobre documentos pendientes."""

    def __init__(self, parent, con):
        super().__init__(parent, padding=6)
        self.con = con
        barra = ttk.Frame(self)
        barra.pack(fill="x")
        self.origen = tk.StringVar(value="ventas")
        ttk.Radiobutton(barra, text="Por cobrar (ventas)", value="ventas", variable=self.origen,
                        command=self.refrescar).pack(side="left")
        ttk.Radiobutton(barra, text="Por pagar (compras)", value="compras", variable=self.origen,
                        command=self.refrescar).pack(side="left", padx=10)
        ttk.Button(barra, text="Actualizar", command=self.refrescar).pack(side="left")
        self.pend = Grilla(self, reportes._COLS_PEND, alto=10)
        self.pend.pack(fill="both", expand=True, pady=4)
        self.pend.tree.bind("<<TreeviewSelect>>", self._sel)

        form = ttk.LabelFrame(self, text="Registrar movimiento sobre el documento seleccionado", padding=6)
        form.pack(fill="x")
        self.v = {k: tk.StringVar(value=d) for k, d in (("fecha", ""), ("tipo", "COBRO"), ("cuenta_caja", "1041"),
                                                        ("medio_pago", "003"), ("num_operacion", ""),
                                                        ("importe", ""))}
        etiquetas = (("fecha", "Fecha"), ("tipo", "Tipo"), ("cuenta_caja", "Cuenta caja/banco"),
                     ("medio_pago", "Medio de pago"), ("num_operacion", "N° operación/constancia"),
                     ("importe", "Importe S/"))
        for i, (k, et) in enumerate(etiquetas):
            ttk.Label(form, text=et).grid(row=0, column=i * 2, sticky="e", padx=3)
            if k == "tipo":
                w = ttk.Combobox(form, textvariable=self.v[k], values=["COBRO", "PAGO", "DETRACCION"], width=11,
                                 state="readonly")
            elif k == "medio_pago":
                w = ttk.Combobox(form, textvariable=self.v[k], values=list(tesoreria.MEDIOS_PAGO), width=5)
            else:
                w = ttk.Entry(form, textvariable=self.v[k], width=11)
            w.grid(row=0, column=i * 2 + 1, padx=3)
        ttk.Button(form, text="Registrar movimiento", command=self.registrar).grid(row=2, column=0, columnspan=3,
                                                                                 sticky="w", pady=4)
        ttk.Label(form, text="  ".join(f"{k}={v}" for k, v in tesoreria.MEDIOS_PAGO.items()),
                  foreground="#777", wraplength=1200).grid(row=1, column=0, columnspan=13, sticky="w", pady=4)

        ttk.Label(self, text="Movimientos registrados", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.movs = Grilla(self, [("fecha", "Fecha"), ("tipo", "Tipo"), ("glosa", "Glosa"), ("cuenta_caja", "Cuenta"),
                                  ("medio_pago", "Medio"), ("num_operacion", "N° operación"), ("importe", "Importe")],
                           alto=8)
        self.movs.pack(fill="both", expand=True)
        ttk.Button(self, text="Anular movimiento seleccionado", command=self.anular).pack(anchor="w", pady=4)
        self.doc_id = None
        self.refrescar()

    def refrescar(self):
        filas = tesoreria.pendientes(self.con, self.origen.get())
        for f in filas:
            f["fecha"] = iso_a_pe(f["fecha"])
        self.pend.cargar(filas, "id")
        movs = [dict(r) for r in self.con.execute("SELECT * FROM tesoreria ORDER BY fecha DESC, id DESC")]
        for m in movs:
            m["fecha"] = iso_a_pe(m["fecha"])
        self.movs.cargar(movs, "id")
        self.v["tipo"].set("COBRO" if self.origen.get() == "ventas" else "PAGO")

    def _sel(self, _e=None):
        iid = self.pend.seleccion()
        if not iid:
            return
        self.doc_id = int(iid)
        vals = self.pend.tree.item(iid, "values")
        self.v["importe"].set(vals[-1].replace(",", ""))

    def registrar(self):
        if not self.doc_id:
            messagebox.showwarning(APP_NAME, "Seleccione un documento pendiente.", parent=self)
            return
        try:
            tesoreria.registrar(self.con, dict(
                fecha=pe_a_iso(self.v["fecha"].get()) or "", tipo=self.v["tipo"].get(), origen=self.origen.get(),
                documento_id=self.doc_id, cuenta_caja=self.v["cuenta_caja"].get().strip(),
                medio_pago=self.v["medio_pago"].get().strip(), num_operacion=self.v["num_operacion"].get().strip(),
                importe=float(self.v["importe"].get().replace(",", "") or 0)))
            self.con.commit()
            self.refrescar()
        except (ValueError, C.ErrorContable, IndexError) as e:
            self.con.rollback()
            messagebox.showerror(APP_NAME, str(e) or "Revise la fecha (DD/MM/AAAA).", parent=self)

    def anular(self):
        iid = self.movs.seleccion()
        if iid and messagebox.askyesno(APP_NAME, "¿Anular el movimiento y su asiento?", parent=self):
            tesoreria.eliminar(self.con, int(iid))
            self.con.commit()
            self.refrescar()


# ===================================================================== reportes
class Reportes(ttk.Frame):
    def __init__(self, parent, con):
        super().__init__(parent, padding=6)
        self.con = con
        barra = ttk.Frame(self)
        barra.pack(fill="x")
        self.rep = tk.StringVar(value=list(reportes.REPORTES)[0])
        ttk.Combobox(barra, textvariable=self.rep, values=list(reportes.REPORTES), width=36,
                     state="readonly").pack(side="left")
        self.desde, self.hasta = tk.StringVar(value="1"), tk.StringVar(value="12")
        for t, v in (("Desde mes", self.desde), ("Hasta mes", self.hasta)):
            ttk.Label(barra, text=t).pack(side="left", padx=(10, 2))
            ttk.Combobox(barra, textvariable=v, values=[str(i) for i in range(1, 13)], width=4,
                         state="readonly").pack(side="left")
        ttk.Button(barra, text="Ver", command=self.ver).pack(side="left", padx=8)
        ttk.Button(barra, text="Exportar a Excel", command=self.exportar).pack(side="left")
        self.cont = ttk.Frame(self)
        self.cont.pack(fill="both", expand=True, pady=6)
        self.datos = None

    def ver(self):
        fn = reportes.REPORTES[self.rep.get()]
        self.datos = fn(self.con, int(self.desde.get()), int(self.hasta.get()))
        for w in self.cont.winfo_children():
            w.destroy()
        titulo, cols, filas = self.datos
        ttk.Label(self.cont, text=titulo, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        g = Grilla(self.cont, cols, alto=25)
        g.pack(fill="both", expand=True)
        g.cargar(filas)

    def exportar(self):
        if not self.datos:
            self.ver()
        titulo, cols, filas = self.datos
        ruta = filedialog.asksaveasfilename(parent=self, defaultextension=".xlsx",
                                            initialfile=titulo.split(":")[-1].strip().replace(" ", "_")[:40] + ".xlsx")
        if ruta:
            exportar.escribir(ruta, self.con, titulo, cols, filas,
                              periodo=f"{db.empresa(self.con)['ejercicio']} meses {self.desde.get()}-{self.hasta.get()}")
            messagebox.showinfo(APP_NAME, f"Exportado a {ruta}", parent=self)


# ===================================================================== tributos
class Tributos(ttk.Frame):
    def __init__(self, parent, con):
        super().__init__(parent, padding=6)
        self.con = con
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        for m in range(1, 13):
            con.execute("INSERT OR IGNORE INTO pdt_mensual(mes) VALUES (?)", (m,))
        con.commit()
        nb.add(Crud(nb, con, "pdt_mensual", [
            Campo("mes", "Mes", "int", ancho=4), Campo("igv_pagado", "IGV pagado", "num"),
            Campo("renta_pagada", "Renta pagada", "num"),
            Campo("retenciones_mes", "Retenciones IGV del mes", "num"),
            Campo("compensacion_itan", "Compensación ITAN", "num"),
            Campo("compensacion_saldo_favor_renta", "Compensación SFA renta", "num")],
            pk="mes", orden="mes", columnas_form=3), text="Datos del PDT 621 (pagos y compensaciones)")
        nb.add(self._renta(nb), text="Impuesto a la Renta anual")
        nb.add(self._itan(nb), text="ITAN")

    def _form(self, parent, campos):
        vars_ = {}
        for i, (k, et) in enumerate(campos):
            ttk.Label(parent, text=et).grid(row=i, column=0, sticky="e", padx=4, pady=3)
            v = tk.StringVar(value="0")
            ttk.Entry(parent, textvariable=v, width=16).grid(row=i, column=1, sticky="w")
            vars_[k] = v
        return vars_

    def _renta(self, nb):
        f = ttk.Frame(nb, padding=10)
        v = self._form(f, [("adiciones", "Adiciones (además de multas 6592)"), ("deducciones", "Deducciones"),
                           ("perdidas", "Pérdidas compensables"), ("participacion", "Participación trabajadores"),
                           ("itan_aplicado", "ITAN aplicado como crédito"),
                           ("saldo_favor_anterior", "Saldo a favor ejercicio anterior")])
        out = tk.Text(f, width=80, height=18, font=("Consolas", 10))
        out.grid(row=0, column=2, rowspan=10, padx=12)

        def calcular():
            try:
                args = {k: float(x.get().replace(",", "") or 0) for k, x in v.items()}
            except ValueError:
                messagebox.showerror(APP_NAME, "Importes inválidos.", parent=self)
                return
            d = tributos.renta_anual(self.con, **args)
            emp = db.empresa(self.con)
            out.delete("1.0", "end")
            lineas = [f"Régimen: {emp['regimen']}",
                      f"Utilidad contable antes de impuestos  {d.utilidad_contable:>14,.2f}",
                      f"(-) Participación trabajadores        {d.participacion_trabajadores:>14,.2f}",
                      f"(+) Adiciones                         {d.adiciones:>14,.2f}",
                      f"(-) Deducciones                       {d.deducciones:>14,.2f}",
                      f"Renta neta                            {d.renta_neta:>14,.2f}",
                      f"(-) Pérdidas compensables             {d.perdidas_compensables:>14,.2f}",
                      f"Renta imponible                       {d.renta_imponible:>14,.2f}", ""]
            for base, tasa in d.detalle_tramos:
                lineas.append(f"   {base:>14,.2f} x {tasa * 100:5.1f} %     = {base * tasa:>14,.2f}")
            lineas += [f"Impuesto resultante                   {d.impuesto:>14,.0f}",
                       f"(-) Pagos a cuenta                    {d.pagos_a_cuenta:>14,.0f}",
                       f"(-) ITAN                              {d.itan_aplicado:>14,.0f}",
                       f"(-) Saldo a favor anterior            {d.saldo_favor_anterior:>14,.0f}",
                       ("IMPUESTO POR REGULARIZAR" if d.resultado > 0 else "SALDO A FAVOR") +
                       f"            {abs(d.resultado):>14,.0f}"]
            out.insert("1.0", "\n".join(lineas))

        ttk.Button(f, text="Calcular", command=calcular).grid(row=7, column=1, sticky="w", pady=8)
        return f

    def _itan(self, nb):
        f = ttk.Frame(nb, padding=10)
        v = self._form(f, [("activo", "Activo neto al 31/12 del año anterior"),
                           ("deducciones", "Deducciones (depreciación, acciones, etc.)")])
        out = tk.Text(f, width=60, height=16, font=("Consolas", 10))
        out.grid(row=0, column=2, rowspan=8, padx=12)

        def calcular():
            r = tributos.calcular_itan(self.con, float(v["activo"].get().replace(",", "") or 0),
                                       float(v["deducciones"].get().replace(",", "") or 0))
            out.delete("1.0", "end")
            txt = [f"Base imponible        {r['base']:>14,.2f}", f"Exceso de S/ 1 000 000 {r['exceso']:>13,.2f}",
                   f"ITAN (0.4 %)          {r['itan']:>14,.0f}", "", "Cuotas (pago fraccionado):"]
            txt += [f"  {n}. {mes:<10} {monto:>12,.2f}" for n, mes, monto in r["cuotas"]]
            out.insert("1.0", "\n".join(txt))

        ttk.Button(f, text="Calcular", command=calcular).grid(row=2, column=1, sticky="w", pady=8)
        return f


# ===================================================================== usuarios
class Usuarios(ttk.Frame):
    def __init__(self, parent, con):
        super().__init__(parent, padding=6)
        self.con = con
        self.g = Grilla(self, [("usuario", "Usuario"), ("rol", "Rol"), ("activo", "Activo")], alto=12)
        self.g.pack(fill="both", expand=True)
        b = ttk.Frame(self)
        b.pack(fill="x", pady=4)
        ttk.Button(b, text="Nuevo usuario", command=self.nuevo).pack(side="left", padx=2)
        ttk.Button(b, text="Cambiar contraseña", command=self.clave).pack(side="left", padx=2)
        ttk.Button(b, text="Activar / desactivar", command=self.toggle).pack(side="left", padx=2)
        self.refrescar()

    def refrescar(self):
        self.g.cargar([dict(r) for r in self.con.execute("SELECT id, usuario, rol, activo FROM usuarios")], "id")

    def nuevo(self):
        u = simpledialog.askstring(APP_NAME, "Usuario:", parent=self)
        if not u:
            return
        p = simpledialog.askstring(APP_NAME, "Contraseña (6+ caracteres):", show="*", parent=self)
        if not p or len(p) < 6:
            return
        rol = "ADMIN" if messagebox.askyesno(APP_NAME, "¿Es administrador?", parent=self) else "CONTADOR"
        h, s = hash_password(p)
        try:
            self.con.execute("INSERT INTO usuarios(usuario, hash, salt, rol) VALUES (?,?,?,?)", (u, h, s, rol))
            self.con.commit()
        except sqlite3.IntegrityError:
            messagebox.showerror(APP_NAME, "Ese usuario ya existe.", parent=self)
        self.refrescar()

    def clave(self):
        iid = self.g.seleccion()
        if not iid:
            return
        p = simpledialog.askstring(APP_NAME, "Nueva contraseña (6+ caracteres):", show="*", parent=self)
        if p and len(p) >= 6:
            h, s = hash_password(p)
            self.con.execute("UPDATE usuarios SET hash=?, salt=? WHERE id=?", (h, s, iid))
            self.con.commit()
            messagebox.showinfo(APP_NAME, "Contraseña actualizada.", parent=self)

    def toggle(self):
        iid = self.g.seleccion()
        if iid:
            self.con.execute("UPDATE usuarios SET activo=1-activo WHERE id=?", (iid,))
            self.con.commit()
            self.refrescar()


def main():
    app = Inicio()
    app.mainloop()
