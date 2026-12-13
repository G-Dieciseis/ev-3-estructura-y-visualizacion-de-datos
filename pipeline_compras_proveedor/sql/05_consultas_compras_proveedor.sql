-- =============================================================================
-- CONSULTAS DE VALIDACIÓN Y ANÁLISIS - FACT_COMPRAS_PROVEEDOR (CAPA GOLD, SQLITE)
-- =============================================================================
-- Requiere haber ejecutado: pipeline_ventas -> python -m pipeline_compras_proveedor

-- =============================================================================
-- PARTE A: VALIDACIONES DE CALIDAD, INTEGRIDAD Y SCD
-- =============================================================================

-- A1. Total de órdenes cargadas (esperado: 900 · periodo 2023-2025)
SELECT COUNT(*) AS total_ordenes_compra
FROM fact_compras_proveedor;

-- A2. Duplicados por id_orden_compra y sk_compra (esperado: 0 filas)
SELECT id_orden_compra, COUNT(*) AS repeticiones
FROM fact_compras_proveedor
GROUP BY id_orden_compra
HAVING COUNT(*) > 1;

SELECT sk_compra, COUNT(*) AS repeticiones
FROM fact_compras_proveedor
GROUP BY sk_compra
HAVING COUNT(*) > 1;

-- A3. Integridad referencial en las 7 llaves foráneas (esperado: 0 huérfanos en todas)
SELECT
    SUM(CASE WHEN pr.sk_proveedor   IS NULL AND f.sk_proveedor        <> -1       THEN 1 ELSE 0 END) AS huerfanos_proveedor,
    SUM(CASE WHEN b.sk_bodega       IS NULL AND f.sk_bodega           <> -1       THEN 1 ELSE 0 END) AS huerfanos_bodega,
    SUM(CASE WHEN p.sk_producto     IS NULL AND f.sk_producto         <> -1       THEN 1 ELSE 0 END) AS huerfanos_producto,
    SUM(CASE WHEN s.sk_sucursal     IS NULL AND f.sk_sucursal         <> -1       THEN 1 ELSE 0 END) AS huerfanos_sucursal,
    SUM(CASE WHEN eo.sk_estado_orden IS NULL AND f.sk_estado_orden    <> -1       THEN 1 ELSE 0 END) AS huerfanos_estado_orden,
    SUM(CASE WHEN tp.sk_tiempo      IS NULL AND f.sk_tiempo_pedido    <> 19000101 THEN 1 ELSE 0 END) AS huerfanos_tiempo_ped,
    SUM(CASE WHEN tr.sk_tiempo      IS NULL AND f.sk_tiempo_recepcion <> 19000101 THEN 1 ELSE 0 END) AS huerfanos_tiempo_rec
FROM fact_compras_proveedor f
LEFT JOIN dim_proveedor    pr ON f.sk_proveedor        = pr.sk_proveedor
LEFT JOIN dim_bodega       b  ON f.sk_bodega           = b.sk_bodega
LEFT JOIN dim_producto     p  ON f.sk_producto         = p.sk_producto
LEFT JOIN dim_sucursal     s  ON f.sk_sucursal         = s.sk_sucursal
LEFT JOIN dim_estado_orden eo ON f.sk_estado_orden     = eo.sk_estado_orden
LEFT JOIN dim_tiempo       tp ON f.sk_tiempo_pedido    = tp.sk_tiempo
LEFT JOIN dim_tiempo       tr ON f.sk_tiempo_recepcion = tr.sk_tiempo;

-- A4. Auditoría SCD Tipo 2 (dim_proveedor): máximo una versión vigente por proveedor (esperado: 0 filas)
SELECT id_proveedor_origen, COUNT(*) AS versiones_vigentes
FROM dim_proveedor
WHERE es_actual = 1
GROUP BY id_proveedor_origen
HAVING COUNT(*) > 1;

-- A5. Auditoría SCD Tipo 1 (dim_bodega): llave natural única sin duplicados (esperado: 0 filas)
SELECT id_bodega_origen, COUNT(*) AS repeticiones
FROM dim_bodega
GROUP BY id_bodega_origen
HAVING COUNT(*) > 1;

