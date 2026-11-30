"""Demostración para la presentación: modifica los datos de origen (Capa Bronze) y
vuelve a correr TODO el pipeline para que los dashboards se actualicen solos.

Cambios que aplica (todos sobre data/capa_bronze/, como si llegaran desde los sistemas de origen):
  SCD Tipo 1 · dim_producto : PROD-012 'Cargador Rápido' recibe categoría 'Accesorios' (antes vacía)
                              y su precio cambia a $49.990.
  SCD Tipo 1 · dim_bodega   : BOD-02 cambia de responsable.
  SCD Tipo 2 · dim_cliente  : CLI-0055 cambia su email (tiene una devolución histórica).
  SCD Tipo 2 · dim_proveedor: PROV-001 cambia su condición de pago de 90 a 30 días.
  Hechos nuevos             : CLI-0055 compra (TRX-900001) y devuelve (TRX-900002) en diciembre 2025.

Uso, desde la raíz del proyecto (con el pipeline ya ejecutado al menos una vez):
    python demo_cambios_scd.py            # aplica los cambios y corre ejecutar_pipeline.py
    python demo_cambios_scd.py --solo-datos   # solo modifica Bronze (luego: python ejecutar_pipeline.py)

Para volver al estado original:
    python ejecutar_pipeline.py --regenerar
(Nota: las versiones históricas SCD2 quedan en Gold; para partir 100% limpio borre
 data/capa_gold/dataretail360_gold.db antes de regenerar, como en el PASO 0 del README.)
"""

import os
import sys
import subprocess

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BRONZE = os.path.join(BASE_DIR, 'data', 'capa_bronze')


def _leer_csv(nombre):
    return pd.read_csv(os.path.join(BRONZE, nombre), dtype=str, keep_default_na=False)


def _escribir_csv(df, nombre):
    df.to_csv(os.path.join(BRONZE, nombre), index=False, encoding='utf-8-sig')


def aplicar_cambios():
    # --- SCD1: producto ---
    ruta_xlsx = os.path.join(BRONZE, 'productos_catalogo.xlsx')
    prod = pd.read_excel(ruta_xlsx)
    m = prod['sku_sistema_tienda'].astype(str).str.contains('012') | prod['sku_sistema_web'].astype(str).str.contains('012')
    prod.loc[m, 'categoria'] = 'Accesorios'
    prod.loc[m, 'precio_unitario'] = 49990
    prod.to_excel(ruta_xlsx, index=False)
    print(f"SCD1 dim_producto : {int(m.sum())} fila(s) de PROD-012 -> categoría 'Accesorios', precio $49.990")

    # --- SCD1: bodega ---
    bod = _leer_csv('bodegas_operaciones.csv')
    m = bod['id_bodega_origen'].str.strip().str.upper() == 'BOD-02'
    bod.loc[m, 'responsable'] = 'Ignacio Fuentes'
    _escribir_csv(bod, 'bodegas_operaciones.csv')
    print(f"SCD1 dim_bodega   : {int(m.sum())} fila(s) de BOD-02 -> responsable 'Ignacio Fuentes'")

    # --- SCD2: cliente ---
    cli = _leer_csv('clientes_marketing.csv')
    m = cli['id_cliente_mkt'] == 'CLI-0055'
    cli.loc[m, 'email'] = 'juan.gonzalez.nuevo@dataretail360.cl'
    _escribir_csv(cli, 'clientes_marketing.csv')
    print(f"SCD2 dim_cliente  : {int(m.sum())} fila(s) de CLI-0055 -> nuevo email")

    # --- SCD2: proveedor ---
    prov = _leer_csv('proveedores_compras.csv')
    m = prov['id_proveedor_origen'] == 'PROV-001'
    prov.loc[m, 'condicion_pago'] = '30 días'
    _escribir_csv(prov, 'proveedores_compras.csv')
    print(f"SCD2 dim_proveedor: {int(m.sum())} fila(s) de PROV-001 -> condición de pago '30 días'")

    # --- Hechos nuevos: una venta y una devolución del cliente modificado ---
    ven = _leer_csv('ventas_comercial.csv')
    nuevas = pd.DataFrame([
        {'id_transaccion': 'TRX-900001', 'fecha_venta': '2025-12-20 11:00:00', 'id_cliente': 'CLI-0055',
         'sku_producto': 'PROD-001', 'canal_venta': 'E-Commerce', 'id_sucursal': '', 'cantidad': '1',
         'monto_total': '434000', 'estado_transaccion': 'COMPLETADA'},
        {'id_transaccion': 'TRX-900002', 'fecha_venta': '2025-12-22 16:30:00', 'id_cliente': 'CLI-0055',
         'sku_producto': 'PROD-012', 'canal_venta': 'E-Commerce', 'id_sucursal': '', 'cantidad': '2',
         'monto_total': '-1200000', 'estado_transaccion': 'COMPLETADA'},
    ])
    ven = ven[~ven['id_transaccion'].isin(nuevas['id_transaccion'])]
    _escribir_csv(pd.concat([ven, nuevas], ignore_index=True), 'ventas_comercial.csv')
    print("Hechos nuevos     : TRX-900001 (venta) y TRX-900002 (devolución de $1.200.000) de CLI-0055")


def main():
    faltan = [f for f in ('productos_catalogo.xlsx', 'bodegas_operaciones.csv', 'clientes_marketing.csv',
                          'proveedores_compras.csv', 'ventas_comercial.csv')
              if not os.path.isfile(os.path.join(BRONZE, f))]
    if faltan:
        sys.exit(f"Faltan archivos en Bronze {faltan}. Ejecute primero: python ejecutar_pipeline.py")

    aplicar_cambios()
    if '--solo-datos' in sys.argv[1:]:
        print("\nDatos modificados. Ahora ejecute: python ejecutar_pipeline.py")
        return

    print("\nRe-ejecutando el pipeline completo (sin regenerar Bronze)...")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    res = subprocess.run([sys.executable, os.path.join(BASE_DIR, 'ejecutar_pipeline.py')], cwd=BASE_DIR, env=env)
    if res.returncode == 0:
        print("\n[OK] Abra dashboard/salida/dashboard_control_scd.html y dashboard_kpi_devoluciones.html para ver los cambios.")
    sys.exit(res.returncode)


if __name__ == '__main__':
    main()
