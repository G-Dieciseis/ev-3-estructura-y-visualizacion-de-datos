-- =============================================================================
-- VISTAS ANALÍTICAS (CAPA SEMÁNTICA) EN CAPA GOLD - SQLITE
-- Dashboards de Ventas (fact_ventas), Compras a Proveedores (fact_compras_proveedor),
-- Devoluciones (fact_devoluciones) y Control de Dimensiones SCD Tipo 1 / Tipo 2.
-- Integran los atributos descriptivos desde las dimensiones sin modificar tablas base.
-- =============================================================================

DROP VIEW IF EXISTS vw_dashboard_ventas;
CREATE VIEW vw_dashboard_ventas AS
SELECT
    f.id_transaccion,
    t.sk_tiempo,
    t.fecha,
    t.anio,
    t.trimestre,
    t.anio || '-Q' || t.trimestre                        AS trimestre_etiqueta,
    t.mes,
    t.nombre_mes,
    t.dia,
    t.dia_semana,
    p.sk_producto,
    p.sku_homologado,
    COALESCE(p.nombre_producto, 'Producto Desconocido')  AS nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')               AS categoria,
    p.precio_unitario                                    AS precio_catalogo,
    s.sk_sucursal,
    s.id_sucursal,
    COALESCE(s.nombre_sucursal, 'Sin Asignar')           AS nombre_sucursal,
    f.sk_canal,
    COALESCE(ca.nombre_canal, 'Sin Canal')               AS canal_venta,
    COALESCE(ca.tipo_canal, 'Sin Definir')               AS tipo_canal,
    f.sk_estado_transaccion,
    COALESCE(et.codigo_estado, 'DESCONOCIDO')            AS estado_transaccion,
    COALESCE(et.descripcion_estado, 'Sin descripción')   AS descripcion_estado_trx,
    f.sk_cliente,
    COALESCE(c.id_cliente_origen, 'SIN_CLIENTE')         AS id_cliente_origen,
    COALESCE(c.nombre_completo, 'Cliente No Identificado') AS nombre_cliente,
    COALESCE(c.es_actual, 0)                             AS es_cliente_vigente,
    f.cantidad,
    f.monto_total                                        AS monto_bruto,
    f.es_anulacion_o_devolucion,
    CASE WHEN f.es_anulacion_o_devolucion = 0 THEN f.monto_total ELSE 0 END AS venta_neta,
    CASE WHEN f.es_anulacion_o_devolucion = 0 THEN f.cantidad    ELSE 0 END AS unidades_netas
FROM fact_ventas f
LEFT JOIN dim_tiempo             t  ON f.sk_tiempo             = t.sk_tiempo
LEFT JOIN dim_producto           p  ON f.sk_producto           = p.sk_producto
LEFT JOIN dim_sucursal           s  ON f.sk_sucursal           = s.sk_sucursal
LEFT JOIN dim_canal              ca ON f.sk_canal              = ca.sk_canal
LEFT JOIN dim_estado_transaccion et ON f.sk_estado_transaccion = et.sk_estado_transaccion
LEFT JOIN dim_cliente            c  ON f.sk_cliente            = c.sk_cliente;

