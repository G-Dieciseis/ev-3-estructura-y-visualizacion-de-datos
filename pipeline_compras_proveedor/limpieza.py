"""Limpieza Bronze -> Silver para proveedores, bodegas y órdenes de compra."""

import os
import logging
import pandas as pd

from .config import BRONZE_DIR, SILVER_DIR, FORMATOS_FECHA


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


def limpiar_proveedores(df_proveedores):
    """Normaliza proveedores, deduplica por RUT y devuelve (df_limpio, mapa_ids_duplicados)."""
    df = df_proveedores.copy()
    df['id_proveedor_origen'] = df['id_proveedor_origen'].astype(str).str.strip().str.upper()
    df['rut_proveedor'] = df['rut_proveedor'].astype(str).str.strip()
    df['razon_social'] = df['razon_social'].astype(str).str.strip().apply(
        lambda s: s.title() if s.islower() else s
    )
    df['email_contacto'] = df['email_contacto'].astype(str).str.strip().str.lower()
    df['region'] = df['region'].fillna('Sin Región').astype(str).str.strip()
    df['condicion_pago'] = df['condicion_pago'].fillna('30 días').astype(str).str.strip()
    df['categoria_proveedor'] = df['categoria_proveedor'].fillna('Nacional').astype(str).str.strip()
    df['estado_proveedor'] = df['estado_proveedor'].fillna('ACTIVO').astype(str).str.strip().str.upper()

    filas_ini = len(df)
    id_conservado = df.groupby('rut_proveedor', sort=False)['id_proveedor_origen'].transform('first')
    mapa_ids = dict(zip(df['id_proveedor_origen'], id_conservado))
    df = df.drop_duplicates(subset=['rut_proveedor'], keep='first').reset_index(drop=True)
    duplicados = filas_ini - len(df)
    logging.info(f"PROVEEDORES: Se eliminaron {duplicados} registros duplicados (RUT).")
    return df, mapa_ids


def limpiar_bodegas(df_bodegas):
    """Normaliza bodegas, imputa regiones nulas y deduplica por id_bodega_origen (keep='last')."""
    df = df_bodegas.copy()
    df['id_bodega_origen'] = df['id_bodega_origen'].astype(str).str.strip().str.upper()
    df['nombre_bodega'] = df['nombre_bodega'].astype(str).str.strip().str.title()
    df['region'] = df['region'].fillna('Sin Región').astype(str).str.strip()
    df['tipo_bodega'] = df['tipo_bodega'].fillna('Bodega Regional').astype(str).str.strip()
    df['capacidad_unidades'] = (
        pd.to_numeric(df['capacidad_unidades'], errors='coerce')
        .fillna(0)
        .clip(lower=0)
        .astype(int)
    )
    df['responsable'] = df['responsable'].fillna('Sin Asignar').astype(str).str.strip().str.title()

    filas_ini = len(df)
    df = df.drop_duplicates(subset=['id_bodega_origen'], keep='last').reset_index(drop=True)
    duplicados = filas_ini - len(df)
    logging.info(f"BODEGAS: Se eliminaron {duplicados} registros duplicados (id_bodega_origen).")
    return df


