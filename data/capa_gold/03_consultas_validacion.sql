-- =============================================================================
-- CONSULTAS DE VALIDACIÓN Y TRAZABILIDAD DE NEGOCIO - FACT_VENTAS (SQLITE)
-- =============================================================================
-- Requiere haber ejecutado: pipeline_ventas/01_limpieza.py -> pipeline_ventas/02_carga.py

-- 1. Trazabilidad de ventas por Canal (dim_canal) y Sucursal (dim_sucursal)
SELECT
    s.nombre_sucursal,
    c.nombre_canal AS canal_venta,
    COUNT(v.id_transaccion) AS total_transacciones,
    SUM(v.monto_total) AS venta_total_clp
FROM fact_ventas v
JOIN dim_sucursal s ON v.sk_sucursal = s.sk_sucursal
JOIN dim_canal    c ON v.sk_canal    = c.sk_canal
GROUP BY s.nombre_sucursal, c.nombre_canal
ORDER BY venta_total_clp DESC;

-- 2. Top 5 Productos más vendidos (Estandarización y homologación SKU - SCD Tipo 1)
SELECT
    p.sku_homologado,
    p.nombre_producto,
    p.categoria,
    SUM(v.cantidad) AS unidades_vendidas,
    SUM(v.monto_total) AS ingresos_totales
FROM fact_ventas v
JOIN dim_producto p ON v.sk_producto = p.sk_producto
GROUP BY p.sku_homologado, p.nombre_producto, p.categoria
ORDER BY ingresos_totales DESC
LIMIT 5;

-- 3. Auditoría de Clientes SCD Tipo 2 (Vigencia de registros)
SELECT
    sk_cliente,
    id_cliente_origen,
    nombre_completo,
    email,
    fecha_inicio,
    fecha_fin,
    es_actual
FROM dim_cliente
WHERE es_actual = 1
LIMIT 10;

-- 4. Control de Anulaciones y Devoluciones
SELECT
    es_anulacion_o_devolucion,
    COUNT(*) AS cantidad_transacciones,
    SUM(monto_total) AS monto_total_acumulado
FROM fact_ventas
GROUP BY es_anulacion_o_devolucion;

-- 5. Duplicados de id_transaccion en fact_ventas (esperado: 0 filas)
SELECT id_transaccion, COUNT(*) AS repeticiones
FROM fact_ventas
GROUP BY id_transaccion
HAVING COUNT(*) > 1;

-- 6. Integridad referencial en las 6 llaves foráneas de fact_ventas (esperado: 0 huérfanos)
SELECT
    SUM(CASE WHEN c.sk_cliente             IS NULL AND f.sk_cliente             <> -1       THEN 1 ELSE 0 END) AS huerfanos_cliente,
    SUM(CASE WHEN p.sk_producto            IS NULL AND f.sk_producto            <> -1       THEN 1 ELSE 0 END) AS huerfanos_producto,
    SUM(CASE WHEN s.sk_sucursal            IS NULL AND f.sk_sucursal            <> -1       THEN 1 ELSE 0 END) AS huerfanos_sucursal,
    SUM(CASE WHEN ca.sk_canal              IS NULL AND f.sk_canal               <> -1       THEN 1 ELSE 0 END) AS huerfanos_canal,
    SUM(CASE WHEN et.sk_estado_transaccion IS NULL AND f.sk_estado_transaccion  <> -1       THEN 1 ELSE 0 END) AS huerfanos_estado,
    SUM(CASE WHEN t.sk_tiempo              IS NULL AND f.sk_tiempo              <> 19000101 THEN 1 ELSE 0 END) AS huerfanos_tiempo
FROM fact_ventas f
LEFT JOIN dim_cliente            c  ON f.sk_cliente            = c.sk_cliente
LEFT JOIN dim_producto           p  ON f.sk_producto           = p.sk_producto
LEFT JOIN dim_sucursal           s  ON f.sk_sucursal           = s.sk_sucursal
LEFT JOIN dim_canal              ca ON f.sk_canal              = ca.sk_canal
LEFT JOIN dim_estado_transaccion et ON f.sk_estado_transaccion = et.sk_estado_transaccion
LEFT JOIN dim_tiempo             t  ON f.sk_tiempo             = t.sk_tiempo;

-- 7. Auditoría SCD Tipo 2: clientes con más de una versión vigente (esperado: 0 filas)
SELECT id_cliente_origen, COUNT(*) AS versiones_vigentes
FROM dim_cliente
WHERE es_actual = 1
GROUP BY id_cliente_origen
HAVING COUNT(*) > 1;
