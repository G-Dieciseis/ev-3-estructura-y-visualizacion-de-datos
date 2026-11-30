"""Validaciones de calidad Silver, SCD Tipo 1/2 e integridad referencial para compras a proveedores."""

import logging
import pandas as pd
from sqlalchemy import inspect

from .config import SK_DEFAULT, SK_TIEMPO_DEFAULT, DIMENSIONES_CONFORMADAS

COLUMNAS_SCD2_PROV = {'sk_proveedor', 'id_proveedor_origen', 'fecha_inicio', 'fecha_fin', 'es_actual'}
COLUMNAS_HISTORIAL = {'fecha_inicio', 'fecha_fin', 'es_actual'}

# (columna SK en fact_compras_proveedor, tabla dimensión, valor por defecto permitido)
LLAVES_SK_FACT = [
    ('sk_proveedor', 'dim_proveedor', SK_DEFAULT),
    ('sk_bodega', 'dim_bodega', SK_DEFAULT),
    ('sk_producto', 'dim_producto', SK_DEFAULT),
    ('sk_sucursal', 'dim_sucursal', SK_DEFAULT),
    ('sk_estado_orden', 'dim_estado_orden', SK_DEFAULT),
    ('sk_tiempo_pedido', 'dim_tiempo', SK_TIEMPO_DEFAULT),
    ('sk_tiempo_recepcion', 'dim_tiempo', SK_TIEMPO_DEFAULT),
]


def validar_dimensiones_conformadas(engine):
    """Verifica que las dimensiones conformadas compartidas ya existan en la base Gold."""
    tablas = set(inspect(engine).get_table_names())
    faltantes = [t for t in DIMENSIONES_CONFORMADAS if t not in tablas]
    if faltantes:
        logging.error(f"Faltan dimensiones conformadas en Gold: {faltantes}. Ejecute primero pipeline_ventas/02_carga.py.")
        raise RuntimeError(f"Dimensiones conformadas faltantes: {faltantes}")


def validar_silver_compras(df_prov, df_bod, df_oc):
    """Valida reglas de calidad de Capa Silver para proveedores, bodegas y órdenes de compra."""
    logging.info("Ejecutando validaciones Silver de compras a proveedores...")
    errores = []

    req_prov = {
        'id_proveedor_origen', 'rut_proveedor', 'razon_social', 'email_contacto',
        'region', 'condicion_pago', 'categoria_proveedor', 'estado_proveedor', 'fecha_registro',
    }
    req_bod = {
        'id_bodega_origen', 'nombre_bodega', 'region', 'tipo_bodega',
        'capacidad_unidades', 'responsable',
    }
    req_oc = {
        'id_orden_compra', 'fecha_pedido', 'fecha_recepcion', 'id_proveedor',
        'id_bodega', 'sku_producto', 'id_sucursal', 'cantidad_pedida',
        'cantidad_recibida', 'costo_unitario', 'monto_pedido',
        'monto_total_compra', 'estado_orden', 'es_orden_cancelada',
    }

    for nombre, df, req in [
        ('proveedores_silver', df_prov, req_prov),
        ('bodegas_silver', df_bod, req_bod),
        ('ordenes_compra_silver', df_oc, req_oc),
    ]:
        faltantes = req - set(df.columns)
        if faltantes:
            errores.append(f"{nombre}: faltan columnas obligatorias {sorted(faltantes)}.")

    if not errores:
        if df_prov['rut_proveedor'].duplicated().any():
            errores.append("proveedores_silver: existen rut_proveedor duplicados.")
        if df_prov['id_proveedor_origen'].duplicated().any():
            errores.append("proveedores_silver: existen id_proveedor_origen duplicados.")
        if df_bod['id_bodega_origen'].duplicated().any():
            errores.append("bodegas_silver: existen id_bodega_origen duplicados.")
        if (df_bod['capacidad_unidades'] < 0).any():
            errores.append("bodegas_silver: existen capacidades negativas.")
        if df_oc['id_orden_compra'].duplicated().any():
            errores.append("ordenes_compra_silver: existen id_orden_compra duplicados.")
        if df_oc['fecha_pedido'].isna().any():
            errores.append("ordenes_compra_silver: existen fecha_pedido nulas.")
        if (df_oc['cantidad_pedida'] <= 0).any():
            errores.append("ordenes_compra_silver: existen cantidad_pedida <= 0.")
        if (df_oc['cantidad_recibida'] < 0).any():
            errores.append("ordenes_compra_silver: existen cantidad_recibida negativas.")
        if (df_oc['costo_unitario'] <= 0).any():
            errores.append("ordenes_compra_silver: existen costo_unitario <= 0.")
        if (df_oc['monto_total_compra'] < 0).any():
            errores.append("ordenes_compra_silver: existen monto_total_compra negativos.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN SILVER COMPRAS FALLIDA: {err}")
        raise ValueError("Capa Silver de compras no superó las validaciones de calidad.")

    logging.info(
        f"VALIDACIÓN SILVER COMPRAS OK: {len(df_prov)} proveedores, {len(df_bod)} bodegas, "
        f"{len(df_oc)} órdenes de compra."
    )


