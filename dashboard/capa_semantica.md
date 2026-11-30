# Capa Semántica · DataRetail 360 (Capa Gold SQLite)

Este documento define el modelo dimensional, las fórmulas oficiales de KPIs, los sinónimos de negocio y las reglas de consulta sobre `data/capa_gold/dataretail360_gold.db` para asegurar respuestas consistentes en consultas analíticas y flujos **NLQ / Text-to-SQL**.

---

## 1. Arquitectura del Modelo Dimensional (Esquema Estrella · 14 Tablas)

### Tablas de Hechos (4) — Llaves sustitutas (`sk_*`) y métricas numéricas

| Tabla | Tipo de Hecho | Grano | Llaves Foráneas | Métricas Clave |
|---|---|---|---|---|
| `fact_ventas` | Transaccional | 1 fila por transacción de venta (`id_transaccion`) | `sk_cliente`, `sk_producto`, `sk_sucursal`, `sk_canal`, `sk_estado_transaccion`, `sk_tiempo` | `cantidad`, `monto_total`, `es_anulacion_o_devolucion` |
| `fact_devoluciones` | Transaccional | 1 fila por transacción con devolución (`sk_devolucion`) | `sk_cliente`, `sk_producto`, `sk_sucursal`, `sk_canal`, `sk_estado_transaccion`, `sk_tiempo` | `cantidad_devuelta`, `monto_devuelto` |
| `fact_compras_proveedor` | Transaccional | 1 fila por orden de compra (`id_orden_compra`) | `sk_proveedor`, `sk_bodega`, `sk_producto`, `sk_sucursal`, `sk_estado_orden`, `sk_tiempo_pedido`, `sk_tiempo_recepcion` | `cantidad_pedida`, `cantidad_recibida`, `costo_unitario`, `monto_pedido`, `monto_total_compra`, `dias_entrega` |
| `fact_inventario` | **Snapshot Periódico** *(semi-aditivo)* | 1 fila por producto × bodega × fecha de corte mensual (`sk_tiempo`, `sk_producto`, `sk_bodega`) | `sk_tiempo`, `sk_producto`, `sk_bodega`, `sk_sucursal`, `sk_estado_stock` | `stock_disponible`, `nivel_reorden`, `stock_maximo`, `unidades_a_reponer`, `valor_inventario` |

### Dimensiones (10)

* **Conformadas (compartidas entre procesos):**
  * `dim_tiempo` (`sk_tiempo`, `fecha`, `anio`, `trimestre`, `mes`, `nombre_mes`, `dia`, `dia_semana`) — jerarquía `anio → trimestre → mes → fecha`.
  * `dim_producto` *(SCD Tipo 1)* (`sk_producto`, `sku_homologado`, `nombre_producto`, `categoria`, `precio_unitario`) — jerarquía `categoria → nombre_producto`.
  * `dim_sucursal` (`sk_sucursal`, `id_sucursal`, `nombre_sucursal`).
  * `dim_bodega` *(SCD Tipo 1)* (`sk_bodega`, `id_bodega_origen`, `nombre_bodega`, `region`, `tipo_bodega`, `capacidad_unidades`, `responsable`) — jerarquía `region → nombre_bodega`.
  * `dim_cliente` *(SCD Tipo 2)* (`sk_cliente`, `id_cliente_origen`, `nombre_completo`, `email`, `rut_cliente`, `fecha_inicio`, `fecha_fin`, `es_actual`).
  * `dim_canal` (`sk_canal`, `nombre_canal`, `tipo_canal`).
  * `dim_estado_transaccion` (`sk_estado_transaccion`, `codigo_estado`, `descripcion_estado`, `es_valida`).
* **Propias de proceso:**
  * `dim_proveedor` *(SCD Tipo 2)* (`sk_proveedor`, `id_proveedor_origen`, `rut_proveedor`, `razon_social`, `region`, `condicion_pago`, `categoria_proveedor`, `estado_proveedor`, `fecha_inicio`, `fecha_fin`, `es_actual`).
  * `dim_estado_orden` (`sk_estado_orden`, `codigo_estado`, `descripcion_estado`, `es_cancelada`).
  * `dim_estado_stock` (`sk_estado_stock`, `codigo_estado`, `descripcion_estado`, `requiere_reposicion`, `prioridad_alerta`).

---

## 2. Vistas Analíticas Recomendadas (Capa Semántica SQL)

