"""Capa de acceso a datos para los dashboards de DataRetail 360 (Ventas, Compras, Devoluciones y SCD)."""

import sqlite3
import pandas as pd

from .vistas_gold import DB_PATH, crear_vistas_dashboard

MESES_ES = {
    1: 'Ene', 2: 'Feb', 3: 'Mar', 4: 'Abr', 5: 'May', 6: 'Jun',
    7: 'Jul', 8: 'Ago', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dic',
}


def _etiqueta_mes(m, anio=None):
    if pd.isna(m):
        return 'Sin Fecha'
    mes_i = int(m)
    nom = MESES_ES.get(mes_i, str(mes_i))
    if anio is not None and pd.notna(anio):
        return f"{int(anio)}-{mes_i:02d} {nom}"
    return f"{mes_i:02d} - {nom}"


def _serie_mes_etiqueta(df, col_anio, col_mes):
    return [
        _etiqueta_mes(m, a)
        for a, m in zip(df[col_anio], df[col_mes])
    ]


def cargar_datos_dashboard(db_path=DB_PATH):
    """Asegura que existan las vistas analíticas y devuelve los DataFrames para el dashboard."""
    crear_vistas_dashboard(db_path=db_path)

    with sqlite3.connect(db_path) as con:
        df_ventas = pd.read_sql("SELECT * FROM vw_dashboard_ventas", con)
        df_compras = pd.read_sql("SELECT * FROM vw_dashboard_compras_proveedor", con)
        df_margen = pd.read_sql("SELECT * FROM vw_dashboard_margen_producto", con)

    # Etiquetas de mes ordenables (AAAA-MM Mes) en español para series multi-año
    if not df_ventas.empty:
        df_ventas['mes_etiqueta'] = _serie_mes_etiqueta(df_ventas, 'anio', 'mes')
        df_ventas['es_anulacion_o_devolucion'] = df_ventas['es_anulacion_o_devolucion'].astype(bool)

    if not df_compras.empty:
        df_compras['mes_etiqueta'] = _serie_mes_etiqueta(df_compras, 'anio_pedido', 'mes_pedido')
        df_compras['es_orden_cancelada'] = df_compras['es_orden_cancelada'].astype(bool)

    return df_ventas, df_compras, df_margen


def cargar_datos_devoluciones(db_path=DB_PATH):
    """Devuelve (df_devoluciones, df_mensual) desde las vistas de devoluciones en Gold."""
    crear_vistas_dashboard(db_path=db_path)

    with sqlite3.connect(db_path) as con:
        df_dev = pd.read_sql("SELECT * FROM vw_dashboard_devoluciones", con)
        df_mensual = pd.read_sql(
            "SELECT * FROM vw_dashboard_devoluciones_mensual ORDER BY anio, mes", con,
        )

    df_dev['mes_etiqueta'] = _serie_mes_etiqueta(df_dev, 'anio', 'mes')
    df_mensual['mes_etiqueta'] = _serie_mes_etiqueta(df_mensual, 'anio', 'mes')
    return df_dev, df_mensual


def cargar_datos_scd(db_path=DB_PATH):
    """Devuelve (df_resumen, df_historial, df_productos, df_bodegas) para el control SCD."""
    crear_vistas_dashboard(db_path=db_path)

    with sqlite3.connect(db_path) as con:
        df_resumen = pd.read_sql("SELECT * FROM vw_dashboard_scd_resumen", con)
        df_historial = pd.read_sql(
            "SELECT * FROM vw_dashboard_scd_historial ORDER BY dimension, id_origen, sk", con,
        )
        df_productos = pd.read_sql(
            "SELECT sk_producto, sku_homologado, nombre_producto, "
            "COALESCE(categoria, 'Sin Categoría') AS categoria, precio_unitario "
            "FROM dim_producto ORDER BY sk_producto", con,
        )
        df_bodegas = pd.read_sql(
            "SELECT sk_bodega, id_bodega_origen, nombre_bodega, region, tipo_bodega, "
            "capacidad_unidades, responsable FROM dim_bodega ORDER BY sk_bodega", con,
        )
    return df_resumen, df_historial, df_productos, df_bodegas


def cargar_detalle_scd(db_path=DB_PATH):
    """Una fila por versión de cada dimensión SCD (para el drill down del Control SCD)."""
    crear_vistas_dashboard(db_path=db_path)
    sql = """
    SELECT 'dim_cliente (SCD Tipo 2)' AS dimension_etiqueta, c.id_cliente_origen AS id_origen, c.sk_cliente AS sk,
           c.nombre_completo AS descripcion, 'email: ' || COALESCE(c.email, '-') AS atributos,
           c.fecha_inicio, c.fecha_fin, c.es_actual,
           (SELECT COUNT(*) FROM fact_ventas v WHERE v.sk_cliente = c.sk_cliente) AS hechos_asociados
    FROM dim_cliente c
    UNION ALL
    SELECT 'dim_proveedor (SCD Tipo 2)', pr.id_proveedor_origen, pr.sk_proveedor, pr.razon_social,
           'pago: ' || COALESCE(pr.condicion_pago, '-') || ' · región: ' || COALESCE(pr.region, '-'),
           pr.fecha_inicio, pr.fecha_fin, pr.es_actual,
           (SELECT COUNT(*) FROM fact_compras_proveedor f WHERE f.sk_proveedor = pr.sk_proveedor)
    FROM dim_proveedor pr
    UNION ALL
    SELECT 'dim_producto (SCD Tipo 1)', p.sku_homologado, p.sk_producto, p.nombre_producto,
           'categoría: ' || COALESCE(p.categoria, 'Sin Categoría') || ' · precio: ' || p.precio_unitario,
           NULL, NULL, 1,
           (SELECT COUNT(*) FROM fact_ventas v WHERE v.sk_producto = p.sk_producto)
    FROM dim_producto p
    UNION ALL
    SELECT 'dim_bodega (SCD Tipo 1)', b.id_bodega_origen, b.sk_bodega, b.nombre_bodega,
           'responsable: ' || COALESCE(b.responsable, '-') || ' · región: ' || COALESCE(b.region, '-'),
           NULL, NULL, 1,
           (SELECT COUNT(*) FROM fact_compras_proveedor f WHERE f.sk_bodega = b.sk_bodega)
    FROM dim_bodega b
    """
    with sqlite3.connect(db_path) as con:
        df = pd.read_sql(sql, con)
    df['estado'] = df['es_actual'].map({1: 'Vigente', 0: 'Histórica'})
    return df


def cargar_datos_inventario(db_path=DB_PATH):
    """Devuelve (df_inventario, df_inv_mensual, df_cobertura) desde las vistas de inventario en Gold."""
    crear_vistas_dashboard(db_path=db_path)

    with sqlite3.connect(db_path) as con:
        df_inv = pd.read_sql("SELECT * FROM vw_dashboard_inventario", con)
        df_mensual = pd.read_sql(
            "SELECT * FROM vw_dashboard_inventario_mensual ORDER BY anio, mes", con,
        )
        df_cobertura = pd.read_sql(
            "SELECT * FROM vw_dashboard_cobertura_producto ORDER BY dias_cobertura ASC", con,
        )

    if not df_inv.empty:
        df_inv['mes_etiqueta'] = _serie_mes_etiqueta(df_inv, 'anio', 'mes')
    if not df_mensual.empty:
        df_mensual['mes_etiqueta'] = _serie_mes_etiqueta(df_mensual, 'anio', 'mes')
    return df_inv, df_mensual, df_cobertura
