"""Bronze -> Silver -> Gold (dim_estado_stock y fact_inventario - Snapshot Periódico).

Uso, desde la raíz del proyecto:
    python -m pipeline_inventario
"""

import logging

from .config import configurar_logging
from .limpieza import ejecutar_limpieza_inventario
from .dimensiones import construir_dim_estado_stock, actualizar_dim_tiempo
from .transformaciones import construir_fact_inventario
from .validaciones import (
    validar_dimensiones_conformadas,
    validar_silver_inventario,
    validar_dimensiones_inventario,
    validar_fact_inventario,
)
from .carga_fact import (
    conectar_gold,
    leer_dimensiones_conformadas,
    cargar_gold_inventario,
)


def main():
    configurar_logging()
    logging.info("==================================================")
    logging.info("INICIANDO PROCESO ETL - INVENTARIO POR BODEGA")
    logging.info("==================================================")

    engine = conectar_gold()
    validar_dimensiones_conformadas(engine)

    # 1. Limpieza Bronze -> Silver y validación Silver
    df_inv = ejecutar_limpieza_inventario()
    validar_silver_inventario(df_inv)

    # 2. Construcción de dim_estado_stock y actualización de dim_tiempo conformada
    dims_conformadas = leer_dimensiones_conformadas(engine)
    dim_estado_stock = construir_dim_estado_stock(engine)
    dim_tiempo = actualizar_dim_tiempo(df_inv, engine)
    dims_conformadas['dim_tiempo'] = dim_tiempo

    validar_dimensiones_inventario(dim_estado_stock, dims_conformadas)

    # 3. Construcción y validación de fact_inventario (Snapshot Periódico)
    dims_todas = {
        **dims_conformadas,
        'dim_estado_stock': dim_estado_stock,
    }
    fact_inventario = construir_fact_inventario(df_inv, dims_todas)
    validar_fact_inventario(fact_inventario, df_inv, dims_todas)

    # 4. Carga transaccional a Gold + índices + validación post-carga
    cargar_gold_inventario(dim_estado_stock, dim_tiempo, fact_inventario, engine)

    logging.info("==================================================")
    logging.info("PROCESO ETL INVENTARIO FINALIZADO EXITOSAMENTE")
    logging.info("==================================================")


if __name__ == "__main__":
    main()
