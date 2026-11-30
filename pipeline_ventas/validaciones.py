"""Validaciones de calidad, SCD e integridad referencial para pipeline_ventas."""

import logging
import pandas as pd

SK_DEFAULT = -1
SK_TIEMPO_DEFAULT = 19000101

COLUMNAS_SCD2 = {'sk_cliente', 'id_cliente_origen', 'fecha_inicio', 'fecha_fin', 'es_actual'}
COLUMNAS_HISTORIAL = {'fecha_inicio', 'fecha_fin', 'es_actual'}
COLUMNAS_PROHIBIDAS_FACT = {'canal_venta', 'estado_transaccion'}

# (columna SK en fact_ventas, tabla de dimensión, valor por defecto permitido)
LLAVES_SK_FACT = [
    ('sk_cliente', 'dim_cliente', SK_DEFAULT),
    ('sk_producto', 'dim_producto', SK_DEFAULT),
    ('sk_sucursal', 'dim_sucursal', SK_DEFAULT),
    ('sk_canal', 'dim_canal', SK_DEFAULT),
    ('sk_estado_transaccion', 'dim_estado_transaccion', SK_DEFAULT),
    ('sk_tiempo', 'dim_tiempo', SK_TIEMPO_DEFAULT),
]


def validar_silver(df_clientes, df_productos, df_ventas, df_inventario):
    """Valida reglas de calidad básicas de los DataFrames de Capa Silver."""
    logging.info("Ejecutando validaciones de Capa Silver...")
    errores = []

    req_clientes = {'id_cliente_mkt', 'nombre_completo', 'email', 'rut_cliente', 'fecha_registro'}
    req_productos = {'sku_homologado', 'nombre_producto', 'categoria', 'precio_unitario'}
    req_ventas = {
        'id_transaccion', 'fecha_venta', 'id_cliente', 'sku_producto',
        'canal_venta', 'id_sucursal', 'cantidad', 'monto_total',
        'estado_transaccion', 'es_anulacion_o_devolucion', 'monto_total_limpio',
    }
    req_inventario = {'codigo_producto', 'id_sucursal', 'stock_disponible'}

    for nombre, df, req in [
        ('clientes_silver', df_clientes, req_clientes),
        ('productos_silver', df_productos, req_productos),
        ('ventas_silver', df_ventas, req_ventas),
        ('inventario_silver', df_inventario, req_inventario),
    ]:
        faltantes = req - set(df.columns)
        if faltantes:
            errores.append(f"{nombre}: faltan columnas obligatorias {sorted(faltantes)}.")

    if not errores:
        if df_clientes['rut_cliente'].duplicated().any():
            errores.append("clientes_silver: existen rut_cliente duplicados.")
        if df_clientes['id_cliente_mkt'].duplicated().any():
            errores.append("clientes_silver: existen id_cliente_mkt duplicados.")
        if df_productos['sku_homologado'].isna().any():
            errores.append("productos_silver: existen sku_homologado nulos.")
        if df_productos['categoria'].isna().any():
            errores.append("productos_silver: existen categorías nulas.")
        if df_ventas['id_transaccion'].duplicated().any():
            errores.append("ventas_silver: existen id_transaccion duplicados.")
        if df_ventas['fecha_venta'].isna().any():
            errores.append("ventas_silver: existen fechas nulas sin imputar.")
        if (df_ventas['monto_total_limpio'] < 0).any():
            errores.append("ventas_silver: existen monto_total_limpio negativos.")
        if (df_ventas['cantidad'] <= 0).any():
            errores.append("ventas_silver: existen cantidades <= 0.")
        if (df_inventario['stock_disponible'] < 0).any():
            errores.append("inventario_silver: existen stocks negativos.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN SILVER FALLIDA: {err}")
        raise ValueError("Capa Silver no superó las validaciones de calidad.")

    logging.info(
        f"VALIDACIÓN SILVER OK: {len(df_clientes)} clientes, {len(df_productos)} productos, "
        f"{len(df_ventas)} ventas, {len(df_inventario)} registros de inventario."
    )


