"""Construcción de fact_devoluciones: mapeo de Surrogate Keys y métricas."""

import logging
import pandas as pd
from datetime import datetime

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT

COLUMNAS_FACT = [
    'sk_devolucion',
    'id_transaccion',
    'sk_cliente',
    'sk_producto',
    'sk_sucursal',
    'sk_canal',
    'sk_estado_transaccion',
    'sk_tiempo',
    'cantidad_devuelta',
    'monto_devuelto',
    'fecha_carga',
]


def construir_fact_devoluciones(df_dev, dims, fecha_carga=None):
    """Reemplaza llaves naturales por Surrogate Keys y calcula las métricas.

    dims: dict con 'dim_cliente', 'dim_producto', 'dim_sucursal', 'dim_canal',
          'dim_estado_transaccion' y 'dim_tiempo'.
    """
    logging.info("Construyendo fact_devoluciones con Surrogate Keys...")

    df_work = df_dev.copy()
    df_work['canal_venta_norm'] = df_work['canal_venta'].fillna('Sin Canal').astype(str).str.strip()
    df_work['estado_trx_norm'] = (
        df_work['estado_transaccion'].fillna('DESCONOCIDO').astype(str).str.strip().str.upper()
    )

    df_fact = df_work.merge(
        dims['dim_cliente'],
        left_on='id_cliente',
        right_on='id_cliente_origen',
        how='left'
    )

    df_fact = df_fact.merge(
        dims['dim_producto'],
        left_on='sku_producto',
        right_on='sku_homologado',
        how='left'
    )

    df_fact = df_fact.merge(
        dims['dim_sucursal'],
        on='id_sucursal',
        how='left'
    )

    df_fact = df_fact.merge(
        dims['dim_canal'],
        left_on='canal_venta_norm',
        right_on='nombre_canal',
        how='left'
    )

    df_fact = df_fact.merge(
        dims['dim_estado_transaccion'],
        left_on='estado_trx_norm',
        right_on='codigo_estado',
        how='left'
    )

    # Llave de tiempo: fecha de la venta original (no existe fecha de devolución en origen)
    df_fact['sk_tiempo_calc'] = pd.to_datetime(df_fact['fecha_venta'], errors='coerce').dt.strftime('%Y%m%d')
    df_fact['sk_tiempo_calc'] = pd.to_numeric(df_fact['sk_tiempo_calc'], errors='coerce')
    df_fact = df_fact.merge(
        dims['dim_tiempo'],
        left_on='sk_tiempo_calc',
        right_on='sk_tiempo',
        how='left'
    )

    # Imputar llaves no encontradas a los valores por defecto del proyecto
    df_fact['sk_cliente'] = df_fact['sk_cliente'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_producto'] = df_fact['sk_producto'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_sucursal'] = df_fact['sk_sucursal'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_canal'] = df_fact['sk_canal'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_estado_transaccion'] = df_fact['sk_estado_transaccion'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_tiempo'] = df_fact['sk_tiempo'].fillna(SK_TIEMPO_DEFAULT).astype(int)

    # SCD Tipo 2: la devolución debe apuntar a la MISMA versión del cliente que su venta original
    # en fact_ventas (versión histórica si el cliente cambió después). Solo las transacciones
    # que aún no están en fact_ventas usan la versión vigente.
    if 'sk_cliente_ventas' in dims:
        mapa = dict(zip(dims['sk_cliente_ventas']['id_transaccion'], dims['sk_cliente_ventas']['sk_cliente']))
        historica = df_fact['id_transaccion'].map(mapa)
        df_fact['sk_cliente'] = historica.fillna(df_fact['sk_cliente']).astype(int)

    # Métricas numéricas
    df_fact['cantidad_devuelta'] = df_fact['cantidad'].astype(int)
    df_fact['monto_devuelto'] = df_fact['monto_total'].abs().astype(int)
    df_fact['fecha_carga'] = fecha_carga or datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    df_fact = df_fact.sort_values('id_transaccion').reset_index(drop=True)
    df_fact.insert(0, 'sk_devolucion', range(1, len(df_fact) + 1))

    return df_fact[COLUMNAS_FACT]
