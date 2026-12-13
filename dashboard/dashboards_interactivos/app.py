"""Dashboard interactivo DataRetail 360 (Ventas, Compras, Devoluciones, Inventario y NLQ).

Conecta directamente a la Capa Gold SQLite ('data/capa_gold/dataretail360_gold.db')
a través de las 10 vistas analíticas del modelo dimensional (4 tablas de hechos).

Ejecución desde la raíz del proyecto:
    python -m streamlit run dashboard/dashboards_interactivos/app.py
"""

import os
import sys

import pandas as pd
import plotly.express as px
import streamlit as st

PROYECTO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROYECTO_DIR not in sys.path:
    sys.path.insert(0, PROYECTO_DIR)

from dashboard.vistas_gold import DB_PATH
from dashboard.datos import (
    cargar_datos_dashboard,
    cargar_datos_devoluciones,
    cargar_datos_inventario,
)
from dashboard.generar_dashboards_kpi import (
    META_VENTA_NETA_MENSUAL,
    UMBRAL_ANULACION_PCT,
    META_FILL_RATE_PCT,
    PRESUPUESTO_COMPRAS_MENSUAL,
    META_MARGEN_PCT,
    UMBRAL_DEVOLUCION_PCT,
    UMBRAL_RIESGO_STOCK_PCT,
    MIN_DIAS_COBERTURA,
    MAX_DIAS_COBERTURA,
)
from dashboard.nlq_consultas import (
    CONSULTAS_NLQ,
    CASOS_ALUCINACION,
    buscar_consultas_nlq,
    ejecutar_sql_solo_lectura,
    evaluar_caso_alucinacion,
    leer_capa_semantica,
)

# Umbrales complementarios propios del panel interactivo (en línea con la Ficha de KPIs)
META_TICKET_PROMEDIO = 200_000
META_LEAD_TIME_DIAS = 12.0
UMBRAL_CANCELACION_OC_PCT = 20.0

# Paleta accesible (Okabe-Ito: distinguible para daltonismo, sin depender solo de rojo/verde)
PALETA = ['#0072B2', '#009E73', '#E69F00', '#56B4E9', '#CC79A7', '#D55E00']

st.set_page_config(
    page_title="DataRetail 360 · Dashboard Analítico",
    page_icon="📊",
    layout="wide",
)


def fmt_clp(valor):
    return f"${int(round(valor)):,}".replace(",", ".")


@st.cache_data(ttl=60)
def obtener_datos():
    df_ventas, df_compras, df_margen = cargar_datos_dashboard()
    df_dev, df_dev_mensual = cargar_datos_devoluciones()
    df_inv, df_inv_mensual, df_cobertura = cargar_datos_inventario()
    return (
        df_ventas, df_compras, df_margen,
        df_dev, df_dev_mensual,
        df_inv, df_inv_mensual, df_cobertura,
    )


