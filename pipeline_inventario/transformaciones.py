"""Construcción de fact_inventario (Snapshot Periódico, hecho semi-aditivo)."""

import logging
from datetime import datetime
import pandas as pd

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT

COLUMNAS_FACT = [
    'sk_inventario',
    'sk_tiempo',
    'sk_producto',
    'sk_bodega',
    'sk_sucursal',
    'sk_estado_stock',
    'stock_disponible',
    'nivel_reorden',
    'stock_maximo',
    'unidades_a_reponer',
    'valor_inventario',
    'fecha_carga',
]


def construir_fact_inventario(df_inv_silver, dims, fecha_carga=None):
    """Reemplaza llaves naturales por Surrogate Keys y calcula valor_inventario."""
    logging.info("Construyendo fact_inventario (Snapshot Periódico) con Surrogate Keys...")

    df = df_inv_silver.copy()

    # Mapeo a dim_producto (SCD1 conformada) trayendo precio_unitario para valorización
    df = df.merge(
        dims['dim_producto'][['sk_producto', 'sku_homologado', 'precio_unitario']],
        left_on='sku_producto',
        right_on='sku_homologado',
        how='left',
    )

    # Mapeo a dim_bodega (SCD1 conformada)
    df = df.merge(
        dims['dim_bodega'][['sk_bodega', 'id_bodega_origen']],
        left_on='id_bodega',
        right_on='id_bodega_origen',
        how='left',
    )

    # Mapeo a dim_sucursal (conformada)
    df = df.merge(
        dims['dim_sucursal'][['sk_sucursal', 'id_sucursal']],
        on='id_sucursal',
        how='left',
    )

    # Mapeo a dim_estado_stock (catálogo)
    df = df.merge(
        dims['dim_estado_stock'][['sk_estado_stock', 'codigo_estado']],
        left_on='estado_stock',
        right_on='codigo_estado',
        how='left',
    )

    # Mapeo a dim_tiempo (conformada)
    sk_t_calc = pd.to_numeric(
        pd.to_datetime(df['fecha_corte'], errors='coerce').dt.strftime('%Y%m%d'),
        errors='coerce',
    )
    sk_tiempo_validos = set(dims['dim_tiempo']['sk_tiempo'])
    df['sk_tiempo'] = sk_t_calc.where(sk_t_calc.isin(sk_tiempo_validos), SK_TIEMPO_DEFAULT).astype(int)

    # Imputar SKs no encontradas
    df['sk_producto'] = df['sk_producto'].fillna(SK_DEFAULT).astype(int)
    df['sk_bodega'] = df['sk_bodega'].fillna(SK_DEFAULT).astype(int)
    df['sk_sucursal'] = df['sk_sucursal'].fillna(SK_DEFAULT).astype(int)
    df['sk_estado_stock'] = df['sk_estado_stock'].fillna(SK_DEFAULT).astype(int)

    # Valorización del stock al corte (semi-aditivo, CLP)
    precio = pd.to_numeric(df['precio_unitario'], errors='coerce').fillna(0).astype(int)
    df['stock_disponible'] = df['stock_disponible'].astype(int)
    df['nivel_reorden'] = df['nivel_reorden'].astype(int)
    df['stock_maximo'] = df['stock_maximo'].astype(int)
    df['unidades_a_reponer'] = df['unidades_a_reponer'].astype(int)
    df['valor_inventario'] = (df['stock_disponible'] * precio).astype(int)
    df['fecha_carga'] = fecha_carga or datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    df = df.sort_values(['sk_tiempo', 'sk_bodega', 'sk_producto']).reset_index(drop=True)
    df.insert(0, 'sk_inventario', range(1, len(df) + 1))

    return df[COLUMNAS_FACT]