-- A6. Control de cantidades y montos inválidos (esperado: 0 inválidos)
SELECT
    SUM(CASE WHEN cantidad_pedida    <= 0 THEN 1 ELSE 0 END) AS cant_pedida_invalida,
    SUM(CASE WHEN cantidad_recibida  <  0 THEN 1 ELSE 0 END) AS cant_recibida_invalida,
    SUM(CASE WHEN costo_unitario     <= 0 THEN 1 ELSE 0 END) AS costo_invalido,
    SUM(CASE WHEN monto_total_compra <  0 THEN 1 ELSE 0 END) AS monto_invalido
FROM fact_compras_proveedor;

-- =============================================================================
-- PARTE B: ANÁLISIS DE NEGOCIO Y CRUCE CON DIMENSIONES CONFORMADAS
-- =============================================================================

-- B1. Desempeño de proveedores: monto comprado, Fill Rate (%) y Lead Time promedio (días)
SELECT
    pr.razon_social,
    pr.region,
    pr.condicion_pago,
    COUNT(*)                                                                 AS ordenes,
    SUM(f.cantidad_pedida)                                                   AS unidades_pedidas,
    SUM(f.cantidad_recibida)                                                 AS unidades_recibidas,
    ROUND(100.0 * SUM(f.cantidad_recibida) / SUM(f.cantidad_pedida), 2)      AS fill_rate_pct,
    ROUND(AVG(f.dias_entrega), 1)                                            AS lead_time_promedio_dias,
    SUM(f.monto_total_compra)                                                AS monto_total_comprado
FROM fact_compras_proveedor f
JOIN dim_proveedor pr ON f.sk_proveedor = pr.sk_proveedor
GROUP BY pr.razon_social, pr.region, pr.condicion_pago
ORDER BY monto_total_comprado DESC;

-- B2. Compras por bodega de recepción (SCD Tipo 1)
SELECT
    b.nombre_bodega,
    b.tipo_bodega,
    b.region,
    COUNT(*)                  AS ordenes,
    SUM(f.cantidad_recibida)  AS unidades_recibidas,
    SUM(f.monto_total_compra) AS monto_total_comprado
FROM fact_compras_proveedor f
JOIN dim_bodega b ON f.sk_bodega = b.sk_bodega
GROUP BY b.nombre_bodega, b.tipo_bodega, b.region
ORDER BY monto_total_comprado DESC;

-- B3. Compras por sucursal destino (dimensión conformada)
SELECT
    s.nombre_sucursal,
    COUNT(*)                  AS ordenes,
    SUM(f.cantidad_recibida)  AS unidades_recibidas,
    SUM(f.monto_total_compra) AS monto_total_comprado
FROM fact_compras_proveedor f
JOIN dim_sucursal s ON f.sk_sucursal = s.sk_sucursal
GROUP BY s.nombre_sucursal
ORDER BY monto_total_comprado DESC;

-- B4. Evolución mensual de aprovisionamiento (dim_tiempo conformada, rol fecha_pedido)
SELECT
    t.anio,
    t.mes,
    t.nombre_mes,
    COUNT(*)                  AS ordenes,
    SUM(f.cantidad_recibida)  AS unidades_recibidas,
    SUM(f.monto_total_compra) AS monto_total_comprado
FROM fact_compras_proveedor f
JOIN dim_tiempo t ON f.sk_tiempo_pedido = t.sk_tiempo
GROUP BY t.anio, t.mes, t.nombre_mes
ORDER BY t.anio, t.mes;

-- B5. Cruce conformado: Costo promedio de compra vs Precio de venta y margen estimado por producto
SELECT
    p.sku_homologado,
    p.nombre_producto,
    p.categoria,
    p.precio_unitario                                                        AS precio_venta_catalogo,
    ROUND(AVG(f.costo_unitario), 0)                                          AS costo_compra_promedio,
    ROUND(100.0 * (p.precio_unitario - AVG(f.costo_unitario)) / p.precio_unitario, 2) AS margen_estimado_pct,
    SUM(f.cantidad_recibida)                                                 AS unidades_compradas
FROM fact_compras_proveedor f
JOIN dim_producto p ON f.sk_producto = p.sk_producto
GROUP BY p.sku_homologado, p.nombre_producto, p.categoria, p.precio_unitario
ORDER BY margen_estimado_pct DESC;