def validar_dimensiones(
    dim_cliente, dim_producto, dim_sucursal, dim_tiempo, dim_canal, dim_estado_transaccion
):
    """Valida unicidad de llaves naturales/sustitutas y reglas de SCD Tipo 1 y Tipo 2."""
    logging.info("Ejecutando validaciones de dimensiones y SCD (Tipo 1 y Tipo 2)...")
    errores = []

    # --- SCD Tipo 2: dim_cliente ---
    faltantes_scd2 = COLUMNAS_SCD2 - set(dim_cliente.columns)
    if faltantes_scd2:
        errores.append(f"dim_cliente: faltan columnas SCD2 {sorted(faltantes_scd2)}.")
    else:
        if dim_cliente['sk_cliente'].duplicated().any() or dim_cliente['sk_cliente'].isna().any():
            errores.append("dim_cliente: sk_cliente tiene duplicados o nulos.")
        vigentes = dim_cliente[dim_cliente['es_actual'] == 1]
        historicas = dim_cliente[dim_cliente['es_actual'] == 0]
        if vigentes['id_cliente_origen'].duplicated().any():
            errores.append("dim_cliente: existe más de una versión vigente (es_actual=1) por cliente.")
        if vigentes['fecha_fin'].notna().any():
            errores.append("dim_cliente: existen registros vigentes (es_actual=1) con fecha_fin no nula.")
        if historicas['fecha_fin'].isna().any():
            errores.append("dim_cliente: existen registros cerrados (es_actual=0) sin fecha_fin.")
        if dim_cliente['fecha_inicio'].isna().any():
            errores.append("dim_cliente: existen registros sin fecha_inicio.")
        if not set(dim_cliente['es_actual'].unique()).issubset({0, 1}):
            errores.append("dim_cliente: es_actual contiene valores distintos de 0 y 1.")

    # --- SCD Tipo 1: dim_producto ---
    if not COLUMNAS_HISTORIAL.isdisjoint(set(dim_producto.columns)):
        errores.append("dim_producto (SCD1): no debe contener columnas de historial.")
    if dim_producto['sk_producto'].duplicated().any() or dim_producto['sk_producto'].isna().any():
        errores.append("dim_producto: sk_producto tiene duplicados o nulos.")
    if dim_producto['sku_homologado'].duplicated().any() or dim_producto['sku_homologado'].isna().any():
        errores.append("dim_producto: sku_homologado tiene duplicados o nulos.")

    # --- dim_sucursal, dim_canal, dim_estado_transaccion y dim_tiempo ---
    if dim_sucursal['sk_sucursal'].duplicated().any() or dim_sucursal['id_sucursal'].duplicated().any():
        errores.append("dim_sucursal: existen sk_sucursal o id_sucursal duplicados.")
    if dim_canal['sk_canal'].duplicated().any() or dim_canal['nombre_canal'].duplicated().any():
        errores.append("dim_canal: existen sk_canal o nombre_canal duplicados.")
    if (
        dim_estado_transaccion['sk_estado_transaccion'].duplicated().any()
        or dim_estado_transaccion['codigo_estado'].duplicated().any()
    ):
        errores.append("dim_estado_transaccion: existen sk_estado_transaccion o codigo_estado duplicados.")
    if dim_tiempo['sk_tiempo'].duplicated().any() or dim_tiempo['sk_tiempo'].isna().any():
        errores.append("dim_tiempo: sk_tiempo tiene duplicados o nulos.")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN DIMENSIÓN FALLIDA: {err}")
        raise ValueError("Las dimensiones no superaron las validaciones de SCD e integridad.")

    logging.info(
        f"VALIDACIÓN DIMENSIONES OK: dim_cliente={len(dim_cliente)} "
        f"(vigentes={int((dim_cliente['es_actual'] == 1).sum())}), "
        f"dim_producto={len(dim_producto)}, dim_sucursal={len(dim_sucursal)}, "
        f"dim_canal={len(dim_canal)}, dim_estado_transaccion={len(dim_estado_transaccion)}, "
        f"dim_tiempo={len(dim_tiempo)}."
    )


def validar_fact_ventas(fact_ventas, df_ventas, dims):
    """Valida conteo, unicidad, estructura de columnas, cuadratura e integridad referencial de fact_ventas."""
    logging.info("Ejecutando validaciones de fact_ventas...")
    errores = []
    total_esperado = len(df_ventas)

    # a) Cantidad de registros = ventas en Silver (sin pérdida ni duplicación por joins)
    if len(fact_ventas) != total_esperado:
        errores.append(f"Se esperaban {total_esperado} registros y se generaron {len(fact_ventas)}.")

    # b) Atributos descriptivos deben residir en sus dimensiones
    prohibidas = COLUMNAS_PROHIBIDAS_FACT & set(fact_ventas.columns)
    if prohibidas:
        errores.append(f"fact_ventas contiene columnas descriptivas no permitidas: {sorted(prohibidas)}.")

    # c) Unicidad y no nulidad de clave de transacción
    if fact_ventas['id_transaccion'].isna().any():
        errores.append("Existen id_transaccion nulos en fact_ventas.")
    if fact_ventas['id_transaccion'].duplicated().any():
        errores.append("Existen id_transaccion duplicados en fact_ventas.")

    # d) Métricas y cuadratura matemática
    if (fact_ventas['cantidad'] <= 0).any():
        errores.append("Existen cantidades <= 0 en fact_ventas.")
    if (fact_ventas['monto_total'] < 0).any():
        errores.append("Existen monto_total negativos en fact_ventas.")
    if fact_ventas['monto_total'].sum() != df_ventas['monto_total_limpio'].sum():
        errores.append(
            f"Descuadre de monto_total: fact_ventas={fact_ventas['monto_total'].sum()} "
            f"vs Silver={df_ventas['monto_total_limpio'].sum()}."
        )

    # e) Integridad referencial de Surrogate Keys (incluyendo versiones históricas en dim_cliente)
    for col, nombre_dim, default in LLAVES_SK_FACT:
        if fact_ventas[col].isna().any():
            errores.append(f"{col}: existen valores nulos en fact_ventas.")
            continue
        validas = set(dims[nombre_dim][col]) | {default}
        invalidas = ~fact_ventas[col].isin(validas)
        if invalidas.any():
            errores.append(f"{col}: {int(invalidas.sum())} llaves no existen en {nombre_dim}.")
        sin_match = int((fact_ventas[col] == default).sum())
        logging.info(f"VALIDACIÓN {col}: {sin_match} registros con valor por defecto ({default}).")

    if errores:
        for err in errores:
            logging.error(f"VALIDACIÓN FACT_VENTAS FALLIDA: {err}")
        raise ValueError("fact_ventas no superó las validaciones. No se cargó la tabla.")

    logging.info(
        f"VALIDACIÓN FACT_VENTAS OK: {len(fact_ventas)} registros, "
        f"{int(fact_ventas['cantidad'].sum())} unidades, "
        f"monto total {fact_ventas['monto_total'].sum()}."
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
            logging.error(f"VALIDACIÓN POST-CARGA FALLIDA: {err}")
        raise ValueError("Error de cuadratura post-carga en SQLite.")
    logging.info("VALIDACIÓN POST-CARGA SQLITE OK: todos los conteos coinciden.")