DROP VIEW IF EXISTS vw_dashboard_compras_proveedor;
CREATE VIEW vw_dashboard_compras_proveedor AS
SELECT
    f.sk_compra,
    f.id_orden_compra,
    f.sk_tiempo_pedido,
    tp.fecha                                             AS fecha_pedido,
    tp.anio                                              AS anio_pedido,
    tp.trimestre                                         AS trimestre_pedido,
    tp.anio || '-Q' || tp.trimestre                      AS trimestre_etiqueta,
    tp.mes                                               AS mes_pedido,
    tp.nombre_mes                                        AS nombre_mes_pedido,
    f.sk_tiempo_recepcion,
    tr.fecha                                             AS fecha_recepcion,
    f.sk_proveedor,
    COALESCE(pr.id_proveedor_origen, 'SIN_PROVEEDOR')    AS id_proveedor_origen,
    COALESCE(pr.razon_social, 'Proveedor No Identificado') AS razon_social,
    COALESCE(pr.region, 'Sin Región')                    AS region_proveedor,
    COALESCE(pr.condicion_pago, 'Sin Definir')           AS condicion_pago,
    COALESCE(pr.categoria_proveedor, 'Sin Definir')      AS categoria_proveedor,
    COALESCE(pr.estado_proveedor, 'DESCONOCIDO')         AS estado_proveedor,
    COALESCE(pr.es_actual, 0)                            AS es_proveedor_vigente,
    f.sk_bodega,
    COALESCE(b.id_bodega_origen, 'SIN_BODEGA')           AS id_bodega_origen,
    COALESCE(b.nombre_bodega, 'Sin Bodega Asignada')     AS nombre_bodega,
    COALESCE(b.region, 'Sin Región')                     AS region_bodega,
    COALESCE(b.tipo_bodega, 'Sin Definir')               AS tipo_bodega,
    b.capacidad_unidades,
    COALESCE(b.responsable, 'Sin Asignar')               AS responsable_bodega,
    f.sk_producto,
    p.sku_homologado,
    COALESCE(p.nombre_producto, 'Producto Desconocido')  AS nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')               AS categoria,
    p.precio_unitario                                    AS precio_venta_catalogo,
    f.sk_sucursal,
    COALESCE(s.nombre_sucursal, 'Sin Asignar')           AS nombre_sucursal,
    f.sk_estado_orden,
    COALESCE(eo.codigo_estado, 'DESCONOCIDO')            AS estado_orden,
    COALESCE(eo.descripcion_estado, 'Sin descripción')   AS descripcion_estado_orden,
    f.cantidad_pedida,
    f.cantidad_recibida,
    f.costo_unitario,
    f.monto_pedido,
    f.monto_total_compra,
    f.dias_entrega,
    COALESCE(eo.es_cancelada, 0)                         AS es_orden_cancelada
FROM fact_compras_proveedor f
LEFT JOIN dim_tiempo       tp ON f.sk_tiempo_pedido    = tp.sk_tiempo
LEFT JOIN dim_tiempo       tr ON f.sk_tiempo_recepcion = tr.sk_tiempo
LEFT JOIN dim_proveedor    pr ON f.sk_proveedor        = pr.sk_proveedor
LEFT JOIN dim_bodega       b  ON f.sk_bodega           = b.sk_bodega
LEFT JOIN dim_producto     p  ON f.sk_producto         = p.sk_producto
LEFT JOIN dim_sucursal     s  ON f.sk_sucursal         = s.sk_sucursal
LEFT JOIN dim_estado_orden eo ON f.sk_estado_orden     = eo.sk_estado_orden;

DROP VIEW IF EXISTS vw_dashboard_margen_producto;
CREATE VIEW vw_dashboard_margen_producto AS
WITH compras_prod AS (
    SELECT
        sk_producto,
        ROUND(AVG(costo_unitario), 0) AS costo_compra_promedio,
        SUM(cantidad_recibida)        AS unidades_compradas,
        SUM(monto_total_compra)       AS monto_comprado
    FROM fact_compras_proveedor
    GROUP BY sk_producto
),
ventas_prod AS (
    SELECT
        sk_producto,
        SUM(CASE WHEN es_anulacion_o_devolucion = 0 THEN cantidad    ELSE 0 END) AS unidades_vendidas_netas,
        SUM(CASE WHEN es_anulacion_o_devolucion = 0 THEN monto_total ELSE 0 END) AS venta_neta_total
    FROM fact_ventas
    GROUP BY sk_producto
)
SELECT
    p.sk_producto,
    p.sku_homologado,
    p.nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')                                       AS categoria,
    p.precio_unitario                                                            AS precio_venta_catalogo,
    COALESCE(cp.costo_compra_promedio, 0)                                        AS costo_compra_promedio,
    CASE
        WHEN p.precio_unitario > 0 AND cp.costo_compra_promedio IS NOT NULL
        THEN ROUND(100.0 * (p.precio_unitario - cp.costo_compra_promedio) / p.precio_unitario, 2)
        ELSE 0
    END                                                                          AS margen_estimado_pct,
    COALESCE(cp.unidades_compradas, 0)                                           AS unidades_compradas,
    COALESCE(cp.monto_comprado, 0)                                               AS monto_comprado,
    COALESCE(vp.unidades_vendidas_netas, 0)                                      AS unidades_vendidas_netas,
    COALESCE(vp.venta_neta_total, 0)                                             AS venta_neta_total
