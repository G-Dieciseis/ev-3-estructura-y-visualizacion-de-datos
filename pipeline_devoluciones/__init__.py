"""Pipeline de devoluciones (Silver -> Gold: fact_devoluciones).

Módulos:
    config.py           - rutas, constantes y logging
    limpieza.py         - lectura de ventas Silver e identificación de devoluciones
    transformaciones.py - mapeo de Surrogate Keys y métricas
    validaciones.py     - controles de dimensiones, llaves y cuadratura
    carga_fact.py       - conexión Gold, lectura de dimensiones y carga de la tabla
    sql/                - consultas de validación y análisis de fact_devoluciones
"""
