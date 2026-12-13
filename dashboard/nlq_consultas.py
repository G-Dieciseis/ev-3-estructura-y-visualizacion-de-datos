"""Módulo NLQ / Text-to-SQL y validación crítica de alucinaciones sobre Capa Gold SQLite.

Opera 100% offline sobre 'dataretail360_gold.db' (sin claves API ni dependencias externas),
apoyado en la capa semántica definida en 'dashboard/capa_semantica.md'.
"""

import os
import re
import sqlite3
import pandas as pd

from .vistas_gold import DB_PATH, DASHBOARD_DIR, crear_vistas_dashboard

CAPA_SEMANTICA_PATH = os.path.join(DASHBOARD_DIR, 'capa_semantica.md')

_PALABRAS_PROHIBIDAS_SQL = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)

# Catálogo de consultas en lenguaje natural -> SQL validado sobre Capa Gold
CONSULTAS_NLQ = [
    {
        'id': 'venta_neta_canal_sucursal',
        'proceso': 'Ventas',
        'pregunta': '¿Qué sucursales y canales generan mayor venta neta?',
        'palabras_clave': ['venta', 'neta', 'sucursal', 'canal', 'ingresos', 'facturacion', 'comercial'],
        'explicacion': (
            "Cruza `fact_ventas` con `dim_sucursal` y `dim_canal` mediante sus llaves sustitutas "
            "filtrando estrictamente `es_anulacion_o_devolucion = 0` para no inflar la venta neta."
        ),
        'sql': (
            "SELECT nombre_sucursal AS sucursal, canal_venta AS canal,\n"
            "       COUNT(*) AS trx_validas,\n"
            "       SUM(venta_neta) AS venta_neta_clp\n"
            "FROM vw_dashboard_ventas\n"
            "WHERE es_anulacion_o_devolucion = 0\n"
            "GROUP BY nombre_sucursal, canal_venta\n"
            "ORDER BY venta_neta_clp DESC;"
        ),
    },
    {
        'id': 'tasa_anulacion_mensual',
        'proceso': 'Ventas',
        'pregunta': '¿Qué meses superaron el umbral del 20% en tasa de anulación o devolución?',
        'palabras_clave': ['anulacion', 'tasa', 'mes', 'umbral', 'alerta', 'ventas'],
        'explicacion': (
            "Agrupa por mes en `vw_dashboard_ventas` y calcula `AVG(es_anulacion_o_devolucion) * 100` "
            "para identificar meses sobre el umbral operativo de 20%."
        ),
        'sql': (
            "SELECT anio, mes, COUNT(*) AS total_trx,\n"
            "       SUM(es_anulacion_o_devolucion) AS trx_anuladas_o_dev,\n"
            "       ROUND(100.0 * AVG(es_anulacion_o_devolucion), 1) AS tasa_anulacion_pct\n"
            "FROM vw_dashboard_ventas\n"
            "GROUP BY anio, mes\n"
            "HAVING ROUND(100.0 * AVG(es_anulacion_o_devolucion), 1) > 20.0\n"
            "ORDER BY tasa_anulacion_pct DESC;"
        ),
    },
    {
        'id': 'devoluciones_categoria',
        'proceso': 'Devoluciones',
        'pregunta': '¿Qué categorías y productos concentran el mayor monto devuelto?',
        'palabras_clave': ['devolucion', 'devoluciones', 'categoria', 'monto', 'devuelto', 'postventa'],
        'explicacion': (
            "Consulta `vw_dashboard_devoluciones` tomando la categoría vigente de `dim_producto` (SCD Tipo 1) "
            "y el canal desde `dim_canal`."
        ),
        'sql': (
            "SELECT categoria, nombre_producto AS producto,\n"
            "       COUNT(*) AS devoluciones,\n"
            "       SUM(cantidad_devuelta) AS unidades_devueltas,\n"
            "       SUM(monto_devuelto) AS monto_devuelto_clp\n"
            "FROM vw_dashboard_devoluciones\n"
            "GROUP BY categoria, nombre_producto\n"
            "ORDER BY monto_devuelto_clp DESC\n"
            "LIMIT 10;"
        ),
    },
    {
        'id': 'fill_rate_proveedores',
        'proceso': 'Compras a Proveedores',
        'pregunta': '¿Qué proveedores tienen el peor Fill Rate (cumplimiento de entregas)?',
        'palabras_clave': ['proveedor', 'proveedores', 'fill', 'rate', 'entrega', 'compras', 'cumplimiento'],
        'explicacion': (
            "Agrupa `vw_dashboard_compras_proveedor` por proveedor (`dim_proveedor` SCD2) "
            "calculando `SUM(cantidad_recibida) / SUM(cantidad_pedida) * 100` frente a la meta de 75%."
        ),
        'sql': (
            "SELECT razon_social AS proveedor, region_proveedor AS region,\n"
            "       COUNT(*) AS ordenes,\n"
            "       SUM(cantidad_pedida) AS pedidas,\n"
            "       SUM(cantidad_recibida) AS recibidas,\n"
            "       ROUND(100.0 * SUM(cantidad_recibida) / SUM(cantidad_pedida), 1) AS fill_rate_pct\n"
            "FROM vw_dashboard_compras_proveedor\n"
            "GROUP BY razon_social, region_proveedor\n"
            "ORDER BY fill_rate_pct ASC\n"
            "LIMIT 10;"
        ),
    },
    {
        'id': 'margen_estimado_productos',
        'proceso': 'Compras + Ventas',
        'pregunta': '¿Cuál es el margen bruto estimado por producto cruzando compras y catálogo?',
        'palabras_clave': ['margen', 'rentabilidad', 'costo', 'precio', 'catalogo', 'producto'],
        'explicacion': (
            "Usa la vista conformada `vw_dashboard_margen_producto`, que cruza `fact_compras_proveedor`, "
            "`fact_ventas` y `dim_producto` mediante la Surrogate Key conformada `sk_producto`."
        ),
        'sql': (
            "SELECT sku_homologado, nombre_producto, categoria,\n"
            "       precio_venta_catalogo, costo_compra_promedio,\n"
            "       margen_estimado_pct, unidades_vendidas_netas\n"
            "FROM vw_dashboard_margen_producto\n"
            "ORDER BY margen_estimado_pct DESC;"
        ),
    },
    {
        'id': 'inventario_reabastecimiento_bodegas',
        'proceso': 'Inventario',
        'pregunta': '¿Qué bodegas y productos requieren reabastecimiento urgente en el último corte?',
        'palabras_clave': ['inventario', 'stock', 'bodega', 'reponer', 'reabastecimiento', 'quiebre', 'critico'],
        'explicacion': (
            "Respeta la semi-aditividad filtrando `es_ultimo_corte = 1` y `requiere_reposicion = 1` "
            "(desde `dim_estado_stock`), priorizando primero `QUIEBRE` y luego `CRITICO`."
        ),
        'sql': (
            "SELECT nombre_bodega AS bodega, responsable_bodega AS responsable,\n"
            "       nombre_producto AS producto, estado_stock,\n"
            "       stock_disponible, nivel_reorden, unidades_a_reponer\n"
            "FROM vw_dashboard_inventario\n"
            "WHERE es_ultimo_corte = 1 AND requiere_reposicion = 1\n"
            "ORDER BY prioridad_alerta ASC, unidades_a_reponer DESC\n"
            "LIMIT 15;"
        ),
    },
    {
        'id': 'cobertura_quiebre_baja_rotacion',
        'proceso': 'Inventario + Ventas',
        'pregunta': '¿Qué productos presentan riesgo de quiebre (< 30 días) o baja rotación (> 120 días)?',
        'palabras_clave': ['rotacion', 'cobertura', 'dias', 'sobrestock', 'quiebre', 'lento'],
        'explicacion': (
            "Responde directamente la pregunta del caso cruzando `fact_inventario` (último corte) "
            "con `fact_ventas` (demanda diaria neta) vía `dim_producto` conformada."
        ),
        'sql': (
            "SELECT sku_homologado, nombre_producto, categoria,\n"
            "       stock_vigente, unidades_vendidas_netas, dias_cobertura,\n"
            "       CASE\n"
            "           WHEN dias_cobertura < 30  THEN 'RIESGO QUIEBRE'\n"
            "           WHEN dias_cobertura > 120 THEN 'BAJA ROTACION'\n"
            "           ELSE 'SALUDABLE'\n"
            "       END AS diagnostico\n"
            "FROM vw_dashboard_cobertura_producto\n"
            "ORDER BY dias_cobertura ASC;"
        ),
    },
    {
        'id': 'control_scd_versiones',
        'proceso': 'Control SCD',
        'pregunta': '¿Cuántas versiones vigentes e históricas existen en las dimensiones SCD Tipo 1 y Tipo 2?',
        'palabras_clave': ['scd', 'historial', 'version', 'versiones', 'cliente', 'proveedor', 'vigente'],
        'explicacion': (
            "Consulta `vw_dashboard_scd_resumen` para auditar el estado de `dim_cliente` (SCD2), "
            "`dim_proveedor` (SCD2), `dim_producto` (SCD1) y `dim_bodega` (SCD1)."
        ),
        'sql': (
            "SELECT dimension, tipo_scd, filas, versiones_vigentes,\n"
            "       versiones_historicas, entidades_con_historial\n"
            "FROM vw_dashboard_scd_resumen;"
        ),
    },
]