def limpiar_ordenes_compra(df_ordenes, mapa_ids_proveedores=None):
    """Limpia y estandariza órdenes de compra: fechas, SKUs, proveedores, costos, cantidades y métricas."""
    df = df_ordenes.copy()
    mapa_ids_proveedores = mapa_ids_proveedores or {}

    df['id_orden_compra'] = df['id_orden_compra'].astype(str).str.strip().str.upper()

    # Fechas con lectura explícita por formato
    fechas_ped = parsear_fechas(df['fecha_pedido'])
    fechas_ped_nulas = int(fechas_ped.isna().sum())
    df['fecha_pedido'] = fechas_ped.dt.strftime('%Y-%m-%d %H:%M:%S').fillna('1900-01-01 00:00:00')

    fechas_rec = parsear_fechas(df['fecha_recepcion'])
    df['fecha_recepcion'] = fechas_rec.dt.strftime('%Y-%m-%d %H:%M:%S')

    # Lead time en días (solo cuando ambas fechas son válidas)
    dias = (fechas_rec - fechas_ped).dt.days
    df['dias_entrega'] = dias.where(dias.notna() & (dias >= 0))

    # Homologación SKU y llaves
    df['sku_producto'] = df['sku_producto'].apply(estandarizar_sku)
    df['id_sucursal'] = pd.to_numeric(df['id_sucursal'], errors='coerce').fillna(-1).astype(int)
    df['id_bodega'] = df['id_bodega'].apply(
        lambda x: str(x).strip().upper() if pd.notna(x) and str(x).strip() else None
    )

    # Normalizar y reasignar IDs de proveedores duplicados al ID conservado por RUT
    df['id_proveedor'] = df['id_proveedor'].apply(
        lambda x: str(x).strip().upper() if pd.notna(x) and str(x).strip() else None
    )
    dups = {k for k, v in mapa_ids_proveedores.items() if k != v}
    reasignadas = int(df['id_proveedor'].isin(dups).sum())
    df['id_proveedor'] = df['id_proveedor'].replace(mapa_ids_proveedores)

    # Estado, cantidades y costos
    df['estado_orden'] = df['estado_orden'].fillna('PENDIENTE').astype(str).str.strip().str.upper()
    df['cantidad_pedida'] = pd.to_numeric(df['cantidad_pedida'], errors='coerce').fillna(1).abs().astype(int)
    df.loc[df['cantidad_pedida'] == 0, 'cantidad_pedida'] = 1

    cant_rec = pd.to_numeric(df['cantidad_recibida'], errors='coerce').fillna(0).abs().astype(int)
    # Órdenes pendientes o canceladas no tienen recepción efectiva
    sin_recepcion = df['estado_orden'].isin(['PENDIENTE', 'CANCELADA'])
    cant_rec = cant_rec.where(~sin_recepcion, 0)
    df['cantidad_recibida'] = cant_rec

    df['costo_unitario'] = pd.to_numeric(df['costo_unitario'], errors='coerce').fillna(0).abs().astype(int)
    df['monto_pedido'] = (df['cantidad_pedida'] * df['costo_unitario']).astype(int)
    df['monto_total_compra'] = (df['cantidad_recibida'] * df['costo_unitario']).astype(int)
    df['es_orden_cancelada'] = df['estado_orden'] == 'CANCELADA'

    logging.info(
        f"ORDENES_COMPRA: {len(df)} registros limpiados ({fechas_ped_nulas} fechas pedido inválidas, "
        f"{reasignadas} órdenes reasignadas desde proveedores duplicados, "
        f"{int(df['es_orden_cancelada'].sum())} canceladas)."
    )
    return df


def ejecutar_limpieza_compras(bronze_dir=BRONZE_DIR, silver_dir=SILVER_DIR):
    """Ejecuta el paso Bronze -> Silver completo para compras a proveedores."""
    os.makedirs(silver_dir, exist_ok=True)
    try:
        df_prov_raw = pd.read_csv(os.path.join(bronze_dir, 'proveedores_compras.csv'))
        df_bod_raw = pd.read_csv(os.path.join(bronze_dir, 'bodegas_operaciones.csv'))
        df_oc_raw = pd.read_csv(os.path.join(bronze_dir, 'ordenes_compra.csv'))
        logging.info(
            f"Cargados archivos Bronze de compras: proveedores={len(df_prov_raw)}, "
            f"bodegas={len(df_bod_raw)}, ordenes_compra={len(df_oc_raw)}."
        )
    except Exception as e:
        logging.error(f"Error al leer archivos Bronze de compras: {str(e)}", exc_info=True)
        raise e

    df_prov, mapa_ids_prov = limpiar_proveedores(df_prov_raw)
    df_bod = limpiar_bodegas(df_bod_raw)
    df_oc = limpiar_ordenes_compra(df_oc_raw, mapa_ids_prov)

    df_prov.to_csv(os.path.join(silver_dir, 'proveedores_silver.csv'), index=False, encoding='utf-8-sig')
    df_bod.to_csv(os.path.join(silver_dir, 'bodegas_silver.csv'), index=False, encoding='utf-8-sig')
    df_oc.to_csv(os.path.join(silver_dir, 'ordenes_compra_silver.csv'), index=False, encoding='utf-8-sig')
    logging.info(f"Archivos Silver de compras guardados en '{silver_dir}'.")

    return df_prov, df_bod, df_oc
