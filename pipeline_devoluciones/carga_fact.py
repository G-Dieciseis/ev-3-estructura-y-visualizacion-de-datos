"""Acceso a la base Gold: conexión, lectura de dimensiones y creación/población de fact_devoluciones."""

import os
import logging
import pandas as pd
from sqlalchemy import create_engine

from .config import DB_PATH, TABLA_DESTINO


def conectar_gold(db_path=DB_PATH):
    if not os.path.exists(db_path):
        logging.error(f"No existe la base Gold en '{db_path}'. Ejecute primero 02_carga.py.")
        raise FileNotFoundError(db_path)
    return create_engine(f"sqlite:///{db_path}")


def leer_dimensiones(engine):
    """Lee las Surrogate Keys de las dimensiones existentes (solo lectura)."""
    logging.info("Consultando Surrogate Keys desde las dimensiones existentes en Gold...")
    return {
        'dim_cliente': pd.read_sql(
            "SELECT sk_cliente, id_cliente_origen FROM dim_cliente WHERE es_actual = 1", con=engine
        ),
        'dim_producto': pd.read_sql("SELECT sk_producto, sku_homologado FROM dim_producto", con=engine),
        'dim_sucursal': pd.read_sql("SELECT sk_sucursal, id_sucursal FROM dim_sucursal", con=engine),
        'dim_canal': pd.read_sql("SELECT sk_canal, nombre_canal FROM dim_canal", con=engine),
        'dim_estado_transaccion': pd.read_sql(
            "SELECT sk_estado_transaccion, codigo_estado FROM dim_estado_transaccion", con=engine
        ),
        'dim_tiempo': pd.read_sql("SELECT sk_tiempo FROM dim_tiempo", con=engine),
        # SCD Tipo 2: todas las versiones del cliente (vigentes e históricas) para validar llaves,
        # y la sk_cliente que fact_ventas asignó a cada transacción (versión del momento de la venta).
        'dim_cliente_todas': pd.read_sql("SELECT sk_cliente FROM dim_cliente", con=engine),
        'sk_cliente_ventas': pd.read_sql("SELECT id_transaccion, sk_cliente FROM fact_ventas", con=engine),
    }


def cargar_fact_devoluciones(fact_devoluciones, engine, total_esperado):
    """Crea/reemplaza únicamente fact_devoluciones (proceso idempotente) y verifica el conteo."""
    try:
        logging.info(f"Cargando '{TABLA_DESTINO}' a la base de datos SQLite...")

        fact_devoluciones.to_sql(TABLA_DESTINO, con=engine, if_exists='replace', index=False)

        filas_db = pd.read_sql(f"SELECT COUNT(*) AS n FROM {TABLA_DESTINO}", con=engine)['n'].iloc[0]
        if filas_db != total_esperado:
            raise ValueError(f"La tabla quedó con {filas_db} filas; se esperaban {total_esperado}.")

        logging.info(f"[OK] Tabla '{TABLA_DESTINO}' cargada ({filas_db} registros).")

    except Exception as e:
        logging.error(f"Error durante la carga a SQLite: {str(e)}")
        raise e