def validar_dimensiones_compras(dim_proveedor, dim_bodega, dims_conformadas, dim_estado_orden=None):
    """Valida reglas SCD Tipo 2 (dim_proveedor), SCD Tipo 1 (dim_bodega), dim_estado_orden y llaves únicas."""
    logging.info("Ejecutando validaciones de dimensiones de compras (SCD1 y SCD2)...")
    errores = []

    # --- SCD Tipo 2: dim_proveedor ---
    faltantes_scd2 = COLUMNAS_SCD2_PROV - set(dim_proveedor.columns)
    if faltantes_scd2:
        errores.append(f"dim_proveedor: faltan columnas SCD2 {sorted(faltantes_scd2)}.")
    else:
        if dim_proveedor['sk_proveedor'].duplicated().any() or dim_proveedor['sk_proveedor'].isna().any():
            errores.append("dim_proveedor: sk_proveedor tiene duplicados o nulos.")
        vigentes = dim_proveedor[dim_proveedor['es_actual'] == 1]
        cerradas = dim_proveedor[dim_proveedor['es_actual'] == 0]
        if vigentes['id_proveedor_origen'].duplicated().any():
            errores.append("dim_proveedor: existe más de una versión vigente (es_actual=1) por proveedor.")
        if vigentes['fecha_fin'].notna().any():
            errores.append("dim_proveedor: existen versiones vigentes con fecha_fin no nula.")
        if cerradas['fecha_fin'].isna().any():
            errores.append("dim_proveedor: existen versiones cerradas sin fecha_fin.")
        if dim_proveedor['fecha_inicio'].isna().any():
            errores.append("dim_proveedor: existen registros sin fecha_inicio.")
        if not set(dim_proveedor['es_actual'].unique()).issubset({0, 1}):
            errores.append("dim_proveedor: es_actual contiene valores distintos de 0 y 1.")

    # --- SCD Tipo 1: dim_bodega ---
    if not COLUMNAS_HISTORIAL.isdisjoint(set(dim_bodega.columns)):
        errores.append("dim_bodega (SCD1): no debe contener columnas de historial.")
    if dim_bodega['sk_bodega'].duplicated().any() or dim_bodega['sk_bodega'].isna().any():
        errores.append("dim_bodega: sk_bodega tiene duplicados o nulos.")
    if dim_bodega['id_bodega_origen'].duplicated().any() or dim_bodega['id_bodega_origen'].isna().any():
        errores.append("dim_bodega: id_bodega_origen tiene duplicados o nulos.")

    # --- dim_estado_orden ---
    if dim_estado_orden is not None:
        if (
            dim_estado_orden['sk_estado_orden'].duplicated().any()
            or dim_estado_orden['codigo_estado'].duplicated().any()
        ):
            errores.append("dim_estado_orden: sk_estado_orden o codigo_estado tiene duplicados.")

    # --- Dimensiones conformadas ---
    for nombre, llave in [
        ('dim_producto', 'sku_homologado'),
        ('dim_sucursal', 'id_sucursal'),
        ('dim_tiempo', 'sk_tiempo'),
    ]:
        if dims_conformadas[nombre][llave].duplicated().any():
            errores.append(f"{nombre}: la llave '{llave}' tiene duplicados.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN DIMENSIÓN COMPRAS FALLIDA: {err}")
        raise ValueError("Las dimensiones de compras no superaron las validaciones de SCD e integridad.")

    logging.info(
        f"VALIDACIÓN DIMENSIONES COMPRAS OK: dim_proveedor={len(dim_proveedor)} "
        f"(vigentes={int((dim_proveedor['es_actual'] == 1).sum())}), "
        f"dim_bodega={len(dim_bodega)}."
    )


