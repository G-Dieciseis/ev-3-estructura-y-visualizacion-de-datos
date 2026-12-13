-- =============================================================================
-- CONSULTAS DE VALIDACIÓN Y ANÁLISIS - FACT_DEVOLUCIONES (CAPA GOLD, SQLITE)
-- =============================================================================
-- Requiere haber ejecutado: 01_limpieza.py -> 02_carga.py -> python -m pipeline_devoluciones
-- Criterio: devolución = transacción con monto original negativo en ventas.
-- sk_tiempo corresponde a la fecha de la venta original (no existe fecha de devolución).

-- =============================================================================
-- PARTE A: VALIDACIONES
-- =============================================================================

-- A1. Total de registros cargados (esperado: 121 · periodo 2023-2025)
SELECT COUNT(*) AS total_devoluciones
FROM fact_devoluciones;

-- A2. Duplicados por transacción y por surrogate key (esperado: 0 filas)
SELECT id_transaccion, COUNT(*) AS repeticiones
FROM fact_devoluciones
GROUP BY id_transaccion
HAVING COUNT(*) > 1;

SELECT sk_devolucion, COUNT(*) AS repeticiones
FROM fact_devoluciones
GROUP BY sk_devolucion
HAVING COUNT(*) > 1;

-- A3. Integridad referencial en las 6 llaves foráneas (esperado: 0 huérfanos en todas)
SELECT
    SUM(CASE WHEN c.sk_cliente             IS NULL AND f.sk_cliente             <> -1       THEN 1 ELSE 0 END) AS huerfanos_cliente,
    SUM(CASE WHEN p.sk_producto            IS NULL AND f.sk_producto            <> -1       THEN 1 ELSE 0 END) AS huerfanos_producto,
    SUM(CASE WHEN s.sk_sucursal            IS NULL AND f.sk_sucursal            <> -1       THEN 1 ELSE 0 END) AS huerfanos_sucursal,
    SUM(CASE WHEN ca.sk_canal              IS NULL AND f.sk_canal               <> -1       THEN 1 ELSE 0 END) AS huerfanos_canal,
    SUM(CASE WHEN et.sk_estado_transaccion IS NULL AND f.sk_estado_transaccion  <> -1       THEN 1 ELSE 0 END) AS huerfanos_estado,
    SUM(CASE WHEN t.sk_tiempo              IS NULL AND f.sk_tiempo              <> 19000101 THEN 1 ELSE 0 END) AS huerfanos_tiempo
FROM fact_devoluciones f
LEFT JOIN dim_cliente            c  ON f.sk_cliente            = c.sk_cliente
LEFT JOIN dim_producto           p  ON f.sk_producto           = p.sk_producto
LEFT JOIN dim_sucursal           s  ON f.sk_sucursal           = s.sk_sucursal
LEFT JOIN dim_canal              ca ON f.sk_canal              = ca.sk_canal
LEFT JOIN dim_estado_transaccion et ON f.sk_estado_transaccion = et.sk_estado_transaccion
LEFT JOIN dim_tiempo             t  ON f.sk_tiempo             = t.sk_tiempo;

-- A4. Uso de valores por defecto (llaves sin coincidencia)
SELECT
    SUM(CASE WHEN sk_cliente            = -1       THEN 1 ELSE 0 END) AS cliente_sin_match,
    SUM(CASE WHEN sk_producto           = -1       THEN 1 ELSE 0 END) AS producto_sin_match,
    SUM(CASE WHEN sk_sucursal           = -1       THEN 1 ELSE 0 END) AS sucursal_sin_match,
    SUM(CASE WHEN sk_canal              = -1       THEN 1 ELSE 0 END) AS canal_sin_match,
    SUM(CASE WHEN sk_estado_transaccion = -1       THEN 1 ELSE 0 END) AS estado_sin_match,
    SUM(CASE WHEN sk_tiempo             = 19000101 THEN 1 ELSE 0 END) AS fecha_sin_match
FROM fact_devoluciones;

-- A5. Montos y cantidades (esperado: 0 inválidos; monto total 23.914.000)
SELECT
    SUM(CASE WHEN monto_devuelto    <= 0 THEN 1 ELSE 0 END) AS montos_invalidos,
    SUM(CASE WHEN cantidad_devuelta <= 0 THEN 1 ELSE 0 END) AS cantidades_invalidas,
    SUM(monto_devuelto)    AS monto_devuelto_total,
    SUM(cantidad_devuelta) AS unidades_devueltas
