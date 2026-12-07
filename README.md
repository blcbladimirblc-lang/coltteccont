# COLTTECCONT 3.1 — Sistema contable y tributario (Perú)

Aplicación de escritorio que reemplaza el libro Excel **"Sistema Contex 2026 2.2"**.
Python 3.11+ · Tkinter · SQLite · openpyxl. Se empaqueta como un único `COLTTECCONT.exe`.

## Generar el ejecutable (Windows)

1. Instale Python 3.11 o superior desde https://www.python.org (marque "tcl/tk and IDLE" y "Add python.exe to PATH").
2. Haga doble clic en `build_exe.bat`.
3. El ejecutable queda en `dist\COLTTECCONT.exe` (≈ 20 MB). Cópielo a cualquier PC; no necesita Python ni Excel.

Alternativa sin instalar nada: suba la carpeta a un repositorio GitHub; el flujo
`.github/workflows/build-windows.yml` genera el `.exe` y lo deja como artefacto descargable.

Para ejecutar sin compilar: `pip install -r requirements.txt` y luego `python main.py`.

## Primer uso

1. Abra `COLTTECCONT.exe` → **Nueva empresa importando el Excel (.xlsm)** y elija su libro.
   Se leen INDICE, USUARIO, PCGE, RUC, RVPLE, RCPLE y DIARIO (no se ejecuta ninguna macro).
2. Defina el usuario administrador y su contraseña. Los usuarios del Excel se importan con su
   contraseña original: cámbielas en la pestaña **Usuarios**.
3. Revise **Parámetros** (UIT, tasas, límites, detracciones) y **Empresa** (régimen, IGV especial).
4. Cada empresa/ejercicio es un archivo `.ctx`. Use **Archivo > Copia de seguridad** con frecuencia.

## Módulos

| Pestaña | Equivale a | Qué hace |
|---|---|---|
| Ventas / Compras | RVPLE, RCPLE | Calcula base/IGV, detracción, bancarización, detecta duplicados y genera el asiento |
| Libro Diario | DIARIO | Asientos manuales con validación de partida doble |
| Reportes | BC, EEGGPP, BHISTORICO, LIBRO CAJA, PDT | Registros 14.1/8.1, Diario, Mayor, Caja y Bancos, Balance de Comprobación, EE.RR., Situación Financiera, PDT 621; exporta a Excel |
| Tributos | PDT, IR, ITAN | Pagos y compensaciones mensuales, renta anual, ITAN |
| Tesorería | LIBRO CAJA, BANCOS | Cobros, pagos y depósitos de detracción con asiento automático; saldos por documento |
| Activos fijos | RA (7.1) | Depreciación lineal mensual y asiento 68/39 con destino 9x |
| Tipo de cambio | — | T/C diario; se aplica solo a operaciones en US$ |
| Archivo > Exportar PLE | columnas CONCATENATE | TXT 5.1 (Diario) y 5.3 (Plan contable) con nombre `LE…` |
| Archivo > Cerrar ejercicio | — | Crea el archivo del año siguiente con el asiento de apertura |

## Estructura del código

```
main.py                 punto de entrada
coltteccont/calculos.py      fórmulas tributarias puras (IGV, detracción, renta, ITAN)
coltteccont/contabilidad.py  asientos, mayor, balance, estados financieros
coltteccont/tributos.py      PDT 621 mensual y renta anual desde la base
coltteccont/ple.py           exportación TXT PLE
coltteccont/importador.py    lectura del Excel original
coltteccont/parametros.py    valores 2026 por defecto
coltteccont/data/            PCGE (1 779 cuentas) y tablas SUNAT 2 y 10
coltteccont/ui/              interfaz Tkinter
tests/                  pruebas (python -m pytest)
```

## Advertencias

- Verifique cada año la UIT, las tasas de detracción y los cronogramas SIRE en SUNAT; todo es editable en **Parámetros**.
- El TXT PLE sigue el formato 5.1/5.3 que usaba el Excel; valide los archivos con el PLE antes de enviarlos.
- Los registros de ventas y compras se presentan en el SIRE; los reportes 14.1/8.1 sirven para conciliar.
