"""Construcción de dim_estado_stock y actualización de dim_tiempo conformada para inventario."""

import logging
import pandas as pd
from sqlalchemy import inspect

CATALOGO_ESTADO_STOCK = [
    ('QUIEBRE', 'Sin existencias (quiebre de stock)', 1, 1),
    ('CRITICO', 'Stock en o bajo nivel de reorden', 1, 2),
    ('OPTIMO', 'Stock dentro de rango operativo', 0, 3),
    ('SOBRESTOCK', 'Stock sobre techo operativo (baja rotación)', 0, 4),
]


def construir_dim_estado_stock(engine):
    """Construye o preserva dim_estado_stock con los estados operativos de inventario."""
    logging.info("Construyendo dim_estado_stock...")
    catalogo = pd.DataFrame(
        CATALOGO_ESTADO_STOCK,
        columns=['codigo_estado', 'descripcion_estado', 'requiere_reposicion', 'prioridad_alerta'],
    )

    tablas = set(inspect(engine).get_table_names())
    cols_dim = (
        set(pd.read_sql("SELECT * FROM dim_estado_stock LIMIT 0", con=engine).columns)
        if 'dim_estado_stock' in tablas else set()
    )

    if not {'sk_estado_stock', 'codigo_estado'} <= cols_dim:
        catalogo.insert(0, 'sk_estado_stock', range(1, len(catalogo) + 1))
        logging.info(f"dim_estado_stock: carga inicial de {len(catalogo)} estados.")
        return catalogo

    dim_exist = pd.read_sql("SELECT * FROM dim_estado_stock ORDER BY sk_estado_stock", con=engine)
    faltantes = catalogo[~catalogo['codigo_estado'].isin(dim_exist['codigo_estado'])].copy().reset_index(drop=True)
    sk_sig = int(dim_exist['sk_estado_stock'].max()) + 1 if not dim_exist.empty else 1
    faltantes.insert(0, 'sk_estado_stock', range(sk_sig, sk_sig + len(faltantes)))
    partes = [df for df in (dim_exist, faltantes) if not df.empty]
    return pd.concat(partes, ignore_index=True)[dim_exist.columns]


def actualizar_dim_tiempo(df_inv_silver, engine):
    """Asegura que todas las fechas de corte mensual existan en dim_tiempo conformada."""
    dim_existente = pd.read_sql("SELECT * FROM dim_tiempo", con=engine)
    fechas_prev = pd.to_datetime(dim_existente['fecha'], errors='coerce').dropna()

    fechas_inv = pd.to_datetime(df_inv_silver['fecha_corte'], errors='coerce').dropna().dt.normalize()
    fechas_inv = fechas_inv[fechas_inv != pd.Timestamp('1900-01-01')]

    todas = pd.Series(pd.concat([fechas_prev.dt.normalize(), fechas_inv]).unique()).sort_values()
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
        logging.info(f"dim_tiempo conformada: se incorporaron {agregadas} fechas nuevas de inventario.")
    return dim_tiempo
