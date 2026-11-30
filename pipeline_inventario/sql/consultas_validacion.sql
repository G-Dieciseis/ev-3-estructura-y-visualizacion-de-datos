-- =============================================================================
-- CONSULTAS DE VALIDACIÓN Y ANÁLISIS DE NEGOCIO - FACT_INVENTARIO (SQLITE)
-- Snapshot Periódico Mensual (hecho semi-aditivo: nunca sumar stock entre meses)
-- =============================================================================

-- 1. Resumen del último corte vigente por bodega (plan de reabastecimiento)
SELECT
    b.nombre_bodega,
    b.region,
    COUNT(*) AS total_skus,
    SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END) AS skus_en_alerta,
    SUM(f.stock_disponible) AS stock_total_corte,
    SUM(f.unidades_a_reponer) AS unidades_a_reponer,
    SUM(f.valor_inventario) AS valor_inventario_clp
FROM fact_inventario f
JOIN dim_bodega       b  ON f.sk_bodega       = b.sk_bodega
JOIN dim_estado_stock es ON f.sk_estado_stock = es.sk_estado_stock
WHERE f.sk_tiempo = (SELECT MAX(sk_tiempo) FROM fact_inventario)
GROUP BY b.nombre_bodega, b.region
ORDER BY unidades_a_reponer DESC;

-- 2. Evolución mensual de tasa de riesgo / quiebre de stock
SELECT
    t.anio,
    t.mes,
    COUNT(*) AS total_registros,
    SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END) AS en_riesgo,
    ROUND(100.0 * SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS tasa_riesgo_pct
FROM fact_inventario f
JOIN dim_tiempo       t  ON f.sk_tiempo       = t.sk_tiempo
JOIN dim_estado_stock es ON f.sk_estado_stock = es.sk_estado_stock
GROUP BY t.anio, t.mes
ORDER BY t.anio, t.mes;

-- 3. Duplicados en el grano de snapshot (sk_tiempo, sk_producto, sk_bodega) (esperado: 0 filas)
SELECT sk_tiempo, sk_producto, sk_bodega, COUNT(*) AS repeticiones
FROM fact_inventario
GROUP BY sk_tiempo, sk_producto, sk_bodega
HAVING COUNT(*) > 1;

-- 4. Integridad referencial en las 5 llaves foráneas de fact_inventario (esperado: 0 huérfanos)
SELECT
    SUM(CASE WHEN t.sk_tiempo       IS NULL AND f.sk_tiempo       <> 19000101 THEN 1 ELSE 0 END) AS huerfanos_tiempo,
    SUM(CASE WHEN p.sk_producto     IS NULL AND f.sk_producto     <> -1       THEN 1 ELSE 0 END) AS huerfanos_producto,
    SUM(CASE WHEN b.sk_bodega       IS NULL AND f.sk_bodega       <> -1       THEN 1 ELSE 0 END) AS huerfanos_bodega,
    SUM(CASE WHEN s.sk_sucursal     IS NULL AND f.sk_sucursal     <> -1       THEN 1 ELSE 0 END) AS huerfanos_sucursal,
    SUM(CASE WHEN e.sk_estado_stock IS NULL AND f.sk_estado_stock <> -1       THEN 1 ELSE 0 END) AS huerfanos_estado
FROM fact_inventario f
LEFT JOIN dim_tiempo       t ON f.sk_tiempo       = t.sk_tiempo
LEFT JOIN dim_producto     p ON f.sk_producto     = p.sk_producto
LEFT JOIN dim_bodega       b ON f.sk_bodega       = b.sk_bodega
LEFT JOIN dim_sucursal     s ON f.sk_sucursal     = s.sk_sucursal
LEFT JOIN dim_estado_stock e ON f.sk_estado_stock = e.sk_estado_stock;