Preferir estas vistas antes de escribir JOINs manuales:
* `vw_dashboard_ventas`
* `vw_dashboard_compras_proveedor`
* `vw_dashboard_margen_producto`
* `vw_dashboard_devoluciones`
* `vw_dashboard_devoluciones_mensual`
* `vw_dashboard_inventario`
* `vw_dashboard_inventario_mensual`
* `vw_dashboard_cobertura_producto`
* `vw_dashboard_scd_resumen`
* `vw_dashboard_scd_historial`

---

## 3. Diccionario de KPIs y Sinónimos de Negocio

| Término de negocio / Sinónimos | Fórmula SQL oficial | Fuente | Umbral / Meta |
|---|---|---|---|
| **Venta neta** ("ingresos netos", "facturación válida") | `SUM(CASE WHEN es_anulacion_o_devolucion = 0 THEN monto_total ELSE 0 END)` | `fact_ventas` / `vw_dashboard_ventas` | Meta ≥ `$16.000.000` / mes |
| **Tasa de anulación/devolución** ("tasa de rechazo") | `100.0 * AVG(es_anulacion_o_devolucion)` | `fact_ventas` / `vw_dashboard_ventas` | Meta ≤ `20%` |
| **Tasa de devolución monetaria** ("% devuelto sobre venta bruta") | `100.0 * SUM(monto_devuelto) / SUM(venta_bruta)` | `vw_dashboard_devoluciones_mensual` | Meta ≤ `4%` mensual |
| **Fill Rate** ("cumplimiento de proveedores", "nivel de servicio") | `100.0 * SUM(cantidad_recibida) / SUM(cantidad_pedida)` | `fact_compras_proveedor` | Meta ≥ `75%` |
| **Aprovisionamiento efectivo** ("monto comprado", "gasto en compras") | `SUM(monto_total_compra)` | `fact_compras_proveedor` | Ref. ≤ `$120.000.000` / mes |
| **Margen bruto estimado** ("rentabilidad por producto") | `100.0 * (precio_venta_catalogo - costo_compra_promedio) / precio_venta_catalogo` | `vw_dashboard_margen_producto` | Meta ≥ `30%` |
| **Tasa de riesgo / quiebre de stock** ("% SKUs críticos") | `100.0 * SUM(requiere_reposicion) / COUNT(*)` por corte mensual | `vw_dashboard_inventario_mensual` | Meta ≤ `25%` |
| **Stock vigente / Unidades a reponer** ("existencias actuales", "reposición urgente") | `SUM(stock_disponible)` / `SUM(unidades_a_reponer)` **solo en `MAX(sk_tiempo)`** | `fact_inventario` / `vw_dashboard_inventario` | `0` quiebres |
| **Días de cobertura** ("rotación", "días de inventario") | `stock_vigente / (unidades_vendidas_netas / 365.0)` | `vw_dashboard_cobertura_producto` | `30` a `120` días |

---

## 4. Reglas de Validación para Consultas NLQ / Text-to-SQL

1. **Semi-aditividad obligatoria en `fact_inventario`:** `stock_disponible` y `valor_inventario` **NUNCA** se suman a través de múltiples fechas de corte (`sk_tiempo`). Para conocer el stock actual o el plan de reposición siempre filtrar `sk_tiempo = (SELECT MAX(sk_tiempo) FROM fact_inventario)` o `es_ultimo_corte = 1`.
2. **Atributos descriptivos en dimensiones:** las columnas `canal_venta`, `estado_transaccion`, `estado_orden`, `es_orden_cancelada` y `estado_stock` pertenecen a sus dimensiones (`dim_canal`, `dim_estado_transaccion`, `dim_estado_orden`, `dim_estado_stock`), no a las tablas `fact_*`. Hacer `JOIN` por llave sustituta o consultar las vistas `vw_dashboard_*`.
3. **Diferenciar venta bruta vs venta neta:** `fact_ventas.monto_total` contiene el valor absoluto de todas las transacciones (incluidas anulaciones y devoluciones). La venta neta exige filtrar `es_anulacion_o_devolucion = 0`.
4. **Vigencia en dimensiones SCD Tipo 2:** al contar clientes o proveedores activos en `dim_cliente` o `dim_proveedor`, filtrar `WHERE es_actual = 1` para no duplicar entidades que tengan versiones históricas cerradas (`es_actual = 0`).
5. **Seguridad y solo lectura:** las consultas analíticas deben ser estrictamente `SELECT` / `WITH` sin exponer datos personales sensibles (`rut_cliente`, `email`) en reportes comerciales.
