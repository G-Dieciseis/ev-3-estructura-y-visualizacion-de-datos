import os
import sys
import logging
import pandas as pd
import numpy as np
from datetime import datetime
from sqlalchemy import create_engine, text, inspect

# =============================================================================
# 1. CONFIGURACIÓN DE RUTAS Y LOGGING
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from validaciones import (
    SK_DEFAULT,
    SK_TIEMPO_DEFAULT,
    validar_silver,
    validar_dimensiones,
    validar_fact_ventas,
    validar_carga_sqlite,
)

SILVER_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'data', 'capa_silver'))
LOG_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'logs'))

os.makedirs(LOG_DIR, exist_ok=True)

LOG_FILE = os.path.join(LOG_DIR, 'etl_process.log')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

logging.info("==================================================")
logging.info("INICIANDO PROCESO ETL - CAPA GOLD (MODELO DIMENSIONAL & SQLITE)")
logging.info("==================================================")

# =============================================================================
# 2. CONEXIÓN A SQLITE
# =============================================================================
db_path = os.path.abspath(os.path.join(BASE_DIR, '..', 'data', 'capa_gold', 'dataretail360_gold.db'))
os.makedirs(os.path.dirname(db_path), exist_ok=True)
engine = create_engine(f"sqlite:///{db_path}")
tablas_existentes = set(inspect(engine).get_table_names())

# =============================================================================
# 3. LECTURA Y VALIDACIÓN DE DATOS CAPA SILVER
# =============================================================================
try:
    df_clientes = pd.read_csv(os.path.join(SILVER_DIR, 'clientes_silver.csv'))
    df_productos = pd.read_csv(os.path.join(SILVER_DIR, 'productos_silver.csv'))
    df_ventas = pd.read_csv(os.path.join(SILVER_DIR, 'ventas_silver.csv'))
    df_inventario = pd.read_csv(os.path.join(SILVER_DIR, 'inventario_silver.csv'))
    logging.info("Archivos de Capa Silver cargados correctamente.")
except Exception as e:
    logging.error(f"Error al leer archivos de Capa Silver: {str(e)}")
    raise e

validar_silver(df_clientes, df_productos, df_ventas, df_inventario)

# =============================================================================
# 4. CONSTRUCCIÓN DE DIMENSIONES (MODELO ESTRELLA)
# =============================================================================

# A. Dimensión Cliente (SCD Tipo 2: Histórico de Cambios)
logging.info("Construyendo dim_cliente (SCD Tipo 2)...")
clientes_silver = df_clientes.rename(columns={'id_cliente_mkt': 'id_cliente_origen'})

ATRIBUTOS_SCD2 = ['nombre_completo', 'email', 'rut_cliente']
fecha_proceso = datetime.now().strftime('%Y-%m-%d')


def _versiones_nuevas(df, fecha_inicio, sk_inicial):
    """Arma filas vigentes (es_actual = 1) con surrogate keys correlativas desde sk_inicial."""
    df = df.copy()
    df['fecha_inicio'] = fecha_inicio
    df['fecha_fin'] = None
    df['es_actual'] = 1
    df.insert(0, 'sk_cliente', range(sk_inicial, sk_inicial + len(df)))
    return df


def _normalizar(df, columnas):
    return df[columnas].fillna('').astype(str)


def _construir_dim_catalogo(df_nuevos, tabla, col_sk, col_nk):
    """Construye una dimensión de catálogo preservando surrogate keys existentes."""
    cols_exist = set(pd.read_sql(f"SELECT * FROM {tabla} LIMIT 0", con=engine).columns) \
        if tabla in tablas_existentes else set()
    if not {col_sk, col_nk} <= cols_exist:
        dim = df_nuevos.copy().reset_index(drop=True)
        dim.insert(0, col_sk, range(1, len(dim) + 1))
        return dim
    dim_exist = pd.read_sql(f"SELECT * FROM {tabla} ORDER BY {col_sk}", con=engine)
    faltantes = df_nuevos[~df_nuevos[col_nk].isin(dim_exist[col_nk])].copy().reset_index(drop=True)
    sk_sig = int(dim_exist[col_sk].max()) + 1 if not dim_exist.empty else 1
    faltantes.insert(0, col_sk, range(sk_sig, sk_sig + len(faltantes)))
    partes = [df for df in (dim_exist, faltantes) if not df.empty]
    return pd.concat(partes, ignore_index=True)[dim_exist.columns]


