"""Rutas, constantes y logging del pipeline de inventario (Snapshot Periódico)."""

import os
import logging

# =============================================================================
# RUTAS (relativas a la raíz del proyecto)
# =============================================================================
PAQUETE_DIR = os.path.dirname(os.path.abspath(__file__))
PROYECTO_DIR = os.path.abspath(os.path.join(PAQUETE_DIR, '..'))
BRONZE_DIR = os.path.join(PROYECTO_DIR, 'data', 'capa_bronze')
SILVER_DIR = os.path.join(PROYECTO_DIR, 'data', 'capa_silver')
LOG_DIR = os.path.join(PROYECTO_DIR, 'logs')
LOG_FILE = os.path.join(LOG_DIR, 'etl_process.log')
DB_PATH = os.path.join(PROYECTO_DIR, 'data', 'capa_gold', 'dataretail360_gold.db')

# =============================================================================
# CONSTANTES
# =============================================================================
SK_DEFAULT = -1
SK_TIEMPO_DEFAULT = 19000101

TABLA_DESTINO = 'fact_inventario'
DIMENSIONES_CONFORMADAS = ['dim_producto', 'dim_sucursal', 'dim_bodega', 'dim_tiempo']

FORMATOS_FECHA = ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d']

NIVEL_REORDEN_DEFAULT = 4
FACTOR_STOCK_MAXIMO = 3

BODEGA_A_SUCURSAL_DEFAULT = {
    'BOD-01': 101,
    'BOD-02': 102,
    'BOD-03': 103,
    'BOD-04': 104,
    'BOD-05': 105,
}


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