# Casos demostrativos de alucinaciones / errores típicos de IA sin capa semántica vs SQL validado
CASOS_ALUCINACION = [
    {
        'id': 'alucinacion_semi_aditividad',
        'titulo': '1. Violación de semi-aditividad en Inventario (stock inflado ~36×)',
        'pregunta': '¿Cuál es el stock total disponible y el valor del inventario de la empresa?',
        'causa_alucinacion': (
            "Sin advertirle que `fact_inventario` es un Snapshot Periódico, una IA suele hacer `SUM(stock_disponible)` "
            "sobre toda la tabla, sumando todos los cortes mensuales históricos (2023–2025) como si fueran existencias acumulativas."
        ),
        'sql_erroneo': (
            "SELECT SUM(stock_disponible) AS stock_total,\n"
            "       SUM(valor_inventario) AS valor_total_clp\n"
            "FROM fact_inventario;"
        ),
        'sql_validado': (
            "SELECT SUM(stock_disponible) AS stock_total,\n"
            "       SUM(valor_inventario) AS valor_total_clp\n"
            "FROM fact_inventario\n"
            "WHERE sk_tiempo = (SELECT MAX(sk_tiempo) FROM fact_inventario);"
        ),
        'tipo_fallo': 'resultado_erroneo',
    },
    {
        'id': 'alucinacion_venta_neta_bruta',
        'titulo': '2. Confusión entre Venta Bruta y Venta Neta (omite anulaciones/devoluciones)',
        'pregunta': '¿Cuánto fue la venta neta acumulada de DataRetail 360?',
        'causa_alucinacion': (
            "Sin capa semántica que defina la regla de negocio, la IA suma `fact_ventas.monto_total` completo "
            "(que guarda montos en valor absoluto), incluyendo transacciones anuladas y devueltas."
        ),
        'sql_erroneo': (
            "SELECT COUNT(*) AS transacciones,\n"
            "       SUM(monto_total) AS venta_clp\n"
            "FROM fact_ventas;"
        ),
        'sql_validado': (
            "SELECT COUNT(*) AS transacciones,\n"
            "       SUM(monto_total) AS venta_clp\n"
            "FROM fact_ventas\n"
            "WHERE es_anulacion_o_devolucion = 0;"
        ),
        'tipo_fallo': 'resultado_erroneo',
    },
    {
        'id': 'alucinacion_columna_dimension',
        'titulo': '3. Columna inexistente al omitir JOIN con la dimensión de canal',
        'pregunta': '¿Cuánto se vendió por cada canal de venta?',
        'causa_alucinacion': (
            "La consulta asume que `canal_venta` es una columna de texto dentro de `fact_ventas`, pero el modelo "
            "dimensional normaliza ese atributo en `dim_canal` y referencia únicamente `sk_canal`."
        ),
        'sql_erroneo': (
            "SELECT canal_venta, SUM(monto_total) AS venta_neta_clp\n"
            "FROM fact_ventas\n"
            "WHERE es_anulacion_o_devolucion = 0\n"
            "GROUP BY canal_venta;"
        ),
        'sql_validado': (
            "SELECT c.nombre_canal AS canal_venta,\n"
            "       SUM(f.monto_total) AS venta_neta_clp\n"
            "FROM fact_ventas f\n"
            "JOIN dim_canal c ON f.sk_canal = c.sk_canal\n"
            "WHERE f.es_anulacion_o_devolucion = 0\n"
            "GROUP BY c.nombre_canal\n"
            "ORDER BY venta_neta_clp DESC;"
        ),
        'tipo_fallo': 'error_sql',
    },
    {
        'id': 'alucinacion_scd2_sin_filtro',
        'titulo': '4. Conteo de clientes en SCD Tipo 2 sin filtrar vigencia (`es_actual = 1`)',
        'pregunta': '¿Cuántos clientes activos existen actualmente en el maestro?',
        'causa_alucinacion': (
            "Si la IA hace `COUNT(*)` directo sobre `dim_cliente` sin filtrar `es_actual = 1`, al haber cambios "
            "versionados (SCD Tipo 2) cuenta tanto la versión cerrada como la vigente, duplicando clientes."
        ),
        'sql_erroneo': (
            "SELECT COUNT(*) AS total_filas_dim_cliente\n"
            "FROM dim_cliente;"
        ),
        'sql_validado': (
            "SELECT COUNT(*) AS clientes_vigentes\n"
            "FROM dim_cliente\n"
            "WHERE es_actual = 1;"
        ),
        'tipo_fallo': 'riesgo_scd2',
    },
]