FROM dim_producto p
LEFT JOIN compras_prod cp ON p.sk_producto = cp.sk_producto
LEFT JOIN ventas_prod  vp ON p.sk_producto = vp.sk_producto;

-- =============================================================================
-- DEVOLUCIONES (fact_devoluciones)
-- Las columnas de producto vienen de dim_producto (SCD Tipo 1): si cambia la
-- categoría o el precio, el dashboard muestra el valor nuevo en toda la historia.
-- Las columnas de cliente vienen de la versión de dim_cliente (SCD Tipo 2)
-- apuntada por la fact (versión histórica o vigente).
-- Canal y estado se resuelven desde dim_canal y dim_estado_transaccion.
-- =============================================================================
DROP VIEW IF EXISTS vw_dashboard_devoluciones;
CREATE VIEW vw_dashboard_devoluciones AS
SELECT
    f.sk_devolucion,
    f.id_transaccion,
    t.sk_tiempo,
    t.fecha,
    t.anio,
    t.trimestre,
    t.anio || '-Q' || t.trimestre                        AS trimestre_etiqueta,
    t.mes,
    t.nombre_mes,
    p.sk_producto,
    p.sku_homologado,
    COALESCE(p.nombre_producto, 'Producto Desconocido')  AS nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')               AS categoria,
    p.precio_unitario                                    AS precio_catalogo,
    s.sk_sucursal,
    COALESCE(s.nombre_sucursal, 'Sin Asignar')           AS nombre_sucursal,
    f.sk_canal,
    COALESCE(ca.nombre_canal, 'Sin Canal')               AS canal_venta,
    COALESCE(ca.tipo_canal, 'Sin Definir')               AS tipo_canal,
    f.sk_estado_transaccion,
    COALESCE(et.codigo_estado, 'DESCONOCIDO')            AS estado_transaccion,
    f.sk_cliente,
    COALESCE(c.id_cliente_origen, 'SIN_CLIENTE')         AS id_cliente_origen,
    COALESCE(c.es_actual, 0)                             AS es_cliente_vigente,
    f.cantidad_devuelta,
    f.monto_devuelto,
    f.fecha_carga
FROM fact_devoluciones f
LEFT JOIN dim_tiempo             t  ON f.sk_tiempo             = t.sk_tiempo
LEFT JOIN dim_producto           p  ON f.sk_producto           = p.sk_producto
LEFT JOIN dim_sucursal           s  ON f.sk_sucursal           = s.sk_sucursal
LEFT JOIN dim_canal              ca ON f.sk_canal              = ca.sk_canal
LEFT JOIN dim_estado_transaccion et ON f.sk_estado_transaccion = et.sk_estado_transaccion
LEFT JOIN dim_cliente            c  ON f.sk_cliente            = c.sk_cliente;

-- Venta bruta mensual (denominador de la tasa de devolución monetaria)
DROP VIEW IF EXISTS vw_dashboard_devoluciones_mensual;
CREATE VIEW vw_dashboard_devoluciones_mensual AS
WITH ventas_mes AS (
    SELECT t.anio, t.trimestre, t.mes, SUM(v.monto_total) AS venta_bruta, COUNT(*) AS transacciones
    FROM fact_ventas v
    JOIN dim_tiempo t ON v.sk_tiempo = t.sk_tiempo
    GROUP BY t.anio, t.trimestre, t.mes
),
dev_mes AS (
    SELECT t.anio, t.mes, SUM(d.monto_devuelto) AS monto_devuelto,
           SUM(d.cantidad_devuelta) AS unidades_devueltas, COUNT(*) AS devoluciones
    FROM fact_devoluciones d
    JOIN dim_tiempo t ON d.sk_tiempo = t.sk_tiempo
    GROUP BY t.anio, t.mes
)
SELECT
    v.anio,
    v.trimestre,
    v.anio || '-Q' || v.trimestre     AS trimestre_etiqueta,
    v.mes,
    v.venta_bruta,
    v.transacciones,
    COALESCE(d.monto_devuelto, 0)     AS monto_devuelto,
    COALESCE(d.unidades_devueltas, 0) AS unidades_devueltas,
    COALESCE(d.devoluciones, 0)       AS devoluciones,
    CASE WHEN v.venta_bruta > 0
         THEN ROUND(100.0 * COALESCE(d.monto_devuelto, 0) / v.venta_bruta, 2)
         ELSE 0 END                   AS tasa_devolucion_pct
