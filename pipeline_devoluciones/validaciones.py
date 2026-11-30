"""Validaciones previas y posteriores a la construcción de fact_devoluciones."""

import logging
from sqlalchemy import inspect

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT, DIMENSIONES_REQUERIDAS

# (dimensión, llave natural usada en el join)
LLAVES_JOIN = [
    ('dim_cliente', 'id_cliente_origen'),
    ('dim_producto', 'sku_homologado'),
    ('dim_sucursal', 'id_sucursal'),
    ('dim_canal', 'nombre_canal'),
    ('dim_estado_transaccion', 'codigo_estado'),
    ('dim_tiempo', 'sk_tiempo'),
]

# (columna SK en la fact, dimensión, valor por defecto permitido)
LLAVES_SK = [
    ('sk_cliente', 'dim_cliente', SK_DEFAULT),
    ('sk_producto', 'dim_producto', SK_DEFAULT),
    ('sk_sucursal', 'dim_sucursal', SK_DEFAULT),
    ('sk_canal', 'dim_canal', SK_DEFAULT),
    ('sk_estado_transaccion', 'dim_estado_transaccion', SK_DEFAULT),
    ('sk_tiempo', 'dim_tiempo', SK_TIEMPO_DEFAULT),
]


def validar_dimensiones_existentes(engine):
    tablas_existentes = inspect(engine).get_table_names()
    faltantes = [t for t in DIMENSIONES_REQUERIDAS if t not in tablas_existentes]
    if faltantes:
        logging.error(f"Faltan dimensiones en Gold: {faltantes}. Ejecute primero 02_carga.py.")
        raise RuntimeError(f"Dimensiones faltantes: {faltantes}")


def validar_llaves_unicas(dims):
    """Las llaves naturales deben ser únicas para que los joins no dupliquen filas."""
    for nombre, llave in LLAVES_JOIN:
        if dims[nombre][llave].duplicated().any():
            logging.error(f"{nombre}: la llave '{llave}' tiene duplicados; el join no sería confiable.")
            raise ValueError(f"Llave duplicada en {nombre}.{llave}")


def validar_fact_devoluciones(fact_devoluciones, df_dev, dims):
    """Lanza ValueError si la fact no supera las validaciones; no se debe cargar en ese caso."""
    logging.info("Ejecutando validaciones de fact_devoluciones...")
    errores = []
    total_esperado = len(df_dev)

    # a) Cantidad de registros = devoluciones identificadas en Silver (sin pérdida ni duplicación por joins)
    if len(fact_devoluciones) != total_esperado:
        errores.append(f"Se esperaban {total_esperado} registros y se generaron {len(fact_devoluciones)}.")

    # b) Sin duplicados
    if fact_devoluciones['id_transaccion'].duplicated().any():
        errores.append("Existen id_transaccion duplicados.")
    if fact_devoluciones['sk_devolucion'].duplicated().any():
        errores.append("Existen sk_devolucion duplicados.")

    # c) Montos devueltos: positivos y cuadrados contra el monto original de Silver
    if (fact_devoluciones['monto_devuelto'] <= 0).any():
        errores.append("Existen montos devueltos <= 0.")
    if fact_devoluciones['monto_devuelto'].sum() != -df_dev['monto_total'].sum():
        errores.append("La suma de monto_devuelto no cuadra con el monto original de Silver.")
    if (fact_devoluciones['cantidad_devuelta'] <= 0).any():
        errores.append("Existen cantidades devueltas <= 0.")

    # d) Surrogate Keys: deben existir en su dimensión o ser el valor por defecto del proyecto
    for col, nombre_dim, default in LLAVES_SK:
        dim_df = dims.get('dim_cliente_todas', dims[nombre_dim]) if col == 'sk_cliente' else dims[nombre_dim]
        validas = set(dim_df[col]) | {default}
        invalidas = ~fact_devoluciones[col].isin(validas)
        if invalidas.any():
            errores.append(f"{col}: {invalidas.sum()} llaves no existen en la dimensión.")
        sin_match = (fact_devoluciones[col] == default).sum()
        logging.info(f"VALIDACIÓN {col}: {sin_match} registros con valor por defecto ({default}).")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN FALLIDA: {err}")
        raise ValueError("fact_devoluciones no superó las validaciones. No se cargó la tabla.")

    logging.info(
        f"VALIDACIONES OK: {len(fact_devoluciones)} registros, "
        f"{fact_devoluciones['cantidad_devuelta'].sum()} unidades, "
        f"monto devuelto total {fact_devoluciones['monto_devuelto'].sum()}."
    )
