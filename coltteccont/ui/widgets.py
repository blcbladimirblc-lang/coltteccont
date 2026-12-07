"""Componentes Tkinter reutilizables: formulario + grilla (CRUD) sobre una tabla SQLite."""
import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime
from tkinter import messagebox, ttk


@dataclass
class Campo:
    clave: str
    etiqueta: str
    tipo: str = "text"          # text | num | int | date | combo | readonly
    opciones: list = field(default_factory=list)
    ancho: int = 14
    en_lista: bool = True
    defecto: object = ""


def iso_a_pe(iso: str) -> str:
    if not iso:
        return ""
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso


def pe_a_iso(txt: str) -> str:
    txt = (txt or "").strip()
    if not txt:
        return ""
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(txt, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"Fecha inválida: {txt} (use DD/MM/AAAA)")


def _decimales(v: float, miles: bool) -> str:
    """2 decimales para importes; más decimales para tasas como 0.004 o 0.295."""
    if v == round(v, 2):
        return f"{v:,.2f}" if miles else f"{v:.2f}"
    return (f"{v:,.6f}" if miles else f"{v:.6f}").rstrip("0")


def fmt_num(v) -> str:
    if isinstance(v, float):
        return _decimales(v, True)
    return "" if v is None else str(v)


class Grilla(ttk.Frame):
    """Treeview con scroll y columnas configurables."""

    def __init__(self, parent, columnas: list[tuple[str, str]], alto=12):
        super().__init__(parent)
        self.columnas = columnas
        self.tree = ttk.Treeview(self, columns=[c for c, _ in columnas], show="headings", height=alto)
        for c, enc in columnas:
            self.tree.heading(c, text=enc)
            largo = c in ("nombre", "glosa", "concepto", "descripcion")
            ancho = 300 if largo else 220 if c == "clave" else max(85, min(200, len(enc) * 10))
            self.tree.column(c, width=ancho, minwidth=40, anchor="w", stretch=largo)
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.tag_configure("negrita", font=("Segoe UI", 9, "bold"))

    def cargar(self, filas: list[dict], iid_clave: str | None = None):
        self.tree.delete(*self.tree.get_children())
        for i, f in enumerate(filas):
            vals = [fmt_num(f.get(c, "")) for c, _ in self.columnas]
            iid = str(f[iid_clave]) if iid_clave and f.get(iid_clave) is not None else f"r{i}"
            self.tree.insert("", "end", iid=iid, values=vals, tags=("negrita",) if f.get("_negrita") else ())

    def seleccion(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None


class Crud(ttk.Frame):
    """Lista + formulario para una tabla con PK 'id' (o pk indicada)."""

    def __init__(self, parent, con, tabla: str, campos: list[Campo], pk: str = "id",
                 filtro_mes: bool = False, orden: str = "", antes_guardar=None, despues_guardar=None,
                 antes_eliminar=None, botones_extra: list[tuple[str, callable]] | None = None, columnas_form=4,
                 alcance: tuple[str, list] | None = None):
        super().__init__(parent, padding=6)
        self.con, self.tabla, self.campos, self.pk = con, tabla, campos, pk
        self.antes_guardar, self.despues_guardar, self.antes_eliminar = antes_guardar, despues_guardar, antes_eliminar
        self.orden = orden or pk
        # alcance: condición fija adicional, p. ej. ("anio=?", [2026])
        self.alc_sql, self.alc_args = alcance if alcance else ("1=1", [])
        self.actual = None
        self.vars: dict[str, tk.Variable] = {}

        barra = ttk.Frame(self)
        barra.pack(fill="x")
        self.mes_var = tk.StringVar(value="Todos")
        if filtro_mes:
            ttk.Label(barra, text="Mes:").pack(side="left")
            cb = ttk.Combobox(barra, textvariable=self.mes_var, width=8, state="readonly",
                              values=["Todos"] + [str(i) for i in range(1, 13)])
            cb.pack(side="left", padx=4)
            cb.bind("<<ComboboxSelected>>", lambda e: self.refrescar())
        ttk.Label(barra, text="Buscar:").pack(side="left", padx=(10, 0))
        self.buscar_var = tk.StringVar()
        e = ttk.Entry(barra, textvariable=self.buscar_var, width=30)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.refrescar())
        ttk.Button(barra, text="Filtrar", command=self.refrescar).pack(side="left")
        self.filtro_mes = filtro_mes

        cols = [(c.clave, c.etiqueta) for c in campos if c.en_lista]
        self.grilla = Grilla(self, cols, alto=12)
        self.grilla.pack(fill="both", expand=True, pady=4)
        self.grilla.tree.bind("<<TreeviewSelect>>", self._al_seleccionar)

        form = ttk.LabelFrame(self, text="Detalle", padding=6)
        form.pack(fill="x")
        for i, c in enumerate(campos):
            r, col = divmod(i, columnas_form)
            ttk.Label(form, text=c.etiqueta).grid(row=r, column=col * 2, sticky="e", padx=3, pady=2)
            var = tk.StringVar(value=str(c.defecto))
            self.vars[c.clave] = var
            if c.tipo == "combo":
                w = ttk.Combobox(form, textvariable=var, values=c.opciones, width=c.ancho)
            else:
                w = ttk.Entry(form, textvariable=var, width=c.ancho,
                              state="readonly" if c.tipo == "readonly" else "normal")
            w.grid(row=r, column=col * 2 + 1, sticky="w", padx=3, pady=2)

        bot = ttk.Frame(self)
        bot.pack(fill="x", pady=4)
        ttk.Button(bot, text="Nuevo", command=self.nuevo).pack(side="left", padx=2)
        ttk.Button(bot, text="Guardar", command=self.guardar).pack(side="left", padx=2)
        ttk.Button(bot, text="Eliminar", command=self.eliminar).pack(side="left", padx=2)
        for txt, fn in botones_extra or []:
            ttk.Button(bot, text=txt, command=fn).pack(side="left", padx=2)
        self.estado = ttk.Label(bot, text="", foreground="#555")
        self.estado.pack(side="right")
        self.refrescar()

    # ------------------------------------------------------------- datos
    def leer_form(self) -> dict:
        d = {}
        for c in self.campos:
            v = self.vars[c.clave].get().strip()
            if c.tipo == "num":
                v = float(v.replace(",", "") or 0)
            elif c.tipo == "int":
                v = int(float(v or 0))
            elif c.tipo == "date":
                v = pe_a_iso(v)
            d[c.clave] = v
        if self.actual is not None:
            d[self.pk] = self.actual
        return d

    def poner_form(self, d: dict):
        for c in self.campos:
            v = d.get(c.clave, c.defecto)
            if c.tipo == "date":
                v = iso_a_pe(v or "")
            elif c.tipo == "num":
                v = "" if v in ("", None) and c.clave == "tasa_igv" else _decimales(float(v or 0), False)
            self.vars[c.clave].set("" if v is None else str(v))

    def refrescar(self):
        where, args = [self.alc_sql], list(self.alc_args)
        if self.filtro_mes and self.mes_var.get() not in ("", "Todos"):
            where.append("mes=?")
            args.append(int(self.mes_var.get()))
        q = self.buscar_var.get().strip()
        if q:
            textos = [c.clave for c in self.campos if c.tipo in ("text", "combo")]
            if textos:
                where.append("(" + " OR ".join(f"CAST({t} AS TEXT) LIKE ?" for t in textos) + ")")
                args += [f"%{q}%"] * len(textos)
        sql = f"SELECT * FROM {self.tabla}" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {self.orden}"
        filas = []
        for r in self.con.execute(sql, args):
            f = dict(r)
            for c in self.campos:
                if c.tipo == "date":
                    f[c.clave] = iso_a_pe(f.get(c.clave) or "")
            filas.append(f)
        self.grilla.cargar(filas, self.pk)
        self.estado.config(text=f"{len(filas)} registros")

    def _al_seleccionar(self, _e=None):
        iid = self.grilla.seleccion()
        if not iid:
            return
        r = self._uno(iid)
        if r:
            self.actual = r[self.pk]
            self.poner_form(dict(r))

    def _uno(self, clave):
        return self.con.execute(f"SELECT * FROM {self.tabla} WHERE {self.pk}=? AND {self.alc_sql}",
                                [clave] + self.alc_args).fetchone()

    def nuevo(self):
        self.actual = None
        self.poner_form({c.clave: c.defecto for c in self.campos})

    def guardar(self):
        try:
            d = self.leer_form()
            if self.antes_guardar:
                d = self.antes_guardar(d)
                if d is None:
                    return
            datos = {k: v for k, v in d.items() if k != self.pk or self.pk != "id"}
            if self.actual is not None:
                sets = ", ".join(f"{k}=?" for k in datos if k != self.pk)
                self.con.execute(f"UPDATE {self.tabla} SET {sets} WHERE {self.pk}=? AND {self.alc_sql}",
                                 [v for k, v in datos.items() if k != self.pk] + [self.actual] + self.alc_args)
                rid = self.actual
            else:
                cols = ", ".join(datos)
                cur = self.con.execute(f"INSERT INTO {self.tabla}({cols}) VALUES ({', '.join('?' * len(datos))})",
                                       list(datos.values()))
                rid = d.get(self.pk) if self.pk != "id" else cur.lastrowid
            if self.despues_guardar:
                self.despues_guardar(rid, d)
            self.con.commit()
            self.actual = rid
            self.refrescar()
            r = self._uno(rid)
            if r:
                self.poner_form(dict(r))
            self.estado.config(text="Guardado")
        except Exception as e:  # noqa: BLE001 - se muestra al usuario
            self.con.rollback()
            messagebox.showerror("COLTTECCONT", str(e), parent=self)

    def eliminar(self):
        if self.actual is None:
            return
        if not messagebox.askyesno("COLTTECCONT", "¿Eliminar el registro seleccionado?", parent=self):
            return
        try:
            if self.antes_eliminar:
                self.antes_eliminar(self.actual)
            self.con.execute(f"DELETE FROM {self.tabla} WHERE {self.pk}=? AND {self.alc_sql}",
                             [self.actual] + self.alc_args)
            self.con.commit()
            self.nuevo()
            self.refrescar()
        except Exception as e:  # noqa: BLE001
            self.con.rollback()
            messagebox.showerror("COLTTECCONT", str(e), parent=self)
