"""Lectura de ventas (Capa Silver) e identificación de devoluciones."""

import os
import logging
import pandas as pd

from .config import SILVER_DIR


def leer_ventas_silver(silver_dir=SILVER_DIR):
    try:
        df_ventas = pd.read_csv(os.path.join(silver_dir, 'ventas_silver.csv'))
        logging.info(f"Cargado 'ventas_silver.csv' ({len(df_ventas)} registros).")
        return df_ventas
    except Exception as e:
        logging.error(f"Error al leer 'ventas_silver.csv': {str(e)}")
        raise e


def identificar_devoluciones(df_ventas):
    """Criterio aprobado: devolución = monto ORIGINAL negativo ('monto_total' conserva el signo).

    Se excluyen montos cero (error de registro) y anulaciones con monto positivo.
    No se usa 'monto_total_limpio' para filtrar porque ya está en valor absoluto.
    """
    df_dev = df_ventas[df_ventas['monto_total'] < 0].copy()
    logging.info(f"DEVOLUCIONES: {len(df_dev)} transacciones con monto original negativo identificadas.")
    return df_dev