def render_tab_ventas(df_ventas):
    st.subheader("Desempeño Comercial · Ventas (`fact_ventas`)")

    if df_ventas.empty:
        st.warning("No hay registros en `vw_dashboard_ventas`. Ejecute primero `python ejecutar_pipeline.py`.")
        return

    # --- Filtros (Slicers) ---
    f0, f1, f2, f3, f4 = st.columns(5)
    anios = sorted(df_ventas['anio'].dropna().astype(int).unique().tolist())
    trimestres = sorted(df_ventas['trimestre_etiqueta'].dropna().unique().tolist())
    canales = sorted(df_ventas['canal_venta'].dropna().unique().tolist())
    sucursales = sorted(df_ventas['nombre_sucursal'].dropna().unique().tolist())
    categorias = sorted(df_ventas['categoria'].dropna().unique().tolist())

    sel_anio = f0.multiselect("Año", anios, default=anios, key="v_anio")
    sel_trim = f1.multiselect("Trimestre", trimestres, default=trimestres, key="v_trim")
    sel_canal = f2.multiselect("Canal de venta", canales, default=canales, key="v_canal")
    sel_suc = f3.multiselect("Sucursal", sucursales, default=sucursales, key="v_suc")
    sel_cat = f4.multiselect("Categoría", categorias, default=categorias, key="v_cat")

    df = df_ventas[
        df_ventas['anio'].isin(sel_anio)
        & df_ventas['trimestre_etiqueta'].isin(sel_trim)
        & df_ventas['canal_venta'].isin(sel_canal)
        & df_ventas['nombre_sucursal'].isin(sel_suc)
        & df_ventas['categoria'].isin(sel_cat)
    ]

    if df.empty:
        st.info("No hay transacciones de ventas para la combinación de filtros seleccionada.")
        return

    # --- Fila 1: Tarjetas KPI con umbrales ---
    venta_neta = df['venta_neta'].sum()
    venta_bruta = df['monto_bruto'].sum()
    total_trx = len(df)
    trx_netas = int((~df['es_anulacion_o_devolucion']).sum())
    unidades_netas = int(df['unidades_netas'].sum())
    ticket_prom = venta_neta / trx_netas if trx_netas > 0 else 0
    tasa_anul = 100.0 * df['es_anulacion_o_devolucion'].mean()

    estado_anul = (
        f"✔ En meta (≤ {UMBRAL_ANULACION_PCT:.0f}%)"
        if tasa_anul <= UMBRAL_ANULACION_PCT
        else f"▲ Alerta (> {UMBRAL_ANULACION_PCT:.0f}%)"
    )
    estado_ticket = (
        f"✔ En meta (≥ {fmt_clp(META_TICKET_PROMEDIO)})"
        if ticket_prom >= META_TICKET_PROMEDIO
        else f"▲ Revisar (< {fmt_clp(META_TICKET_PROMEDIO)})"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Venta Neta Total", fmt_clp(venta_neta), f"Bruto: {fmt_clp(venta_bruta)}", delta_color="off")
    k2.metric("Ticket Promedio Neto", fmt_clp(ticket_prom), estado_ticket, delta_color="off")
    k3.metric("Unidades Netas Vendidas", f"{unidades_netas:,}".replace(",", "."), f"{trx_netas} trx válidas / {total_trx} tot.", delta_color="off")
    k4.metric("Tasa Anulación / Devolución", f"{tasa_anul:.1f}%", estado_anul, delta_color="off")

    st.divider()

    # --- Fila 2: Tendencia con Drill-down (Año -> Trimestre -> Mes) + Categoría/Producto ---
    c_izq, c_der = st.columns([3, 2])

    with c_izq:
        nivel = st.radio(
            "Nivel de drill-down temporal (`dim_tiempo`):",
            ["Mes", "Trimestre", "Año"],
            horizontal=True,
            key="v_drill",
        )
        if nivel == "Mes":
            col_x, ord_cols = 'mes_etiqueta', ['anio', 'mes']
        elif nivel == "Trimestre":
            col_x, ord_cols = 'trimestre_etiqueta', ['anio', 'trimestre']
        else:
            col_x, ord_cols = 'anio', ['anio']

        grp_cols = list(dict.fromkeys(ord_cols + [col_x]))
        serie = (
            df.groupby(grp_cols, as_index=False)['venta_neta']
            .sum()
            .sort_values(ord_cols)
        )
        if nivel == "Año":
            serie[col_x] = serie[col_x].astype(int).astype(str)
        peak = serie.loc[serie['venta_neta'].idxmax()]
        titulo_tendencia = f"El peak de venta neta fue {fmt_clp(peak['venta_neta'])} en {peak[col_x]}"

        fig_tend = px.line(
            serie,
            x=col_x,
            y='venta_neta',
            markers=True,
            title=titulo_tendencia,
            labels={col_x: nivel, 'venta_neta': 'Venta Neta (CLP)'},
            color_discrete_sequence=[PALETA[0]],
        )
        fig_tend.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_tickprefix="$")
        st.plotly_chart(fig_tend, width="stretch")

    with c_der:
        vista_prod = st.radio(
            "Desglose por:",
            ["Categoría", "Top 8 Productos"],
            horizontal=True,
            key="v_prod_vista",
        )
        if vista_prod == "Categoría":
            agrup = (
                df.groupby('categoria', as_index=False)['venta_neta']
                .sum()
                .sort_values('venta_neta', ascending=True)
            )
            lider = agrup.iloc[-1]
            fig_prod = px.bar(
                agrup,
                x='venta_neta',
                y='categoria',
                orientation='h',
                title=f"Líder por categoría: {lider['categoria']} ({fmt_clp(lider['venta_neta'])})",
                labels={'venta_neta': 'Venta Neta (CLP)', 'categoria': 'Categoría'},
                color_discrete_sequence=[PALETA[1]],
            )
        else:
            agrup = (
                df.groupby('nombre_producto', as_index=False)['venta_neta']
                .sum()
                .sort_values('venta_neta', ascending=False)
                .head(8)
                .sort_values('venta_neta', ascending=True)
            )
            lider = agrup.iloc[-1]
            fig_prod = px.bar(
                agrup,
                x='venta_neta',
                y='nombre_producto',
                orientation='h',
                title=f"Producto líder: {lider['nombre_producto']} ({fmt_clp(lider['venta_neta'])})",
                labels={'venta_neta': 'Venta Neta (CLP)', 'nombre_producto': 'Producto'},
                color_discrete_sequence=[PALETA[1]],
            )
        fig_prod.update_layout(margin=dict(l=10, r=10, t=50, b=10), xaxis_tickprefix="$")
        st.plotly_chart(fig_prod, width="stretch")

    # --- Fila 3: Canal y Sucursal ---
    suc_canal = (
        df.groupby(['nombre_sucursal', 'canal_venta'], as_index=False)
        .agg(venta_neta=('venta_neta', 'sum'), transacciones=('id_transaccion', 'count'))
        .sort_values('venta_neta', ascending=False)
    )
    top_suc = suc_canal.groupby('nombre_sucursal')['venta_neta'].sum().idxmax()
    fig_suc = px.bar(
        suc_canal,
        x='nombre_sucursal',
        y='venta_neta',
        color='canal_venta',
        barmode='group',
        title=f"Venta neta por sucursal y canal · Mayor aporte: {top_suc}",
        labels={'nombre_sucursal': 'Sucursal / Canal', 'venta_neta': 'Venta Neta (CLP)', 'canal_venta': 'Canal'},
        color_discrete_sequence=PALETA,
    )
    fig_suc.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_tickprefix="$")
    st.plotly_chart(fig_suc, width="stretch")

    # --- Tabla de detalle + Ficha de KPIs ---
    with st.expander("📋 Tabla de detalle de transacciones (filtrada)", expanded=False):
        cols_mostrar = [
            'id_transaccion', 'fecha', 'nombre_sucursal', 'canal_venta',
            'sku_homologado', 'nombre_producto', 'categoria',
            'nombre_cliente', 'cantidad', 'monto_bruto', 'venta_neta', 'es_anulacion_o_devolucion',
        ]
        st.dataframe(df[cols_mostrar].sort_values('fecha', ascending=False), width="stretch", hide_index=True)
        st.download_button(
            "Descargar detalle de ventas (CSV)",
            df[cols_mostrar].to_csv(index=False).encode('utf-8-sig'),
            file_name="detalle_ventas_filtrado.csv",
            mime="text/csv",
        )

    with st.expander("📑 Ficha de KPIs · Ventas", expanded=False):
        st.table(pd.DataFrame([
            {"KPI": "Venta Neta Total", "Fórmula": "SUM(monto_total) donde es_anulacion_o_devolucion = 0",
             "Fuente Gold": "vw_dashboard_ventas (fact_ventas)", "Umbral": f"Meta ≥ {fmt_clp(META_VENTA_NETA_MENSUAL)} / mes", "Dueño": "Gerencia Comercial"},
            {"KPI": "Ticket Promedio Neto", "Fórmula": "Venta Neta Total / Transacciones Válidas",
             "Fuente Gold": "vw_dashboard_ventas (fact_ventas)", "Umbral": f"Meta ≥ {fmt_clp(META_TICKET_PROMEDIO)}", "Dueño": "Jefatura Comercial"},
            {"KPI": "Tasa Anulación / Devolución", "Fórmula": "Trx marcadas / Total Trx × 100",
             "Fuente Gold": "vw_dashboard_ventas (fact_ventas)", "Umbral": f"Meta ≤ {UMBRAL_ANULACION_PCT:.0f}% (alerta > {UMBRAL_ANULACION_PCT:.0f}%)", "Dueño": "Operaciones / Postventa"},
        ]))