columnas_dim_cli = set(pd.read_sql("SELECT * FROM dim_cliente LIMIT 0", con=engine).columns) \
    if 'dim_cliente' in tablas_existentes else set()

if not {'sk_cliente', 'id_cliente_origen', 'es_actual', 'fecha_fin'} <= columnas_dim_cli:
    dim_cliente = _versiones_nuevas(
        clientes_silver, clientes_silver['fecha_registro'].fillna('2025-01-01').values, 1)
    logging.info(f"SCD2: carga inicial de {len(dim_cliente)} clientes.")
else:
    dim_existente = pd.read_sql("SELECT * FROM dim_cliente ORDER BY sk_cliente", con=engine)
    vigentes = dim_existente[dim_existente['es_actual'] == 1].set_index('id_cliente_origen')
    silver_idx = clientes_silver.set_index('id_cliente_origen')
    ids_historicos = set(dim_existente['id_cliente_origen'])

    no_vigentes_ids = silver_idx.index.difference(vigentes.index)
    nuevos_ids = no_vigentes_ids.difference(ids_historicos)
    reactivados_ids = no_vigentes_ids.intersection(ids_historicos)

    comunes = silver_idx.index.intersection(vigentes.index)
    distintos = (
        _normalizar(silver_idx.loc[comunes], ATRIBUTOS_SCD2)
        != _normalizar(vigentes.loc[comunes], ATRIBUTOS_SCD2)
    ).any(axis=1)
    cambiados_ids = comunes[distintos.values]
    bajas_ids = vigentes.index.difference(silver_idx.index)

    cerrar = dim_existente['id_cliente_origen'].isin(cambiados_ids.union(bajas_ids)) & \
        (dim_existente['es_actual'] == 1)
    dim_existente.loc[cerrar, 'es_actual'] = 0
    dim_existente.loc[cerrar, 'fecha_fin'] = fecha_proceso

    sk_siguiente = int(dim_existente['sk_cliente'].max()) + 1 if not dim_existente.empty else 1

    altas = clientes_silver[clientes_silver['id_cliente_origen'].isin(nuevos_ids)]
    df_altas = _versiones_nuevas(altas, altas['fecha_registro'].fillna('2025-01-01').values, sk_siguiente)
    sk_siguiente += len(df_altas)

    reactivados = clientes_silver[clientes_silver['id_cliente_origen'].isin(reactivados_ids)]
    df_reactivados = _versiones_nuevas(reactivados, fecha_proceso, sk_siguiente)
    sk_siguiente += len(df_reactivados)

    cambios = clientes_silver[clientes_silver['id_cliente_origen'].isin(cambiados_ids)]
    df_cambios = _versiones_nuevas(cambios, fecha_proceso, sk_siguiente)

    partes = [df for df in (dim_existente, df_altas, df_reactivados, df_cambios) if not df.empty]
    dim_cliente = pd.concat(partes, ignore_index=True)[dim_existente.columns]
    logging.info(
        f"SCD2: {len(df_altas)} clientes nuevos, {len(df_reactivados)} reactivados, "
        f"{len(df_cambios)} con cambios versionados, {len(comunes) - len(df_cambios)} sin cambios, "
        f"{len(bajas_ids)} cerrados por no existir en Silver."
    )

dim_cliente_vigente = dim_cliente[dim_cliente['es_actual'] == 1]

# B. Dimensión Producto (SCD Tipo 1: Sobrescribe sin historial, preservando sk_producto)
logging.info("Construyendo dim_producto (SCD Tipo 1)...")
ATRIBUTOS_SCD1_PROD = ['nombre_producto', 'categoria', 'precio_unitario']
productos_silver = (
    df_productos[['sku_homologado'] + ATRIBUTOS_SCD1_PROD]
    .drop_duplicates(subset=['sku_homologado'], keep='last')
    .reset_index(drop=True)
)

columnas_dim_prod = set(pd.read_sql("SELECT * FROM dim_producto LIMIT 0", con=engine).columns) \
    if 'dim_producto' in tablas_existentes else set()

if not {'sk_producto', 'sku_homologado'} <= columnas_dim_prod:
    dim_producto = productos_silver.copy()
    dim_producto.insert(0, 'sk_producto', range(1, len(dim_producto) + 1))
    logging.info(f"SCD1 (dim_producto): carga inicial de {len(dim_producto)} productos.")
