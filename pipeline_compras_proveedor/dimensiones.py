"""Construcción de dimensiones propias (SCD Tipo 2 y SCD Tipo 1) y actualización de dim_tiempo."""

import logging
from datetime import datetime
import pandas as pd
from sqlalchemy import inspect

from .config import ATRIBUTOS_SCD2_PROVEEDOR, ATRIBUTOS_SCD1_BODEGA


def _normalizar(df, columnas):
    return df[columnas].fillna('').astype(str)


def _versiones_nuevas_proveedor(df, fecha_inicio, sk_inicial):
    """Arma filas vigentes (es_actual = 1) con surrogate keys correlativas desde sk_inicial."""
    out = df.copy()
    out['fecha_inicio'] = fecha_inicio
    out['fecha_fin'] = None
    out['es_actual'] = 1
    out.insert(0, 'sk_proveedor', range(sk_inicial, sk_inicial + len(out)))
    return out


def construir_dim_proveedor_scd2(df_proveedores_silver, engine, fecha_proceso=None):
    """Construye o actualiza dim_proveedor aplicando SCD Tipo 2 real."""
    logging.info("Construyendo dim_proveedor (SCD Tipo 2)...")
    fecha_proceso = fecha_proceso or datetime.now().strftime('%Y-%m-%d')
    tablas = set(inspect(engine).get_table_names())
    cols_dim = (
        set(pd.read_sql("SELECT * FROM dim_proveedor LIMIT 0", con=engine).columns)
        if 'dim_proveedor' in tablas else set()
    )

    if not {'sk_proveedor', 'id_proveedor_origen', 'es_actual', 'fecha_fin'} <= cols_dim:
        dim_proveedor = _versiones_nuevas_proveedor(
            df_proveedores_silver,
            df_proveedores_silver['fecha_registro'].fillna('2025-01-01').values,
            1,
        )
        logging.info(f"SCD2 (dim_proveedor): carga inicial de {len(dim_proveedor)} proveedores.")
        return dim_proveedor

    dim_existente = pd.read_sql("SELECT * FROM dim_proveedor ORDER BY sk_proveedor", con=engine)
    vigentes = dim_existente[dim_existente['es_actual'] == 1].set_index('id_proveedor_origen')
    silver_idx = df_proveedores_silver.set_index('id_proveedor_origen')
    ids_historicos = set(dim_existente['id_proveedor_origen'])

    no_vigentes = silver_idx.index.difference(vigentes.index)
    nuevos_ids = no_vigentes.difference(ids_historicos)
    reactivados_ids = no_vigentes.intersection(ids_historicos)

    comunes = silver_idx.index.intersection(vigentes.index)
    distintos = (
        _normalizar(silver_idx.loc[comunes], ATRIBUTOS_SCD2_PROVEEDOR)
        != _normalizar(vigentes.loc[comunes], ATRIBUTOS_SCD2_PROVEEDOR)
    ).any(axis=1)
    cambiados_ids = comunes[distintos.values]
    bajas_ids = vigentes.index.difference(silver_idx.index)

    cerrar = (
        dim_existente['id_proveedor_origen'].isin(cambiados_ids.union(bajas_ids))
        & (dim_existente['es_actual'] == 1)
    )
    dim_existente.loc[cerrar, 'es_actual'] = 0
    dim_existente.loc[cerrar, 'fecha_fin'] = fecha_proceso

    sk_sig = int(dim_existente['sk_proveedor'].max()) + 1 if not dim_existente.empty else 1

    altas = df_proveedores_silver[df_proveedores_silver['id_proveedor_origen'].isin(nuevos_ids)]
    df_altas = _versiones_nuevas_proveedor(
        altas, altas['fecha_registro'].fillna('2025-01-01').values, sk_sig
    )
    sk_sig += len(df_altas)

    reactivados = df_proveedores_silver[df_proveedores_silver['id_proveedor_origen'].isin(reactivados_ids)]
    df_reactivados = _versiones_nuevas_proveedor(reactivados, fecha_proceso, sk_sig)
    sk_sig += len(df_reactivados)

    cambios = df_proveedores_silver[df_proveedores_silver['id_proveedor_origen'].isin(cambiados_ids)]
    df_cambios = _versiones_nuevas_proveedor(cambios, fecha_proceso, sk_sig)

    partes = [df for df in (dim_existente, df_altas, df_reactivados, df_cambios) if not df.empty]
    dim_proveedor = pd.concat(partes, ignore_index=True)[dim_existente.columns]
    logging.info(
        f"SCD2 (dim_proveedor): {len(df_altas)} nuevos, {len(df_reactivados)} reactivados, "
        f"{len(df_cambios)} con cambios versionados, {len(comunes) - len(df_cambios)} sin cambios, "
        f"{len(bajas_ids)} cerrados."
    )
    return dim_proveedor


