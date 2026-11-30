"""Validaciones de calidad Silver, dimensiones e integridad referencial para inventario."""

import logging
import pandas as pd
from sqlalchemy import inspect

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT, DIMENSIONES_CONFORMADAS

ESTADOS_VALIDOS = {'QUIEBRE', 'CRITICO', 'OPTIMO', 'SOBRESTOCK'}
COLUMNAS_PROHIBIDAS_FACT = {'estado_stock', 'es_quiebre', 'requiere_reposicion', 'sku_producto', 'id_bodega'}

LLAVES_SK_FACT = [
    ('sk_tiempo', 'dim_tiempo', SK_TIEMPO_DEFAULT),
    ('sk_producto', 'dim_producto', SK_DEFAULT),
    ('sk_bodega', 'dim_bodega', SK_DEFAULT),
    ('sk_sucursal', 'dim_sucursal', SK_DEFAULT),
    ('sk_estado_stock', 'dim_estado_stock', SK_DEFAULT),
]


def validar_dimensiones_conformadas(engine):
    """Verifica que existan en Gold dim_producto, dim_sucursal, dim_bodega y dim_tiempo."""
    tablas = set(inspect(engine).get_table_names())
    faltantes = [t for t in DIMENSIONES_CONFORMADAS if t not in tablas]
    if faltantes:
        logging.error(
            f"Faltan dimensiones conformadas en Gold: {faltantes}. "
            "Ejecute primero pipeline_ventas y pipeline_compras_proveedor."
        )
        raise RuntimeError(f"Dimensiones conformadas faltantes: {faltantes}")


def validar_silver_inventario(df_inv):
    """Valida reglas de calidad en inventario_bodegas_silver."""
    logging.info("Ejecutando validaciones Silver de inventario...")
    errores = []

    req = {
        'fecha_corte', 'sku_producto', 'id_bodega', 'id_sucursal',
        'stock_disponible', 'nivel_reorden', 'stock_maximo',
        'estado_stock', 'unidades_a_reponer',
    }
    faltantes = req - set(df_inv.columns)
    if faltantes:
        errores.append(f"inventario_bodegas_silver: faltan columnas {sorted(faltantes)}.")
    else:
        if df_inv.duplicated(subset=['fecha_corte', 'sku_producto', 'id_bodega']).any():
            errores.append("inventario_bodegas_silver: existen duplicados en (fecha_corte, sku_producto, id_bodega).")
        if (df_inv['stock_disponible'] < 0).any():
            errores.append("inventario_bodegas_silver: existen stock_disponible negativos.")
        if (df_inv['nivel_reorden'] <= 0).any():
            errores.append("inventario_bodegas_silver: existen nivel_reorden <= 0.")
        if (df_inv['stock_maximo'] <= df_inv['nivel_reorden']).any():
            errores.append("inventario_bodegas_silver: existen stock_maximo <= nivel_reorden.")
        if (df_inv['unidades_a_reponer'] < 0).any():
            errores.append("inventario_bodegas_silver: existen unidades_a_reponer negativas.")
        if not set(df_inv['estado_stock'].unique()).issubset(ESTADOS_VALIDOS):
            errores.append("inventario_bodegas_silver: existen códigos estado_stock fuera de catálogo.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN SILVER INVENTARIO FALLIDA: {err}")
        raise ValueError("Capa Silver de inventario no superó las validaciones.")

    logging.info(f"VALIDACIÓN SILVER INVENTARIO OK: {len(df_inv)} snapshots mensuales.")


def validar_dimensiones_inventario(dim_estado_stock, dims_conformadas):
    """Valida unicidad de llaves en dim_estado_stock y dimensiones conformadas."""
    errores = []
    if (
        dim_estado_stock['sk_estado_stock'].duplicated().any()
        or dim_estado_stock['codigo_estado'].duplicated().any()
    ):
        errores.append("dim_estado_stock: existen sk_estado_stock o codigo_estado duplicados.")
    if not set(dim_estado_stock['requiere_reposicion'].unique()).issubset({0, 1}):
        errores.append("dim_estado_stock: requiere_reposicion debe contener solo 0 y 1.")
    for nombre, llave in [
        ('dim_producto', 'sku_homologado'),
        ('dim_bodega', 'id_bodega_origen'),
        ('dim_sucursal', 'id_sucursal'),
        ('dim_tiempo', 'sk_tiempo'),
    ]:
        if dims_conformadas[nombre][llave].duplicated().any():
            errores.append(f"{nombre}: la llave conformada '{llave}' tiene duplicados.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN DIMENSIONES INVENTARIO FALLIDA: {err}")
        raise ValueError("Las dimensiones de inventario no superaron las validaciones.")

    logging.info(f"VALIDACIÓN DIMENSIONES INVENTARIO OK: dim_estado_stock={len(dim_estado_stock)}.")