else:
    dim_prod_existente = pd.read_sql("SELECT * FROM dim_producto ORDER BY sk_producto", con=engine)
    exist_idx = dim_prod_existente.set_index('sku_homologado')
    silver_prod_idx = productos_silver.set_index('sku_homologado')

    comunes_prod = silver_prod_idx.index.intersection(exist_idx.index)
    nuevos_prod = silver_prod_idx.index.difference(exist_idx.index)

    cambios_mask = (
        _normalizar(silver_prod_idx.loc[comunes_prod], ATRIBUTOS_SCD1_PROD)
        != _normalizar(exist_idx.loc[comunes_prod], ATRIBUTOS_SCD1_PROD)
    ).any(axis=1)
    actualizados_skus = comunes_prod[cambios_mask.values]
    for sku in actualizados_skus:
        for col in ATRIBUTOS_SCD1_PROD:
            exist_idx.loc[sku, col] = silver_prod_idx.loc[sku, col]

    dim_prod_actualizada = exist_idx.reset_index()[dim_prod_existente.columns]

    sk_prod_sig = int(dim_prod_actualizada['sk_producto'].max()) + 1 if not dim_prod_actualizada.empty else 1
    df_prod_nuevos = productos_silver[productos_silver['sku_homologado'].isin(nuevos_prod)].copy()
    df_prod_nuevos.insert(0, 'sk_producto', range(sk_prod_sig, sk_prod_sig + len(df_prod_nuevos)))

    partes_prod = [df for df in (dim_prod_actualizada, df_prod_nuevos) if not df.empty]
    dim_producto = pd.concat(partes_prod, ignore_index=True)[dim_prod_existente.columns]
    logging.info(
        f"SCD1 (dim_producto): {len(actualizados_skus)} sobrescritos (mismo sk_producto), "
        f"{len(df_prod_nuevos)} nuevos, {len(comunes_prod) - len(actualizados_skus)} sin cambios."
    )

# C. Dimensión Sucursal (preservando sk_sucursal si ya existe)
logging.info("Construyendo dim_sucursal...")
sucursales_unicas = pd.DataFrame({'id_sucursal': pd.unique(df_ventas['id_sucursal'])})
sucursales_unicas['nombre_sucursal'] = sucursales_unicas['id_sucursal'].apply(
    lambda x: "Canal Digital / Sin Asignar" if x == -1 else f"Sucursal Centro #{int(x)}"
)
dim_sucursal = _construir_dim_catalogo(sucursales_unicas, 'dim_sucursal', 'sk_sucursal', 'id_sucursal')

# D. Dimensión Canal (conformada)
logging.info("Construyendo dim_canal...")
df_ventas['canal_venta_norm'] = df_ventas['canal_venta'].fillna('Sin Canal').astype(str).str.strip()
canales_unicos = pd.DataFrame({'nombre_canal': sorted(df_ventas['canal_venta_norm'].unique())})
canales_unicos['tipo_canal'] = canales_unicos['nombre_canal'].apply(
    lambda c: 'Físico' if 'tienda' in c.lower() else 'Digital'
)
dim_canal = _construir_dim_catalogo(canales_unicos, 'dim_canal', 'sk_canal', 'nombre_canal')

# E. Dimensión Estado de Transacción (conformada)
logging.info("Construyendo dim_estado_transaccion...")
DESCRIPCIONES_ESTADO_TRX = {
    'COMPLETADA': 'Transacción completada',
    'ANULADA': 'Transacción anulada',
    'PENDIENTE': 'Transacción pendiente',
}
df_ventas['estado_trx_norm'] = (
    df_ventas['estado_transaccion'].fillna('DESCONOCIDO').astype(str).str.strip().str.upper()
)
estados_unicos = pd.DataFrame({'codigo_estado': sorted(df_ventas['estado_trx_norm'].unique())})
estados_unicos['descripcion_estado'] = estados_unicos['codigo_estado'].map(
    lambda e: DESCRIPCIONES_ESTADO_TRX.get(e, f"Estado {e.title()}")
)
dim_estado_transaccion = _construir_dim_catalogo(
    estados_unicos, 'dim_estado_transaccion', 'sk_estado_transaccion', 'codigo_estado'
)

# F. Dimensión Tiempo (union de fechas existentes y nuevas)
logging.info("Construyendo dim_tiempo...")
df_ventas['fecha_dt'] = pd.to_datetime(df_ventas['fecha_venta'], errors='coerce')
fechas_unicas = pd.to_datetime(df_ventas['fecha_dt'].dt.date.dropna().unique())

