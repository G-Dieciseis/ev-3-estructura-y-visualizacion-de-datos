"""Generador automático de Dashboards KPI con Storytelling y Drill-down (DataRetail 360).

Lee directamente la Capa Gold SQLite ('dataretail360_gold.db') a través de sus
vistas analíticas y genera reportes HTML autocontenidos (actualizados cada vez
que cambian los datos en Gold) con botones de granularidad (Mes / Trimestre / Año
y Producto / Categoría) + drill-down interactivo por clic hasta el detalle para:
1. Ventas (fact_ventas):
   - V1: Venta Neta Mensual vs meta
   - V3: Tasa de Anulación / Devolución (%) vs umbral
2. Compras a Proveedores (fact_compras_proveedor):
   - C1: Fill Rate de Proveedores (%) vs meta
   - C3: Monto de Aprovisionamiento Mensual vs presupuesto referencial
   - C4: Margen Bruto Estimado (%) por producto/categoría (cruce conformado)
3. Devoluciones (fact_devoluciones):
   - D1: Tasa de Devolución Monetaria (%) vs umbral
   - D2: Monto devuelto por categoría (dim_producto, SCD Tipo 1)
4. Control de Dimensiones SCD (dim_cliente / dim_proveedor Tipo 2, dim_producto / dim_bodega Tipo 1)

Uso desde la raíz del proyecto:
    python -m dashboard.generar_dashboards_kpi
"""

import os
import html
import json
import logging
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go

from .vistas_gold import DB_PATH, DASHBOARD_DIR
from .datos import (
    cargar_datos_dashboard,
    cargar_datos_devoluciones,
    cargar_datos_inventario,
    cargar_datos_scd,
    cargar_detalle_scd,
)

SALIDA_DIR = os.path.join(DASHBOARD_DIR, 'salida')

# Metas y umbrales de referencia para la Ficha de KPIs
META_VENTA_NETA_MENSUAL = 16_000_000       # CLP / mes
UMBRAL_ANULACION_PCT = 20.0                # % máximo aceptable
META_FILL_RATE_PCT = 75.0                  # % mínimo objetivo
PRESUPUESTO_COMPRAS_MENSUAL = 120_000_000  # CLP / mes (referencial)
META_MARGEN_PCT = 30.0                     # % mínimo objetivo
UMBRAL_DEVOLUCION_PCT = 4.0                # % máximo de monto devuelto sobre venta bruta
UMBRAL_RIESGO_STOCK_PCT = 25.0             # % máximo aceptable de SKUs-bodega en QUIEBRE/CRITICO
MIN_DIAS_COBERTURA = 30.0                  # días mínimos antes de riesgo de quiebre
MAX_DIAS_COBERTURA = 120.0                 # días máximos antes de alerta de baja rotación / sobrestock

# Paleta accesible (Okabe-Ito: segura para daltonismo, complementada con etiquetas)
COLOR_AZUL = '#0072B2'
COLOR_TEAL = '#009E73'
COLOR_ALERTA = '#D55E00'
COLOR_GRIS = '#6B7280'
COLOR_META = '#1F2937'

CSS_BASE = """
body {
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    background: #F4F6F9;
    color: #1F2937;
    margin: 0;
    padding: 24px;
}
.container { max-width: 1180px; margin: 0 auto; }
header {
    background: #FFFFFF;
    border-left: 6px solid #0072B2;
    border-radius: 10px;
    padding: 20px 26px;
    margin-bottom: 22px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}
header h1 { margin: 0 0 6px 0; font-size: 24px; color: #0F172A; }
header p { margin: 0; color: #475569; font-size: 14px; }
.meta-bar { margin-top: 8px; font-size: 12px; color: #64748B; }
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
}
.kpi-card {
    background: #FFFFFF;
    border-radius: 10px;
    padding: 18px 22px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
    border-top: 4px solid #0072B2;
}
.kpi-card.ok { border-top-color: #009E73; }
.kpi-card.alerta { border-top-color: #D55E00; }
.kpi-label { font-size: 13px; font-weight: 600; color: #475569; text-transform: uppercase; letter-spacing: 0.4px; }
.kpi-value { font-size: 30px; font-weight: 700; color: #0F172A; margin: 8px 0 6px 0; }
.kpi-status {
    display: inline-block;
    font-size: 12px;
    font-weight: 600;
    padding: 3px 9px;
    border-radius: 999px;
    margin-bottom: 6px;
}
.kpi-status.ok { background: #E6F7F2; color: #006B4E; }
.kpi-status.alerta { background: #FDF0E6; color: #9E4200; }
.kpi-sub { font-size: 13px; color: #64748B; }
.chart-card {
    background: #FFFFFF;
    border-radius: 10px;
    padding: 20px 24px 12px 24px;
    margin-bottom: 22px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}
.story-title { font-size: 18px; font-weight: 700; color: #0F172A; margin: 0 0 4px 0; }
.story-sub { font-size: 13px; color: #475569; margin: 0 0 12px 0; }
.ficha {
    background: #FFFFFF;
    border-radius: 10px;
    padding: 18px 24px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}
.ficha h2 { margin: 0 0 12px 0; font-size: 16px; color: #0F172A; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid #E2E8F0; }
th { background: #F8FAFC; color: #334155; font-weight: 600; }
.tabla-card {
    background: #FFFFFF;
    border-radius: 10px;
    padding: 18px 24px;
    margin-bottom: 22px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
    overflow-x: auto;
}
.tag { display: inline-block; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; }
.tag.vigente { background: #E6F7F2; color: #006B4E; }
.tag.historica { background: #EEF2F7; color: #475569; }
.vacio { color: #64748B; font-style: italic; }
.drill-hint-top { font-size: 12px; color: #64748B; margin: 0 0 6px 0; }
.drill-hint { font-size: 12px; color: #0072B2; margin: 4px 0 10px 0; font-weight: 600; }
.drill { border-top: 1px dashed #CBD5E1; margin-top: 8px; padding-top: 12px; display: none; }
.drill.activo { display: block; }
.drill-migas { font-size: 13px; margin-bottom: 6px; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.drill-migas button {
    border: 1px solid #CBD5E1; background: #F8FAFC; color: #0F172A; border-radius: 999px;
    padding: 3px 10px; font-size: 12px; cursor: pointer;
}
.drill-migas button.actual { background: #0072B2; color: #FFFFFF; border-color: #0072B2; cursor: default; }
.drill-titulo { font-size: 15px; font-weight: 700; color: #0F172A; margin: 6px 0 2px 0; }
.drill-nota { font-size: 12px; color: #64748B; margin: 0 0 8px 0; }
.drill-tabla { overflow-x: auto; max-height: 420px; overflow-y: auto; }
.drill-tabla td.num, .drill-tabla th.num { text-align: right; }
.vista-global-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid #E2E8F0;
}
.vista-global-label {
    font-size: 12px;
    font-weight: 600;
    color: #475569;
    margin-right: 4px;
}
.vista-btn {
    border: 1px solid #CBD5E1;
    background: #F8FAFC;
    color: #0F172A;
    border-radius: 999px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
}
.vista-btn:hover { background: #E2E8F0; }
.vista-btn.activo {
    background: #0072B2;
    color: #FFFFFF;
    border-color: #0072B2;
}
.badge-vista {
    display: inline-block;
    font-size: 12px;
    font-weight: 600;
    padding: 2px 10px;
    border-radius: 999px;
    background: #E0F2FE;
    color: #0369A1;
    margin-left: 8px;
    vertical-align: middle;
}
"""

TITULOS_DINAMICOS_JS = r"""
(function () {
  function iniciarTitulosDinamicos() {
    if (typeof Plotly === 'undefined') { return setTimeout(iniciarTitulosDinamicos, 100); }
    var cfgEl = document.getElementById('titulos-dinamicos-config');
    if (!cfgEl) return;
    var cfg = JSON.parse(cfgEl.textContent);
    var listos = cfg.graficos.every(function (g) {
      var el = document.getElementById(g.div_id);
      return el && typeof el.on === 'function' && Array.isArray(el.data);
    });
    if (!listos) { return setTimeout(iniciarTitulosDinamicos, 100); }

    var h1 = document.getElementById('dashboard-titulo');
    var subHeader = document.getElementById('dashboard-subtitulo');
    var globalBtns = Array.prototype.slice.call(document.querySelectorAll('.vista-btn'));

    function indiceActivo(divId) {
      var g = document.getElementById(divId);
      if (!g || !g.data) return 0;
      for (var i = 0; i < g.data.length; i++) {
        if (g.data[i].visible !== false) return i;
      }
      return 0;
    }

    function actualizarTextoGrafico(gCfg, idx) {
      var vista = gCfg.vistas[idx] || gCfg.vistas[0];
      if (!vista) return;
      var tEl = document.getElementById(gCfg.titulo_id);
      var sEl = document.getElementById(gCfg.subtitulo_id);
      if (tEl) {
        tEl.textContent = vista.titulo;
        if (vista.badge) {
          var sp = document.createElement('span');
          sp.className = 'badge-vista';
          sp.textContent = vista.badge;
          tEl.appendChild(sp);
        }
      }
      if (sEl) sEl.textContent = vista.subtitulo;
    }

    function actualizarHeaderTemporal() {
      if (!cfg.header_vistas || !cfg.header_vistas.length) return;
      var temporales = cfg.graficos.filter(function (g) { return g.es_temporal; });
      if (!temporales.length) return;
      var indices = temporales.map(function (g) { return indiceActivo(g.div_id); });
      var todosIguales = indices.every(function (v) { return v === indices[0]; });
      var idxComun = todosIguales ? indices[0] : -1;

      if (idxComun >= 0 && cfg.header_vistas[idxComun]) {
        h1.textContent = cfg.header_vistas[idxComun].titulo;
        if (subHeader) subHeader.textContent = cfg.header_vistas[idxComun].subtitulo;
      } else if (cfg.header_mixto) {
        h1.textContent = cfg.header_mixto.titulo;
        if (subHeader) subHeader.textContent = cfg.header_mixto.subtitulo;
      }
      globalBtns.forEach(function (btn) {
        var bIdx = Number(btn.getAttribute('data-vista-idx'));
        btn.classList.toggle('activo', bIdx === idxComun);
      });
    }

    function cerrarDrill(gCfg) {
      var p = document.getElementById(gCfg.panel_id);
      if (p) { p.classList.remove('activo'); p.innerHTML = ''; }
    }

    cfg.graficos.forEach(function (gCfg) {
      var div = document.getElementById(gCfg.div_id);
      div.on('plotly_buttonclicked', function (ev) {
        var idx = (ev && typeof ev.active === 'number') ? ev.active : indiceActivo(gCfg.div_id);
        actualizarTextoGrafico(gCfg, idx);
        cerrarDrill(gCfg);
        setTimeout(actualizarHeaderTemporal, 20);
      });
      div.on('plotly_restyle', function () {
        var idx = indiceActivo(gCfg.div_id);
        actualizarTextoGrafico(gCfg, idx);
        if (gCfg.es_temporal) actualizarHeaderTemporal();
      });
    });

    globalBtns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var idx = Number(btn.getAttribute('data-vista-idx'));
        cfg.graficos.forEach(function (gCfg) {
          if (!gCfg.es_temporal) return;
          var div = document.getElementById(gCfg.div_id);
          var menu = div && div.layout && div.layout.updatemenus && div.layout.updatemenus[0];
          if (menu && menu.buttons && menu.buttons[idx]) {
            var args = menu.buttons[idx].args || [];
            var traceUpdate = args[0] || {};
            var layoutUpdate = Object.assign({}, args[1] || {}, { 'updatemenus[0].active': idx });
            Plotly.update(div, traceUpdate, layoutUpdate);
            actualizarTextoGrafico(gCfg, idx);
            cerrarDrill(gCfg);
          }
        });
        actualizarHeaderTemporal();
      });
    });
  }

  if (document.readyState === 'complete') iniciarTitulosDinamicos();
  else window.addEventListener('load', iniciarTitulosDinamicos);
})();
"""

DRILL_JS = r"""
(function () {
  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }
  function fmt(v, tipo) {
    if (v === null || v === undefined || v === '') return '—';
    if (tipo === 'clp') return '$' + Math.round(num(v)).toLocaleString('es-CL');
    if (tipo === 'pct') return num(v).toFixed(1) + '%';
    if (tipo === 'int') return Math.round(num(v)).toLocaleString('es-CL');
    return String(v);
  }
  function agregar(filas, m) {
    if (m.agg === 'count') return filas.length;
    if (m.agg === 'sum') return filas.reduce(function (a, r) { return a + num(r[m.campo]); }, 0);
    if (m.agg === 'mean') return filas.length ? filas.reduce(function (a, r) { return a + num(r[m.campo]); }, 0) / filas.length : 0;
    if (m.agg === 'ratio') {
      var n = 0, d = 0;
      filas.forEach(function (r) { n += num(r[m.num]); d += num(r[m.den]); });
      return d ? 100 * n / d : 0;
    }
    return 0;
  }
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt !== undefined) e.textContent = txt;
    return e;
  }
  function iniciar(cfg) {
    var datos = JSON.parse(document.getElementById(cfg.id + '-datos').textContent);
    var panel = document.getElementById(cfg.id + '-panel');
    var grafico = document.getElementById(cfg.grafico);
    var filtros = [];
    var nivelesActivos = cfg.niveles;

    function filtradas() {
      return datos.filter(function (r) {
        return filtros.every(function (f) { return String(r[f.campo]) === String(f.valor); });
      });
    }
    function render() {
      panel.innerHTML = '';
      if (!filtros.length) { panel.classList.remove('activo'); return; }
      panel.classList.add('activo');
      var filas = filtradas();
      var m = cfg.medida;

      var migas = el('div', 'drill-migas');
      var bTodo = el('button', '', '✕ Cerrar');
      bTodo.onclick = function () { filtros = []; render(); };
      migas.appendChild(bTodo);
      filtros.forEach(function (f, i) {
        var b = el('button', i === filtros.length - 1 ? 'actual' : '', f.etiqueta + ': ' + f.valor);
        if (i < filtros.length - 1) b.onclick = function () { filtros = filtros.slice(0, i + 1); render(); };
        migas.appendChild(migas.childNodes.length ? el('span', '', '›') : el('span'));
        migas.appendChild(b);
      });
      panel.appendChild(migas);
      panel.appendChild(el('p', 'drill-nota',
        m.etiqueta + ' en la selección: ' + fmt(agregar(filas, m), m.tipo) + ' · ' + filas.length + ' registro(s)'));

      var nivel = nivelesActivos[filtros.length];
      if (nivel) {
        var grupos = {};
        filas.forEach(function (r) { var k = r[nivel.campo]; (grupos[k] = grupos[k] || []).push(r); });
        var items = Object.keys(grupos).map(function (k) { return { k: k, v: agregar(grupos[k], m), n: grupos[k].length }; });
        items.sort(function (a, b) { return a.v - b.v; });
        panel.appendChild(el('div', 'drill-titulo', m.etiqueta + ' por ' + nivel.etiqueta.toLowerCase()));
        panel.appendChild(el('p', 'drill-nota', 'Toca una barra para seguir bajando de nivel.'));
        var div = el('div');
        panel.appendChild(div);
        var colores = items.map(function (it) {
          if (m.referencia === undefined || m.referencia === null) return '#0072B2';
          var malo = m.mayor_es_mejor ? it.v < m.referencia : it.v > m.referencia;
          return malo ? '#D55E00' : '#009E73';
        });
        var traza = {
          type: 'bar', orientation: 'h',
          x: items.map(function (it) { return it.v; }),
          y: items.map(function (it) { return it.k; }),
          text: items.map(function (it) { return fmt(it.v, m.tipo) + ' (' + it.n + ')'; }),
          textposition: 'outside', cliponaxis: false,
          marker: { color: colores },
          hovertemplate: '%{y}<br>' + m.etiqueta + ': %{text}<extra></extra>'
        };
        var maxV = Math.max.apply(null, items.map(function (it) { return it.v; }).concat([m.referencia || 0]));
        var layout = {
          height: Math.max(220, 34 * items.length + 70),
          margin: { l: 10, r: 30, t: 10, b: 30 }, plot_bgcolor: '#FFFFFF',
          xaxis: { range: [0, maxV * 1.35 || 1], gridcolor: '#E2E8F0',
                   tickprefix: m.tipo === 'clp' ? '$' : '', ticksuffix: m.tipo === 'pct' ? '%' : '' },
          yaxis: { automargin: true, type: 'category' }, showlegend: false, shapes: [],
          bargap: items.length < 3 ? 0.55 : 0.25
        };
        if (m.referencia !== undefined && m.referencia !== null) {
          layout.shapes.push({ type: 'line', x0: m.referencia, x1: m.referencia, yref: 'paper', y0: 0, y1: 1,
                               line: { dash: 'dash', color: '#1F2937', width: 1.5 } });
        }
        Plotly.newPlot(div, [traza], layout, { displayModeBar: false, responsive: true });
        div.on('plotly_click', function (ev) {
          filtros.push({ campo: nivel.campo, etiqueta: nivel.etiqueta, valor: ev.points[0].y });
          render();
        });
      }

      var cols = cfg.columnas;
      var orden = cfg.orden;
      var lista = filas.slice();
      if (orden) lista.sort(function (a, b) { return num(b[orden]) - num(a[orden]); });
      var limite = 150;
      panel.appendChild(el('div', 'drill-titulo', 'Detalle de registros'));
      panel.appendChild(el('p', 'drill-nota', 'Mostrando ' + Math.min(limite, lista.length) + ' de ' + lista.length +
        (orden ? ' (ordenados de mayor a menor)' : '')));
      var cont = el('div', 'drill-tabla');
      var t = el('table'), th = el('thead'), trh = el('tr');
      cols.forEach(function (c) { trh.appendChild(el('th', c.tipo && c.tipo !== 'txt' ? 'num' : '', c.etiqueta)); });
      th.appendChild(trh); t.appendChild(th);
      var tb = el('tbody');
      lista.slice(0, limite).forEach(function (r) {
        var tr = el('tr');
        cols.forEach(function (c) { tr.appendChild(el('td', c.tipo && c.tipo !== 'txt' ? 'num' : '', fmt(r[c.campo], c.tipo))); });
        tb.appendChild(tr);
      });
      t.appendChild(tb); cont.appendChild(t); panel.appendChild(cont);
    }

    grafico.on('plotly_click', function (ev) {
      var p = ev.points[0];
      var valor = cfg.eje === 'y' ? p.y : p.x;
      nivelesActivos = (cfg.niveles_por_traza && cfg.niveles_por_traza[p.curveNumber]) || cfg.niveles;
      var n0 = nivelesActivos[0];
      filtros = [{ campo: n0.campo, etiqueta: n0.etiqueta, valor: valor }];
      render();
      panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
  }
  function arrancar() {
    if (typeof Plotly === 'undefined') { return setTimeout(arrancar, 100); }
    var cfgs = JSON.parse(document.getElementById('drill-config').textContent);
    var listos = cfgs.every(function (cfg) {
      var g = document.getElementById(cfg.grafico);
      return g && typeof g.on === 'function';
    });
    if (!listos) { return setTimeout(arrancar, 100); }
    cfgs.forEach(iniciar);
  }
  if (document.readyState === 'complete') arrancar(); else window.addEventListener('load', arrancar);
})();
"""