def construir_dim_bodega_scd1(df_bodegas_silver, engine):
    """Construye o actualiza dim_bodega aplicando SCD Tipo 1 real (preservando sk_bodega)."""
    logging.info("Construyendo dim_bodega (SCD Tipo 1)...")
    bodegas_silver = (
        df_bodegas_silver[['id_bodega_origen'] + ATRIBUTOS_SCD1_BODEGA]
        .drop_duplicates(subset=['id_bodega_origen'], keep='last')
        .reset_index(drop=True)
    )

    tablas = set(inspect(engine).get_table_names())
    cols_dim = (
        set(pd.read_sql("SELECT * FROM dim_bodega LIMIT 0", con=engine).columns)
        if 'dim_bodega' in tablas else set()
    )

    if not {'sk_bodega', 'id_bodega_origen'} <= cols_dim:
        dim_bodega = bodegas_silver.copy()
        dim_bodega.insert(0, 'sk_bodega', range(1, len(dim_bodega) + 1))
        logging.info(f"SCD1 (dim_bodega): carga inicial de {len(dim_bodega)} bodegas.")
        return dim_bodega

    dim_existente = pd.read_sql("SELECT * FROM dim_bodega ORDER BY sk_bodega", con=engine)
    exist_idx = dim_existente.set_index('id_bodega_origen')
    silver_idx = bodegas_silver.set_index('id_bodega_origen')

    comunes = silver_idx.index.intersection(exist_idx.index)
    nuevas = silver_idx.index.difference(exist_idx.index)

    cambios_mask = (
        _normalizar(silver_idx.loc[comunes], ATRIBUTOS_SCD1_BODEGA)
        != _normalizar(exist_idx.loc[comunes], ATRIBUTOS_SCD1_BODEGA)
    ).any(axis=1)
    actualizadas = comunes[cambios_mask.values]
    for bod_id in actualizadas:
        for col in ATRIBUTOS_SCD1_BODEGA:
            exist_idx.loc[bod_id, col] = silver_idx.loc[bod_id, col]

    dim_actualizada = exist_idx.reset_index()[dim_existente.columns]

    sk_sig = int(dim_actualizada['sk_bodega'].max()) + 1 if not dim_actualizada.empty else 1
    df_nuevas = bodegas_silver[bodegas_silver['id_bodega_origen'].isin(nuevas)].copy()
    df_nuevas.insert(0, 'sk_bodega', range(sk_sig, sk_sig + len(df_nuevas)))

    partes = [df for df in (dim_actualizada, df_nuevas) if not df.empty]
    dim_bodega = pd.concat(partes, ignore_index=True)[dim_existente.columns]
    logging.info(
        f"SCD1 (dim_bodega): {len(actualizadas)} sobrescritas (mismo sk_bodega), "
        f"{len(df_nuevas)} nuevas, {len(comunes) - len(actualizadas)} sin cambios."
    )
    return dim_bodega


