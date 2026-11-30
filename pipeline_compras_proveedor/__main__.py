"""Bronze -> Silver -> Gold (dim_proveedor SCD2, dim_bodega SCD1 y fact_compras_proveedor).

Uso, desde la raíz del proyecto:
    python -m pipeline_compras_proveedor
"""

import logging

from .config import configurar_logging
from .limpieza import ejecutar_limpieza_compras
from .dimensiones import (
    construir_dim_proveedor_scd2,
    construir_dim_bodega_scd1,
    construir_dim_estado_orden,
    actualizar_dim_tiempo,
)
from .transformaciones import construir_fact_compras
from .validaciones import (
    validar_dimensiones_conformadas,
    validar_silver_compras,
    validar_dimensiones_compras,
    validar_fact_compras,
)
from .carga_fact import (
    conectar_gold,
    leer_dimensiones_conformadas,
    leer_fact_previa,
    cargar_gold_compras,
)


def main():
    configurar_logging()
    logging.info("==================================================")
    logging.info("INICIANDO PROCESO ETL - COMPRAS A PROVEEDORES")
    logging.info("==================================================")

    engine = conectar_gold()
    validar_dimensiones_conformadas(engine)

    # 1. Limpieza Bronze -> Silver y validación Silver
    df_prov, df_bod, df_oc = ejecutar_limpieza_compras()
    validar_silver_compras(df_prov, df_bod, df_oc)

    # 2. Construcción de dimensiones propias (SCD2, SCD1 y estado orden) + actualización dim_tiempo
    dims_conformadas = leer_dimensiones_conformadas(engine)
    dim_proveedor = construir_dim_proveedor_scd2(df_prov, engine)
    dim_bodega = construir_dim_bodega_scd1(df_bod, engine)
    dim_estado_orden = construir_dim_estado_orden(df_oc, engine)
    dim_tiempo = actualizar_dim_tiempo(df_oc, engine)
    dims_conformadas['dim_tiempo'] = dim_tiempo

    validar_dimensiones_compras(dim_proveedor, dim_bodega, dims_conformadas, dim_estado_orden=dim_estado_orden)

    # 3. Construcción y validación de fact_compras_proveedor (preservando historial SCD2)
    dims_todas = {
        **dims_conformadas,
        'dim_proveedor': dim_proveedor,
        'dim_bodega': dim_bodega,
        'dim_estado_orden': dim_estado_orden,
    }
    fact_prev = leer_fact_previa(engine)
    fact_compras = construir_fact_compras(df_oc, dims_todas, fact_prev=fact_prev)
    validar_fact_compras(fact_compras, df_oc, dims_todas)

    # 4. Carga transaccional a Gold + índices + validación post-carga
    cargar_gold_compras(dim_proveedor, dim_bodega, dim_estado_orden, dim_tiempo, fact_compras, engine)

    logging.info("==================================================")
    logging.info("PROCESO ETL COMPRAS A PROVEEDORES FINALIZADO EXITOSAMENTE")
    logging.info("==================================================")


if __name__ == "__main__":
    main()