FROM ventas_mes v
LEFT JOIN dev_mes d ON v.anio = d.anio AND v.mes = d.mes;

-- =============================================================================
-- CONTROL DE DIMENSIONES SCD (TIPO 1 Y TIPO 2)
-- =============================================================================
-- Resumen por dimensión: filas, versiones vigentes/históricas y entidades con historial.
DROP VIEW IF EXISTS vw_dashboard_scd_resumen;
CREATE VIEW vw_dashboard_scd_resumen AS
SELECT 'dim_cliente' AS dimension, 'SCD Tipo 2' AS tipo_scd,
       COUNT(*) AS filas,
       SUM(CASE WHEN es_actual = 1 THEN 1 ELSE 0 END) AS versiones_vigentes,
       SUM(CASE WHEN es_actual = 0 THEN 1 ELSE 0 END) AS versiones_historicas,
       (SELECT COUNT(*) FROM (SELECT id_cliente_origen FROM dim_cliente
                              GROUP BY id_cliente_origen HAVING COUNT(*) > 1)) AS entidades_con_historial
FROM dim_cliente
UNION ALL
SELECT 'dim_proveedor', 'SCD Tipo 2',
       COUNT(*),
       SUM(CASE WHEN es_actual = 1 THEN 1 ELSE 0 END),
       SUM(CASE WHEN es_actual = 0 THEN 1 ELSE 0 END),
       (SELECT COUNT(*) FROM (SELECT id_proveedor_origen FROM dim_proveedor
                              GROUP BY id_proveedor_origen HAVING COUNT(*) > 1))
FROM dim_proveedor
UNION ALL
SELECT 'dim_producto', 'SCD Tipo 1', COUNT(*), COUNT(*), 0, 0 FROM dim_producto
UNION ALL
SELECT 'dim_bodega', 'SCD Tipo 1', COUNT(*), COUNT(*), 0, 0 FROM dim_bodega;

-- Historial SCD Tipo 2: solo entidades con más de una versión, con los hechos
-- asociados a cada versión (trazabilidad: ventas antiguas -> versión histórica).
DROP VIEW IF EXISTS vw_dashboard_scd_historial;
CREATE VIEW vw_dashboard_scd_historial AS
SELECT
    'dim_cliente'                      AS dimension,
    c.id_cliente_origen                AS id_origen,
    c.sk_cliente                       AS sk,
    c.nombre_completo                  AS descripcion,
    'email: ' || COALESCE(c.email, '-') AS atributos,
    c.fecha_inicio,
    c.fecha_fin,
    c.es_actual,
    (SELECT COUNT(*) FROM fact_ventas v WHERE v.sk_cliente = c.sk_cliente)       AS hechos_asociados,
    (SELECT COUNT(*) FROM fact_devoluciones d WHERE d.sk_cliente = c.sk_cliente) AS devoluciones_asociadas