if 'dim_tiempo' in tablas_existentes:
    dim_tiempo_existente = pd.read_sql("SELECT fecha FROM dim_tiempo", con=engine)
    fechas_prev = pd.to_datetime(dim_tiempo_existente['fecha'], errors='coerce').dropna()
    fechas_todas = pd.Series(pd.concat([pd.Series(fechas_prev), pd.Series(fechas_unicas)]).unique()).sort_values()
else:
    fechas_todas = pd.Series(fechas_unicas).sort_values()

dim_tiempo = pd.DataFrame({'fecha': fechas_todas.reset_index(drop=True)})
dim_tiempo['sk_tiempo'] = dim_tiempo['fecha'].dt.strftime('%Y%m%d').astype(int)
dim_tiempo['anio'] = dim_tiempo['fecha'].dt.year
dim_tiempo['mes'] = dim_tiempo['fecha'].dt.month
dim_tiempo['nombre_mes'] = dim_tiempo['fecha'].dt.strftime('%B')
dim_tiempo['dia'] = dim_tiempo['fecha'].dt.day
dim_tiempo['trimestre'] = dim_tiempo['fecha'].dt.quarter
dim_tiempo['dia_semana'] = dim_tiempo['fecha'].dt.strftime('%A')

# Validar todas las dimensiones y reglas SCD antes de construir la tabla de hechos
validar_dimensiones(
    dim_cliente, dim_producto, dim_sucursal, dim_tiempo, dim_canal, dim_estado_transaccion
)

# =============================================================================
# 5. CONSTRUCCIÓN Y VALIDACIÓN DE LA TABLA DE HECHOS (fact_ventas)
# =============================================================================
logging.info("Construyendo fact_ventas con Surrogate Keys...")

df_fact = df_ventas.copy()
df_fact['fecha_solo_dia'] = df_fact['fecha_dt'].dt.date

# Mapeo de Surrogate Keys via Joins
df_fact = df_fact.merge(
    dim_cliente_vigente[['sk_cliente', 'id_cliente_origen']],
    left_on='id_cliente',
    right_on='id_cliente_origen',
    how='left'
)

df_fact = df_fact.merge(
    dim_producto[['sk_producto', 'sku_homologado']],
    left_on='sku_producto',
    right_on='sku_homologado',
    how='left'
)

df_fact = df_fact.merge(
    dim_sucursal[['sk_sucursal', 'id_sucursal']],
    on='id_sucursal',
    how='left'
)

df_fact = df_fact.merge(
    dim_canal[['sk_canal', 'nombre_canal']],
    left_on='canal_venta_norm',
    right_on='nombre_canal',
    how='left'
)

df_fact = df_fact.merge(
    dim_estado_transaccion[['sk_estado_transaccion', 'codigo_estado']],
    left_on='estado_trx_norm',
    right_on='codigo_estado',
    how='left'
)

df_fact['fecha_solo_dia_dt'] = pd.to_datetime(df_fact['fecha_solo_dia'])
df_fact = df_fact.merge(
    dim_tiempo[['sk_tiempo', 'fecha']],
    left_on='fecha_solo_dia_dt',
    right_on='fecha',
    how='left'
)

# Imputar llaves no encontradas a valor por defecto (-1 / 19000101)
df_fact['sk_cliente'] = df_fact['sk_cliente'].fillna(SK_DEFAULT).astype(int)
df_fact['sk_producto'] = df_fact['sk_producto'].fillna(SK_DEFAULT).astype(int)
df_fact['sk_sucursal'] = df_fact['sk_sucursal'].fillna(SK_DEFAULT).astype(int)
df_fact['sk_canal'] = df_fact['sk_canal'].fillna(SK_DEFAULT).astype(int)
df_fact['sk_estado_transaccion'] = df_fact['sk_estado_transaccion'].fillna(SK_DEFAULT).astype(int)
df_fact['sk_tiempo'] = df_fact['sk_tiempo'].fillna(SK_TIEMPO_DEFAULT).astype(int)

