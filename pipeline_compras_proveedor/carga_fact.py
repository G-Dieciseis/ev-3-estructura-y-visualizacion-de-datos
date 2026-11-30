"""Acceso a la base Gold: conexión, lectura de dimensiones conformadas y carga transaccional."""

import os
import logging
import pandas as pd
from sqlalchemy import create_engine, inspect, text

from .config import DB_PATH, TABLA_DESTINO
from .validaciones import validar_carga_sqlite


def conectar_gold(db_path=DB_PATH):
    if not os.path.exists(db_path):
        logging.error(f"No existe la base Gold en '{db_path}'. Ejecute primero pipeline_ventas/02_carga.py.")
        raise FileNotFoundError(db_path)
    return create_engine(f"sqlite:///{db_path}")


def leer_dimensiones_conformadas(engine):
    """Lee las dimensiones conformadas existentes en Gold (producto, sucursal y tiempo)."""
    logging.info("Consultando dimensiones conformadas desde Gold...")
    return {
        'dim_producto': pd.read_sql("SELECT sk_producto, sku_homologado FROM dim_producto", con=engine),
        'dim_sucursal': pd.read_sql("SELECT sk_sucursal, id_sucursal FROM dim_sucursal", con=engine),
        'dim_tiempo': pd.read_sql("SELECT * FROM dim_tiempo", con=engine),
    }


def leer_fact_previa(engine):
    """Lee id_orden_compra y sk_proveedor de fact_compras_proveedor si ya existe (para SCD2)."""
    if TABLA_DESTINO not in set(inspect(engine).get_table_names()):
        return None
    cols = set(pd.read_sql(f"SELECT * FROM {TABLA_DESTINO} LIMIT 0", con=engine).columns)
    if not {'id_orden_compra', 'sk_proveedor'} <= cols:
        return None
    return pd.read_sql(f"SELECT id_orden_compra, sk_proveedor FROM {TABLA_DESTINO}", con=engine)


def cargar_gold_compras(dim_proveedor, dim_bodega, dim_estado_orden, dim_tiempo, fact_compras, engine):
    """Persiste dim_proveedor, dim_bodega, dim_estado_orden, dim_tiempo y fact_compras_proveedor + índices."""
    try:
        logging.info("Cargando tablas de compras a proveedores a SQLite...")
        with engine.begin() as conn:
            dim_proveedor.to_sql('dim_proveedor', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_proveedor' (SCD Tipo 2) cargada.")

            dim_bodega.to_sql('dim_bodega', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_bodega' (SCD Tipo 1) cargada.")

            dim_estado_orden.to_sql('dim_estado_orden', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_estado_orden' cargada.")

            dim_tiempo.to_sql('dim_tiempo', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_tiempo' conformada actualizada.")

            fact_compras.to_sql(TABLA_DESTINO, con=conn, if_exists='replace', index=False)
            logging.info(f"[OK] Tabla '{TABLA_DESTINO}' cargada ({len(fact_compras)} registros).")

            for ddl in (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_fact_compras_oc ON fact_compras_proveedor (id_orden_compra)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_proveedor ON fact_compras_proveedor (sk_proveedor)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_bodega ON fact_compras_proveedor (sk_bodega)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_producto ON fact_compras_proveedor (sk_producto)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_sucursal ON fact_compras_proveedor (sk_sucursal)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_estado ON fact_compras_proveedor (sk_estado_orden)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_tiempo_ped ON fact_compras_proveedor (sk_tiempo_pedido)",
                "CREATE INDEX IF NOT EXISTS idx_fact_compras_tiempo_rec ON fact_compras_proveedor (sk_tiempo_recepcion)",
                "CREATE INDEX IF NOT EXISTS idx_dim_proveedor_origen_actual ON dim_proveedor (id_proveedor_origen, es_actual)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_bodega_origen ON dim_bodega (id_bodega_origen)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_estado_orden_codigo ON dim_estado_orden (codigo_estado)",
            ):
                conn.execute(text(ddl))
            logging.info("[OK] Índices analíticos de compras creados en SQLite.")

        validar_carga_sqlite(engine, {
            'dim_proveedor': len(dim_proveedor),
            'dim_bodega': len(dim_bodega),
            'dim_estado_orden': len(dim_estado_orden),
            'dim_tiempo': len(dim_tiempo),
            TABLA_DESTINO: len(fact_compras),
        })
    except Exception as e:
        logging.error(f"Error durante la carga de compras a SQLite: {str(e)}")
        raise e