FROM dim_cliente c
WHERE c.id_cliente_origen IN (
    SELECT id_cliente_origen FROM dim_cliente GROUP BY id_cliente_origen HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'dim_proveedor',
    pr.id_proveedor_origen,
    pr.sk_proveedor,
    pr.razon_social,
    'pago: ' || COALESCE(pr.condicion_pago, '-') || ' · región: ' || COALESCE(pr.region, '-')
        || ' · estado: ' || COALESCE(pr.estado_proveedor, '-'),
    pr.fecha_inicio,
    pr.fecha_fin,
    pr.es_actual,
    (SELECT COUNT(*) FROM fact_compras_proveedor f WHERE f.sk_proveedor = pr.sk_proveedor),
    0
FROM dim_proveedor pr
WHERE pr.id_proveedor_origen IN (
    SELECT id_proveedor_origen FROM dim_proveedor GROUP BY id_proveedor_origen HAVING COUNT(*) > 1
);

-- =============================================================================
-- INVENTARIO POR BODEGA (fact_inventario - Snapshot Periódico, semi-aditivo)
-- stock_disponible y valor_inventario se suman entre productos/bodegas en una
-- misma fecha de corte, nunca a través de múltiples meses.
-- =============================================================================
DROP VIEW IF EXISTS vw_dashboard_inventario;
CREATE VIEW vw_dashboard_inventario AS
SELECT
    f.sk_inventario,
    f.sk_tiempo,
    t.fecha                                              AS fecha_corte,
    t.anio,
    t.trimestre,
    t.anio || '-Q' || t.trimestre                        AS trimestre_etiqueta,
    t.mes,
    t.nombre_mes,
    CASE WHEN f.sk_tiempo = (SELECT MAX(sk_tiempo) FROM fact_inventario) THEN 1 ELSE 0 END AS es_ultimo_corte,
    f.sk_producto,
    p.sku_homologado,
    COALESCE(p.nombre_producto, 'Producto Desconocido')  AS nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')               AS categoria,
    p.precio_unitario                                    AS precio_catalogo,
    f.sk_bodega,
    COALESCE(b.id_bodega_origen, 'SIN_BODEGA')           AS id_bodega_origen,
    COALESCE(b.nombre_bodega, 'Sin Bodega Asignada')     AS nombre_bodega,
    COALESCE(b.region, 'Sin Región')                     AS region_bodega,
    COALESCE(b.tipo_bodega, 'Sin Definir')               AS tipo_bodega,
    COALESCE(b.responsable, 'Sin Asignar')               AS responsable_bodega,
    f.sk_sucursal,
    COALESCE(s.nombre_sucursal, 'Sin Asignar')           AS nombre_sucursal,
    f.sk_estado_stock,
    COALESCE(es.codigo_estado, 'DESCONOCIDO')            AS estado_stock,
    COALESCE(es.descripcion_estado, 'Sin descripción')   AS descripcion_estado_stock,
    COALESCE(es.requiere_reposicion, 0)                  AS requiere_reposicion,
    COALESCE(es.prioridad_alerta, 4)                     AS prioridad_alerta,
    f.stock_disponible,
    f.nivel_reorden,
    f.stock_maximo,
    f.unidades_a_reponer,
    f.valor_inventario,
    f.fecha_carga
FROM fact_inventario f
LEFT JOIN dim_tiempo       t  ON f.sk_tiempo       = t.sk_tiempo
LEFT JOIN dim_producto     p  ON f.sk_producto     = p.sk_producto
LEFT JOIN dim_bodega       b  ON f.sk_bodega       = b.sk_bodega
LEFT JOIN dim_sucursal     s  ON f.sk_sucursal     = s.sk_sucursal
LEFT JOIN dim_estado_stock es ON f.sk_estado_stock = es.sk_estado_stock;

DROP VIEW IF EXISTS vw_dashboard_inventario_mensual;
CREATE VIEW vw_dashboard_inventario_mensual AS
SELECT
    t.anio,
    t.trimestre,
    t.anio || '-Q' || t.trimestre                                             AS trimestre_etiqueta,
    t.mes,
    f.sk_tiempo,
    t.fecha                                                                   AS fecha_corte,
    COUNT(*)                                                                  AS total_registros,
    SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END)               AS en_riesgo,
    SUM(CASE WHEN es.codigo_estado = 'QUIEBRE' THEN 1 ELSE 0 END)             AS en_quiebre,
    SUM(CASE WHEN es.codigo_estado = 'CRITICO' THEN 1 ELSE 0 END)             AS en_critico,
    SUM(CASE WHEN es.codigo_estado = 'SOBRESTOCK' THEN 1 ELSE 0 END)          AS en_sobrestock,
    ROUND(100.0 * SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS tasa_riesgo_pct,
    SUM(f.stock_disponible)                                                   AS stock_total_corte,
    SUM(f.valor_inventario)                                                   AS valor_inventario_corte,
    SUM(f.unidades_a_reponer)                                                 AS unidades_a_reponer_corte
FROM fact_inventario f
JOIN dim_tiempo       t  ON f.sk_tiempo       = t.sk_tiempo
JOIN dim_estado_stock es ON f.sk_estado_stock = es.sk_estado_stock
GROUP BY t.anio, t.trimestre, t.mes, f.sk_tiempo, t.fecha;

-- Cruce conformado: stock del último corte (fact_inventario) vs demanda anual del último año (fact_ventas)
DROP VIEW IF EXISTS vw_dashboard_cobertura_producto;
CREATE VIEW vw_dashboard_cobertura_producto AS
WITH ultimo_corte AS (
    SELECT f.sk_tiempo AS sk_tiempo_max, t.anio AS anio_vigente
    FROM fact_inventario f
    JOIN dim_tiempo t ON f.sk_tiempo = t.sk_tiempo
    ORDER BY f.sk_tiempo DESC
    LIMIT 1
),
inv_actual AS (
    SELECT
        f.sk_producto,
        SUM(f.stock_disponible)                                     AS stock_vigente,
        SUM(f.valor_inventario)                                     AS valor_inventario_vigente,
        SUM(f.unidades_a_reponer)                                   AS unidades_a_reponer,
        SUM(CASE WHEN es.requiere_reposicion = 1 THEN 1 ELSE 0 END) AS bodegas_en_riesgo,
        COUNT(*)                                                    AS total_bodegas
    FROM fact_inventario f
    JOIN ultimo_corte     uc ON f.sk_tiempo       = uc.sk_tiempo_max
    JOIN dim_estado_stock es ON f.sk_estado_stock = es.sk_estado_stock
    GROUP BY f.sk_producto
),
ventas_anuales AS (
    SELECT
        v.sk_producto,
        SUM(CASE WHEN v.es_anulacion_o_devolucion = 0 THEN v.cantidad ELSE 0 END) AS unidades_vendidas_netas
    FROM fact_ventas v
    JOIN dim_tiempo   t  ON v.sk_tiempo = t.sk_tiempo
    JOIN ultimo_corte uc ON t.anio      = uc.anio_vigente
    GROUP BY v.sk_producto
)
SELECT
    p.sk_producto,
    p.sku_homologado,
    p.nombre_producto,
    COALESCE(p.categoria, 'Sin Categoría')                  AS categoria,
    p.precio_unitario                                       AS precio_catalogo,
    COALESCE(ia.stock_vigente, 0)                           AS stock_vigente,
    COALESCE(ia.valor_inventario_vigente, 0)                AS valor_inventario_vigente,
    COALESCE(ia.unidades_a_reponer, 0)                      AS unidades_a_reponer,
    COALESCE(ia.bodegas_en_riesgo, 0)                       AS bodegas_en_riesgo,
    COALESCE(ia.total_bodegas, 0)                           AS total_bodegas,
    COALESCE(va.unidades_vendidas_netas, 0)                 AS unidades_vendidas_netas,
    ROUND(COALESCE(va.unidades_vendidas_netas, 0) / 365.0, 2) AS demanda_diaria_prom,
    CASE
        WHEN COALESCE(va.unidades_vendidas_netas, 0) > 0
        THEN ROUND(COALESCE(ia.stock_vigente, 0) / (va.unidades_vendidas_netas / 365.0), 1)
        ELSE 0
    END                                                     AS dias_cobertura
FROM dim_producto p
LEFT JOIN inv_actual     ia ON p.sk_producto = ia.sk_producto
LEFT JOIN ventas_anuales va ON p.sk_producto = va.sk_producto;