def _json_seguro(obj):
    """JSON embebible en <script> (sin cierre de etiqueta ni NaN)."""
    txt = json.dumps(obj, ensure_ascii=False, default=str, allow_nan=False)
    return txt.replace('</', '<\\/')


def _registros(df, columnas):
    """DataFrame -> lista de dicts JSON-safe (NaN -> None) con solo las columnas pedidas."""
    sub = df[columnas].copy()
    for c in sub.columns:
        if pd.api.types.is_bool_dtype(sub[c]):
            sub[c] = sub[c].astype(int)
    sub = sub.astype(object).where(pd.notna(sub), None)
    return sub.to_dict(orient='records')


def _drill(datos, niveles, medida, columnas, eje='x', orden=None, niveles_por_traza=None):
    """Configuración de drill down de un gráfico.

    datos: DataFrame con el detalle (una fila por hecho).
    niveles: [(columna, etiqueta), ...]; el primero coincide con el eje de la traza inicial.
    niveles_por_traza: lista opcional de jerarquías (una por traza de updatemenus) para que
                       el clic respete el nivel temporal/categoría activo en el gráfico.
    medida: dict(agg='sum'|'count'|'mean'|'ratio', campo|num/den, etiqueta, tipo='clp'|'pct'|'int',
                 referencia=None, mayor_es_mejor=False)
    columnas: [(columna, etiqueta, tipo), ...] para la tabla de detalle.
    """
    campos_extra = [
        c for lista in (niveles_por_traza or []) for c, _ in lista
    ]
    campos = list(dict.fromkeys(
        [c for c, _ in niveles] + campos_extra + [c for c, _, _ in columnas]
        + [medida.get(k) for k in ('campo', 'num', 'den') if medida.get(k)]
    ))
    cfg = {
        'datos': _registros(datos, campos),
        'niveles': [{'campo': c, 'etiqueta': e} for c, e in niveles],
        'medida': medida,
        'columnas': [{'campo': c, 'etiqueta': e, 'tipo': t} for c, e, t in columnas],
        'eje': eje,
        'orden': orden,
    }
    if niveles_por_traza:
        cfg['niveles_por_traza'] = [
            [{'campo': c, 'etiqueta': e} for c, e in lista]
            for lista in niveles_por_traza
        ]
    return cfg


def _fmt_clp(valor):
    return f"${int(round(valor)):,}".replace(",", ".")


def _fmt_millones(valor):
    return f"${valor / 1_000_000:,.1f}M".replace(",", ".")


def _ref_hline_layout(y_val, texto):
    """Devuelve shapes y annotations equivalentes a una línea horizontal de meta/referencia."""
    return {
        "shapes": [dict(
            type="line",
            xref="paper",
            x0=0,
            x1=1,
            yref="y",
            y0=y_val,
            y1=y_val,
            line=dict(dash="dash", color=COLOR_META, width=1.5),
        )],
        "annotations": [dict(
            xref="paper",
            x=1.0,
            xanchor="right",
            yref="y",
            y=y_val,
            yanchor="bottom",
            yshift=4,
            text=texto,
            showarrow=False,
            font=dict(size=12, color=COLOR_META),
            bgcolor="rgba(255,255,255,0.85)",
        )],
    }


def _menu_drilldown_tiempo(ref_mensual=None, prefijo_ref=None):
    """Botones interactivos Plotly para drill-down temporal (Mes / Trimestre / Año)."""
    args_mes = {"xaxis.title.text": "Mes", "xaxis.tickangle": -45}
    args_trim = {"xaxis.title.text": "Trimestre", "xaxis.tickangle": -45}
    args_anio = {"xaxis.title.text": "Año", "xaxis.tickangle": 0}
    if ref_mensual is not None and prefijo_ref:
        args_mes.update(_ref_hline_layout(ref_mensual, f"{prefijo_ref} mensual: {_fmt_millones(ref_mensual)}"))
        args_trim.update(_ref_hline_layout(ref_mensual * 3, f"{prefijo_ref} trimestral: {_fmt_millones(ref_mensual * 3)}"))
        args_anio.update(_ref_hline_layout(ref_mensual * 12, f"{prefijo_ref} anual: {_fmt_millones(ref_mensual * 12)}"))

    return [dict(
        type="buttons",
        direction="right",
        x=0.0,
        y=1.16,
        xanchor="left",
        yanchor="top",
        bgcolor="#F1F5F9",
        bordercolor="#CBD5E1",
        font=dict(size=12, color="#0F172A"),
        buttons=[
            dict(label="Mes", method="update", args=[{"visible": [True, False, False]}, args_mes]),
            dict(label="Trimestre", method="update", args=[{"visible": [False, True, False]}, args_trim]),
            dict(label="Año", method="update", args=[{"visible": [False, False, True]}, args_anio]),
        ],
    )]


def _rango_anios_txt(anios):
    vals = sorted({int(a) for a in pd.Series(anios).dropna().tolist()})
    if not vals:
        return ""
    if len(vals) == 1:
        return f"Año {vals[0]}"
    return f"Periodo {vals[0]}–{vals[-1]} ({len(vals)} años)"


def _armar_html(titulo, subtitulo, fuente, actualizado, tarjetas_html, bloques_graficos, ficha_filas,
                secciones_extra_html="", header_vistas=None, header_mixto=None):
    filas_ficha_html = "\n".join(
        f"<tr><td><strong>{f['kpi']}</strong></td><td>{f['formula']}</td>"
        f"<td><code>{f['fuente']}</code></td><td>{f['umbral']}</td><td>{f['dueno']}</td></tr>"
        for f in ficha_filas
    )
    graficos_html = ""
    drill_cfgs = []
    drill_datos_html = ""
    titulos_cfg_graficos = []

    for i, b in enumerate(bloques_graficos):
        div_id = f"grafico-{i}"
        titulo_id = f"story-title-{i}"
        subtitulo_id = f"story-sub-{i}"
        panel_id = f"drill-{i}-panel"

        plot_div = b['fig'].to_html(
            full_html=False,
            include_plotlyjs=True if i == 0 else False,
            div_id=div_id,
            config={'displayModeBar': False, 'responsive': True},
        )
        hint_top_html = f"<p class='drill-hint-top'>{b['drill_hint']}</p>" if b.get('drill_hint') else ""
        drill_html = ""
        if b.get('drill'):
            d = dict(b['drill'])
            datos = d.pop('datos')
            cfg_id = f"drill-{i}"
            drill_cfgs.append({**d, 'id': cfg_id, 'grafico': div_id})
            drill_datos_html += (
                f"<script type='application/json' id='{cfg_id}-datos'>{_json_seguro(datos)}</script>\n"
            )
            niveles_txt = " › ".join(n['etiqueta'] for n in d['niveles']) + " › detalle"
            drill_html = (
                f"<p class='drill-hint'>🔎 Drill down: toca una barra o punto del gráfico "
                f"({html.escape(niveles_txt)})</p>"
                f"<div class='drill' id='{panel_id}'></div>"
            )

        vistas = b.get('vistas')
        if vistas:
            titulos_cfg_graficos.append({
                'div_id': div_id,
                'titulo_id': titulo_id,
                'subtitulo_id': subtitulo_id,
                'panel_id': panel_id,
                'es_temporal': bool(b.get('es_temporal')),
                'vistas': vistas,
            })
            v0 = vistas[0]
            badge_html = f"<span class='badge-vista'>{html.escape(v0['badge'])}</span>" if v0.get('badge') else ""
            tit_ini = f"{html.escape(v0['titulo'])}{badge_html}"
            sub_ini = html.escape(v0['subtitulo'])
        else:
            tit_ini = b['titulo']
            sub_ini = b['subtitulo']

        graficos_html += (
            f"<section class='chart-card'>"
            f"<h2 class='story-title' id='{titulo_id}'>{tit_ini}</h2>"
            f"<p class='story-sub' id='{subtitulo_id}'>{sub_ini}</p>"
            f"{hint_top_html}"
            f"{plot_div}"
            f"{drill_html}"
            f"</section>\n"
        )
    scripts_drill = ""
    if drill_cfgs:
        scripts_drill = (
            drill_datos_html
            + f"<script type='application/json' id='drill-config'>{_json_seguro(drill_cfgs)}</script>\n"
            + f"<script>{DRILL_JS}</script>"
        )

    barra_global = ""
    scripts_dinamicos = ""
    if header_vistas:
        titulo = header_vistas[0]['titulo']
        subtitulo = header_vistas[0]['subtitulo']
        barra_global = (
            "<div class='vista-global-bar'>"
            "<span class='vista-global-label'>Vista global del dashboard:</span>"
            "<button type='button' class='vista-btn activo' data-vista-idx='0'>Vista Mensual</button>"
            "<button type='button' class='vista-btn' data-vista-idx='1'>Vista Trimestral</button>"
            "<button type='button' class='vista-btn' data-vista-idx='2'>Vista Anual</button>"
            "</div>"
        )
    if titulos_cfg_graficos:
        cfg_dinamico = {
            'header_vistas': header_vistas or [],
            'header_mixto': header_mixto,
            'graficos': titulos_cfg_graficos,
        }
        scripts_dinamicos = (
            f"\n  <script type='application/json' id='titulos-dinamicos-config'>{_json_seguro(cfg_dinamico)}</script>\n"
            f"  <script>{TITULOS_DINAMICOS_JS}</script>"
        )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{titulo}</title>
  <style>{CSS_BASE}</style>
</head>
<body>
  <div class="container">
    <header>
      <h1 id="dashboard-titulo">{titulo}</h1>
      <p id="dashboard-subtitulo">{subtitulo}</p>
      <div class="meta-bar">Fuente: <code>{fuente}</code> · Última actualización automática: <strong>{actualizado}</strong></div>
      {barra_global}
    </header>
    <section class="kpi-grid">{tarjetas_html}</section>
    {graficos_html}
    {secciones_extra_html}
    <section class="ficha">
      <h2>Ficha de KPIs</h2>
      <table>
        <thead>
          <tr><th>KPI</th><th>Fórmula</th><th>Fuente Gold</th><th>Meta / Umbral</th><th>Dueño</th></tr>
        </thead>
        <tbody>
          {filas_ficha_html}
        </tbody>
      </table>
    </section>
  </div>
  {scripts_drill}{scripts_dinamicos}
