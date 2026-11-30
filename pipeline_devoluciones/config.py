"""Rutas, constantes y logging del pipeline de devoluciones."""

import os
import logging

# =============================================================================
# RUTAS (relativas a la raíz del proyecto)
# =============================================================================
PAQUETE_DIR = os.path.dirname(os.path.abspath(__file__))
PROYECTO_DIR = os.path.abspath(os.path.join(PAQUETE_DIR, '..'))
SILVER_DIR = os.path.join(PROYECTO_DIR, 'data', 'capa_silver')
LOG_DIR = os.path.join(PROYECTO_DIR, 'logs')
LOG_FILE = os.path.join(LOG_DIR, 'etl_process.log')
DB_PATH = os.path.join(PROYECTO_DIR, 'data', 'capa_gold', 'dataretail360_gold.db')

# =============================================================================
# CONSTANTES
# =============================================================================
# Valores por defecto para llaves sin coincidencia (mismos que usa 02_carga.py)
SK_DEFAULT = -1
SK_TIEMPO_DEFAULT = 19000101

# Única tabla que este pipeline escribe en la base Gold
TABLA_DESTINO = 'fact_devoluciones'
DIMENSIONES_REQUERIDAS = [
    'dim_cliente', 'dim_producto', 'dim_sucursal', 'dim_canal', 'dim_estado_transaccion', 'dim_tiempo',
]


def configurar_logging():
    """Configura el log compartido del ETL (archivo + consola)."""
    os.makedirs(LOG_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - [%(levelname)s] - %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILE, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
