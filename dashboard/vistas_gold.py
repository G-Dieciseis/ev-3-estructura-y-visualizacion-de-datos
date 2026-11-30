"""Crea o actualiza las vistas SQL analíticas en dataretail360_gold.db para los dashboards.

Uso desde la raíz del proyecto:
    python -m dashboard.vistas_gold
"""

import os
import sqlite3
import logging

DASHBOARD_DIR = os.path.dirname(os.path.abspath(__file__))
PROYECTO_DIR = os.path.abspath(os.path.join(DASHBOARD_DIR, '..'))
DB_PATH = os.path.join(PROYECTO_DIR, 'data', 'capa_gold', 'dataretail360_gold.db')
SQL_VISTAS_PATH = os.path.join(DASHBOARD_DIR, 'sql', 'vistas_dashboard.sql')

TABLAS_REQUERIDAS = [
    'fact_ventas',
    'fact_devoluciones',
    'fact_compras_proveedor',
    'fact_inventario',
    'dim_cliente',
    'dim_producto',
    'dim_sucursal',
    'dim_canal',
    'dim_estado_transaccion',
    'dim_tiempo',
    'dim_proveedor',
    'dim_bodega',
    'dim_estado_orden',
    'dim_estado_stock',
]

VISTAS_ESPERADAS = [
    'vw_dashboard_ventas',
    'vw_dashboard_compras_proveedor',
    'vw_dashboard_margen_producto',
    'vw_dashboard_devoluciones',
    'vw_dashboard_devoluciones_mensual',
    'vw_dashboard_scd_resumen',
    'vw_dashboard_scd_historial',
    'vw_dashboard_inventario',
    'vw_dashboard_inventario_mensual',
    'vw_dashboard_cobertura_producto',
]


def crear_vistas_dashboard(db_path=DB_PATH, sql_path=SQL_VISTAS_PATH):
    """Aplica vistas_dashboard.sql sobre la base Gold SQLite de forma idempotente."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(
            f"No existe la base Gold en '{db_path}'. Ejecute primero 'python ejecutar_pipeline.py'."
        )

    with open(sql_path, encoding='utf-8') as f:
        script_sql = f.read()

    with sqlite3.connect(db_path) as con:
        tablas = {
            r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        faltantes = [t for t in TABLAS_REQUERIDAS if t not in tablas]
        if faltantes:
            raise RuntimeError(
                f"Faltan tablas en Gold para crear las vistas del dashboard: {faltantes}. "
                "Ejecute primero pipeline_ventas, pipeline_devoluciones y pipeline_compras_proveedor."
            )

        con.executescript(script_sql)
        vistas = {
            r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()
        }
        vistas_faltantes = [v for v in VISTAS_ESPERADAS if v not in vistas]
        if vistas_faltantes:
            raise RuntimeError(f"No se pudieron crear las vistas: {vistas_faltantes}")

    logging.info(f"[OK] Vistas analíticas creadas/actualizadas en '{db_path}': {VISTAS_ESPERADAS}")
    return VISTAS_ESPERADAS


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - [%(levelname)s] - %(message)s')
    vistas = crear_vistas_dashboard()
    print(f"[OK] Vistas analíticas listas en Gold: {', '.join(vistas)}")


if __name__ == '__main__':
    main()