</body>
</html>
"""


def _tarjeta(label, valor, ok, estado_txt, detalle):
    cls = 'ok' if ok else 'alerta'
    return (
        f"<div class='kpi-card {cls}'>"
        f"<div class='kpi-label'>{label}</div>"
        f"<div class='kpi-value'>{valor}</div>"
        f"<div class='kpi-status {cls}'>{estado_txt}</div>"
        f"<div class='kpi-sub'>{detalle}</div>"
        f"</div>"
    )


def construir_dashboard_ventas(df_ventas, actualizado):
    """Construye el HTML de KPIs de Ventas con drill-down temporal y por clic."""
    mensual = (
        df_ventas.groupby(['anio', 'mes', 'mes_etiqueta'], as_index=False)
        .agg(
            venta_neta=('venta_neta', 'sum'),
            total_trx=('id_transaccion', 'count'),
            anuladas=('es_anulacion_o_devolucion', 'sum'),
        )
        .sort_values(['anio', 'mes'])
    )
    mensual['tasa_anul_pct'] = (100.0 * mensual['anuladas'] / mensual['total_trx']).round(1)

    trimestral = (
        df_ventas.groupby(['anio', 'trimestre', 'trimestre_etiqueta'], as_index=False)
        .agg(
            venta_neta=('venta_neta', 'sum'),
            total_trx=('id_transaccion', 'count'),
            anuladas=('es_anulacion_o_devolucion', 'sum'),
        )
        .sort_values(['anio', 'trimestre'])
    )
    trimestral['tasa_anul_pct'] = (100.0 * trimestral['anuladas'] / trimestral['total_trx']).round(1)

    anual = (
        df_ventas.groupby('anio', as_index=False)
        .agg(
            venta_neta=('venta_neta', 'sum'),
            total_trx=('id_transaccion', 'count'),
            anuladas=('es_anulacion_o_devolucion', 'sum'),
        )
        .sort_values('anio')
    )
    anual['anio_txt'] = anual['anio'].astype(int).astype(str)
    anual['tasa_anul_pct'] = (100.0 * anual['anuladas'] / anual['total_trx']).round(1)
    periodo_txt = _rango_anios_txt(anual['anio'])

    total_venta_neta = float(df_ventas['venta_neta'].sum())
    prom_mensual = float(mensual['venta_neta'].mean())
    meses_en_meta_v1 = int((mensual['venta_neta'] >= META_VENTA_NETA_MENSUAL).sum())
    total_meses = len(mensual)
    peak_v1 = mensual.loc[mensual['venta_neta'].idxmax()]
    min_v1 = mensual.loc[mensual['venta_neta'].idxmin()]

    tasa_global = float(100.0 * df_ventas['es_anulacion_o_devolucion'].mean())
    brecha_v3 = tasa_global - UMBRAL_ANULACION_PCT
    meses_alerta_v3 = int((mensual['tasa_anul_pct'] > UMBRAL_ANULACION_PCT).sum())
    peak_v3 = mensual.loc[mensual['tasa_anul_pct'].idxmax()]
    min_v3 = mensual.loc[mensual['tasa_anul_pct'].idxmin()]

    # --- Gráfico V1: Venta Neta con drill-down (Mes / Trimestre / Año) ---
    colores_v1 = [COLOR_TEAL if v >= META_VENTA_NETA_MENSUAL else COLOR_AZUL for v in mensual['venta_neta']]
    colores_v1_q = [COLOR_TEAL if v >= META_VENTA_NETA_MENSUAL * 3 else COLOR_AZUL for v in trimestral['venta_neta']]
    colores_v1_a = [COLOR_TEAL if v >= META_VENTA_NETA_MENSUAL * 12 else COLOR_AZUL for v in anual['venta_neta']]
    mostrar_txt_m_v1 = total_meses <= 18
    fig_v1 = go.Figure()
    fig_v1.add_trace(go.Scatter(
        x=mensual['mes_etiqueta'],
        y=mensual['venta_neta'],
        mode='lines+markers+text' if mostrar_txt_m_v1 else 'lines+markers',
        text=[_fmt_millones(v) for v in mensual['venta_neta']] if mostrar_txt_m_v1 else None,
        textposition='top center',
        line=dict(color=COLOR_AZUL, width=2.5),
        marker=dict(size=8 if not mostrar_txt_m_v1 else 10, color=colores_v1, line=dict(color='#FFFFFF', width=1.2)),
        hovertemplate='%{x}<br>Venta Neta: $%{y:,.0f}<extra></extra>',
        visible=True,
    ))
    fig_v1.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['venta_neta'],
        marker_color=colores_v1_q,
        text=[_fmt_millones(v) for v in trimestral['venta_neta']],
        textposition='outside',
        hovertemplate='%{x}<br>Venta Neta Trimestral: $%{y:,.0f}<extra></extra>',
        visible=False,
    ))
    fig_v1.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['venta_neta'],
        marker_color=colores_v1_a,
        text=[_fmt_millones(v) for v in anual['venta_neta']],
        textposition='outside',
        hovertemplate='Año %{x}<br>Venta Neta Anual: $%{y:,.0f}<extra></extra>',
        visible=False,
    ))
    ref_v1 = _ref_hline_layout(META_VENTA_NETA_MENSUAL, f"Meta mensual: {_fmt_millones(META_VENTA_NETA_MENSUAL)}")
    fig_v1.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(ref_mensual=META_VENTA_NETA_MENSUAL, prefijo_ref="Meta"),
        shapes=ref_v1["shapes"],
        annotations=ref_v1["annotations"],
        yaxis=dict(title='Venta Neta (CLP)', tickprefix='$', gridcolor='#E2E8F0', rangemode='tozero'),
        xaxis=dict(title='Mes', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    titulo_v1 = (
        f"La venta neta sumó {_fmt_millones(total_venta_neta)} ({periodo_txt}): {meses_en_meta_v1} de {total_meses} meses "
        f"superaron la meta de {_fmt_millones(META_VENTA_NETA_MENSUAL)}"
    )
    sub_v1 = (
        f"El mayor peak ocurrió en {peak_v1['mes_etiqueta']} ({_fmt_millones(peak_v1['venta_neta'])}) "
        f"y el punto más bajo en {min_v1['mes_etiqueta']} ({_fmt_millones(min_v1['venta_neta'])})."
    )

    # --- Gráfico V3: Tasa de Anulación / Devolución con drill-down (Mes / Trimestre / Año) ---
    colores_v3_m = [COLOR_ALERTA if t > UMBRAL_ANULACION_PCT else COLOR_AZUL for t in mensual['tasa_anul_pct']]
    colores_v3_q = [COLOR_ALERTA if t > UMBRAL_ANULACION_PCT else COLOR_AZUL for t in trimestral['tasa_anul_pct']]
    colores_v3_a = [COLOR_ALERTA if t > UMBRAL_ANULACION_PCT else COLOR_AZUL for t in anual['tasa_anul_pct']]
    fig_v3 = go.Figure()
    fig_v3.add_trace(go.Bar(
        x=mensual['mes_etiqueta'],
        y=mensual['tasa_anul_pct'],
        marker_color=colores_v3_m,
        text=[f"{t:.1f}%" for t in mensual['tasa_anul_pct']] if mostrar_txt_m_v1 else None,
        textposition='outside',
        hovertemplate='%{x}<br>Anulación/Devolución: %{y:.1f}%<extra></extra>',
        visible=True,
    ))
    fig_v3.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['tasa_anul_pct'],
        marker_color=colores_v3_q,
        text=[f"{t:.1f}%" for t in trimestral['tasa_anul_pct']],
        textposition='outside',
        hovertemplate='%{x}<br>Anulación/Devolución Trimestral: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_v3.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['tasa_anul_pct'],
        marker_color=colores_v3_a,
        text=[f"{t:.1f}%" for t in anual['tasa_anul_pct']],
        textposition='outside',
        hovertemplate='Año %{x}<br>Anulación/Devolución Anual: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_v3.add_hline(
        y=UMBRAL_ANULACION_PCT,
        line_dash='dash',
        line_color=COLOR_META,
        annotation_text=f"Umbral máximo: {UMBRAL_ANULACION_PCT:.0f}%",
        annotation_position="top right",
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )
    fig_v3.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(),
        yaxis=dict(title='Tasa (%)', ticksuffix='%', gridcolor='#E2E8F0', range=[0, max(mensual['tasa_anul_pct'].max() * 1.25, 30)]),
        xaxis=dict(title='Mes', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    if brecha_v3 > 0:
        titulo_v3 = (
            f"La tasa de anulación/devolución llegó a {tasa_global:.1f}% (+{brecha_v3:.1f} pts sobre el umbral): "
            f"{meses_alerta_v3} de {total_meses} meses estuvieron en alerta"
        )
    else:
        titulo_v3 = (
            f"La tasa de anulación/devolución se mantuvo controlada en {tasa_global:.1f}% "
            f"(bajo el umbral máximo de {UMBRAL_ANULACION_PCT:.0f}%)"
        )
    sub_v3 = (
        f"El mayor foco de alerta se registró en {peak_v3['mes_etiqueta']} ({peak_v3['tasa_anul_pct']:.1f}%) "
        f"y el mejor desempeño en {min_v3['mes_etiqueta']} ({min_v3['tasa_anul_pct']:.1f}%)."
    )

    ok_v1 = prom_mensual >= META_VENTA_NETA_MENSUAL
    ok_v3 = tasa_global <= UMBRAL_ANULACION_PCT

    tarjetas = (
        _tarjeta(
            "KPI 1 · Venta Neta Acumulada",
            _fmt_clp(total_venta_neta),
            ok_v1,
            f"✔ Promedio mensual en meta ({_fmt_millones(prom_mensual)})"
            if ok_v1 else f"▲ Promedio mensual {_fmt_millones(prom_mensual)} vs meta {_fmt_millones(META_VENTA_NETA_MENSUAL)}",
            f"{meses_en_meta_v1} de {total_meses} meses alcanzaron la meta mensual · "
            f"{int((~df_ventas['es_anulacion_o_devolucion']).sum())} trx netas",
        )
        + _tarjeta(
            "KPI 2 · Tasa de Anulación / Devolución",
            f"{tasa_global:.1f}%",
            ok_v3,
            f"✔ En meta (≤ {UMBRAL_ANULACION_PCT:.0f}%)"
            if ok_v3 else f"▲ Alerta (+{brecha_v3:.1f} pts sobre {UMBRAL_ANULACION_PCT:.0f}%)",
            f"{int(df_ventas['es_anulacion_o_devolucion'].sum())} de {len(df_ventas)} transacciones marcadas",
        )
    )

    # --- Datos de detalle para drill down por clic (compatible con Mes / Trimestre / Año) ---
    det_v = df_ventas.copy()
    det_v['anio_txt'] = det_v['anio'].astype(int).astype(str)
    det_v['anulada'] = det_v['es_anulacion_o_devolucion'].astype(int)
    det_v['uno'] = 1
    det_v['estado'] = det_v['anulada'].map({1: 'Anulada/Devuelta', 0: 'Válida'})
    det_v['fecha'] = det_v['fecha'].astype(str).str[:10]
    cols_v = [('id_transaccion', 'Transacción', 'txt'), ('fecha', 'Fecha', 'txt'),
              ('nombre_producto', 'Producto', 'txt'), ('canal_venta', 'Canal', 'txt'),
              ('nombre_sucursal', 'Sucursal', 'txt'), ('estado', 'Estado', 'txt'),
              ('cantidad', 'Unid.', 'int'), ('monto_bruto', 'Monto bruto', 'clp'), ('venta_neta', 'Venta neta', 'clp')]

    niveles_v1_mes = [('mes_etiqueta', 'Mes'), ('categoria', 'Categoría'), ('nombre_producto', 'Producto')]
    niveles_v3_mes = [('mes_etiqueta', 'Mes'), ('canal_venta', 'Canal'), ('nombre_sucursal', 'Sucursal')]

    ficha = [
        {
            'kpi': 'Venta Neta Mensual',
            'formula': 'SUM(monto_total) donde es_anulacion_o_devolucion = 0',
            'fuente': 'vw_dashboard_ventas (fact_ventas)',
            'umbral': f'Meta ≥ {_fmt_clp(META_VENTA_NETA_MENSUAL)} / mes',
            'dueno': 'Gerencia Comercial',
        },
        {
            'kpi': 'Tasa de Anulación / Devolución',
            'formula': 'COUNT(es_anulacion_o_devolucion = 1) / COUNT(*) × 100',
            'fuente': 'vw_dashboard_ventas (fact_ventas)',
            'umbral': f'Meta ≤ {UMBRAL_ANULACION_PCT:.0f}% (alerta > {UMBRAL_ANULACION_PCT:.0f}%)',
            'dueno': 'Operaciones / Postventa',
        },
    ]

    q_meta_v1 = int((trimestral['venta_neta'] >= META_VENTA_NETA_MENSUAL * 3).sum())
    a_meta_v1 = int((anual['venta_neta'] >= META_VENTA_NETA_MENSUAL * 12).sum())
    pk_q1, mn_q1 = trimestral.loc[trimestral['venta_neta'].idxmax()], trimestral.loc[trimestral['venta_neta'].idxmin()]
    pk_a1, mn_a1 = anual.loc[anual['venta_neta'].idxmax()], anual.loc[anual['venta_neta'].idxmin()]

    q_al_v3 = int((trimestral['tasa_anul_pct'] > UMBRAL_ANULACION_PCT).sum())
    a_al_v3 = int((anual['tasa_anul_pct'] > UMBRAL_ANULACION_PCT).sum())
    pk_q3, mn_q3 = trimestral.loc[trimestral['tasa_anul_pct'].idxmax()], trimestral.loc[trimestral['tasa_anul_pct'].idxmin()]
    pk_a3, mn_a3 = anual.loc[anual['tasa_anul_pct'].idxmax()], anual.loc[anual['tasa_anul_pct'].idxmin()]

    return _armar_html(
        titulo="DataRetail 360 · Dashboard KPI de Ventas (Vista Mensual)",
        subtitulo=f"Seguimiento mensual de Venta Neta y Tasa de Anulación/Devolución ({periodo_txt}) desde Capa Gold (pipeline_ventas).",
        header_vistas=[
            {'titulo': 'DataRetail 360 · Dashboard KPI de Ventas (Vista Mensual)',
             'subtitulo': f'Seguimiento mensual de Venta Neta y Tasa de Anulación/Devolución ({periodo_txt} · {total_meses} meses) desde Capa Gold.'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Ventas (Vista Trimestral)',
             'subtitulo': f'Evolución trimestral de Venta Neta y Tasa de Anulación/Devolución ({periodo_txt} · {len(trimestral)} trimestres) desde Capa Gold.'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Ventas (Vista Anual)',
             'subtitulo': f'Comparativa anual de Venta Neta y Tasa de Anulación/Devolución ({periodo_txt}) desde Capa Gold.'},
        ],
        header_mixto={
            'titulo': 'DataRetail 360 · Dashboard KPI de Ventas (Vista Combinada)',
            'subtitulo': f'Los gráficos muestran distintas granularidades temporales en paralelo ({periodo_txt}).',
        },
        fuente="dataretail360_gold.db → vw_dashboard_ventas",
        actualizado=actualizado,
        tarjetas_html=tarjetas,
        bloques_graficos=[
            {
                'titulo': titulo_v1, 'subtitulo': sub_v1, 'fig': fig_v1,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_v1, 'subtitulo': sub_v1},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"La venta neta trimestral sumó {_fmt_millones(total_venta_neta)} ({periodo_txt}): "
                         f"{q_meta_v1} de {len(trimestral)} trimestres superaron la meta de {_fmt_millones(META_VENTA_NETA_MENSUAL * 3)}"
                     ),
                     'subtitulo': (
                         f"Peak trimestral en {pk_q1['trimestre_etiqueta']} ({_fmt_millones(pk_q1['venta_neta'])}) "
                         f"y mínimo en {mn_q1['trimestre_etiqueta']} ({_fmt_millones(mn_q1['venta_neta'])})."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"La venta neta anual sumó {_fmt_millones(total_venta_neta)} ({periodo_txt}): "
                         f"{a_meta_v1} de {len(anual)} años superaron la meta de {_fmt_millones(META_VENTA_NETA_MENSUAL * 12)}"
                     ),
                     'subtitulo': (
                         f"Mejor año: {pk_a1['anio_txt']} ({_fmt_millones(pk_a1['venta_neta'])}) "
                         f"frente a {mn_a1['anio_txt']} ({_fmt_millones(mn_a1['venta_neta'])})."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_v,
                    niveles=niveles_v1_mes,
                    niveles_por_traza=[
                        niveles_v1_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_v1_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_v1_mes,
                    ],
                    medida={'agg': 'sum', 'campo': 'venta_neta', 'etiqueta': 'Venta neta', 'tipo': 'clp'},
                    columnas=cols_v, orden='venta_neta',
                ),
            },
            {
                'titulo': titulo_v3, 'subtitulo': sub_v3, 'fig': fig_v3,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_v3, 'subtitulo': sub_v3},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"Tasa trimestral de anulación/devolución: {tasa_global:.1f}% global "
                         f"({q_al_v3} de {len(trimestral)} trimestres sobre {UMBRAL_ANULACION_PCT:.0f}%)"
                     ),
                     'subtitulo': (
                         f"Mayor tasa en {pk_q3['trimestre_etiqueta']} ({pk_q3['tasa_anul_pct']:.1f}%) "
                         f"y menor tasa en {mn_q3['trimestre_etiqueta']} ({mn_q3['tasa_anul_pct']:.1f}%)."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"Tasa anual de anulación/devolución: {tasa_global:.1f}% global "
                         f"({a_al_v3} de {len(anual)} años sobre {UMBRAL_ANULACION_PCT:.0f}%)"
                     ),
                     'subtitulo': (
                         f"Año más alto: {pk_a3['anio_txt']} ({pk_a3['tasa_anul_pct']:.1f}%) "
                         f"vs mejor año: {mn_a3['anio_txt']} ({mn_a3['tasa_anul_pct']:.1f}%)."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_v,
                    niveles=niveles_v3_mes,
                    niveles_por_traza=[
                        niveles_v3_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_v3_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_v3_mes,
                    ],
                    medida={'agg': 'ratio', 'num': 'anulada', 'den': 'uno', 'etiqueta': 'Tasa de anulación/devolución',
                            'tipo': 'pct', 'referencia': UMBRAL_ANULACION_PCT},
                    columnas=cols_v, orden='anulada',
                ),
            },
        ],
        ficha_filas=ficha,
    )


def construir_dashboard_compras(df_compras, df_margen, actualizado):
    """Construye el HTML de KPIs de Compras con drill-down temporal, por categoría y por clic."""
    mensual = (
        df_compras.groupby(['anio_pedido', 'mes_pedido', 'mes_etiqueta'], as_index=False)
        .agg(
            unid_ped=('cantidad_pedida', 'sum'),
            unid_rec=('cantidad_recibida', 'sum'),
            monto_compra=('monto_total_compra', 'sum'),
            ordenes=('id_orden_compra', 'count'),
        )
        .sort_values(['anio_pedido', 'mes_pedido'])
    )
    mensual['fill_rate_pct'] = (100.0 * mensual['unid_rec'] / mensual['unid_ped']).round(1)

    trimestral = (
        df_compras.groupby(['anio_pedido', 'trimestre_pedido', 'trimestre_etiqueta'], as_index=False)
        .agg(
            unid_ped=('cantidad_pedida', 'sum'),
            unid_rec=('cantidad_recibida', 'sum'),
            monto_compra=('monto_total_compra', 'sum'),
        )
        .sort_values(['anio_pedido', 'trimestre_pedido'])
    )
    trimestral['fill_rate_pct'] = (100.0 * trimestral['unid_rec'] / trimestral['unid_ped']).round(1)

    anual = (
        df_compras.groupby('anio_pedido', as_index=False)
        .agg(
            unid_ped=('cantidad_pedida', 'sum'),
            unid_rec=('cantidad_recibida', 'sum'),
            monto_compra=('monto_total_compra', 'sum'),
        )
        .sort_values('anio_pedido')
    )
    anual['anio_txt'] = anual['anio_pedido'].astype(int).astype(str)
    anual['fill_rate_pct'] = (100.0 * anual['unid_rec'] / anual['unid_ped']).round(1)
    periodo_txt = _rango_anios_txt(anual['anio_pedido'])

    unid_ped_tot = int(df_compras['cantidad_pedida'].sum())
    unid_rec_tot = int(df_compras['cantidad_recibida'].sum())
    fill_global = (100.0 * unid_rec_tot / unid_ped_tot) if unid_ped_tot > 0 else 0.0
    brecha_c1 = fill_global - META_FILL_RATE_PCT
    meses_en_meta_c1 = int((mensual['fill_rate_pct'] >= META_FILL_RATE_PCT).sum())
    total_meses = len(mensual)
    mejor_c1 = mensual.loc[mensual['fill_rate_pct'].idxmax()]
    peor_c1 = mensual.loc[mensual['fill_rate_pct'].idxmin()]

    monto_total_c3 = float(df_compras['monto_total_compra'].sum())
    prom_c3 = float(mensual['monto_compra'].mean())
    meses_sobre_pres = int((mensual['monto_compra'] > PRESUPUESTO_COMPRAS_MENSUAL).sum())
    peak_c3 = mensual.loc[mensual['monto_compra'].idxmax()]
    min_c3 = mensual.loc[mensual['monto_compra'].idxmin()]

    margen_ord = df_margen.sort_values('margen_estimado_pct', ascending=True)
    margen_cat = (
        df_margen.groupby('categoria', as_index=False)['margen_estimado_pct']
        .mean()
        .round(1)
        .sort_values('margen_estimado_pct', ascending=True)
    )
    margen_prom = float(margen_ord['margen_estimado_pct'].mean())
    prods_en_meta = int((margen_ord['margen_estimado_pct'] >= META_MARGEN_PCT).sum())
    total_prods = len(margen_ord)
    lider_c4 = margen_ord.iloc[-1]
    menor_c4 = margen_ord.iloc[0]

    # --- Gráfico C1: Fill Rate con drill-down (Mes / Trimestre / Año) ---
    colores_c1_m = [COLOR_TEAL if v >= META_FILL_RATE_PCT else COLOR_ALERTA for v in mensual['fill_rate_pct']]
    colores_c1_q = [COLOR_TEAL if v >= META_FILL_RATE_PCT else COLOR_ALERTA for v in trimestral['fill_rate_pct']]
    colores_c1_a = [COLOR_TEAL if v >= META_FILL_RATE_PCT else COLOR_ALERTA for v in anual['fill_rate_pct']]
    mostrar_txt_m_c = total_meses <= 18
    fig_c1 = go.Figure()
    fig_c1.add_trace(go.Scatter(
        x=mensual['mes_etiqueta'],
        y=mensual['fill_rate_pct'],
        mode='lines+markers+text' if mostrar_txt_m_c else 'lines+markers',
        text=[f"{v:.1f}%" for v in mensual['fill_rate_pct']] if mostrar_txt_m_c else None,
        textposition='top center',
        line=dict(color=COLOR_AZUL, width=2.5),
        marker=dict(size=8 if not mostrar_txt_m_c else 10, color=colores_c1_m, line=dict(color='#FFFFFF', width=1.2)),
        hovertemplate='%{x}<br>Fill Rate: %{y:.1f}%<extra></extra>',
        visible=True,
    ))
    fig_c1.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['fill_rate_pct'],
        marker_color=colores_c1_q,
        text=[f"{v:.1f}%" for v in trimestral['fill_rate_pct']],
        textposition='outside',
        hovertemplate='%{x}<br>Fill Rate Trimestral: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_c1.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['fill_rate_pct'],
        marker_color=colores_c1_a,
        text=[f"{v:.1f}%" for v in anual['fill_rate_pct']],
        textposition='outside',
        hovertemplate='Año %{x}<br>Fill Rate Anual: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_c1.add_hline(
        y=META_FILL_RATE_PCT,
        line_dash='dash',
        line_color=COLOR_META,
        annotation_text=f"Meta Fill Rate: {META_FILL_RATE_PCT:.0f}%",
        annotation_position="top right",
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )
    fig_c1.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(),
        yaxis=dict(title='Fill Rate (%)', ticksuffix='%', gridcolor='#E2E8F0', range=[0, 108]),
        xaxis=dict(title='Mes del pedido', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    verbo_c1 = "cumplió" if meses_en_meta_c1 == 1 else "cumplieron"
    if fill_global < META_FILL_RATE_PCT:
        titulo_c1 = (
            f"El Fill Rate de proveedores promedió {fill_global:.1f}% ({brecha_c1:.1f} pts bajo la meta de {META_FILL_RATE_PCT:.0f}%): "
            f"solo {meses_en_meta_c1} de {total_meses} meses {verbo_c1} el objetivo"
        )
    else:
        titulo_c1 = (
            f"El Fill Rate de proveedores alcanzó {fill_global:.1f}% (+{brecha_c1:.1f} pts sobre la meta): "
            f"{meses_en_meta_c1} de {total_meses} meses {verbo_c1}"
        )
    sub_c1 = (
        f"El mejor cumplimiento se dio en {mejor_c1['mes_etiqueta']} ({mejor_c1['fill_rate_pct']:.1f}%) "
        f"y la mayor brecha en {peor_c1['mes_etiqueta']} ({peor_c1['fill_rate_pct']:.1f}%), presionando el riesgo de quiebre de stock."
    )

    # --- Gráfico C3: Monto de Aprovisionamiento con drill-down (Mes / Trimestre / Año) ---
    colores_c3 = [COLOR_ALERTA if m > PRESUPUESTO_COMPRAS_MENSUAL else COLOR_AZUL for m in mensual['monto_compra']]
    colores_c3_q = [COLOR_ALERTA if m > PRESUPUESTO_COMPRAS_MENSUAL * 3 else COLOR_AZUL for m in trimestral['monto_compra']]
    colores_c3_a = [COLOR_ALERTA if m > PRESUPUESTO_COMPRAS_MENSUAL * 12 else COLOR_TEAL for m in anual['monto_compra']]
    fig_c3 = go.Figure()
    fig_c3.add_trace(go.Bar(
        x=mensual['mes_etiqueta'],
        y=mensual['monto_compra'],
        marker_color=colores_c3,
        text=[_fmt_millones(m) for m in mensual['monto_compra']] if mostrar_txt_m_c else None,
        textposition='outside',
        hovertemplate='%{x}<br>Monto Comprado: $%{y:,.0f}<extra></extra>',
        visible=True,
    ))
    fig_c3.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['monto_compra'],
        marker_color=colores_c3_q,
        text=[_fmt_millones(m) for m in trimestral['monto_compra']],
        textposition='outside',
        hovertemplate='%{x}<br>Monto Comprado Trimestral: $%{y:,.0f}<extra></extra>',
        visible=False,
    ))
    fig_c3.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['monto_compra'],
        marker_color=colores_c3_a,
        text=[_fmt_millones(m) for m in anual['monto_compra']],
        textposition='outside',
        hovertemplate='Año %{x}<br>Monto Comprado Anual: $%{y:,.0f}<extra></extra>',
        visible=False,
    ))
    ref_c3 = _ref_hline_layout(PRESUPUESTO_COMPRAS_MENSUAL, f"Referencia mensual: {_fmt_millones(PRESUPUESTO_COMPRAS_MENSUAL)}")
    fig_c3.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(ref_mensual=PRESUPUESTO_COMPRAS_MENSUAL, prefijo_ref="Referencia"),
        shapes=ref_c3["shapes"],
        annotations=ref_c3["annotations"],
        yaxis=dict(
            title='Monto Comprado Efectivo (CLP)',
            tickprefix='$',
            gridcolor='#E2E8F0',
            rangemode='tozero',
        ),
        xaxis=dict(title='Mes del pedido', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    titulo_c3 = (
        f"El aprovisionamiento efectivo acumuló {_fmt_millones(monto_total_c3)} ({periodo_txt}): "
        f"{meses_sobre_pres} de {total_meses} meses superaron la referencia de {_fmt_millones(PRESUPUESTO_COMPRAS_MENSUAL)}"
    )
    sub_c3 = (
        f"El mayor desembolso se concentró en {peak_c3['mes_etiqueta']} ({_fmt_millones(peak_c3['monto_compra'])}) "
        f"frente a un mínimo de {_fmt_millones(min_c3['monto_compra'])} en {min_c3['mes_etiqueta']}."
    )

    # --- Gráfico C4: Margen Bruto Estimado con drill-down (Producto / Categoría) ---
    colores_c4_p = [COLOR_TEAL if m >= META_MARGEN_PCT else COLOR_ALERTA for m in margen_ord['margen_estimado_pct']]
    colores_c4_c = [COLOR_TEAL if m >= META_MARGEN_PCT else COLOR_ALERTA for m in margen_cat['margen_estimado_pct']]
    fig_c4 = go.Figure()
    fig_c4.add_trace(go.Bar(
        x=margen_ord['margen_estimado_pct'],
        y=margen_ord['nombre_producto'],
        orientation='h',
        marker_color=colores_c4_p,
        text=[f"{m:.1f}%" for m in margen_ord['margen_estimado_pct']],
        textposition='outside',
        customdata=margen_ord[['precio_venta_catalogo', 'costo_compra_promedio', 'categoria']].values,
        hovertemplate=(
            '<b>%{y}</b> (%{customdata[2]})<br>'
            'Margen estimado: %{x:.1f}%<br>'
            'Precio catálogo: $%{customdata[0]:,.0f}<br>'
            'Costo compra prom.: $%{customdata[1]:,.0f}<extra></extra>'
        ),
        visible=True,
    ))
    fig_c4.add_trace(go.Bar(
        x=margen_cat['margen_estimado_pct'],
        y=margen_cat['categoria'],
        orientation='h',
        marker_color=colores_c4_c,
        text=[f"{m:.1f}%" for m in margen_cat['margen_estimado_pct']],
        textposition='outside',
        hovertemplate='<b>%{y}</b><br>Margen promedio: %{x:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_c4.add_vline(
        x=META_MARGEN_PCT,
        line_dash='dash',
        line_color=COLOR_META,
        annotation_text=f"Meta: {META_MARGEN_PCT:.0f}%",
        annotation_position="top right",
    )
    fig_c4.update_layout(
        height=460,
        margin=dict(l=20, r=40, t=55, b=20),
        plot_bgcolor='#FFFFFF',
        updatemenus=[dict(
            type="buttons",
            direction="right",
            x=0.0,
            y=1.14,
            xanchor="left",
            yanchor="top",
            bgcolor="#F1F5F9",
            bordercolor="#CBD5E1",
            font=dict(size=12, color="#0F172A"),
            buttons=[
                dict(label="Producto", method="update", args=[{"visible": [True, False]}]),
                dict(label="Categoría", method="update", args=[{"visible": [False, True]}]),
            ],
        )],
        xaxis=dict(title='Margen Bruto Estimado (%)', ticksuffix='%', gridcolor='#E2E8F0', range=[0, max(margen_ord['margen_estimado_pct'].max() * 1.18, 45)]),
        yaxis=dict(title=''),
        showlegend=False,
    )

    titulo_c4 = (
        f"{prods_en_meta} de {total_prods} productos superan la meta de {META_MARGEN_PCT:.0f}% de margen estimado "
        f"(promedio general: {margen_prom:.1f}%)"
    )
    sub_c4 = (
        f"Lidera {lider_c4['nombre_producto']} ({lider_c4['margen_estimado_pct']:.1f}%) y el menor margen corresponde a "
        f"{menor_c4['nombre_producto']} ({menor_c4['margen_estimado_pct']:.1f}%), cruzando fact_compras_proveedor con dim_producto."
    )

    ok_c1 = fill_global >= META_FILL_RATE_PCT
    ok_c3 = prom_c3 <= PRESUPUESTO_COMPRAS_MENSUAL
    ok_c4 = margen_prom >= META_MARGEN_PCT

    tarjetas = (
        _tarjeta(
            "KPI 1 · Fill Rate de Proveedores",
            f"{fill_global:.1f}%",
            ok_c1,
            f"✔ En meta (≥ {META_FILL_RATE_PCT:.0f}%)"
            if ok_c1 else f"▲ Alerta ({brecha_c1:.1f} pts bajo meta {META_FILL_RATE_PCT:.0f}%)",
            f"{unid_rec_tot:,} recibidas de {unid_ped_tot:,} pedidas".replace(",", "."),
        )
        + _tarjeta(
            "KPI 2 · Aprovisionamiento Efectivo",
            _fmt_clp(monto_total_c3),
            ok_c3,
            f"✔ Promedio mensual {_fmt_millones(prom_c3)} dentro de ref."
            if ok_c3 else f"▲ Promedio {_fmt_millones(prom_c3)} sobre ref. {_fmt_millones(PRESUPUESTO_COMPRAS_MENSUAL)}",
            f"{len(df_compras)} órdenes de compra · {meses_sobre_pres} meses sobre referencia",
        )
        + _tarjeta(
            "KPI 3 · Margen Bruto Estimado",
            f"{margen_prom:.1f}%",
            ok_c4,
            f"✔ En meta (≥ {META_MARGEN_PCT:.0f}%)"
            if ok_c4 else f"▲ Bajo meta ({META_MARGEN_PCT:.0f}%)",
            f"{prods_en_meta} de {total_prods} productos sobre meta (cruce conformado)",
        )
    )

    # --- Datos de detalle para drill down por clic (compatible con Mes/Trimestre/Año y Producto/Categoría) ---
    det_c = df_compras.copy()
    det_c['anio_txt'] = det_c['anio_pedido'].astype(int).astype(str)
    det_c['fecha_pedido'] = det_c['fecha_pedido'].astype(str).str[:10]
    precio = pd.to_numeric(det_c['precio_venta_catalogo'], errors='coerce')
    det_c['margen_linea_pct'] = (100.0 * (precio - det_c['costo_unitario']) / precio).where(precio > 0).round(2)
    cols_c = [('id_orden_compra', 'Orden', 'txt'), ('fecha_pedido', 'Fecha pedido', 'txt'),
              ('razon_social', 'Proveedor', 'txt'), ('nombre_producto', 'Producto', 'txt'),
              ('nombre_bodega', 'Bodega', 'txt'), ('estado_orden', 'Estado', 'txt'),
              ('cantidad_pedida', 'Pedidas', 'int'), ('cantidad_recibida', 'Recibidas', 'int'),
              ('costo_unitario', 'Costo unit.', 'clp'), ('monto_total_compra', 'Monto', 'clp')]

    niveles_c1_mes = [('mes_etiqueta', 'Mes'), ('razon_social', 'Proveedor'), ('nombre_producto', 'Producto')]
    niveles_c3_mes = [('mes_etiqueta', 'Mes'), ('razon_social', 'Proveedor'), ('nombre_bodega', 'Bodega')]
    niveles_c4_prod = [('nombre_producto', 'Producto'), ('razon_social', 'Proveedor')]

    ficha = [
        {
            'kpi': 'Fill Rate de Proveedores',
            'formula': 'SUM(cantidad_recibida) / SUM(cantidad_pedida) × 100',
            'fuente': 'vw_dashboard_compras_proveedor (fact_compras_proveedor)',
            'umbral': f'Meta ≥ {META_FILL_RATE_PCT:.0f}% (alerta < {META_FILL_RATE_PCT:.0f}%)',
            'dueno': 'Operaciones / Abastecimiento',
        },
        {
            'kpi': 'Monto de Aprovisionamiento Mensual',
            'formula': 'SUM(cantidad_recibida × costo_unitario)',
            'fuente': 'vw_dashboard_compras_proveedor (fact_compras_proveedor)',
            'umbral': f'Referencia ≤ {_fmt_clp(PRESUPUESTO_COMPRAS_MENSUAL)} / mes',
            'dueno': 'Jefatura de Compras',
        },
        {
            'kpi': 'Margen Bruto Estimado (%)',
            'formula': '(precio_venta_catalogo − costo_compra_promedio) / precio_venta_catalogo × 100',
            'fuente': 'vw_dashboard_margen_producto (fact_compras_proveedor + dim_producto)',
            'umbral': f'Meta ≥ {META_MARGEN_PCT:.0f}%',
            'dueno': 'Gerencia Comercial / Compras',
        },
    ]

    q_ok_c1 = int((trimestral['fill_rate_pct'] >= META_FILL_RATE_PCT).sum())
    a_ok_c1 = int((anual['fill_rate_pct'] >= META_FILL_RATE_PCT).sum())
    mj_q1, pr_q1 = trimestral.loc[trimestral['fill_rate_pct'].idxmax()], trimestral.loc[trimestral['fill_rate_pct'].idxmin()]
    mj_a1, pr_a1 = anual.loc[anual['fill_rate_pct'].idxmax()], anual.loc[anual['fill_rate_pct'].idxmin()]

    q_over_c3 = int((trimestral['monto_compra'] > PRESUPUESTO_COMPRAS_MENSUAL * 3).sum())
    a_over_c3 = int((anual['monto_compra'] > PRESUPUESTO_COMPRAS_MENSUAL * 12).sum())
    pk_q3, mn_q3 = trimestral.loc[trimestral['monto_compra'].idxmax()], trimestral.loc[trimestral['monto_compra'].idxmin()]
    pk_a3, mn_a3 = anual.loc[anual['monto_compra'].idxmax()], anual.loc[anual['monto_compra'].idxmin()]

    cats_en_meta = int((margen_cat['margen_estimado_pct'] >= META_MARGEN_PCT).sum())

    return _armar_html(
        titulo="DataRetail 360 · Dashboard KPI de Compras a Proveedores (Vista Mensual)",
        subtitulo=f"Seguimiento mensual de Fill Rate, Monto de Aprovisionamiento y Margen Estimado ({periodo_txt}) desde Capa Gold.",
        header_vistas=[
            {'titulo': 'DataRetail 360 · Dashboard KPI de Compras a Proveedores (Vista Mensual)',
             'subtitulo': f'Seguimiento mensual de Fill Rate, Aprovisionamiento y Margen Estimado ({periodo_txt} · {total_meses} meses) desde Capa Gold.'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Compras a Proveedores (Vista Trimestral)',
             'subtitulo': f'Evolución trimestral de Fill Rate, Aprovisionamiento y Margen Estimado ({periodo_txt} · {len(trimestral)} trimestres) desde Capa Gold.'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Compras a Proveedores (Vista Anual)',
             'subtitulo': f'Comparativa anual de Fill Rate, Aprovisionamiento y Margen Estimado ({periodo_txt}) desde Capa Gold.'},
        ],
        header_mixto={
            'titulo': 'DataRetail 360 · Dashboard KPI de Compras a Proveedores (Vista Combinada)',
            'subtitulo': f'Los gráficos temporales muestran distintas granularidades en paralelo ({periodo_txt}).',
        },
        fuente="dataretail360_gold.db → vw_dashboard_compras_proveedor & vw_dashboard_margen_producto",
        actualizado=actualizado,
        tarjetas_html=tarjetas,
        bloques_graficos=[
            {
                'titulo': titulo_c1, 'subtitulo': sub_c1, 'fig': fig_c1,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_c1, 'subtitulo': sub_c1},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"El Fill Rate trimestral promedió {fill_global:.1f}%: "
                         f"{q_ok_c1} de {len(trimestral)} trimestres cumplieron la meta de {META_FILL_RATE_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Mejor trimestre: {mj_q1['trimestre_etiqueta']} ({mj_q1['fill_rate_pct']:.1f}%) "
                         f"vs menor desempeño en {pr_q1['trimestre_etiqueta']} ({pr_q1['fill_rate_pct']:.1f}%)."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"El Fill Rate anual promedió {fill_global:.1f}%: "
                         f"{a_ok_c1} de {len(anual)} años cumplieron la meta de {META_FILL_RATE_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Mejor año: {mj_a1['anio_txt']} ({mj_a1['fill_rate_pct']:.1f}%) "
                         f"frente a {pr_a1['anio_txt']} ({pr_a1['fill_rate_pct']:.1f}%)."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_c,
                    niveles=niveles_c1_mes,
                    niveles_por_traza=[
                        niveles_c1_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_c1_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_c1_mes,
                    ],
                    medida={'agg': 'ratio', 'num': 'cantidad_recibida', 'den': 'cantidad_pedida', 'etiqueta': 'Fill Rate',
                            'tipo': 'pct', 'referencia': META_FILL_RATE_PCT, 'mayor_es_mejor': True},
                    columnas=cols_c, orden='cantidad_pedida',
                ),
            },
            {
                'titulo': titulo_c3, 'subtitulo': sub_c3, 'fig': fig_c3,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_c3, 'subtitulo': sub_c3},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"El aprovisionamiento trimestral acumuló {_fmt_millones(monto_total_c3)} ({periodo_txt}): "
                         f"{q_over_c3} de {len(trimestral)} trimestres superaron la referencia de {_fmt_millones(PRESUPUESTO_COMPRAS_MENSUAL * 3)}"
                     ),
                     'subtitulo': (
                         f"Mayor desembolso en {pk_q3['trimestre_etiqueta']} ({_fmt_millones(pk_q3['monto_compra'])}) "
                         f"frente a un mínimo de {_fmt_millones(mn_q3['monto_compra'])} en {mn_q3['trimestre_etiqueta']}."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"El aprovisionamiento anual acumuló {_fmt_millones(monto_total_c3)} ({periodo_txt}): "
                         f"{a_over_c3} de {len(anual)} años superaron la referencia de {_fmt_millones(PRESUPUESTO_COMPRAS_MENSUAL * 12)}"
                     ),
                     'subtitulo': (
                         f"Mayor gasto anual en {pk_a3['anio_txt']} ({_fmt_millones(pk_a3['monto_compra'])}) "
                         f"vs {mn_a3['anio_txt']} ({_fmt_millones(mn_a3['monto_compra'])})."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_c,
                    niveles=niveles_c3_mes,
                    niveles_por_traza=[
                        niveles_c3_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_c3_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_c3_mes,
                    ],
                    medida={'agg': 'sum', 'campo': 'monto_total_compra', 'etiqueta': 'Monto comprado', 'tipo': 'clp'},
                    columnas=cols_c, orden='monto_total_compra',
                ),
            },
            {
                'titulo': titulo_c4, 'subtitulo': sub_c4, 'fig': fig_c4,
                'es_temporal': False,
                'vistas': [
                    {'badge': 'Por Producto', 'titulo': titulo_c4, 'subtitulo': sub_c4},
                    {'badge': 'Por Categoría',
                     'titulo': (
                         f"{cats_en_meta} de {len(margen_cat)} categorías superan la meta de {META_MARGEN_PCT:.0f}% "
                         f"de margen estimado (promedio general: {margen_prom:.1f}%)"
                     ),
                     'subtitulo': (
                         f"Lidera {margen_cat.iloc[-1]['categoria']} ({margen_cat.iloc[-1]['margen_estimado_pct']:.1f}%) "
                         f"y el menor promedio corresponde a {margen_cat.iloc[0]['categoria']} ({margen_cat.iloc[0]['margen_estimado_pct']:.1f}%)."
                     )},
                ],
                'drill_hint': 'Drill-down de producto (dim_producto): haz clic en Producto o Categoría.',
                'drill': _drill(
                    det_c[det_c['margen_linea_pct'].notna()],
                    niveles=niveles_c4_prod,
                    niveles_por_traza=[
                        niveles_c4_prod,
                        [('categoria', 'Categoría')] + niveles_c4_prod,
                    ],
                    medida={'agg': 'mean', 'campo': 'margen_linea_pct', 'etiqueta': 'Margen estimado',
                            'tipo': 'pct', 'referencia': META_MARGEN_PCT, 'mayor_es_mejor': True},
                    columnas=cols_c + [('margen_linea_pct', 'Margen %', 'pct')], eje='y', orden='margen_linea_pct',
                ),
            },
        ],
        ficha_filas=ficha,
    )


def construir_dashboard_devoluciones(df_dev, df_mensual, actualizado):
    """Construye el HTML de KPIs de Devoluciones (D1: Tasa de Devolución Monetaria + D2: Monto por categoría)."""
    venta_bruta_tot = float(df_mensual['venta_bruta'].sum())
    monto_dev_tot = float(df_dev['monto_devuelto'].sum())
    tasa_global = (100.0 * monto_dev_tot / venta_bruta_tot) if venta_bruta_tot > 0 else 0.0
    brecha_d1 = tasa_global - UMBRAL_DEVOLUCION_PCT
    total_meses = len(df_mensual)
    meses_alerta = int((df_mensual['tasa_devolucion_pct'] > UMBRAL_DEVOLUCION_PCT).sum())
    peak_d1 = df_mensual.loc[df_mensual['tasa_devolucion_pct'].idxmax()]
    min_d1 = df_mensual.loc[df_mensual['tasa_devolucion_pct'].idxmin()]
    n_dev = len(df_dev)
    unidades = int(df_dev['cantidad_devuelta'].sum())
    ticket_prom = monto_dev_tot / n_dev if n_dev else 0.0

    # Agregaciones trimestral y anual para botones de drill-down temporal en D1
    trimestral = (
        df_mensual.groupby(['anio', 'trimestre', 'trimestre_etiqueta'], as_index=False)
        .agg(venta_bruta=('venta_bruta', 'sum'), monto_devuelto=('monto_devuelto', 'sum'),
             devoluciones=('devoluciones', 'sum'))
        .sort_values(['anio', 'trimestre'])
    )
    trimestral['tasa_devolucion_pct'] = (
        100.0 * trimestral['monto_devuelto'] / trimestral['venta_bruta']
    ).where(trimestral['venta_bruta'] > 0, 0).round(2)

    anual = (
        df_mensual.groupby('anio', as_index=False)
        .agg(venta_bruta=('venta_bruta', 'sum'), monto_devuelto=('monto_devuelto', 'sum'),
             devoluciones=('devoluciones', 'sum'))
        .sort_values('anio')
    )
    anual['anio_txt'] = anual['anio'].astype(int).astype(str)
    anual['tasa_devolucion_pct'] = (
        100.0 * anual['monto_devuelto'] / anual['venta_bruta']
    ).where(anual['venta_bruta'] > 0, 0).round(2)

    por_cat = (
        df_dev.groupby('categoria', as_index=False)
        .agg(monto=('monto_devuelto', 'sum'), devoluciones=('id_transaccion', 'count'),
             unidades=('cantidad_devuelta', 'sum'))
        .sort_values('monto', ascending=True)
    )
    por_cat['participacion_pct'] = (100.0 * por_cat['monto'] / monto_dev_tot).round(1) if monto_dev_tot else 0.0
    lider_cat = por_cat.iloc[-1] if not por_cat.empty else None

    por_prod = (
        df_dev.groupby(['nombre_producto', 'categoria'], as_index=False)
        .agg(monto=('monto_devuelto', 'sum'), devoluciones=('id_transaccion', 'count'))
        .sort_values('monto', ascending=False)
    )
    top_prod = por_prod.iloc[0] if not por_prod.empty else None

    # --- Gráfico D1: Tasa de devolución monetaria con drill-down (Mes / Trimestre / Año) ---
    colores_d1_m = [COLOR_ALERTA if t > UMBRAL_DEVOLUCION_PCT else COLOR_AZUL for t in df_mensual['tasa_devolucion_pct']]
    colores_d1_q = [COLOR_ALERTA if t > UMBRAL_DEVOLUCION_PCT else COLOR_AZUL for t in trimestral['tasa_devolucion_pct']]
    colores_d1_a = [COLOR_ALERTA if t > UMBRAL_DEVOLUCION_PCT else COLOR_AZUL for t in anual['tasa_devolucion_pct']]
    mostrar_txt_m_d = total_meses <= 18
    fig_d1 = go.Figure()
    fig_d1.add_trace(go.Bar(
        x=df_mensual['mes_etiqueta'],
        y=df_mensual['tasa_devolucion_pct'],
        marker_color=colores_d1_m,
        text=[f"{t:.1f}%" for t in df_mensual['tasa_devolucion_pct']] if mostrar_txt_m_d else None,
        textposition='outside',
        customdata=df_mensual[['monto_devuelto', 'venta_bruta', 'devoluciones']].values,
        hovertemplate=(
            '%{x}<br>Tasa de devolución: %{y:.2f}%<br>'
            'Monto devuelto: $%{customdata[0]:,.0f}<br>'
            'Venta bruta: $%{customdata[1]:,.0f}<br>'
            'Devoluciones: %{customdata[2]}<extra></extra>'
        ),
        visible=True,
    ))
    fig_d1.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['tasa_devolucion_pct'],
        marker_color=colores_d1_q,
        text=[f"{t:.1f}%" for t in trimestral['tasa_devolucion_pct']],
        textposition='outside',
        customdata=trimestral[['monto_devuelto', 'venta_bruta', 'devoluciones']].values,
        hovertemplate=(
            '%{x}<br>Tasa Trimestral: %{y:.2f}%<br>'
            'Monto devuelto: $%{customdata[0]:,.0f}<br>'
            'Devoluciones: %{customdata[2]}<extra></extra>'
        ),
        visible=False,
    ))
    fig_d1.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['tasa_devolucion_pct'],
        marker_color=colores_d1_a,
        text=[f"{t:.1f}%" for t in anual['tasa_devolucion_pct']],
        textposition='outside',
        customdata=anual[['monto_devuelto', 'venta_bruta', 'devoluciones']].values,
        hovertemplate=(
            'Año %{x}<br>Tasa Anual: %{y:.2f}%<br>'
            'Monto devuelto: $%{customdata[0]:,.0f}<br>'
            'Devoluciones: %{customdata[2]}<extra></extra>'
        ),
        visible=False,
    ))
    fig_d1.add_hline(
        y=UMBRAL_DEVOLUCION_PCT,
        line_dash='dash',
        line_color=COLOR_META,
        annotation_text=f"Umbral máximo: {UMBRAL_DEVOLUCION_PCT:.0f}%",
        annotation_position="top right",
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )
    fig_d1.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(),
        yaxis=dict(title='Monto devuelto / venta bruta (%)', ticksuffix='%', gridcolor='#E2E8F0',
                   range=[0, max(df_mensual['tasa_devolucion_pct'].max() * 1.25, UMBRAL_DEVOLUCION_PCT * 1.4)]),
        xaxis=dict(title='Mes de la venta original', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    verbo_d1 = "superó" if meses_alerta == 1 else "superaron"
    if brecha_d1 > 0:
        titulo_d1 = (
            f"Las devoluciones sumaron {_fmt_millones(monto_dev_tot)} ({tasa_global:.1f}% de la venta bruta, "
            f"+{brecha_d1:.1f} pts sobre el umbral): {meses_alerta} de {total_meses} meses {verbo_d1} el {UMBRAL_DEVOLUCION_PCT:.0f}%"
        )
    else:
        titulo_d1 = (
            f"Las devoluciones sumaron {_fmt_millones(monto_dev_tot)} ({tasa_global:.1f}% de la venta bruta, bajo el umbral): "
            f"{meses_alerta} de {total_meses} meses {verbo_d1} el {UMBRAL_DEVOLUCION_PCT:.0f}%"
        )
    sub_d1 = (
        f"El peak se registró en {peak_d1['mes_etiqueta']} ({peak_d1['tasa_devolucion_pct']:.1f}%, "
        f"{_fmt_millones(peak_d1['monto_devuelto'])}) y el mejor mes fue {min_d1['mes_etiqueta']} "
        f"({min_d1['tasa_devolucion_pct']:.1f}%)."
    )

    # --- Gráfico D2: Monto devuelto por categoría (SCD Tipo 1) ---
    colores_d2 = [COLOR_ALERTA if c == 'Sin Categoría' else COLOR_AZUL for c in por_cat['categoria']]
    if lider_cat is not None:
        colores_d2[-1] = COLOR_ALERTA if lider_cat['participacion_pct'] >= 40 else colores_d2[-1]
    fig_d2 = go.Figure()
    fig_d2.add_trace(go.Bar(
        x=por_cat['monto'],
        y=por_cat['categoria'],
        orientation='h',
        marker_color=colores_d2,
        text=[f"{_fmt_millones(m)} · {p:.0f}%" for m, p in zip(por_cat['monto'], por_cat['participacion_pct'])],
        textposition='outside',
        customdata=por_cat[['devoluciones', 'unidades']].values,
        hovertemplate=(
            '<b>%{y}</b><br>Monto devuelto: $%{x:,.0f}<br>'
            'Devoluciones: %{customdata[0]}<br>Unidades: %{customdata[1]}<extra></extra>'
        ),
    ))
    fig_d2.update_layout(
        height=max(260, 70 * len(por_cat) + 80),
        margin=dict(l=20, r=60, t=25, b=20),
        plot_bgcolor='#FFFFFF',
        xaxis=dict(title='Monto devuelto (CLP)', tickprefix='$', gridcolor='#E2E8F0', rangemode='tozero',
                   range=[0, (por_cat['monto'].max() * 1.35) if not por_cat.empty else 1]),
        yaxis=dict(title=''),
        showlegend=False,
    )

    if lider_cat is not None:
        titulo_d2 = (
            f"{lider_cat['categoria']} concentra el {lider_cat['participacion_pct']:.0f}% del monto devuelto "
            f"({_fmt_millones(lider_cat['monto'])} en {int(lider_cat['devoluciones'])} devoluciones)"
        )
    else:
        titulo_d2 = "No hay devoluciones registradas en Gold"
    sin_cat = por_cat[por_cat['categoria'] == 'Sin Categoría']
    sub_d2 = (
        f"El producto más devuelto en monto es {top_prod['nombre_producto']} ({_fmt_millones(top_prod['monto'])}). "
        if top_prod is not None else ""
    )
    sub_d2 += (
        f"Hay {_fmt_millones(sin_cat['monto'].iloc[0])} en productos sin categoría: corregirlos en el catálogo "
        f"los reasigna aquí automáticamente (SCD Tipo 1)."
        if not sin_cat.empty else
        "Todas las devoluciones tienen categoría; la categoría se toma de dim_producto (SCD Tipo 1, valor vigente)."
    )

    ok_d1 = tasa_global <= UMBRAL_DEVOLUCION_PCT
    ok_meses = meses_alerta == 0

    tarjetas = (
        _tarjeta(
            "KPI 1 · Tasa de Devolución Monetaria",
            f"{tasa_global:.2f}%",
            ok_d1,
            f"✔ En meta (≤ {UMBRAL_DEVOLUCION_PCT:.0f}%)"
            if ok_d1 else f"▲ Alerta (+{brecha_d1:.1f} pts sobre {UMBRAL_DEVOLUCION_PCT:.0f}%)",
            f"{_fmt_clp(monto_dev_tot)} devueltos sobre {_fmt_clp(venta_bruta_tot)} de venta bruta",
        )
        + _tarjeta(
            "KPI 2 · Meses sobre el umbral",
            f"{meses_alerta} de {total_meses}",
            ok_meses,
            "✔ Ningún mes en alerta" if ok_meses else f"▲ Peak en {peak_d1['mes_etiqueta']} ({peak_d1['tasa_devolucion_pct']:.1f}%)",
            f"Umbral mensual: {UMBRAL_DEVOLUCION_PCT:.0f}% del monto vendido",
        )
        + _tarjeta(
            "Contexto · Volumen devuelto",
            f"{n_dev} devoluciones",
            True,
            f"{unidades} unidades",
            f"Ticket promedio devuelto: {_fmt_clp(ticket_prom)}",
        )
    )

    # --- Datos de detalle para drill down por clic ---
    det_d = df_dev.copy()
    det_d['anio_txt'] = det_d['anio'].astype(int).astype(str)
    det_d['fecha'] = det_d['fecha'].astype(str).str[:10]
    det_d['version_cliente'] = det_d['es_cliente_vigente'].map({1: 'Vigente', 0: 'Histórica'})
    cols_d = [('id_transaccion', 'Transacción', 'txt'), ('fecha', 'Fecha venta', 'txt'),
              ('nombre_producto', 'Producto', 'txt'), ('categoria', 'Categoría', 'txt'),
              ('canal_venta', 'Canal', 'txt'), ('nombre_sucursal', 'Sucursal', 'txt'),
              ('id_cliente_origen', 'Cliente', 'txt'), ('version_cliente', 'Versión cliente (SCD2)', 'txt'),
              ('cantidad_devuelta', 'Unid.', 'int'), ('monto_devuelto', 'Monto devuelto', 'clp')]

    niveles_d1_mes = [('mes_etiqueta', 'Mes'), ('categoria', 'Categoría'), ('nombre_producto', 'Producto')]

    ficha = [
        {
            'kpi': 'Tasa de Devolución Monetaria',
            'formula': 'SUM(monto_devuelto) / SUM(fact_ventas.monto_total) × 100',
            'fuente': 'vw_dashboard_devoluciones_mensual (fact_devoluciones + fact_ventas)',
            'umbral': f'Meta ≤ {UMBRAL_DEVOLUCION_PCT:.0f}% mensual (alerta > {UMBRAL_DEVOLUCION_PCT:.0f}%)',
            'dueno': 'Operaciones / Postventa · revisión mensual',
        },
        {
            'kpi': 'Monto Devuelto por Categoría',
            'formula': 'SUM(monto_devuelto) agrupado por dim_producto.categoria (valor vigente, SCD1)',
            'fuente': 'vw_dashboard_devoluciones (fact_devoluciones + dim_producto)',
            'umbral': 'Alerta si una categoría concentra ≥ 40% o hay montos "Sin Categoría"',
            'dueno': 'Gerencia Comercial / Category Manager · revisión mensual',
        },
    ]

    periodo_txt = _rango_anios_txt(anual['anio'])
    q_al_d1 = int((trimestral['tasa_devolucion_pct'] > UMBRAL_DEVOLUCION_PCT).sum())
    a_al_d1 = int((anual['tasa_devolucion_pct'] > UMBRAL_DEVOLUCION_PCT).sum())
    pk_qd1, mn_qd1 = trimestral.loc[trimestral['tasa_devolucion_pct'].idxmax()], trimestral.loc[trimestral['tasa_devolucion_pct'].idxmin()]
    pk_ad1, mn_ad1 = anual.loc[anual['tasa_devolucion_pct'].idxmax()], anual.loc[anual['tasa_devolucion_pct'].idxmin()]

    return _armar_html(
        titulo="DataRetail 360 · Dashboard KPI de Devoluciones (Vista Mensual)",
        subtitulo=f"Seguimiento mensual de la Tasa de Devolución y su concentración por categoría ({periodo_txt}) desde Capa Gold.",
        header_vistas=[
            {'titulo': 'DataRetail 360 · Dashboard KPI de Devoluciones (Vista Mensual)',
             'subtitulo': f'Evolución mensual de la Tasa de Devolución Monetaria y concentración por categoría ({periodo_txt} · {total_meses} meses).'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Devoluciones (Vista Trimestral)',
             'subtitulo': f'Evolución trimestral de la Tasa de Devolución Monetaria y concentración por categoría ({periodo_txt} · {len(trimestral)} trimestres).'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Devoluciones (Vista Anual)',
             'subtitulo': f'Comparativa anual de la Tasa de Devolución Monetaria y concentración por categoría ({periodo_txt}).'},
        ],
        header_mixto={
            'titulo': 'DataRetail 360 · Dashboard KPI de Devoluciones',
            'subtitulo': f'Seguimiento de devoluciones ({periodo_txt}).',
        },
        fuente="dataretail360_gold.db → vw_dashboard_devoluciones & vw_dashboard_devoluciones_mensual",
        actualizado=actualizado,
        tarjetas_html=tarjetas,
        bloques_graficos=[
            {
                'titulo': titulo_d1, 'subtitulo': sub_d1, 'fig': fig_d1,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_d1, 'subtitulo': sub_d1},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"Devoluciones trimestrales: {_fmt_millones(monto_dev_tot)} ({tasa_global:.1f}% global) · "
                         f"{q_al_d1} de {len(trimestral)} trimestres sobre {UMBRAL_DEVOLUCION_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Peak trimestral en {pk_qd1['trimestre_etiqueta']} ({pk_qd1['tasa_devolucion_pct']:.1f}%) "
                         f"y menor tasa en {mn_qd1['trimestre_etiqueta']} ({mn_qd1['tasa_devolucion_pct']:.1f}%)."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"Devoluciones anuales: {_fmt_millones(monto_dev_tot)} ({tasa_global:.1f}% global) · "
                         f"{a_al_d1} de {len(anual)} año(s) sobre {UMBRAL_DEVOLUCION_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Mayor tasa anual en {pk_ad1['anio_txt']} ({pk_ad1['tasa_devolucion_pct']:.2f}%) "
                         f"y mejor año en {mn_ad1['anio_txt']} ({mn_ad1['tasa_devolucion_pct']:.2f}%)."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_d,
                    niveles=niveles_d1_mes,
                    niveles_por_traza=[
                        niveles_d1_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_d1_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_d1_mes,
                    ],
                    medida={'agg': 'sum', 'campo': 'monto_devuelto', 'etiqueta': 'Monto devuelto', 'tipo': 'clp'},
                    columnas=cols_d, orden='monto_devuelto',
                ),
            },
            {
                'titulo': titulo_d2, 'subtitulo': sub_d2, 'fig': fig_d2,
                'drill': _drill(
                    det_d,
                    niveles=[('categoria', 'Categoría'), ('nombre_producto', 'Producto'), ('canal_venta', 'Canal')],
                    medida={'agg': 'sum', 'campo': 'monto_devuelto', 'etiqueta': 'Monto devuelto', 'tipo': 'clp'},
                    columnas=cols_d, eje='y', orden='monto_devuelto',
                ),
            },
        ],
        ficha_filas=ficha,
    )


def _tabla_html(df, columnas, formatos=None):
    """Tabla HTML simple (valores escapados). columnas: lista de (columna, encabezado)."""
    formatos = formatos or {}
    if df.empty:
        return "<p class='vacio'>Sin registros.</p>"
    cab = "".join(f"<th>{html.escape(h)}</th>" for _, h in columnas)
    filas = []
    for _, r in df.iterrows():
        celdas = []
        for col, _ in columnas:
            v = r[col]
            if col in formatos:
                celdas.append(f"<td>{formatos[col](v)}</td>")
            else:
                celdas.append(f"<td>{'—' if pd.isna(v) else html.escape(str(v))}</td>")
        filas.append("<tr>" + "".join(celdas) + "</tr>")
    return f"<table><thead><tr>{cab}</tr></thead><tbody>{''.join(filas)}</tbody></table>"


def construir_dashboard_scd(df_resumen, df_historial, df_productos, df_bodegas, actualizado, df_detalle=None):
    """Construye el HTML de Control de Dimensiones SCD (Tipo 1 y Tipo 2)."""
    res = df_resumen.set_index('dimension')
    hist_cli = int(res.loc['dim_cliente', 'entidades_con_historial'])
    hist_prov = int(res.loc['dim_proveedor', 'entidades_con_historial'])
    vers_hist = int(res['versiones_historicas'].sum())

    # --- Gráfico S1: versiones vigentes vs históricas por dimensión ---
    orden = df_resumen.iloc[::-1]
    etiquetas = [f"{d} ({t})" for d, t in zip(orden['dimension'], orden['tipo_scd'])]
    fig_s1 = go.Figure()
    fig_s1.add_trace(go.Bar(
        y=etiquetas, x=orden['versiones_vigentes'], orientation='h', name='Vigentes',
        marker_color=COLOR_AZUL, text=orden['versiones_vigentes'], textposition='inside',
        hovertemplate='%{y}<br>Vigentes: %{x}<extra></extra>',
    ))
    fig_s1.add_trace(go.Bar(
        y=etiquetas, x=orden['versiones_historicas'], orientation='h', name='Históricas (cerradas)',
        marker_color=COLOR_ALERTA,
        text=[str(v) if v else '' for v in orden['versiones_historicas']], textposition='outside',
        hovertemplate='%{y}<br>Históricas: %{x}<extra></extra>',
    ))
    fig_s1.update_layout(
        barmode='stack',
        height=300,
        margin=dict(l=20, r=40, t=25, b=20),
        plot_bgcolor='#FFFFFF',
        xaxis=dict(title='Filas en la dimensión', gridcolor='#E2E8F0', rangemode='tozero'),
        legend=dict(orientation='h', y=1.12, x=0),
    )

    if vers_hist > 0:
        titulo_s1 = (
            f"SCD Tipo 2 conserva {vers_hist} versión(es) histórica(s): {hist_cli} cliente(s) y "
            f"{hist_prov} proveedor(es) cambiaron sus atributos sin perder su historia"
        )
    else:
        titulo_s1 = (
            "Aún no hay cambios versionados: todas las filas de las dimensiones SCD Tipo 2 están vigentes"
        )
    sub_s1 = (
        "Tipo 2 (dim_cliente, dim_proveedor) cierra la versión anterior (es_actual = 0, fecha_fin) y crea una nueva; "
        "Tipo 1 (dim_producto, dim_bodega) sobrescribe el valor y mantiene una sola fila por llave."
    )

    def _tag(v):
        return "<span class='tag vigente'>Vigente</span>" if int(v) == 1 else "<span class='tag historica'>Histórica</span>"

    tabla_hist = _tabla_html(
        df_historial,
        [('dimension', 'Dimensión'), ('id_origen', 'ID origen'), ('sk', 'SK'), ('descripcion', 'Nombre'),
         ('atributos', 'Atributos de la versión'), ('fecha_inicio', 'Desde'), ('fecha_fin', 'Hasta'),
         ('es_actual', 'Estado'), ('hechos_asociados', 'Ventas / compras'),
         ('devoluciones_asociadas', 'Devoluciones')],
        formatos={'es_actual': _tag},
    )
    tabla_prod = _tabla_html(
        df_productos,
        [('sk_producto', 'SK'), ('sku_homologado', 'SKU'), ('nombre_producto', 'Producto'),
         ('categoria', 'Categoría'), ('precio_unitario', 'Precio catálogo')],
        formatos={'precio_unitario': _fmt_clp},
    )
    tabla_bod = _tabla_html(
        df_bodegas,
        [('sk_bodega', 'SK'), ('id_bodega_origen', 'ID'), ('nombre_bodega', 'Bodega'), ('region', 'Región'),
         ('tipo_bodega', 'Tipo'), ('capacidad_unidades', 'Capacidad'), ('responsable', 'Responsable')],
    )
    extra = (
        "<section class='tabla-card'><h2 class='story-title'>Historial SCD Tipo 2: versiones por entidad</h2>"
        "<p class='story-sub'>Solo entidades con más de una versión. La columna de hechos muestra cuántas ventas/compras "
        "quedaron ligadas a cada versión: las antiguas conservan la SK histórica y las nuevas usan la vigente.</p>"
        f"{tabla_hist}</section>"
        "<section class='tabla-card'><h2 class='story-title'>SCD Tipo 1: catálogo de productos vigente (dim_producto)</h2>"
        "<p class='story-sub'>Una fila por SKU; un cambio de precio o categoría sobrescribe el valor y se refleja en "
        "todos los dashboards (por ejemplo, devoluciones por categoría).</p>"
        f"{tabla_prod}</section>"
        "<section class='tabla-card'><h2 class='story-title'>SCD Tipo 1: bodegas vigentes (dim_bodega)</h2>"
        f"<p class='story-sub'>Una fila por bodega, sin historial.</p>{tabla_bod}</section>"
    )

    tarjetas = (
        _tarjeta(
            "Clientes con historial (SCD2)",
            f"{hist_cli}",
            True,
            f"{int(res.loc['dim_cliente', 'versiones_vigentes'])} vigentes",
            f"{int(res.loc['dim_cliente', 'versiones_historicas'])} versiones históricas en dim_cliente",
        )
        + _tarjeta(
            "Proveedores con historial (SCD2)",
            f"{hist_prov}",
            True,
            f"{int(res.loc['dim_proveedor', 'versiones_vigentes'])} vigentes",
            f"{int(res.loc['dim_proveedor', 'versiones_historicas'])} versiones históricas en dim_proveedor",
        )
        + _tarjeta(
            "Productos y bodegas (SCD1)",
            f"{int(res.loc['dim_producto', 'filas'])} · {int(res.loc['dim_bodega', 'filas'])}",
            True,
            "1 fila por llave (sobrescritura)",
            "dim_producto · dim_bodega",
        )
    )

    ficha = [
        {
            'kpi': 'Entidades con historial (SCD2)',
            'formula': 'COUNT(id_origen) con COUNT(versiones) > 1',
            'fuente': 'vw_dashboard_scd_resumen (dim_cliente, dim_proveedor)',
            'umbral': 'Control: cada cambio de atributo debe crear 1 versión nueva y cerrar la anterior',
            'dueno': 'Equipo de Datos · cada ejecución del ETL',
        },
        {
            'kpi': 'Trazabilidad de hechos por versión',
            'formula': 'COUNT(fact_*) por sk de cada versión',
            'fuente': 'vw_dashboard_scd_historial',
            'umbral': 'Hechos antiguos en la versión histórica; hechos nuevos en la vigente',
            'dueno': 'Equipo de Datos · cada ejecución del ETL',
        },
    ]

    return _armar_html(
        titulo="DataRetail 360 · Control de Dimensiones SCD (Tipo 1 y Tipo 2)",
        subtitulo="Muestra cómo los cambios en los datos de origen quedan versionados (Tipo 2) o sobrescritos (Tipo 1) en Capa Gold.",
        fuente="dataretail360_gold.db → vw_dashboard_scd_resumen & vw_dashboard_scd_historial",
        actualizado=actualizado,
        tarjetas_html=tarjetas,
        bloques_graficos=[{'titulo': titulo_s1, 'subtitulo': sub_s1, 'fig': fig_s1, 'drill': None if df_detalle is None else _drill(
            df_detalle,
            niveles=[('dimension_etiqueta', 'Dimensión'), ('estado', 'Estado'), ('id_origen', 'ID origen')],
            medida={'agg': 'count', 'etiqueta': 'Filas', 'tipo': 'int'},
            columnas=[('id_origen', 'ID origen', 'txt'), ('sk', 'SK', 'int'), ('descripcion', 'Nombre', 'txt'),
                      ('atributos', 'Atributos', 'txt'), ('fecha_inicio', 'Desde', 'txt'),
                      ('fecha_fin', 'Hasta', 'txt'), ('estado', 'Estado', 'txt'),
                      ('hechos_asociados', 'Hechos asociados', 'int')],
            eje='y')}],
        ficha_filas=ficha,
        secciones_extra_html=extra,
    )


def construir_dashboard_inventario(df_inv, df_mensual, df_cobertura, actualizado):
    """Construye el HTML de KPIs de Inventario (Snapshot Periódico, respetando semi-aditividad)."""
    ultimo = df_mensual.iloc[-1]
    ultimo_corte_txt = str(ultimo['fecha_corte'])[:10]
    inv_actual = df_inv[df_inv['es_ultimo_corte'] == 1].copy()

    tasa_actual = float(ultimo['tasa_riesgo_pct'])
    brecha_i1 = tasa_actual - UMBRAL_RIESGO_STOCK_PCT
    en_riesgo_act = int(ultimo['en_riesgo'])
    en_quiebre_act = int(ultimo['en_quiebre'])
    en_critico_act = int(ultimo['en_critico'])
    total_act = int(ultimo['total_registros'])
    meses_alerta = int((df_mensual['tasa_riesgo_pct'] > UMBRAL_RIESGO_STOCK_PCT).sum())
    total_meses = len(df_mensual)
    peak_i1 = df_mensual.loc[df_mensual['tasa_riesgo_pct'].idxmax()]
    min_i1 = df_mensual.loc[df_mensual['tasa_riesgo_pct'].idxmin()]

    unidades_reponer_act = int(ultimo['unidades_a_reponer_corte'])
    valor_inv_act = float(ultimo['valor_inventario_corte'])
    stock_tot_act = int(ultimo['stock_total_corte'])

    # Agregaciones trimestral y anual de tasa de riesgo (tasa sobre cortes, nunca suma de stock)
    trimestral = (
        df_mensual.groupby(['anio', 'trimestre', 'trimestre_etiqueta'], as_index=False)
        .agg(en_riesgo=('en_riesgo', 'sum'), total_registros=('total_registros', 'sum'),
             en_quiebre=('en_quiebre', 'sum'))
        .sort_values(['anio', 'trimestre'])
    )
    trimestral['tasa_riesgo_pct'] = (100.0 * trimestral['en_riesgo'] / trimestral['total_registros']).round(1)

    anual = (
        df_mensual.groupby('anio', as_index=False)
        .agg(en_riesgo=('en_riesgo', 'sum'), total_registros=('total_registros', 'sum'),
             en_quiebre=('en_quiebre', 'sum'))
        .sort_values('anio')
    )
    anual['anio_txt'] = anual['anio'].astype(int).astype(str)
    anual['tasa_riesgo_pct'] = (100.0 * anual['en_riesgo'] / anual['total_registros']).round(1)

    # --- Gráfico I1: Tasa de riesgo / quiebre de stock con drill-down (Mes / Trimestre / Año) ---
    colores_i1_m = [COLOR_ALERTA if t > UMBRAL_RIESGO_STOCK_PCT else COLOR_AZUL for t in df_mensual['tasa_riesgo_pct']]
    colores_i1_q = [COLOR_ALERTA if t > UMBRAL_RIESGO_STOCK_PCT else COLOR_AZUL for t in trimestral['tasa_riesgo_pct']]
    colores_i1_a = [COLOR_ALERTA if t > UMBRAL_RIESGO_STOCK_PCT else COLOR_AZUL for t in anual['tasa_riesgo_pct']]
    mostrar_txt_m_i = total_meses <= 18
    fig_i1 = go.Figure()
    fig_i1.add_trace(go.Scatter(
        x=df_mensual['mes_etiqueta'],
        y=df_mensual['tasa_riesgo_pct'],
        mode='lines+markers+text' if mostrar_txt_m_i else 'lines+markers',
        text=[f"{t:.1f}%" for t in df_mensual['tasa_riesgo_pct']] if mostrar_txt_m_i else None,
        textposition='top center',
        line=dict(color=COLOR_AZUL, width=2.5),
        marker=dict(size=8 if not mostrar_txt_m_i else 10, color=colores_i1_m, line=dict(color='#FFFFFF', width=1.2)),
        customdata=df_mensual[['en_riesgo', 'en_quiebre', 'unidades_a_reponer_corte']].values,
        hovertemplate=(
            '%{x}<br>Riesgo/Quiebre: %{y:.1f}%<br>'
            'SKU-bodega en alerta: %{customdata[0]} (%{customdata[1]} en quiebre)<br>'
            'Unidades a reponer: %{customdata[2]}<extra></extra>'
        ),
        visible=True,
    ))
    fig_i1.add_trace(go.Bar(
        x=trimestral['trimestre_etiqueta'],
        y=trimestral['tasa_riesgo_pct'],
        marker_color=colores_i1_q,
        text=[f"{t:.1f}%" for t in trimestral['tasa_riesgo_pct']],
        textposition='outside',
        hovertemplate='%{x}<br>Riesgo/Quiebre Trimestral: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_i1.add_trace(go.Bar(
        x=anual['anio_txt'],
        y=anual['tasa_riesgo_pct'],
        marker_color=colores_i1_a,
        text=[f"{t:.1f}%" for t in anual['tasa_riesgo_pct']],
        textposition='outside',
        hovertemplate='Año %{x}<br>Riesgo/Quiebre Anual: %{y:.1f}%<extra></extra>',
        visible=False,
    ))
    fig_i1.add_hline(
        y=UMBRAL_RIESGO_STOCK_PCT,
        line_dash='dash',
        line_color=COLOR_META,
        annotation_text=f"Umbral máximo: {UMBRAL_RIESGO_STOCK_PCT:.0f}%",
        annotation_position="top right",
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )
    fig_i1.update_layout(
        height=440,
        margin=dict(l=20, r=20, t=55, b=95),
        plot_bgcolor='#FFFFFF',
        updatemenus=_menu_drilldown_tiempo(),
        yaxis=dict(title='SKU-bodega en riesgo / quiebre (%)', ticksuffix='%', gridcolor='#E2E8F0',
                   range=[0, max(df_mensual['tasa_riesgo_pct'].max() * 1.25, UMBRAL_RIESGO_STOCK_PCT * 1.4)]),
        xaxis=dict(title='Mes del corte', type='category', tickangle=-45, automargin=True),
        showlegend=False,
    )

    verbo_i1 = "superó" if meses_alerta == 1 else "superaron"
    if brecha_i1 > 0:
        titulo_i1 = (
            f"Al cierre de {ultimo_corte_txt}, el {tasa_actual:.1f}% del inventario está en riesgo o quiebre "
            f"(+{brecha_i1:.1f} pts sobre el umbral): {meses_alerta} de {total_meses} meses {verbo_i1} el {UMBRAL_RIESGO_STOCK_PCT:.0f}%"
        )
    else:
        titulo_i1 = (
            f"Al cierre de {ultimo_corte_txt}, el riesgo de quiebre se mantuvo en {tasa_actual:.1f}% "
            f"(bajo el umbral de {UMBRAL_RIESGO_STOCK_PCT:.0f}%): {meses_alerta} de {total_meses} meses en alerta"
        )
    sub_i1 = (
        f"El peak de presión ocurrió en {peak_i1['mes_etiqueta']} ({peak_i1['tasa_riesgo_pct']:.1f}%) "
        f"y el corte más holgado en {min_i1['mes_etiqueta']} ({min_i1['tasa_riesgo_pct']:.1f}%)."
    )

    # --- Gráfico I2: Plan de reabastecimiento del último corte (Bodega / Categoría, semi-aditivo) ---
    por_bod = (
        inv_actual.groupby(['nombre_bodega', 'region_bodega', 'responsable_bodega'], as_index=False)
        .agg(
            unidades_a_reponer=('unidades_a_reponer', 'sum'),
            en_riesgo=('requiere_reposicion', 'sum'),
            stock_disponible=('stock_disponible', 'sum'),
            valor_inventario=('valor_inventario', 'sum'),
        )
        .sort_values('unidades_a_reponer', ascending=True)
    )
    por_cat = (
        inv_actual.groupby('categoria', as_index=False)
        .agg(
            unidades_a_reponer=('unidades_a_reponer', 'sum'),
            en_riesgo=('requiere_reposicion', 'sum'),
            stock_disponible=('stock_disponible', 'sum'),
            valor_inventario=('valor_inventario', 'sum'),
        )
        .sort_values('unidades_a_reponer', ascending=True)
    )
    lider_bod = por_bod.iloc[-1]

    fig_i2 = go.Figure()
    fig_i2.add_trace(go.Bar(
        x=por_bod['unidades_a_reponer'],
        y=por_bod['nombre_bodega'],
        orientation='h',
        marker_color=[COLOR_ALERTA if u >= por_bod['unidades_a_reponer'].max() * 0.75 and u > 0 else COLOR_AZUL
                      for u in por_bod['unidades_a_reponer']],
        text=[f"{int(u)} unid. ({int(r)} SKU en alerta)" for u, r in zip(por_bod['unidades_a_reponer'], por_bod['en_riesgo'])],
        textposition='outside',
        customdata=por_bod[['region_bodega', 'responsable_bodega', 'stock_disponible', 'valor_inventario']].values,
        hovertemplate=(
            '<b>%{y}</b> (%{customdata[0]})<br>'
            'Responsable: %{customdata[1]}<br>'
            'Unidades a reponer: %{x}<br>'
            'Stock actual: %{customdata[2]} unid. ($%{customdata[3]:,.0f})<extra></extra>'
        ),
        visible=True,
    ))
    fig_i2.add_trace(go.Bar(
        x=por_cat['unidades_a_reponer'],
        y=por_cat['categoria'],
        orientation='h',
        marker_color=[COLOR_ALERTA if c == 'Sin Categoría' else COLOR_AZUL for c in por_cat['categoria']],
        text=[f"{int(u)} unid. ({int(r)} alertas)" for u, r in zip(por_cat['unidades_a_reponer'], por_cat['en_riesgo'])],
        textposition='outside',
        customdata=por_cat[['stock_disponible', 'valor_inventario']].values,
        hovertemplate=(
            '<b>%{y}</b><br>Unidades a reponer: %{x}<br>'
            'Stock actual: %{customdata[0]} unid. ($%{customdata[1]:,.0f})<extra></extra>'
        ),
        visible=False,
    ))
    max_i2 = max(int(por_bod['unidades_a_reponer'].max()), int(por_cat['unidades_a_reponer'].max()), 1)
    fig_i2.update_layout(
        height=390,
        margin=dict(l=20, r=70, t=55, b=20),
        plot_bgcolor='#FFFFFF',
        updatemenus=[dict(
            type="buttons",
            direction="right",
            x=0.0,
            y=1.15,
            xanchor="left",
            yanchor="top",
            bgcolor="#F1F5F9",
            bordercolor="#CBD5E1",
            font=dict(size=12, color="#0F172A"),
            buttons=[
                dict(label="Bodega", method="update", args=[{"visible": [True, False]}]),
                dict(label="Categoría", method="update", args=[{"visible": [False, True]}]),
            ],
        )],
        xaxis=dict(title='Unidades a reponer (último corte)', gridcolor='#E2E8F0', range=[0, max_i2 * 1.45]),
        yaxis=dict(title=''),
        showlegend=False,
    )

    titulo_i2 = (
        f"Se requieren {unidades_reponer_act} unidades de reposición en el corte vigente ({ultimo_corte_txt}), "
        f"lideradas por {lider_bod['nombre_bodega']}"
    )
    sub_i2 = (
        f"Hecho semi-aditivo: solo considera el último corte ({stock_tot_act} unid. valorizadas en {_fmt_millones(valor_inv_act)}). "
        f"Responsable de {lider_bod['nombre_bodega']}: {lider_bod['responsable_bodega']} (dim_bodega SCD1)."
    )

    # --- Gráfico I3: Días de Cobertura / Rotación por Producto (Cruce Ventas + Inventario) ---
    cob_ord = df_cobertura.sort_values('dias_cobertura', ascending=True)
    cob_cat = (
        df_cobertura.groupby('categoria', as_index=False)
        .agg(dias_cobertura=('dias_cobertura', 'mean'), stock_vigente=('stock_vigente', 'sum'))
        .round({'dias_cobertura': 1})
        .sort_values('dias_cobertura', ascending=True)
    )
    prods_quiebre = int((cob_ord['dias_cobertura'] < MIN_DIAS_COBERTURA).sum())
    prods_lentos = int((cob_ord['dias_cobertura'] > MAX_DIAS_COBERTURA).sum())
    cob_prom = float(cob_ord['dias_cobertura'].mean())
    mas_urgente = cob_ord.iloc[0]
    mas_lento = cob_ord.iloc[-1]

    def _color_cob(d):
        if d < MIN_DIAS_COBERTURA or d > MAX_DIAS_COBERTURA:
            return COLOR_ALERTA
        return COLOR_TEAL

    fig_i3 = go.Figure()
    fig_i3.add_trace(go.Bar(
        x=cob_ord['dias_cobertura'],
        y=cob_ord['nombre_producto'],
        orientation='h',
        marker_color=[_color_cob(d) for d in cob_ord['dias_cobertura']],
        text=[f"{d:.0f} días" for d in cob_ord['dias_cobertura']],
        textposition='outside',
        customdata=cob_ord[['categoria', 'stock_vigente', 'unidades_vendidas_netas', 'bodegas_en_riesgo']].values,
        hovertemplate=(
            '<b>%{y}</b> (%{customdata[0]})<br>'
            'Cobertura estimada: %{x:.1f} días<br>'
            'Stock vigente (5 bodegas): %{customdata[1]} unid.<br>'
            'Venta neta anual: %{customdata[2]} unid.<br>'
            'Bodegas en alerta: %{customdata[3]}<extra></extra>'
        ),
        visible=True,
    ))
    fig_i3.add_trace(go.Bar(
        x=cob_cat['dias_cobertura'],
        y=cob_cat['categoria'],
        orientation='h',
        marker_color=[_color_cob(d) for d in cob_cat['dias_cobertura']],
        text=[f"{d:.0f} días" for d in cob_cat['dias_cobertura']],
        textposition='outside',
        customdata=cob_cat[['stock_vigente']].values,
        hovertemplate='<b>%{y}</b><br>Cobertura promedio: %{x:.1f} días<br>Stock vigente: %{customdata[0]} unid.<extra></extra>',
        visible=False,
    ))
    fig_i3.add_vline(
        x=MIN_DIAS_COBERTURA,
        line_dash='dash',
        line_color=COLOR_ALERTA,
        annotation_text=f"Riesgo < {MIN_DIAS_COBERTURA:.0f}d",
        annotation_position="top right",
    )
    fig_i3.add_vline(
        x=MAX_DIAS_COBERTURA,
        line_dash='dot',
        line_color=COLOR_META,
        annotation_text=f"Baja rotación > {MAX_DIAS_COBERTURA:.0f}d",
        annotation_position="top right",
    )
    fig_i3.update_layout(
        height=460,
        margin=dict(l=20, r=50, t=55, b=20),
        plot_bgcolor='#FFFFFF',
        updatemenus=[dict(
            type="buttons",
            direction="right",
            x=0.0,
            y=1.14,
            xanchor="left",
            yanchor="top",
            bgcolor="#F1F5F9",
            bordercolor="#CBD5E1",
            font=dict(size=12, color="#0F172A"),
            buttons=[
                dict(label="Producto", method="update", args=[{"visible": [True, False]}]),
                dict(label="Categoría", method="update", args=[{"visible": [False, True]}]),
            ],
        )],
        xaxis=dict(
            title='Días de cobertura estimados (stock vigente / demanda diaria)',
            gridcolor='#E2E8F0',
            range=[0, max(float(cob_ord['dias_cobertura'].max()) * 1.18, MAX_DIAS_COBERTURA * 1.25)],
        ),
        yaxis=dict(title=''),
        showlegend=False,
    )

    titulo_i3 = (
        f"Cruce Ventas + Inventario: {prods_quiebre} producto(s) con riesgo de quiebre (< {MIN_DIAS_COBERTURA:.0f}d) "
        f"y {prods_lentos} con baja rotación (> {MAX_DIAS_COBERTURA:.0f}d)"
    )
    sub_i3 = (
        f"Mayor urgencia de compra: {mas_urgente['nombre_producto']} ({mas_urgente['dias_cobertura']:.0f} días); "
        f"menor rotación: {mas_lento['nombre_producto']} ({mas_lento['dias_cobertura']:.0f} días)."
    )

    ok_i1 = tasa_actual <= UMBRAL_RIESGO_STOCK_PCT
    ok_i2 = en_quiebre_act == 0
    ok_i3 = prods_quiebre == 0

    tarjetas = (
        _tarjeta(
            "KPI 1 · Riesgo de Stock (Último Corte)",
            f"{tasa_actual:.1f}%",
            ok_i1,
            f"✔ En meta (≤ {UMBRAL_RIESGO_STOCK_PCT:.0f}%)"
            if ok_i1 else f"▲ Alerta (+{brecha_i1:.1f} pts sobre {UMBRAL_RIESGO_STOCK_PCT:.0f}%)",
            f"{en_riesgo_act} de {total_act} SKU-bodega en alerta ({en_quiebre_act} quiebre · {en_critico_act} crítico)",
        )
        + _tarjeta(
            "KPI 2 · Reabastecimiento Urgente",
            f"{unidades_reponer_act} unid.",
            ok_i2,
            "✔ Sin quiebres totales" if ok_i2 else f"▲ {en_quiebre_act} SKU-bodega con stock 0",
            f"Stock vigente ({ultimo_corte_txt}): {stock_tot_act} unid. · {_fmt_clp(valor_inv_act)} (semi-aditivo)",
        )
        + _tarjeta(
            "KPI 3 · Cobertura Promedio",
            f"{cob_prom:.0f} días",
            ok_i3,
            "✔ Cobertura mínima cubierta" if ok_i3 else f"▲ {prods_quiebre} prod. < {MIN_DIAS_COBERTURA:.0f} días",
            f"{prods_lentos} prod. con baja rotación (> {MAX_DIAS_COBERTURA:.0f} días) · cruce fact_ventas",
        )
    )

    # --- Datos de detalle para drill down por clic ---
    det_i = df_inv.copy()
    det_i['anio_txt'] = det_i['anio'].astype(int).astype(str)
    det_i['fecha_corte'] = det_i['fecha_corte'].astype(str).str[:10]
    det_i['uno'] = 1
    det_i_act = det_i[det_i['es_ultimo_corte'] == 1].copy()

    cols_i = [
        ('fecha_corte', 'Corte', 'txt'),
        ('nombre_bodega', 'Bodega', 'txt'),
        ('responsable_bodega', 'Responsable', 'txt'),
        ('nombre_producto', 'Producto', 'txt'),
        ('categoria', 'Categoría', 'txt'),
        ('estado_stock', 'Estado', 'txt'),
        ('stock_disponible', 'Stock', 'int'),
        ('nivel_reorden', 'Reorden', 'int'),
        ('unidades_a_reponer', 'A reponer', 'int'),
        ('valor_inventario', 'Valor', 'clp'),
    ]

    niveles_i1_mes = [('mes_etiqueta', 'Mes'), ('nombre_bodega', 'Bodega'), ('categoria', 'Categoría'), ('nombre_producto', 'Producto')]
    niveles_i2_bod = [('nombre_bodega', 'Bodega'), ('categoria', 'Categoría'), ('nombre_producto', 'Producto')]
    niveles_i2_cat = [('categoria', 'Categoría'), ('nombre_bodega', 'Bodega'), ('nombre_producto', 'Producto')]
    niveles_i3_prod = [('nombre_producto', 'Producto'), ('nombre_bodega', 'Bodega')]
    niveles_i3_cat = [('categoria', 'Categoría'), ('nombre_producto', 'Producto'), ('nombre_bodega', 'Bodega')]

    ficha = [
        {
            'kpi': 'Tasa de Riesgo / Quiebre de Stock (%)',
            'formula': 'COUNT(dim_estado_stock.requiere_reposicion = 1) / COUNT(*) × 100 por corte mensual',
            'fuente': 'vw_dashboard_inventario_mensual (fact_inventario + dim_estado_stock)',
            'umbral': f'Meta ≤ {UMBRAL_RIESGO_STOCK_PCT:.0f}% (alerta > {UMBRAL_RIESGO_STOCK_PCT:.0f}%)',
            'dueno': 'Operaciones / Planificación de Inventario · revisión mensual',
        },
        {
            'kpi': 'Unidades a Reponer y Stock Valorizado (Último Corte)',
            'formula': 'SUM(unidades_a_reponer) y SUM(valor_inventario) en MAX(sk_tiempo) (hecho semi-aditivo)',
            'fuente': 'vw_dashboard_inventario (fact_inventario + dim_bodega + dim_producto)',
            'umbral': '0 SKU-bodega en estado QUIEBRE; reabastecer todo estado CRITICO/QUIEBRE',
            'dueno': 'Jefatura de Bodegas y Abastecimiento',
        },
        {
            'kpi': 'Días de Cobertura / Rotación de Inventario',
            'formula': 'stock_vigente / (unidades_vendidas_netas / 365) (cruce conformado por dim_producto)',
            'fuente': 'vw_dashboard_cobertura_producto (fact_inventario + fact_ventas)',
            'umbral': f'Rango saludable: {MIN_DIAS_COBERTURA:.0f} a {MAX_DIAS_COBERTURA:.0f} días',
            'dueno': 'Operaciones / Gerencia Comercial',
        },
    ]

    periodo_txt = _rango_anios_txt(anual['anio'])
    q_al_i1 = int((trimestral['tasa_riesgo_pct'] > UMBRAL_RIESGO_STOCK_PCT).sum())
    a_al_i1 = int((anual['tasa_riesgo_pct'] > UMBRAL_RIESGO_STOCK_PCT).sum())
    pk_qi1, mn_qi1 = trimestral.loc[trimestral['tasa_riesgo_pct'].idxmax()], trimestral.loc[trimestral['tasa_riesgo_pct'].idxmin()]
    pk_ai1, mn_ai1 = anual.loc[anual['tasa_riesgo_pct'].idxmax()], anual.loc[anual['tasa_riesgo_pct'].idxmin()]
    lider_cat_inv = por_cat.iloc[-1]
    cats_quiebre = int((cob_cat['dias_cobertura'] < MIN_DIAS_COBERTURA).sum())
    cats_lentos = int((cob_cat['dias_cobertura'] > MAX_DIAS_COBERTURA).sum())

    return _armar_html(
        titulo="DataRetail 360 · Dashboard KPI de Inventario por Bodega (Vista Mensual)",
        subtitulo=f"Monitoreo mensual de existencias (Snapshot Periódico semi-aditivo · {periodo_txt}), alertas de reabastecimiento y rotación.",
        header_vistas=[
            {'titulo': 'DataRetail 360 · Dashboard KPI de Inventario por Bodega (Vista Mensual)',
             'subtitulo': f'Evolución mensual de riesgo de quiebre (Snapshot Periódico semi-aditivo · {periodo_txt} · {total_meses} cortes).'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Inventario por Bodega (Vista Trimestral)',
             'subtitulo': f'Resumen trimestral de riesgo de quiebre y plan de reabastecimiento ({periodo_txt} · {len(trimestral)} trimestres).'},
            {'titulo': 'DataRetail 360 · Dashboard KPI de Inventario por Bodega (Vista Anual)',
             'subtitulo': f'Comparativa anual de riesgo de quiebre, reabastecimiento y rotación ({periodo_txt}).'},
        ],
        header_mixto={
            'titulo': 'DataRetail 360 · Dashboard KPI de Inventario por Bodega',
            'subtitulo': f'Monitoreo de inventario semi-aditivo ({periodo_txt}).',
        },
        fuente="dataretail360_gold.db → vw_dashboard_inventario, vw_dashboard_inventario_mensual & vw_dashboard_cobertura_producto",
        actualizado=actualizado,
        tarjetas_html=tarjetas,
        bloques_graficos=[
            {
                'titulo': titulo_i1, 'subtitulo': sub_i1, 'fig': fig_i1,
                'es_temporal': True,
                'vistas': [
                    {'badge': 'Mensual', 'titulo': titulo_i1, 'subtitulo': sub_i1},
                    {'badge': 'Trimestral',
                     'titulo': (
                         f"Riesgo trimestral de stock: {q_al_i1} de {len(trimestral)} trimestres "
                         f"superaron el umbral de {UMBRAL_RIESGO_STOCK_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Mayor tensión en {pk_qi1['trimestre_etiqueta']} ({pk_qi1['tasa_riesgo_pct']:.1f}%) "
                         f"y menor riesgo en {mn_qi1['trimestre_etiqueta']} ({mn_qi1['tasa_riesgo_pct']:.1f}%)."
                     )},
                    {'badge': 'Anual',
                     'titulo': (
                         f"Riesgo anual de stock: {a_al_i1} de {len(anual)} años "
                         f"superaron el umbral de {UMBRAL_RIESGO_STOCK_PCT:.0f}%"
                     ),
                     'subtitulo': (
                         f"Evolución anual: mayor riesgo en {pk_ai1['anio_txt']} ({pk_ai1['tasa_riesgo_pct']:.1f}%) "
                         f"y mejor control en {mn_ai1['anio_txt']} ({mn_ai1['tasa_riesgo_pct']:.1f}%)."
                     )},
                ],
                'drill_hint': 'Drill-down temporal (dim_tiempo): haz clic en Mes, Trimestre o Año.',
                'drill': _drill(
                    det_i,
                    niveles=niveles_i1_mes,
                    niveles_por_traza=[
                        niveles_i1_mes,
                        [('trimestre_etiqueta', 'Trimestre')] + niveles_i1_mes,
                        [('anio_txt', 'Año'), ('trimestre_etiqueta', 'Trimestre')] + niveles_i1_mes,
                    ],
                    medida={'agg': 'ratio', 'num': 'requiere_reposicion', 'den': 'uno',
                            'etiqueta': 'Tasa de riesgo/quiebre', 'tipo': 'pct',
                            'referencia': UMBRAL_RIESGO_STOCK_PCT},
                    columnas=cols_i, orden='unidades_a_reponer',
                ),
            },
            {
                'titulo': titulo_i2, 'subtitulo': sub_i2, 'fig': fig_i2,
                'es_temporal': False,
                'vistas': [
                    {'badge': 'Por Bodega', 'titulo': titulo_i2, 'subtitulo': sub_i2},
                    {'badge': 'Por Categoría',
                     'titulo': (
                         f"Plan de reabastecimiento por categoría: {unidades_reponer_act} unidades en {ultimo_corte_txt}, "
                         f"concentradas en {lider_cat_inv['categoria']}"
                     ),
                     'subtitulo': (
                         f"Hecho semi-aditivo: {lider_cat_inv['categoria']} concentra {int(lider_cat_inv['unidades_a_reponer'])} "
                         f"unidades a reponer ({int(lider_cat_inv['en_riesgo'])} alertas SKU-bodega) en el corte vigente."
                     )},
                ],
                'drill_hint': 'Drill-down de ubicación (dim_bodega / dim_producto): haz clic en Bodega o Categoría.',
                'drill': _drill(
                    det_i_act,
                    niveles=niveles_i2_bod,
                    niveles_por_traza=[niveles_i2_bod, niveles_i2_cat],
                    medida={'agg': 'sum', 'campo': 'unidades_a_reponer', 'etiqueta': 'Unidades a reponer', 'tipo': 'int'},
                    columnas=cols_i, eje='y', orden='unidades_a_reponer',
                ),
            },
            {
                'titulo': titulo_i3, 'subtitulo': sub_i3, 'fig': fig_i3,
                'es_temporal': False,
                'vistas': [
                    {'badge': 'Por Producto', 'titulo': titulo_i3, 'subtitulo': sub_i3},
                    {'badge': 'Por Categoría',
                     'titulo': (
                         f"Cruce Ventas + Inventario por categoría: {cats_quiebre} en riesgo (< {MIN_DIAS_COBERTURA:.0f}d) "
                         f"y {cats_lentos} de baja rotación (> {MAX_DIAS_COBERTURA:.0f}d)"
                     ),
                     'subtitulo': (
                         f"Menor cobertura promedio: {cob_cat.iloc[0]['categoria']} ({cob_cat.iloc[0]['dias_cobertura']:.0f} días); "
                         f"mayor cobertura: {cob_cat.iloc[-1]['categoria']} ({cob_cat.iloc[-1]['dias_cobertura']:.0f} días)."
                     )},
                ],
                'drill_hint': 'Drill-down de producto (dim_producto): haz clic en Producto o Categoría.',
                'drill': _drill(
                    det_i_act,
                    niveles=niveles_i3_prod,
                    niveles_por_traza=[niveles_i3_prod, niveles_i3_cat],
                    medida={'agg': 'sum', 'campo': 'stock_disponible', 'etiqueta': 'Stock vigente (unid.)', 'tipo': 'int'},
                    columnas=cols_i, eje='y', orden='unidades_a_reponer',
                ),
            },
        ],
        ficha_filas=ficha,
    )


def generar_dashboards_kpi(db_path=DB_PATH, salida_dir=SALIDA_DIR):
    """Genera los 5 dashboards HTML (4 de negocio + Control SCD) actualizados desde Gold."""
    os.makedirs(salida_dir, exist_ok=True)
    df_ventas, df_compras, df_margen = cargar_datos_dashboard(db_path=db_path)
    actualizado = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    ruta_ventas = os.path.join(salida_dir, 'dashboard_kpi_ventas.html')
    ruta_compras = os.path.join(salida_dir, 'dashboard_kpi_compras_proveedor.html')
    ruta_devoluciones = os.path.join(salida_dir, 'dashboard_kpi_devoluciones.html')
    ruta_scd = os.path.join(salida_dir, 'dashboard_control_scd.html')
    ruta_inventario = os.path.join(salida_dir, 'dashboard_kpi_inventario.html')

    df_dev, df_dev_mensual = cargar_datos_devoluciones(db_path=db_path)
    df_inv, df_inv_mensual, df_cobertura = cargar_datos_inventario(db_path=db_path)
    df_resumen, df_historial, df_productos, df_bodegas = cargar_datos_scd(db_path=db_path)
    df_detalle_scd = cargar_detalle_scd(db_path=db_path)

    with open(ruta_ventas, 'w', encoding='utf-8') as f:
        f.write(construir_dashboard_ventas(df_ventas, actualizado))
    with open(ruta_compras, 'w', encoding='utf-8') as f:
        f.write(construir_dashboard_compras(df_compras, df_margen, actualizado))
    with open(ruta_devoluciones, 'w', encoding='utf-8') as f:
        f.write(construir_dashboard_devoluciones(df_dev, df_dev_mensual, actualizado))
    with open(ruta_scd, 'w', encoding='utf-8') as f:
        f.write(construir_dashboard_scd(df_resumen, df_historial, df_productos, df_bodegas, actualizado,
                                        df_detalle=df_detalle_scd))
    with open(ruta_inventario, 'w', encoding='utf-8') as f:
        f.write(construir_dashboard_inventario(df_inv, df_inv_mensual, df_cobertura, actualizado))

    logging.info(f"[OK] Dashboard KPI Ventas generado en '{ruta_ventas}'.")
    logging.info(f"[OK] Dashboard KPI Compras Proveedor generado en '{ruta_compras}'.")
    logging.info(f"[OK] Dashboard KPI Devoluciones generado en '{ruta_devoluciones}'.")
    logging.info(f"[OK] Dashboard Control SCD generado en '{ruta_scd}'.")
    logging.info(f"[OK] Dashboard KPI Inventario generado en '{ruta_inventario}'.")
    return ruta_ventas, ruta_compras


def rutas_dashboards(salida_dir=SALIDA_DIR):
    """Rutas de los 5 dashboards HTML que genera generar_dashboards_kpi()."""
    return [os.path.join(salida_dir, n) for n in (
        'dashboard_kpi_ventas.html', 'dashboard_kpi_compras_proveedor.html',
        'dashboard_kpi_devoluciones.html', 'dashboard_control_scd.html',
        'dashboard_kpi_inventario.html')]


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - [%(levelname)s] - %(message)s')
    generar_dashboards_kpi()
    print("[OK] Dashboards KPI generados:")
    for ruta in rutas_dashboards():
        print(f"  - {ruta}")


if __name__ == '__main__':
    main()