def validar_fact_compras(fact_compras, df_oc, dims):
    """Valida conteo, unicidad, cuadratura de montos e integridad referencial de fact_compras_proveedor."""
    logging.info("Ejecutando validaciones de fact_compras_proveedor...")
    errores = []
    esperado = len(df_oc)

    if len(fact_compras) != esperado:
        errores.append(f"Se esperaban {esperado} registros y se generaron {len(fact_compras)}.")
    if fact_compras['id_orden_compra'].duplicated().any() or fact_compras['id_orden_compra'].isna().any():
        errores.append("Existen id_orden_compra duplicados o nulos.")
    if fact_compras['sk_compra'].duplicated().any() or fact_compras['sk_compra'].isna().any():
        errores.append("Existen sk_compra duplicados o nulos.")
    if (fact_compras['cantidad_pedida'] <= 0).any():
        errores.append("Existen cantidad_pedida <= 0.")
    if (fact_compras['cantidad_recibida'] < 0).any():
        errores.append("Existen cantidad_recibida negativas.")
    if (fact_compras['costo_unitario'] <= 0).any():
        errores.append("Existen costo_unitario <= 0.")
    if fact_compras['monto_total_compra'].sum() != df_oc['monto_total_compra'].sum():
        errores.append(
            f"Descuadre de monto_total_compra: fact={fact_compras['monto_total_compra'].sum()} "
            f"vs Silver={df_oc['monto_total_compra'].sum()}."
        )
    if fact_compras['monto_pedido'].sum() != df_oc['monto_pedido'].sum():
        errores.append(
            f"Descuadre de monto_pedido: fact={fact_compras['monto_pedido'].sum()} "
            f"vs Silver={df_oc['monto_pedido'].sum()}."
        )

    # Integridad referencial en las 6 Surrogate Keys
    for col_fact, nombre_dim, default in LLAVES_SK_FACT:
        col_dim = 'sk_tiempo' if nombre_dim == 'dim_tiempo' else col_fact
        if fact_compras[col_fact].isna().any():
            errores.append(f"{col_fact}: existen valores nulos.")
            continue
        validas = set(dims[nombre_dim][col_dim]) | {default}
        invalidas = ~fact_compras[col_fact].isin(validas)
        if invalidas.any():
            errores.append(f"{col_fact}: {int(invalidas.sum())} llaves no existen en {nombre_dim}.")
        sin_match = int((fact_compras[col_fact] == default).sum())
        logging.info(f"VALIDACIÓN {col_fact}: {sin_match} registros con valor por defecto ({default}).")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN FACT_COMPRAS FALLIDA: {err}")
        raise ValueError("fact_compras_proveedor no superó las validaciones. No se cargó la tabla.")

    logging.info(
        f"VALIDACIÓN FACT_COMPRAS OK: {len(fact_compras)} órdenes, "
        f"{int(fact_compras['cantidad_recibida'].sum())}/{int(fact_compras['cantidad_pedida'].sum())} unidades recibidas, "
        f"monto total compra {fact_compras['monto_total_compra'].sum()}."
    )


def validar_carga_sqlite(engine, conteos_esperados):
    """Verifica tras la escritura en SQLite que cada tabla quedó con el conteo esperado."""
    errores = []
    for tabla, esperado in conteos_esperados.items():
        actual = int(pd.read_sql(f"SELECT COUNT(*) AS n FROM {tabla}", con=engine)['n'].iloc[0])
        if actual != esperado:
            errores.append(f"Tabla '{tabla}' quedó con {actual} filas; se esperaban {esperado}.")
    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN POST-CARGA COMPRAS FALLIDA: {err}")
        raise ValueError("Error de cuadratura post-carga en SQLite para compras a proveedores.")
    logging.info("VALIDACIÓN POST-CARGA SQLITE (COMPRAS) OK: todos los conteos coinciden.")