def render_tab_compras(df_compras, df_margen):
    st.subheader("Aprovisionamiento y Desempeño de Proveedores (`fact_compras_proveedor`)")

    if df_compras.empty:
        st.warning("No hay registros en `vw_dashboard_compras_proveedor`. Ejecute primero `python -m pipeline_compras_proveedor`.")
        return

    # --- Filtros (Slicers) ---
    f0, f1, f2, f3, f4, f5 = st.columns(6)
    anios = sorted(df_compras['anio_pedido'].dropna().astype(int).unique().tolist())
    trimestres = sorted(df_compras['trimestre_etiqueta'].dropna().unique().tolist())
    regiones = sorted(df_compras['region_proveedor'].dropna().unique().tolist())
    bodegas = sorted(df_compras['nombre_bodega'].dropna().unique().tolist())
    estados = sorted(df_compras['estado_orden'].dropna().unique().tolist())
    categorias = sorted(df_compras['categoria'].dropna().unique().tolist())

    sel_anio = f0.multiselect("Año pedido", anios, default=anios, key="c_anio")
    sel_trim = f1.multiselect("Trimestre pedido", trimestres, default=trimestres, key="c_trim")
    sel_reg = f2.multiselect("Región proveedor", regiones, default=regiones, key="c_reg")
    sel_bod = f3.multiselect("Bodega (SCD1)", bodegas, default=bodegas, key="c_bod")
    sel_est = f4.multiselect("Estado orden", estados, default=estados, key="c_est")
    sel_cat = f5.multiselect("Categoría", categorias, default=categorias, key="c_cat")

    df = df_compras[
        df_compras['anio_pedido'].isin(sel_anio)
        & df_compras['trimestre_etiqueta'].isin(sel_trim)
        & df_compras['region_proveedor'].isin(sel_reg)
        & df_compras['nombre_bodega'].isin(sel_bod)
        & df_compras['estado_orden'].isin(sel_est)
        & df_compras['categoria'].isin(sel_cat)
    ]

    if df.empty:
        st.info("No hay órdenes de compra para la combinación de filtros seleccionada.")
        return

    # --- Fila 1: Tarjetas KPI con umbrales ---
    monto_comprado = df['monto_total_compra'].sum()
    monto_pedido = df['monto_pedido'].sum()
    unid_rec = int(df['cantidad_recibida'].sum())
    unid_ped = int(df['cantidad_pedida'].sum())
    fill_rate = (100.0 * unid_rec / unid_ped) if unid_ped > 0 else 0.0
    lead_time = df['dias_entrega'].dropna().mean()
    lead_time_txt = f"{lead_time:.1f} días" if pd.notna(lead_time) else "N/A"
    tasa_cancel = 100.0 * df['es_orden_cancelada'].mean()

    estado_fr = (
        f"✔ En meta (≥ {META_FILL_RATE_PCT:.0f}%)"
        if fill_rate >= META_FILL_RATE_PCT
        else f"▲ Alerta (< {META_FILL_RATE_PCT:.0f}%)"
    )
    estado_lt = (
        f"✔ En meta (≤ {META_LEAD_TIME_DIAS:.0f} días)"
        if (pd.notna(lead_time) and lead_time <= META_LEAD_TIME_DIAS)
        else f"▲ Alerta (> {META_LEAD_TIME_DIAS:.0f} días)"
    )
    estado_canc = (
        f"✔ En meta (≤ {UMBRAL_CANCELACION_OC_PCT:.0f}%)"
        if tasa_cancel <= UMBRAL_CANCELACION_OC_PCT
        else f"▲ Alerta (> {UMBRAL_CANCELACION_OC_PCT:.0f}%)"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Monto Comprado Efectivo", fmt_clp(monto_comprado), f"Pedido: {fmt_clp(monto_pedido)}", delta_color="off")
    k2.metric("Fill Rate (Unidades)", f"{fill_rate:.1f}%", f"{estado_fr} · {unid_rec:,}/{unid_ped:,}".replace(",", "."), delta_color="off")
    k3.metric("Lead Time Promedio", lead_time_txt, estado_lt, delta_color="off")
    k4.metric("Tasa Órdenes Canceladas", f"{tasa_cancel:.1f}%", f"{estado_canc} · {len(df)} OC", delta_color="off")

    st.divider()

    # --- Fila 2: Evolución temporal con Drill-down + Ranking de Proveedores ---
    c_izq, c_der = st.columns([3, 2])

    with c_izq:
        nivel = st.radio(
            "Nivel de drill-down temporal (`dim_tiempo`, fecha pedido):",
            ["Mes", "Trimestre", "Año"],
            horizontal=True,
            key="c_drill",
        )
        if nivel == "Mes":
            col_x, ord_cols = 'mes_etiqueta', ['anio_pedido', 'mes_pedido']
        elif nivel == "Trimestre":
            col_x, ord_cols = 'trimestre_etiqueta', ['anio_pedido', 'trimestre_pedido']
        else:
            col_x, ord_cols = 'anio_pedido', ['anio_pedido']

        grp_cols = list(dict.fromkeys(ord_cols + [col_x]))
        serie = (
            df.groupby(grp_cols, as_index=False)['monto_total_compra']
            .sum()
            .sort_values(ord_cols)
        )
        if nivel == "Año":
            serie[col_x] = serie[col_x].astype(int).astype(str)
        peak = serie.loc[serie['monto_total_compra'].idxmax()]
        fig_tend = px.line(
            serie,
            x=col_x,
            y='monto_total_compra',
            markers=True,
            title=f"Peak de aprovisionamiento: {fmt_clp(peak['monto_total_compra'])} en {peak[col_x]}",
            labels={col_x: nivel, 'monto_total_compra': 'Monto Comprado (CLP)'},
            color_discrete_sequence=[PALETA[5]],
        )
        fig_tend.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_tickprefix="$")
        st.plotly_chart(fig_tend, width="stretch")

    with c_der:
        prov_df = (
            df.groupby('razon_social', as_index=False)
            .agg(
                monto_total_compra=('monto_total_compra', 'sum'),
                unid_rec=('cantidad_recibida', 'sum'),
                unid_ped=('cantidad_pedida', 'sum'),
            )
        )
        prov_df['fill_rate_pct'] = (100.0 * prov_df['unid_rec'] / prov_df['unid_ped']).round(1)
        top_prov = prov_df.sort_values('monto_total_compra', ascending=False).head(8).sort_values('monto_total_compra')
        lider = top_prov.iloc[-1]
        fig_prov = px.bar(
            top_prov,
            x='monto_total_compra',
            y='razon_social',
            orientation='h',
            hover_data={'fill_rate_pct': True},
            title=f"Top proveedores · Líder: {lider['razon_social']}",
            labels={'monto_total_compra': 'Monto Comprado (CLP)', 'razon_social': 'Proveedor', 'fill_rate_pct': 'Fill Rate (%)'},
            color_discrete_sequence=[PALETA[0]],
        )
        fig_prov.update_layout(margin=dict(l=10, r=10, t=50, b=10), xaxis_tickprefix="$")
        st.plotly_chart(fig_prov, width="stretch")

    # --- Fila 3: Bodegas (SCD1) / Sucursales + Cruce conformado de Margen Estimado ---
    b_izq, b_der = st.columns(2)

    with b_izq:
        bod_df = (
            df.groupby(['nombre_bodega', 'tipo_bodega'], as_index=False)
            .agg(monto_total_compra=('monto_total_compra', 'sum'), unidades=('cantidad_recibida', 'sum'))
            .sort_values('monto_total_compra', ascending=False)
        )
        top_bod = bod_df.iloc[0]['nombre_bodega']
        fig_bod = px.bar(
            bod_df,
            x='nombre_bodega',
            y='monto_total_compra',
            color='tipo_bodega',
            title=f"Aprovisionamiento por bodega (SCD1) · Principal: {top_bod}",
            labels={'nombre_bodega': 'Bodega', 'monto_total_compra': 'Monto Comprado (CLP)', 'tipo_bodega': 'Tipo'},
            color_discrete_sequence=PALETA,
        )
        fig_bod.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_tickprefix="$")
        st.plotly_chart(fig_bod, width="stretch")

    with b_der:
        margen_filt = df_margen[df_margen['categoria'].isin(sel_cat)].sort_values('margen_estimado_pct', ascending=True)
        if not margen_filt.empty:
            mejor = margen_filt.iloc[-1]
            fig_marg = px.bar(
                margen_filt,
                x='margen_estimado_pct',
                y='nombre_producto',
                color='categoria',
                orientation='h',
                hover_data={'precio_venta_catalogo': True, 'costo_compra_promedio': True},
                title=f"Margen estimado por producto (cruce conformado) · Máx: {mejor['margen_estimado_pct']:.1f}%",
                labels={
                    'margen_estimado_pct': 'Margen Estimado (%)',
                    'nombre_producto': 'Producto',
                    'categoria': 'Categoría',
                },
                color_discrete_sequence=PALETA,
            )
            fig_marg.update_layout(margin=dict(l=10, r=10, t=50, b=10), xaxis_ticksuffix="%")
            st.plotly_chart(fig_marg, width="stretch")

    # --- Tabla de detalle + Ficha de KPIs ---
    with st.expander("📋 Tabla de detalle de órdenes de compra (filtrada)", expanded=False):
        cols_mostrar = [
            'id_orden_compra', 'fecha_pedido', 'fecha_recepcion', 'estado_orden',
            'razon_social', 'region_proveedor', 'condicion_pago',
            'nombre_bodega', 'nombre_sucursal', 'sku_homologado', 'nombre_producto',
            'cantidad_pedida', 'cantidad_recibida', 'costo_unitario', 'monto_total_compra', 'dias_entrega',
        ]
        st.dataframe(df[cols_mostrar].sort_values('fecha_pedido', ascending=False), width="stretch", hide_index=True)
        st.download_button(
            "Descargar detalle de compras (CSV)",
            df[cols_mostrar].to_csv(index=False).encode('utf-8-sig'),
            file_name="detalle_compras_proveedor_filtrado.csv",
            mime="text/csv",
        )

    with st.expander("📑 Ficha de KPIs · Compras a Proveedores", expanded=False):
        st.table(pd.DataFrame([
            {"KPI": "Monto Comprado Efectivo", "Fórmula": "SUM(cantidad_recibida × costo_unitario)",
             "Fuente Gold": "vw_dashboard_compras_proveedor", "Umbral": f"Referencia ≤ {fmt_clp(PRESUPUESTO_COMPRAS_MENSUAL)} / mes", "Dueño": "Jefatura de Compras"},
            {"KPI": "Fill Rate (%)", "Fórmula": "SUM(cantidad_recibida) / SUM(cantidad_pedida) × 100",
             "Fuente Gold": "vw_dashboard_compras_proveedor", "Umbral": f"Meta ≥ {META_FILL_RATE_PCT:.0f}% (alerta < {META_FILL_RATE_PCT:.0f}%)", "Dueño": "Operaciones / Abastecimiento"},
            {"KPI": "Lead Time Promedio", "Fórmula": "AVG(fecha_recepcion − fecha_pedido) en días",
             "Fuente Gold": "vw_dashboard_compras_proveedor", "Umbral": f"Meta ≤ {META_LEAD_TIME_DIAS:.0f} días", "Dueño": "Logística"},
            {"KPI": "Margen Estimado (%)", "Fórmula": "(precio_venta_catalogo − costo_compra_promedio) / precio_venta_catalogo × 100",
             "Fuente Gold": "vw_dashboard_margen_producto (cruce conformado)", "Umbral": f"Meta ≥ {META_MARGEN_PCT:.0f}%", "Dueño": "Gerencia Comercial / Compras"},
        ]))