def actualizar_dim_tiempo(df_ordenes_silver, engine):
    """Asegura que todas las fechas válidas de pedido y recepción existan en dim_tiempo conformada."""
    dim_existente = pd.read_sql("SELECT * FROM dim_tiempo", con=engine)
    fechas_prev = pd.to_datetime(dim_existente['fecha'], errors='coerce').dropna()

    fechas_ped = pd.to_datetime(df_ordenes_silver['fecha_pedido'], errors='coerce').dropna()
    fechas_rec = pd.to_datetime(df_ordenes_silver['fecha_recepcion'], errors='coerce').dropna()
    fechas_nuevas = pd.concat([fechas_ped, fechas_rec]).dt.normalize()
    fechas_nuevas = fechas_nuevas[fechas_nuevas != pd.Timestamp('1900-01-01')]

    todas = pd.Series(pd.concat([fechas_prev.dt.normalize(), fechas_nuevas]).unique()).sort_values()
    dim_tiempo = pd.DataFrame({'fecha': todas.reset_index(drop=True)})
    dim_tiempo['sk_tiempo'] = dim_tiempo['fecha'].dt.strftime('%Y%m%d').astype(int)
    dim_tiempo['anio'] = dim_tiempo['fecha'].dt.year
    dim_tiempo['mes'] = dim_tiempo['fecha'].dt.month
    dim_tiempo['nombre_mes'] = dim_tiempo['fecha'].dt.strftime('%B')
    dim_tiempo['dia'] = dim_tiempo['fecha'].dt.day
    dim_tiempo['trimestre'] = dim_tiempo['fecha'].dt.quarter
    dim_tiempo['dia_semana'] = dim_tiempo['fecha'].dt.strftime('%A')

    agregadas = len(dim_tiempo) - len(dim_existente)
    if agregadas > 0:
        logging.info(f"dim_tiempo conformada: se incorporaron {agregadas} fechas nuevas de compras.")
    return dim_tiempo


DESCRIPCIONES_ESTADO_ORDEN = {
    'RECIBIDA': 'Orden recibida completa',
    'PARCIAL': 'Orden recibida parcialmente',
    'PENDIENTE': 'Orden pendiente de recepción',
    'CANCELADA': 'Orden cancelada',
}


def construir_dim_estado_orden(df_ordenes_silver, engine):
    """Construye dim_estado_orden con los estados de las órdenes de compra."""
    logging.info("Construyendo dim_estado_orden...")
    codigos = sorted(
        df_ordenes_silver['estado_orden'].fillna('PENDIENTE').astype(str).str.strip().str.upper().unique()
    )
    nuevos = pd.DataFrame({
        'codigo_estado': codigos,
        'descripcion_estado': [DESCRIPCIONES_ESTADO_ORDEN.get(c, f"Orden {c.title()}") for c in codigos],
        'es_cancelada': [1 if c == 'CANCELADA' else 0 for c in codigos],
    })

    tablas = set(inspect(engine).get_table_names())
    cols_dim = (
        set(pd.read_sql("SELECT * FROM dim_estado_orden LIMIT 0", con=engine).columns)
        if 'dim_estado_orden' in tablas else set()
    )
    if not {'sk_estado_orden', 'codigo_estado'} <= cols_dim:
        nuevos.insert(0, 'sk_estado_orden', range(1, len(nuevos) + 1))
        return nuevos

    dim_exist = pd.read_sql("SELECT * FROM dim_estado_orden ORDER BY sk_estado_orden", con=engine)
    faltantes = nuevos[~nuevos['codigo_estado'].isin(dim_exist['codigo_estado'])].copy().reset_index(drop=True)
    sk_sig = int(dim_exist['sk_estado_orden'].max()) + 1 if not dim_exist.empty else 1
    faltantes.insert(0, 'sk_estado_orden', range(sk_sig, sk_sig + len(faltantes)))
    partes = [df for df in (dim_exist, faltantes) if not df.empty]
    return pd.concat(partes, ignore_index=True)[dim_exist.columns]
