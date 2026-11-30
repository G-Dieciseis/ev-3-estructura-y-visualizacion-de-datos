"""Construcción de fact_compras_proveedor: mapeo de Surrogate Keys, preservación SCD2 y métricas."""

import logging
from datetime import datetime
import pandas as pd

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT

COLUMNAS_FACT = [
    'sk_compra',
    'id_orden_compra',
    'sk_proveedor',
    'sk_bodega',
    'sk_producto',
    'sk_sucursal',
    'sk_estado_orden',
    'sk_tiempo_pedido',
    'sk_tiempo_recepcion',
    'cantidad_pedida',
    'cantidad_recibida',
    'costo_unitario',
    'monto_pedido',
    'monto_total_compra',
    'dias_entrega',
    'fecha_carga',
]


def construir_fact_compras(df_oc, dims, fact_prev=None, fecha_carga=None):
    """Reemplaza llaves naturales por Surrogate Keys y preserva sk_proveedor histórica (SCD2)."""
    logging.info("Construyendo fact_compras_proveedor con Surrogate Keys...")

    dim_prov_vigente = dims['dim_proveedor']
    if 'es_actual' in dim_prov_vigente.columns:
        dim_prov_vigente = dim_prov_vigente[dim_prov_vigente['es_actual'] == 1]

    df_work = df_oc.copy()
    df_work['estado_orden_norm'] = (
        df_work['estado_orden'].fillna('PENDIENTE').astype(str).str.strip().str.upper()
    )

    df_fact = df_work.merge(
        dim_prov_vigente[['sk_proveedor', 'id_proveedor_origen']],
        left_on='id_proveedor',
        right_on='id_proveedor_origen',
        how='left',
    )

    df_fact = df_fact.merge(
        dims['dim_bodega'][['sk_bodega', 'id_bodega_origen']],
        left_on='id_bodega',
        right_on='id_bodega_origen',
        how='left',
    )

    df_fact = df_fact.merge(
        dims['dim_producto'][['sk_producto', 'sku_homologado']],
        left_on='sku_producto',
        right_on='sku_homologado',
        how='left',
    )

    df_fact = df_fact.merge(
        dims['dim_sucursal'][['sk_sucursal', 'id_sucursal']],
        on='id_sucursal',
        how='left',
    )

    df_fact = df_fact.merge(
        dims['dim_estado_orden'][['sk_estado_orden', 'codigo_estado']],
        left_on='estado_orden_norm',
        right_on='codigo_estado',
        how='left',
    )

    # Dimensión tiempo con dos roles: fecha de pedido y fecha de recepción
    sks_tiempo_validas = set(dims['dim_tiempo']['sk_tiempo'])
    sk_ped = pd.to_numeric(
        pd.to_datetime(df_fact['fecha_pedido'], errors='coerce').dt.strftime('%Y%m%d'),
        errors='coerce',
    )
    df_fact['sk_tiempo_pedido'] = sk_ped.where(sk_ped.isin(sks_tiempo_validas), SK_TIEMPO_DEFAULT).astype(int)

    sk_rec = pd.to_numeric(
        pd.to_datetime(df_fact['fecha_recepcion'], errors='coerce').dt.strftime('%Y%m%d'),
        errors='coerce',
    )
    df_fact['sk_tiempo_recepcion'] = sk_rec.where(sk_rec.isin(sks_tiempo_validas), SK_TIEMPO_DEFAULT).astype(int)

    # Imputar llaves sin match a valores por defecto del proyecto
    df_fact['sk_proveedor'] = df_fact['sk_proveedor'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_bodega'] = df_fact['sk_bodega'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_producto'] = df_fact['sk_producto'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_sucursal'] = df_fact['sk_sucursal'].fillna(SK_DEFAULT).astype(int)
    df_fact['sk_estado_orden'] = df_fact['sk_estado_orden'].fillna(SK_DEFAULT).astype(int)

    # Preservar sk_proveedor histórica en órdenes ya cargadas en Gold (propósito central de SCD2)
    if fact_prev is not None and not fact_prev.empty:
        sks_prov_validas = set(dims['dim_proveedor']['sk_proveedor'])
        prev_valid = fact_prev[
            (fact_prev['sk_proveedor'] != SK_DEFAULT) & (fact_prev['sk_proveedor'].isin(sks_prov_validas))
        ]
        mapa_sk_hist = dict(zip(prev_valid['id_orden_compra'], prev_valid['sk_proveedor']))
        sk_hist = df_fact['id_orden_compra'].map(mapa_sk_hist)
        preservadas = int((sk_hist.notna() & (sk_hist != df_fact['sk_proveedor'])).sum())
        df_fact['sk_proveedor'] = sk_hist.fillna(df_fact['sk_proveedor']).astype(int)
        if preservadas:
            logging.info(
                f"SCD2 (fact_compras_proveedor): {preservadas} órdenes históricas conservaron su sk_proveedor original."
            )

    df_fact['cantidad_pedida'] = df_fact['cantidad_pedida'].astype(int)
    df_fact['cantidad_recibida'] = df_fact['cantidad_recibida'].astype(int)
    df_fact['costo_unitario'] = df_fact['costo_unitario'].astype(int)
    df_fact['monto_pedido'] = df_fact['monto_pedido'].astype(int)
    df_fact['monto_total_compra'] = df_fact['monto_total_compra'].astype(int)
    df_fact['fecha_carga'] = fecha_carga or datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    df_fact = df_fact.sort_values('id_orden_compra').reset_index(drop=True)
    df_fact.insert(0, 'sk_compra', range(1, len(df_fact) + 1))

    return df_fact[COLUMNAS_FACT]