# Preservar la sk_cliente histórica en ventas ya existentes en Gold (clave para SCD Tipo 2)
if 'fact_ventas' in tablas_existentes:
    cols_fact_prev = set(pd.read_sql("SELECT * FROM fact_ventas LIMIT 0", con=engine).columns)
    if {'id_transaccion', 'sk_cliente'} <= cols_fact_prev:
        fact_prev = pd.read_sql("SELECT id_transaccion, sk_cliente FROM fact_ventas", con=engine)
        sks_validas = set(dim_cliente['sk_cliente'])
        fact_prev_valid = fact_prev[
            (fact_prev['sk_cliente'] != SK_DEFAULT) & (fact_prev['sk_cliente'].isin(sks_validas))
        ]
        mapa_sk_hist = dict(zip(fact_prev_valid['id_transaccion'], fact_prev_valid['sk_cliente']))
        sk_hist = df_fact['id_transaccion'].map(mapa_sk_hist)
        preservadas = int((sk_hist.notna() & (sk_hist != df_fact['sk_cliente'])).sum())
        df_fact['sk_cliente'] = sk_hist.fillna(df_fact['sk_cliente']).astype(int)
        if preservadas:
            logging.info(
                f"SCD2 (fact_ventas): {preservadas} ventas históricas conservaron su sk_cliente original."
            )

# Seleccionar llaves sustitutas y métricas numéricas
fact_ventas = df_fact[[
    'id_transaccion',
    'sk_cliente',
    'sk_producto',
    'sk_sucursal',
    'sk_canal',
    'sk_estado_transaccion',
    'sk_tiempo',
    'cantidad',
    'monto_total_limpio',
    'es_anulacion_o_devolucion'
]].rename(columns={'monto_total_limpio': 'monto_total'})

dims_para_validar = {
    'dim_cliente': dim_cliente,
    'dim_producto': dim_producto,
    'dim_sucursal': dim_sucursal,
    'dim_canal': dim_canal,
    'dim_estado_transaccion': dim_estado_transaccion,
    'dim_tiempo': dim_tiempo,
}
validar_fact_ventas(fact_ventas, df_ventas, dims_para_validar)

# =============================================================================
# 6. CARGA A SQLite (CAPA GOLD) + ÍNDICES + VALIDACIÓN POST-CARGA
# =============================================================================
try:
    logging.info("Cargando tablas a la base de datos SQLite...")

    with engine.begin() as conn:
        dim_cliente.to_sql('dim_cliente', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_cliente' cargada.")

        dim_producto.to_sql('dim_producto', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_producto' cargada.")

        dim_sucursal.to_sql('dim_sucursal', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_sucursal' cargada.")

        dim_canal.to_sql('dim_canal', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_canal' cargada.")

        dim_estado_transaccion.to_sql('dim_estado_transaccion', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_estado_transaccion' cargada.")

        dim_tiempo.to_sql('dim_tiempo', con=conn, if_exists='replace', index=False)
        logging.info("[OK] Tabla 'dim_tiempo' cargada.")

        fact_ventas.to_sql('fact_ventas', con=conn, if_exists='replace', index=False)
        logging.info(f"[OK] Tabla 'fact_ventas' cargada ({len(fact_ventas)} registros).")

        for ddl in (
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_cliente ON fact_ventas (sk_cliente)",
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_producto ON fact_ventas (sk_producto)",
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_sucursal ON fact_ventas (sk_sucursal)",
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_canal ON fact_ventas (sk_canal)",
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_estado ON fact_ventas (sk_estado_transaccion)",
            "CREATE INDEX IF NOT EXISTS idx_fact_ventas_tiempo ON fact_ventas (sk_tiempo)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_fact_ventas_trx ON fact_ventas (id_transaccion)",
            "CREATE INDEX IF NOT EXISTS idx_dim_cliente_origen_actual ON dim_cliente (id_cliente_origen, es_actual)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_producto_sku ON dim_producto (sku_homologado)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_canal_nombre ON dim_canal (nombre_canal)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_dim_estado_trx_codigo ON dim_estado_transaccion (codigo_estado)",
        ):
            conn.execute(text(ddl))
        logging.info("[OK] Índices analíticos creados en SQLite.")

    validar_carga_sqlite(engine, {
        'dim_cliente': len(dim_cliente),
        'dim_producto': len(dim_producto),
        'dim_sucursal': len(dim_sucursal),
        'dim_canal': len(dim_canal),
        'dim_estado_transaccion': len(dim_estado_transaccion),
        'dim_tiempo': len(dim_tiempo),
        'fact_ventas': len(fact_ventas),
    })

except Exception as e:
    logging.error(f"Error durante la carga a SQLite: {str(e)}")
    raise e

logging.info("==================================================")
logging.info("PROCESO ETL CAPA GOLD FINALIZADO EXITOSAMENTE")
logging.info("==================================================")
