"""Limpieza Bronze -> Silver para snapshots mensuales de inventario por bodega."""

import os
import logging
import pandas as pd

from .config import (
    BRONZE_DIR,
    SILVER_DIR,
    FORMATOS_FECHA,
    NIVEL_REORDEN_DEFAULT,
    FACTOR_STOCK_MAXIMO,
    BODEGA_A_SUCURSAL_DEFAULT,
)


def estandarizar_sku(sku):
    """Estandariza SKUs no homologados (P_001, PROD_001, SKU0001, WEB_0001) a 'PROD-XXX'."""
    if pd.isna(sku):
        return "PROD-999"

    sku_str = str(sku).upper().strip().replace('_', '-')
    if "SKU" in sku_str or sku_str.startswith(("P-", "WEB-", "PROD-")):
        num = ''.join(filter(str.isdigit, sku_str))
        return f"PROD-{int(num):03d}" if num else sku_str

    return sku_str


def parsear_fechas(serie):
    """Parsea fechas mezcladas leyendo cada formato explícitamente sin invertir día/mes."""
    txt = serie.where(serie.notna(), None).astype(object)
    txt_str = pd.Series([str(v).strip() if pd.notna(v) else '' for v in txt], index=serie.index)
    fechas = pd.Series(pd.NaT, index=serie.index, dtype='datetime64[ns]')
    for formato in FORMATOS_FECHA:
        fechas = fechas.fillna(pd.to_datetime(txt_str, format=formato, errors='coerce'))
    return fechas


def clasificar_estado_stock(stock_disponible, nivel_reorden, stock_maximo):
    """Clasifica el nivel de existencias en códigos de estado para dim_estado_stock."""
    if stock_disponible <= 0:
        return 'QUIEBRE'
    if stock_disponible <= nivel_reorden:
        return 'CRITICO'
    if stock_disponible > stock_maximo:
        return 'SOBRESTOCK'
    return 'OPTIMO'


def limpiar_inventario_bodegas(df_raw):
    """Limpia snapshots de inventario: fechas, SKUs, bodegas, negativos, duplicados y métricas."""
    df = df_raw.copy()
    filas_ini = len(df)

    # Descartar filas sin llave natural de snapshot (producto o bodega)
    df['sku_producto'] = df['sku_producto'].apply(
        lambda x: str(x).strip() if pd.notna(x) and str(x).strip() else None
    )
    df['id_bodega'] = df['id_bodega'].apply(
        lambda x: str(x).strip().upper() if pd.notna(x) and str(x).strip() else None
    )
    fechas = parsear_fechas(df['fecha_corte'])
    df['fecha_corte'] = fechas.dt.strftime('%Y-%m-%d')

    df = df.dropna(subset=['fecha_corte', 'sku_producto', 'id_bodega']).reset_index(drop=True)
    incompletos = filas_ini - len(df)

    # Homologar SKU y normalizar sucursal (respaldo por mapa de bodega si falta)
    df['sku_producto'] = df['sku_producto'].apply(estandarizar_sku)
    suc_num = pd.to_numeric(df['id_sucursal'], errors='coerce')
    suc_fallback = df['id_bodega'].map(BODEGA_A_SUCURSAL_DEFAULT).fillna(-1)
    df['id_sucursal'] = suc_num.fillna(suc_fallback).astype(int)

    # Stock disponible: ajustar negativos a 0
    stock_num = pd.to_numeric(df['stock_disponible'], errors='coerce').fillna(0)
    negativos = int((stock_num < 0).sum())
    df['stock_disponible'] = stock_num.clip(lower=0).astype(int)

    # Nivel de reorden y techo operativo (stock_maximo)
    reorden_num = pd.to_numeric(df['nivel_reorden'], errors='coerce')
    reorden_num = reorden_num.where(reorden_num.notna() & (reorden_num > 0), NIVEL_REORDEN_DEFAULT)
    df['nivel_reorden'] = reorden_num.astype(int)

    max_num = pd.to_numeric(df['stock_maximo'], errors='coerce')
    invalido_max = max_num.isna() | (max_num <= df['nivel_reorden'])
    df['stock_maximo'] = max_num.where(~invalido_max, df['nivel_reorden'] * FACTOR_STOCK_MAXIMO).astype(int)

    # Deduplicar por grano de snapshot (fecha_corte, sku_producto, id_bodega) conservando última lectura
    antes_dup = len(df)
    df = df.drop_duplicates(subset=['fecha_corte', 'sku_producto', 'id_bodega'], keep='last').reset_index(drop=True)
    duplicados = antes_dup - len(df)

    # Clasificación de estado (para mapear a dim_estado_stock) y unidades a reponer
    df['estado_stock'] = [
        clasificar_estado_stock(s, r, m)
        for s, r, m in zip(df['stock_disponible'], df['nivel_reorden'], df['stock_maximo'])
    ]
    df['unidades_a_reponer'] = [
        int(max(0, m - s)) if s <= r else 0
        for s, r, m in zip(df['stock_disponible'], df['nivel_reorden'], df['stock_maximo'])
    ]

    df = df.sort_values(['fecha_corte', 'id_bodega', 'sku_producto']).reset_index(drop=True)
    logging.info(
        f"INVENTARIO_BODEGAS: {len(df)} snapshots limpios "
        f"({incompletos} incompletos descartados, {duplicados} duplicados resueltos, "
        f"{negativos} stocks negativos ajustados a 0)."
    )
    return df


def ejecutar_limpieza_inventario(bronze_dir=BRONZE_DIR, silver_dir=SILVER_DIR):
    """Ejecuta el paso Bronze -> Silver para inventario por bodega."""
    os.makedirs(silver_dir, exist_ok=True)
    ruta_bronze = os.path.join(bronze_dir, 'inventario_bodegas.csv')
    try:
        df_raw = pd.read_csv(ruta_bronze)
        logging.info(f"Cargado 'inventario_bodegas.csv' ({len(df_raw)} registros).")
    except Exception as e:
        logging.error(f"Error al leer archivo Bronze de inventario: {str(e)}", exc_info=True)
        raise e

    df_silver = limpiar_inventario_bodegas(df_raw)
    ruta_silver = os.path.join(silver_dir, 'inventario_bodegas_silver.csv')
    df_silver.to_csv(ruta_silver, index=False, encoding='utf-8-sig')
    logging.info(f"INVENTARIO_BODEGAS: Guardado en '{ruta_silver}'.")
    return df_silver