def render_tab_devoluciones(df_dev, df_dev_mensual):
    st.subheader("Control Postventa · Devoluciones (`fact_devoluciones`)")

    if df_dev.empty:
        st.warning("No hay registros en `vw_dashboard_devoluciones`. Ejecute primero `python -m pipeline_devoluciones`.")
        return

    f0, f1, f2, f3, f4 = st.columns(5)
    anios = sorted(df_dev['anio'].dropna().astype(int).unique().tolist())
    trimestres = sorted(df_dev['trimestre_etiqueta'].dropna().unique().tolist())
    canales = sorted(df_dev['canal_venta'].dropna().unique().tolist())
    sucursales = sorted(df_dev['nombre_sucursal'].dropna().unique().tolist())
    categorias = sorted(df_dev['categoria'].dropna().unique().tolist())

    sel_anio = f0.multiselect("Año", anios, default=anios, key="d_anio")
    sel_trim = f1.multiselect("Trimestre", trimestres, default=trimestres, key="d_trim")
    sel_canal = f2.multiselect("Canal de venta", canales, default=canales, key="d_canal")
    sel_suc = f3.multiselect("Sucursal", sucursales, default=sucursales, key="d_suc")
    sel_cat = f4.multiselect("Categoría (SCD1)", categorias, default=categorias, key="d_cat")

    df = df_dev[
        df_dev['anio'].isin(sel_anio)
        & df_dev['trimestre_etiqueta'].isin(sel_trim)
        & df_dev['canal_venta'].isin(sel_canal)
        & df_dev['nombre_sucursal'].isin(sel_suc)
        & df_dev['categoria'].isin(sel_cat)
    ]

    if df.empty:
        st.info("No hay devoluciones para la combinación de filtros seleccionada.")
        return

    venta_bruta_tot = float(df_dev_mensual['venta_bruta'].sum())
    monto_dev_tot = float(df['monto_devuelto'].sum())
    tasa_global = (100.0 * monto_dev_tot / venta_bruta_tot) if venta_bruta_tot > 0 else 0.0
    n_dev = len(df)
    unid_dev = int(df['cantidad_devuelta'].sum())
    ticket_dev = monto_dev_tot / n_dev if n_dev > 0 else 0.0
    meses_alerta = int((df_dev_mensual['tasa_devolucion_pct'] > UMBRAL_DEVOLUCION_PCT).sum())

    estado_d1 = (
        f"✔ En meta (≤ {UMBRAL_DEVOLUCION_PCT:.0f}%)"
        if tasa_global <= UMBRAL_DEVOLUCION_PCT
        else f"▲ Alerta (> {UMBRAL_DEVOLUCION_PCT:.0f}%)"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Monto Devuelto (filtro)", fmt_clp(monto_dev_tot), f"{n_dev} devoluciones · {unid_dev} unid.", delta_color="off")
    k2.metric("Tasa Devolución Monetaria", f"{tasa_global:.2f}%", estado_d1, delta_color="off")
    k3.metric("Meses sobre umbral (global)", f"{meses_alerta} de {len(df_dev_mensual)}", f"Umbral ≤ {UMBRAL_DEVOLUCION_PCT:.0f}%", delta_color="off")
    k4.metric("Ticket Promedio Devuelto", fmt_clp(ticket_dev), "Por transacción devuelta", delta_color="off")

    st.divider()

    c_izq, c_der = st.columns([3, 2])
    with c_izq:
        nivel = st.radio(
            "Nivel temporal (`dim_tiempo`):",
            ["Mes", "Trimestre", "Año"],
            horizontal=True,
            key="d_drill",
        )
        if nivel == "Mes":
            fig_m = px.bar(
                df_dev_mensual,
                x='mes_etiqueta',
                y='tasa_devolucion_pct',
                title=f"Tasa mensual de devolución monetaria (umbral {UMBRAL_DEVOLUCION_PCT:.0f}%)",
                labels={'mes_etiqueta': 'Mes', 'tasa_devolucion_pct': 'Tasa (%)'},
                color_discrete_sequence=[PALETA[0]],
            )
        elif nivel == "Trimestre":
            q_df = (
                df_dev_mensual.groupby(['anio', 'trimestre', 'trimestre_etiqueta'], as_index=False)
                .agg(monto_devuelto=('monto_devuelto', 'sum'), venta_bruta=('venta_bruta', 'sum'))
                .sort_values(['anio', 'trimestre'])
            )
            q_df['tasa_devolucion_pct'] = (100.0 * q_df['monto_devuelto'] / q_df['venta_bruta']).round(2)
            fig_m = px.bar(
                q_df,
                x='trimestre_etiqueta',
                y='tasa_devolucion_pct',
                title=f"Tasa trimestral de devolución monetaria (umbral {UMBRAL_DEVOLUCION_PCT:.0f}%)",
                labels={'trimestre_etiqueta': 'Trimestre', 'tasa_devolucion_pct': 'Tasa (%)'},
                color_discrete_sequence=[PALETA[0]],
            )
        else:
            a_df = (
                df_dev_mensual.groupby('anio', as_index=False)
                .agg(monto_devuelto=('monto_devuelto', 'sum'), venta_bruta=('venta_bruta', 'sum'))
                .sort_values('anio')
            )
            a_df['anio_txt'] = a_df['anio'].astype(int).astype(str)
            a_df['tasa_devolucion_pct'] = (100.0 * a_df['monto_devuelto'] / a_df['venta_bruta']).round(2)
            fig_m = px.bar(
                a_df,
                x='anio_txt',
                y='tasa_devolucion_pct',
                title=f"Tasa anual de devolución monetaria (umbral {UMBRAL_DEVOLUCION_PCT:.0f}%)",
                labels={'anio_txt': 'Año', 'tasa_devolucion_pct': 'Tasa (%)'},
                color_discrete_sequence=[PALETA[0]],
            )
        fig_m.add_hline(y=UMBRAL_DEVOLUCION_PCT, line_dash='dash', line_color='#1F2937')
        fig_m.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_ticksuffix="%")
        st.plotly_chart(fig_m, width="stretch")

    with c_der:
        por_cat = (
            df.groupby('categoria', as_index=False)['monto_devuelto']
            .sum()
            .sort_values('monto_devuelto', ascending=True)
        )
        lider = por_cat.iloc[-1]
        fig_cat = px.bar(
            por_cat,
            x='monto_devuelto',
            y='categoria',
            orientation='h',
            title=f"Monto devuelto por categoría (SCD1) · Líder: {lider['categoria']}",
            labels={'monto_devuelto': 'Monto Devuelto (CLP)', 'categoria': 'Categoría'},
            color_discrete_sequence=[PALETA[5]],
        )
        fig_cat.update_layout(margin=dict(l=10, r=10, t=50, b=10), xaxis_tickprefix="$")
        st.plotly_chart(fig_cat, width="stretch")

    with st.expander("📋 Tabla de detalle de devoluciones (filtrada)", expanded=False):
        cols_mostrar = [
            'id_transaccion', 'fecha', 'nombre_sucursal', 'canal_venta',
            'sku_homologado', 'nombre_producto', 'categoria',
            'id_cliente_origen', 'es_cliente_vigente', 'cantidad_devuelta', 'monto_devuelto',
        ]
        st.dataframe(df[cols_mostrar].sort_values('monto_devuelto', ascending=False), width="stretch", hide_index=True)
        st.download_button(
            "Descargar detalle de devoluciones (CSV)",
            df[cols_mostrar].to_csv(index=False).encode('utf-8-sig'),
            file_name="detalle_devoluciones_filtrado.csv",
            mime="text/csv",
        )

    with st.expander("📑 Ficha de KPIs · Devoluciones", expanded=False):
        st.table(pd.DataFrame([
            {"KPI": "Tasa de Devolución Monetaria", "Fórmula": "SUM(monto_devuelto) / SUM(fact_ventas.monto_total) × 100",
             "Fuente Gold": "vw_dashboard_devoluciones_mensual", "Umbral": f"Meta ≤ {UMBRAL_DEVOLUCION_PCT:.0f}% mensual", "Dueño": "Operaciones / Postventa"},
            {"KPI": "Monto Devuelto por Categoría", "Fórmula": "SUM(monto_devuelto) agrupado por dim_producto.categoria (SCD1)",
             "Fuente Gold": "vw_dashboard_devoluciones", "Umbral": "Alerta si ≥ 40% o existe 'Sin Categoría'", "Dueño": "Gerencia Comercial"},
        ]))