FROM fact_devoluciones;

-- A6. Trazabilidad contra fact_ventas: toda devolución debe existir en ventas,
--     estar marcada como anulación/devolución y tener el mismo monto y llaves
--     (esperado: 0 filas)
SELECT d.id_transaccion,
       v.id_transaccion             AS en_fact_ventas,
       v.es_anulacion_o_devolucion,
       d.monto_devuelto, v.monto_total,
       d.sk_producto, v.sk_producto
FROM fact_devoluciones d
LEFT JOIN fact_ventas v ON d.id_transaccion = v.id_transaccion
WHERE v.id_transaccion IS NULL
   OR v.es_anulacion_o_devolucion <> 1
   OR d.monto_devuelto        <> v.monto_total
   OR d.sk_cliente            <> v.sk_cliente
   OR d.sk_producto           <> v.sk_producto
   OR d.sk_sucursal           <> v.sk_sucursal
   OR d.sk_canal              <> v.sk_canal
   OR d.sk_estado_transaccion <> v.sk_estado_transaccion
   OR d.sk_tiempo             <> v.sk_tiempo;

-- =============================================================================
-- PARTE B: ANÁLISIS DE NEGOCIO
-- =============================================================================

-- B1. Devoluciones por producto y categoría
SELECT
    p.sku_homologado,
    p.nombre_producto,
    p.categoria,
    COUNT(*)                 AS devoluciones,
    SUM(f.cantidad_devuelta) AS unidades_devueltas,
    SUM(f.monto_devuelto)    AS monto_devuelto
FROM fact_devoluciones f
JOIN dim_producto p ON f.sk_producto = p.sk_producto
GROUP BY p.sku_homologado, p.nombre_producto, p.categoria
ORDER BY monto_devuelto DESC;

-- B2. Devoluciones por canal de venta (dim_canal conformada)
SELECT
    c.nombre_canal          AS canal_venta,
    c.tipo_canal,
    COUNT(*)                AS devoluciones,
    SUM(f.monto_devuelto)   AS monto_devuelto
FROM fact_devoluciones f
JOIN dim_canal c ON f.sk_canal = c.sk_canal
GROUP BY c.nombre_canal, c.tipo_canal
ORDER BY monto_devuelto DESC;

-- B3. Devoluciones por sucursal
SELECT
    s.nombre_sucursal,
    COUNT(*)              AS devoluciones,
    SUM(f.monto_devuelto) AS monto_devuelto
FROM fact_devoluciones f
JOIN dim_sucursal s ON f.sk_sucursal = s.sk_sucursal
GROUP BY s.nombre_sucursal
ORDER BY monto_devuelto DESC;

-- B4. Devoluciones por mes de la venta original
SELECT
    t.anio,
    t.mes,
    t.nombre_mes,
    COUNT(*)              AS devoluciones,
    SUM(f.monto_devuelto) AS monto_devuelto
FROM fact_devoluciones f
JOIN dim_tiempo t ON f.sk_tiempo = t.sk_tiempo
GROUP BY t.anio, t.mes, t.nombre_mes
ORDER BY t.anio, t.mes;

-- B5. Devoluciones por estado de la transacción original (dim_estado_transaccion)
SELECT
    e.codigo_estado       AS estado_transaccion,
    e.descripcion_estado,
    COUNT(*)              AS devoluciones,
    SUM(f.monto_devuelto) AS monto_devuelto
FROM fact_devoluciones f
JOIN dim_estado_transaccion e ON f.sk_estado_transaccion = e.sk_estado_transaccion
GROUP BY e.codigo_estado, e.descripcion_estado
ORDER BY devoluciones DESC;

-- B6. Tasa de devolución por producto (devoluciones / transacciones en fact_ventas)
SELECT
    p.nombre_producto,
    COUNT(v.id_transaccion) AS transacciones,
    COUNT(d.id_transaccion) AS devoluciones,
    ROUND(100.0 * COUNT(d.id_transaccion) / COUNT(v.id_transaccion), 2) AS tasa_devolucion_pct
FROM fact_ventas v
JOIN dim_producto p ON v.sk_producto = p.sk_producto
LEFT JOIN fact_devoluciones d ON v.id_transaccion = d.id_transaccion
GROUP BY p.nombre_producto
ORDER BY tasa_devolucion_pct DESC;
