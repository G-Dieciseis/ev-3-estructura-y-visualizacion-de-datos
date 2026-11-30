"""Silver -> Gold (fact_devoluciones).

Uso, desde la raíz del proyecto:
    python -m pipeline_devoluciones
"""

import logging

from .config import configurar_logging
from .limpieza import leer_ventas_silver, identificar_devoluciones
from .validaciones import validar_dimensiones_existentes, validar_llaves_unicas, validar_fact_devoluciones
from .transformaciones import construir_fact_devoluciones
from .carga_fact import conectar_gold, leer_dimensiones, cargar_fact_devoluciones


def main():
    configurar_logging()
    logging.info("==================================================")
    logging.info("INICIANDO PROCESO ETL - CAPA GOLD (FACT_DEVOLUCIONES)")
    logging.info("==================================================")

    engine = conectar_gold()
    validar_dimensiones_existentes(engine)

    df_dev = identificar_devoluciones(leer_ventas_silver())

    dims = leer_dimensiones(engine)
    validar_llaves_unicas(dims)

    fact_devoluciones = construir_fact_devoluciones(df_dev, dims)
    validar_fact_devoluciones(fact_devoluciones, df_dev, dims)

    cargar_fact_devoluciones(fact_devoluciones, engine, total_esperado=len(df_dev))

    logging.info("==================================================")
    logging.info("PROCESO ETL FACT_DEVOLUCIONES FINALIZADO EXITOSAMENTE")
    logging.info("==================================================")


if __name__ == "__main__":
    main()