def render_tab_inventario(df_inv, df_inv_mensual, df_cobertura):
    st.subheader("Existencias y Reabastecimiento · Inventario por Bodega (`fact_inventario` · Snapshot Periódico)")
    st.caption(
        "Hecho semi-aditivo: los KPIs de stock y unidades a reponer se evalúan sobre el corte mensual seleccionado "
        "(nunca se suma stock entre meses distintos)."
    )

    if df_inv.empty:
        st.warning("No hay registros en `vw_dashboard_inventario`. Ejecute primero `python -m pipeline_inventario`.")
        return

    cortes = sorted(df_inv['mes_etiqueta'].dropna().unique().tolist())
    bodegas = sorted(df_inv['nombre_bodega'].dropna().unique().tolist())
    categorias = sorted(df_inv['categoria'].dropna().unique().tolist())
    estados = sorted(df_inv['estado_stock'].dropna().unique().tolist())

    f1, f2, f3, f4 = st.columns(4)
    sel_corte = f1.selectbox("Corte mensual vigente (semi-aditivo)", cortes, index=len(cortes) - 1, key="i_corte")
    sel_bod = f2.multiselect("Bodega (SCD1)", bodegas, default=bodegas, key="i_bod")
    sel_cat = f3.multiselect("Categoría (SCD1)", categorias, default=categorias, key="i_cat")
    sel_est = f4.multiselect("Estado de stock", estados, default=estados, key="i_est")

    df = df_inv[
        (df_inv['mes_etiqueta'] == sel_corte)
        & df_inv['nombre_bodega'].isin(sel_bod)
        & df_inv['categoria'].isin(sel_cat)
        & df_inv['estado_stock'].isin(sel_est)
    ]

    if df.empty:
        st.info("No hay registros de inventario para la combinación de filtros seleccionada.")
        return

    tasa_riesgo = 100.0 * df['requiere_reposicion'].mean()
    en_quiebre = int((df['estado_stock'] == 'QUIEBRE').sum())
    stock_corte = int(df['stock_disponible'].sum())
    valor_corte = float(df['valor_inventario'].sum())
    a_reponer = int(df['unidades_a_reponer'].sum())
    prods_quiebre = int((df_cobertura['dias_cobertura'] < MIN_DIAS_COBERTURA).sum())
    prods_lentos = int((df_cobertura['dias_cobertura'] > MAX_DIAS_COBERTURA).sum())

    estado_r = (
        f"✔ En meta (≤ {UMBRAL_RIESGO_STOCK_PCT:.0f}%)"
        if tasa_riesgo <= UMBRAL_RIESGO_STOCK_PCT
        else f"▲ Alerta (> {UMBRAL_RIESGO_STOCK_PCT:.0f}%)"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Tasa Riesgo / Quiebre", f"{tasa_riesgo:.1f}%", f"{estado_r} · {en_quiebre} quiebres", delta_color="off")
    k2.metric("Unidades a Reponer", f"{a_reponer:,}".replace(",", "."), f"Corte {sel_corte}", delta_color="off")
    k3.metric("Stock Valorizado (Corte)", fmt_clp(valor_corte), f"{stock_corte:,} unid. (semi-aditivo)".replace(",", "."), delta_color="off")
    k4.metric("Cobertura (Cruce Ventas)", f"{df_cobertura['dias_cobertura'].mean():.0f} días", f"{prods_quiebre} <30d · {prods_lentos} >120d", delta_color="off")

    st.divider()

    c_izq, c_der = st.columns([3, 2])
    with c_izq:
        fig_r = px.line(
            df_inv_mensual,
            x='mes_etiqueta',
            y='tasa_riesgo_pct',
            markers=True,
            title=f"Evolución mensual de riesgo/quiebre de stock (umbral {UMBRAL_RIESGO_STOCK_PCT:.0f}%)",
            labels={'mes_etiqueta': 'Mes de corte', 'tasa_riesgo_pct': 'Riesgo / Quiebre (%)'},
            color_discrete_sequence=[PALETA[0]],
        )
        fig_r.add_hline(y=UMBRAL_RIESGO_STOCK_PCT, line_dash='dash', line_color='#1F2937')
        fig_r.update_layout(margin=dict(l=10, r=10, t=50, b=10), yaxis_ticksuffix="%")
        st.plotly_chart(fig_r, width="stretch")

    with c_der:
        por_bod = (
            df.groupby(['nombre_bodega', 'region_bodega'], as_index=False)['unidades_a_reponer']
            .sum()
            .sort_values('unidades_a_reponer', ascending=True)
        )
        fig_b = px.bar(
            por_bod,
            x='unidades_a_reponer',
            y='nombre_bodega',
            orientation='h',
            color='region_bodega',
            title=f"Plan de reabastecimiento por bodega ({sel_corte})",
            labels={'unidades_a_reponer': 'Unidades a reponer', 'nombre_bodega': 'Bodega', 'region_bodega': 'Región'},
            color_discrete_sequence=PALETA,
        )
        fig_b.update_layout(margin=dict(l=10, r=10, t=50, b=10))
        st.plotly_chart(fig_b, width="stretch")

    # Cobertura / rotación cruzada con Ventas
    cob_filt = df_cobertura[df_cobertura['categoria'].isin(sel_cat)].sort_values('dias_cobertura', ascending=True)
    if not cob_filt.empty:
        fig_cob = px.bar(
            cob_filt,
            x='dias_cobertura',
            y='nombre_producto',
            orientation='h',
            color='categoria',
            hover_data={'stock_vigente': True, 'unidades_vendidas_netas': True, 'bodegas_en_riesgo': True},
            title=f"Días de cobertura por producto (cruce Ventas + Inventario) · Saludable: {MIN_DIAS_COBERTURA:.0f}–{MAX_DIAS_COBERTURA:.0f} días",
            labels={'dias_cobertura': 'Días de cobertura', 'nombre_producto': 'Producto', 'categoria': 'Categoría'},
            color_discrete_sequence=PALETA,
        )
        fig_cob.add_vline(x=MIN_DIAS_COBERTURA, line_dash='dash', line_color='#D55E00')
        fig_cob.add_vline(x=MAX_DIAS_COBERTURA, line_dash='dot', line_color='#1F2937')
        fig_cob.update_layout(margin=dict(l=10, r=10, t=50, b=10))
        st.plotly_chart(fig_cob, width="stretch")

    with st.expander("📋 Tabla de detalle de inventario del corte seleccionado", expanded=False):
        cols_mostrar = [
            'fecha_corte', 'nombre_bodega', 'region_bodega', 'responsable_bodega',
            'sku_homologado', 'nombre_producto', 'categoria', 'estado_stock',
            'stock_disponible', 'nivel_reorden', 'stock_maximo', 'unidades_a_reponer', 'valor_inventario',
        ]
        st.dataframe(
            df.sort_values(['prioridad_alerta', 'unidades_a_reponer'], ascending=[True, False])[cols_mostrar],
            width="stretch",
            hide_index=True,
        )
        st.download_button(
            "Descargar corte de inventario (CSV)",
            df[cols_mostrar].to_csv(index=False).encode('utf-8-sig'),
            file_name=f"inventario_corte_{sel_corte.replace(' ', '_')}.csv",
            mime="text/csv",
        )

    with st.expander("📑 Ficha de KPIs · Inventario por Bodega", expanded=False):
        st.table(pd.DataFrame([
            {"KPI": "Tasa de Riesgo / Quiebre (%)", "Fórmula": "COUNT(dim_estado_stock.requiere_reposicion = 1) / COUNT(*) × 100",
             "Fuente Gold": "vw_dashboard_inventario_mensual", "Umbral": f"Meta ≤ {UMBRAL_RIESGO_STOCK_PCT:.0f}%", "Dueño": "Operaciones / Inventario"},
            {"KPI": "Unidades a Reponer / Stock Valorizado", "Fórmula": "SUM en MAX(sk_tiempo) (hecho semi-aditivo)",
             "Fuente Gold": "vw_dashboard_inventario", "Umbral": "0 quiebres en el corte vigente", "Dueño": "Jefatura de Bodegas"},
            {"KPI": "Días de Cobertura", "Fórmula": "stock_vigente / (unidades_vendidas_netas / 365)",
             "Fuente Gold": "vw_dashboard_cobertura_producto (cruce Ventas)", "Umbral": f"{MIN_DIAS_COBERTURA:.0f} a {MAX_DIAS_COBERTURA:.0f} días", "Dueño": "Operaciones / Comercial"},
        ]))


def render_tab_nlq(db_path=DB_PATH):
    st.subheader("Consultas en Lenguaje Natural (NLQ / Text-to-SQL) y Validación Crítica")
    st.caption(
        "Demostración 100% offline sobre `dataretail360_gold.db` apoyada en `dashboard/capa_semantica.md`: "
        "traduce preguntas de negocio a SQL validado, permite probar cualquier consulta SELECT generada por IA "
        "y evidencia cómo detectar alucinaciones antes de comunicar cifras."
    )

    # --- 1. Pregunta en lenguaje natural -> SQL validado -> ejecución real ---
    st.markdown("#### 1. Consultas NLQ → Text-to-SQL sobre el Modelo Dimensional")
    busqueda = st.text_input(
        "Escribe una pregunta de negocio (o filtra por palabra clave, ej.: quiebre, margen, fill rate, venta neta):",
        placeholder="Ej.: ¿Qué productos presentan riesgo de quiebre o baja rotación?",
        key="nlq_busqueda",
    )
    coincidencias = buscar_consultas_nlq(busqueda)
    opciones = [f"[{c['proceso']}] {c['pregunta']}" for c in coincidencias]
    sel_idx = st.selectbox(
        "Pregunta seleccionada:",
        range(len(opciones)),
        format_func=lambda i: opciones[i],
        key="nlq_select",
    )
    consulta = coincidencias[sel_idx]

    st.info(f"**Regla semántica aplicada:** {consulta['explicacion']}")
    sql_editado = st.text_area(
        "SQL generado / validable en modo solo lectura (puedes escribir o pegar aquí una consulta SELECT para verificarla en vivo):",
        value=consulta['sql'],
        height=165,
        key=f"nlq_sql_{consulta['id']}",
    )

    try:
        df_res = ejecutar_sql_solo_lectura(sql_editado, db_path=db_path)
        st.success(f"Consulta ejecutada correctamente sobre Capa Gold ({len(df_res)} fila(s)).")
        st.dataframe(df_res, width="stretch", hide_index=True)
    except Exception as exc:
        st.error(f"Validación SQL rechazada o error de ejecución: {exc}")

    st.divider()

    # --- 2. Detección de alucinaciones típicas de IA (en vivo contra Gold) ---
    st.markdown("#### 2. Validación Crítica: Alucinaciones Típicas de IA vs SQL Validado")
    titulos_aluc = [c['titulo'] for c in CASOS_ALUCINACION]
    idx_aluc = st.selectbox(
        "Selecciona un caso de alucinación para comparar en vivo contra `dataretail360_gold.db`:",
        range(len(titulos_aluc)),
        format_func=lambda i: titulos_aluc[i],
        key="nlq_aluc",
    )
    caso = CASOS_ALUCINACION[idx_aluc]
    st.write(f"**Pregunta de negocio:** *{caso['pregunta']}*")
    st.warning(f"**Por qué ocurre la alucinación sin capa semántica:** {caso['causa_alucinacion']}")

    res_aluc = evaluar_caso_alucinacion(caso, db_path=db_path)
    col_err, col_ok = st.columns(2)
    with col_err:
        st.markdown("**❌ SQL típico sin validar (alucinación / error)**")
        st.code(caso['sql_erroneo'], language='sql')
        if res_aluc['error_sql']:
            st.error(f"Error al ejecutar: `{res_aluc['error_sql']}`")
        else:
            st.dataframe(res_aluc['df_erroneo'], width="stretch", hide_index=True)

    with col_ok:
        st.markdown("**✅ SQL validado con Capa Semántica**")
        st.code(caso['sql_validado'], language='sql')
        st.dataframe(res_aluc['df_validado'], width="stretch", hide_index=True)

    # --- 3. Visor de Capa Semántica ---
    with st.expander("📘 Ver Capa Semántica completa (`dashboard/capa_semantica.md`)", expanded=False):
        st.markdown(leer_capa_semantica())


def main():
    st.title("📊 DataRetail 360 · Panel Analítico Integral (Capa Gold)")
    st.caption(
        "Conectado directamente a SQLite (`dataretail360_gold.db`) · "
        "4 tablas de hechos (`fact_ventas`, `fact_compras_proveedor`, `fact_devoluciones`, `fact_inventario`) + validación NLQ / Text-to-SQL."
    )

    with st.sidebar:
        st.header("Conexión Capa Gold")
        st.markdown(
            "- **Origen:** `data/capa_gold/dataretail360_gold.db`\n"
            "- **Tablas de hechos (4):** `fact_ventas`, `fact_devoluciones`, `fact_compras_proveedor`, `fact_inventario`\n"
            "- **Vistas analíticas:** 10 vistas `vw_dashboard_*`\n"
            "- **Dimensiones conformadas:** `dim_tiempo`, `dim_producto`, `dim_sucursal`, `dim_bodega`, `dim_cliente`, `dim_canal`, `dim_estado_transaccion`"
        )
        if st.button("🔄 Recargar datos desde Gold"):
            st.cache_data.clear()
            st.rerun()

    try:
        (
            df_ventas, df_compras, df_margen,
            df_dev, df_dev_mensual,
            df_inv, df_inv_mensual, df_cobertura,
        ) = obtener_datos()
    except Exception as e:
        st.error(f"No se pudo conectar a la Capa Gold: {e}")
        st.stop()

    tab_ventas, tab_compras, tab_dev, tab_inv, tab_nlq = st.tabs([
        "🛒 Ventas",
        "📦 Compras Proveedores",
        "↩️ Devoluciones",
        "🏬 Inventario",
        "🤖 NLQ / Text-to-SQL",
    ])

    with tab_ventas:
        render_tab_ventas(df_ventas)

    with tab_compras:
        render_tab_compras(df_compras, df_margen)

    with tab_dev:
        render_tab_devoluciones(df_dev, df_dev_mensual)

    with tab_inv:
        render_tab_inventario(df_inv, df_inv_mensual, df_cobertura)

    with tab_nlq:
        render_tab_nlq(db_path=DB_PATH)


if __name__ == '__main__':
    main()