def validar_fact_inventario(fact_inv, df_inv_silver, dims):
    """Valida grano único de snapshot, estructura de columnas, cuadratura e integridad referencial."""
    logging.info("Ejecutando validaciones de fact_inventario...")
    errores = []

    if len(fact_inv) != len(df_inv_silver):
        errores.append(f"Se esperaban {len(df_inv_silver)} snapshots y se generaron {len(fact_inv)}.")

    prohibidas = COLUMNAS_PROHIBIDAS_FACT & set(fact_inv.columns)
    if prohibidas:
        errores.append(f"fact_inventario contiene columnas descriptivas no permitidas: {sorted(prohibidas)}.")

    if fact_inv['sk_inventario'].duplicated().any():
        errores.append("Existen sk_inventario duplicados.")
    if fact_inv.duplicated(subset=['sk_tiempo', 'sk_producto', 'sk_bodega']).any():
        errores.append("Se violó el grano de snapshot: duplicados en (sk_tiempo, sk_producto, sk_bodega).")

    for col_m in ('stock_disponible', 'unidades_a_reponer', 'valor_inventario'):
        if (fact_inv[col_m] < 0).any():
            errores.append(f"Existen valores negativos en {col_m}.")

    if int(fact_inv['stock_disponible'].sum()) != int(df_inv_silver['stock_disponible'].sum()):
        errores.append("Descuadre en la suma de stock_disponible contra Silver.")
    if int(fact_inv['unidades_a_reponer'].sum()) != int(df_inv_silver['unidades_a_reponer'].sum()):
        errores.append("Descuadre en la suma de unidades_a_reponer contra Silver.")

    for col, nombre_dim, default in LLAVES_SK_FACT:
        if fact_inv[col].isna().any():
            errores.append(f"{col}: existen nulos en fact_inventario.")
            continue
        validas = set(dims[nombre_dim][col]) | {default}
        invalidas = ~fact_inv[col].isin(validas)
        if invalidas.any():
            errores.append(f"{col}: {int(invalidas.sum())} llaves no existen en {nombre_dim}.")
        sin_match = int((fact_inv[col] == default).sum())
        logging.info(f"VALIDACIÓN {col}: {sin_match} registros con valor por defecto ({default}).")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN FACT_INVENTARIO FALLIDA: {err}")
        raise ValueError("fact_inventario no superó las validaciones. No se cargó la tabla.")

    ultimo_corte = int(fact_inv['sk_tiempo'].max())
    corte_act = fact_inv[fact_inv['sk_tiempo'] == ultimo_corte]
    logging.info(
        f"VALIDACIÓN FACT_INVENTARIO OK: {len(fact_inv)} snapshots mensuales. "
        f"Último corte ({ultimo_corte}): stock={int(corte_act['stock_disponible'].sum())} unid., "
        f"valor=${int(corte_act['valor_inventario'].sum()):,}, "
        f"a reponer={int(corte_act['unidades_a_reponer'].sum())} unid."
    )


def validar_carga_sqlite(engine, conteos_esperados):
    """Verifica tras la carga en SQLite que los conteos coinciden exactamente."""
    errores = []
    for tabla, esperado in conteos_esperados.items():
        actual = int(pd.read_sql(f"SELECT COUNT(*) AS n FROM {tabla}", con=engine)['n'].iloc[0])
        if actual != esperado:
            errores.append(f"Tabla '{tabla}' quedó con {actual} filas; se esperaban {esperado}.")
    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN POST-CARGA INVENTARIO FALLIDA: {err}")
        raise ValueError("Error de cuadratura post-carga de inventario en SQLite.")
    logging.info("VALIDACIÓN POST-CARGA INVENTARIO SQLITE OK: todos los conteos coinciden.")