def leer_capa_semantica(path=CAPA_SEMANTICA_PATH):
    """Lee el contenido markdown de la capa semántica."""
    with open(path, encoding='utf-8') as f:
        return f.read()


def buscar_consultas_nlq(texto):
    """Devuelve consultas ordenadas por coincidencia de palabras clave con la pregunta en lenguaje natural."""
    texto_norm = (texto or '').strip().lower()
    if not texto_norm:
        return list(CONSULTAS_NLQ)

    tokens = set(re.findall(r"[a-z0-9áéíóúñ]+", texto_norm))
    puntuadas = []
    for item in CONSULTAS_NLQ:
        bolsa = set(item['palabras_clave']) | set(re.findall(r"[a-z0-9áéíóúñ]+", item['pregunta'].lower()))
        score = len(tokens & bolsa)
        if score > 0:
            puntuadas.append((score, item))
    puntuadas.sort(key=lambda x: x[0], reverse=True)
    return [it for _, it in puntuadas] if puntuadas else list(CONSULTAS_NLQ)


def ejecutar_sql_solo_lectura(sql, db_path=DB_PATH):
    """Ejecuta una consulta estrictamente de solo lectura (SELECT/WITH) contra Gold SQLite."""
    consulta = (sql or '').strip()
    if not consulta:
        raise ValueError("La consulta SQL está vacía.")

    # Quitar comentarios simples al inicio para validar verbo principal
    sin_comentarios = "\n".join(
        ln for ln in consulta.splitlines() if not ln.strip().startswith('--')
    ).strip()
    if not re.match(r"^(SELECT|WITH)\b", sin_comentarios, re.IGNORECASE):
        raise ValueError("Solo se permiten consultas de lectura (SELECT / WITH).")
    if _PALABRAS_PROHIBIDAS_SQL.search(sin_comentarios):
        raise ValueError("La consulta contiene palabras clave no permitidas en modo solo lectura.")
    # Impedir múltiples sentencias encadenadas
    partes = [p.strip() for p in sin_comentarios.split(';') if p.strip()]
    if len(partes) > 1:
        raise ValueError("Ejecute una sola sentencia SELECT por vez.")

    crear_vistas_dashboard(db_path=db_path)
    con = sqlite3.connect(db_path)
    try:
        return pd.read_sql(partes[0], con)
    finally:
        con.close()


def evaluar_caso_alucinacion(caso, db_path=DB_PATH):
    """Ejecuta el SQL erróneo (capturando su error si falla) y el SQL validado para compararlos."""
    df_validado = ejecutar_sql_solo_lectura(caso['sql_validado'], db_path=db_path)
    df_erroneo = None
    error_sql = None
    try:
        df_erroneo = ejecutar_sql_solo_lectura(caso['sql_erroneo'], db_path=db_path)
    except Exception as exc:
        error_sql = str(exc)
    return {
        'df_erroneo': df_erroneo,
        'error_sql': error_sql,
        'df_validado': df_validado,
    }
