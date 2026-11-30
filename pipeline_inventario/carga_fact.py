"""Acceso a la base Gold: conexión, lectura de dimensiones conformadas y carga transaccional."""

import os
import logging
import pandas as pd
from sqlalchemy import create_engine, text

from .config import DB_PATH, TABLA_DESTINO
from .validaciones import validar_carga_sqlite


def conectar_gold(db_path=DB_PATH):
    if not os.path.exists(db_path):
        logging.error(
            f"No existe la base Gold en '{db_path}'. "
            "Ejecute primero pipeline_ventas y pipeline_compras_proveedor."
        )
        raise FileNotFoundError(db_path)
    return create_engine(f"sqlite:///{db_path}")


def leer_dimensiones_conformadas(engine):
    """Lee las dimensiones conformadas desde Gold (producto, bodega, sucursal y tiempo)."""
    logging.info("Consultando dimensiones conformadas desde Gold para inventario...")
    return {
        'dim_producto': pd.read_sql(
            "SELECT sk_producto, sku_homologado, precio_unitario FROM dim_producto", con=engine
        ),
        'dim_bodega': pd.read_sql(
            "SELECT sk_bodega, id_bodega_origen FROM dim_bodega", con=engine
        ),
        'dim_sucursal': pd.read_sql(
            "SELECT sk_sucursal, id_sucursal FROM dim_sucursal", con=engine
        ),
        'dim_tiempo': pd.read_sql("SELECT * FROM dim_tiempo", con=engine),
    }


def cargar_gold_inventario(dim_estado_stock, dim_tiempo, fact_inventario, engine):
    """Persiste dim_estado_stock, dim_tiempo conformada y fact_inventario + índices en SQLite."""
    try:
        logging.info("Cargando tablas de inventario a SQLite...")
        with engine.begin() as conn:
            dim_estado_stock.to_sql('dim_estado_stock', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_estado_stock' cargada.")

            dim_tiempo.to_sql('dim_tiempo', con=conn, if_exists='replace', index=False)
            logging.info("[OK] Tabla 'dim_tiempo' conformada actualizada.")

            fact_inventario.to_sql(TABLA_DESTINO, con=conn, if_exists='replace', index=False)
            logging.info(f"[OK] Tabla '{TABLA_DESTINO}' cargada ({len(fact_inventario)} snapshots).")

            for ddl in (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_fact_inv_grano ON fact_inventario (sk_tiempo, sk_producto, sk_bodega)",
                "CREATE INDEX IF NOT EXISTS idx_fact_inv_tiempo ON fact_inventario (sk_tiempo)",
                "CREATE INDEX IF NOT EXISTS idx_fact_inv_producto ON fact_inventario (sk_producto)",
                "CREATE INDEX IF NOT EXISTS idx_fact_inv_bodega ON fact_inventario (sk_bodega)",
                "CREATE INDEX IF NOT EXISTS idx_fact_inv_sucursal ON fact_inventario (sk_sucursal)",
                "CREATE INDEX IF NOT EXISTS idx_fact_inv_estado ON fact_inventario (sk_estado_stock)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_estado_stock_codigo ON dim_estado_stock (codigo_estado)",
            ):
                conn.execute(text(ddl))
            logging.info("[OK] Índices analíticos de inventario creados en SQLite.")

        validar_carga_sqlite(engine, {
            'dim_estado_stock': len(dim_estado_stock),
            'dim_tiempo': len(dim_tiempo),
            TABLA_DESTINO: len(fact_inventario),
        })
    except Exception as e:
        logging.error(f"Error durante la carga de inventario a SQLite: {str(e)}")
        raise e
