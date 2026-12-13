"""Pruebas de la capa de conexión al dashboard (vistas SQL Gold, dashboards HTML y demo SCD)."""

import os
import sqlite3
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar  # agrega raíz a sys.path
from dashboard.vistas_gold import crear_vistas_dashboard, VISTAS_ESPERADAS
from dashboard.datos import (
    cargar_datos_dashboard,
    cargar_datos_devoluciones,
    cargar_datos_inventario,
    cargar_datos_scd,
)
from dashboard.generar_dashboards_kpi import generar_dashboards_kpi, rutas_dashboards
from dashboard.nlq_consultas import (
    CONSULTAS_NLQ,
    CASOS_ALUCINACION,
    buscar_consultas_nlq,
    ejecutar_sql_solo_lectura,
    evaluar_caso_alucinacion,
    leer_capa_semantica,
)


class TestDashboardConexionGold(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal()
        ejecutar(['ejecutar_pipeline.py'], cwd=cls.proyecto)
        cls.db = os.path.join(cls.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')

    @classmethod
    def tearDownClass(cls):
        eliminar(cls.proyecto)

    def test_vistas_creadas_e_idempotentes(self):
        vistas = crear_vistas_dashboard(db_path=self.db)
        self.assertEqual(vistas, VISTAS_ESPERADAS)
        with sqlite3.connect(self.db) as con:
            existentes = {
                r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()
            }
        self.assertTrue(set(VISTAS_ESPERADAS) <= existentes)

    def test_cargar_datos_dashboard_cuadra_con_tablas_hechos(self):
        df_ventas, df_compras, df_margen = cargar_datos_dashboard(db_path=self.db)

        self.assertEqual(len(df_ventas), 2900)
        self.assertEqual(len(df_compras), 900)
        self.assertEqual(len(df_margen), 13)
        self.assertEqual(set(df_ventas['anio'].astype(int).unique()), {2023, 2024, 2025})
        self.assertEqual(set(df_compras['anio_pedido'].astype(int).unique()), {2023, 2024, 2025})

        # Cuadratura exacta contra tablas base
        with sqlite3.connect(self.db) as con:
            monto_v = con.execute("SELECT SUM(monto_total) FROM fact_ventas").fetchone()[0]
            monto_c = con.execute("SELECT SUM(monto_total_compra) FROM fact_compras_proveedor").fetchone()[0]
        self.assertEqual(df_ventas['monto_bruto'].sum(), monto_v)
        self.assertEqual(df_compras['monto_total_compra'].sum(), monto_c)
        self.assertTrue((df_margen['margen_estimado_pct'] > 0).all())
        self.assertNotIn(None, set(df_margen['categoria']))

    def test_genera_dashboards_kpi_html_con_titulos_narrativos(self):
        salida = os.path.join(self.proyecto, 'dashboard', 'salida')
        ruta_v, ruta_c = generar_dashboards_kpi(db_path=self.db, salida_dir=salida)

        self.assertTrue(os.path.isfile(ruta_v))
        self.assertTrue(os.path.isfile(ruta_c))

        with open(ruta_v, encoding='utf-8') as f:
            html_v = f.read()
        with open(ruta_c, encoding='utf-8') as f:
            html_c = f.read()

        # Verificar KPIs, títulos narrativos, ambos drill-downs y ficha de KPIs
        self.assertIn('La venta neta sumó', html_v)
        self.assertIn('La tasa de anulación/devolución', html_v)
        self.assertIn('Drill-down temporal', html_v)
        self.assertIn('niveles_por_traza', html_v)
        self.assertIn('Ficha de KPIs', html_v)

        self.assertIn('El Fill Rate de proveedores', html_c)
        self.assertIn('El aprovisionamiento efectivo acumuló', html_c)
        self.assertIn('superan la meta de 30% de margen estimado', html_c)
        self.assertIn('Drill-down de producto', html_c)
        self.assertIn('niveles_por_traza', html_c)
        self.assertIn('Ficha de KPIs', html_c)

    def test_devoluciones_cuadra_con_fact(self):
        df_dev, df_mensual = cargar_datos_devoluciones(db_path=self.db)
        with sqlite3.connect(self.db) as con:
            monto_d = con.execute("SELECT SUM(monto_devuelto) FROM fact_devoluciones").fetchone()[0]
            monto_v = con.execute("SELECT SUM(monto_total) FROM fact_ventas").fetchone()[0]
        self.assertEqual(len(df_dev), 121)
        self.assertEqual(set(df_dev['anio'].astype(int).unique()), {2023, 2024, 2025})
        self.assertEqual(len(df_mensual), 36)
        self.assertEqual(df_dev['monto_devuelto'].sum(), monto_d)
        self.assertEqual(df_mensual['monto_devuelto'].sum(), monto_d)
        self.assertEqual(df_mensual['venta_bruta'].sum(), monto_v)
        # Canal y estado se resuelven desde dim_canal y dim_estado_transaccion
        self.assertIn('canal_venta', df_dev.columns)
        self.assertIn('estado_transaccion', df_dev.columns)
        self.assertTrue((df_dev['canal_venta'] != 'Sin Canal').all())

    def test_genera_dashboards_devoluciones_y_scd(self):
        salida = os.path.join(self.proyecto, 'dashboard', 'salida')
        generar_dashboards_kpi(db_path=self.db, salida_dir=salida)
        for ruta in rutas_dashboards(salida):
            self.assertTrue(os.path.isfile(ruta), ruta)
        with open(rutas_dashboards(salida)[2], encoding='utf-8') as f:
            html_d = f.read()
        with open(rutas_dashboards(salida)[3], encoding='utf-8') as f:
            html_s = f.read()
        with open(rutas_dashboards(salida)[4], encoding='utf-8') as f:
            html_i = f.read()
        self.assertIn('Las devoluciones sumaron', html_d)
        self.assertIn('Drill-down temporal', html_d)
        self.assertIn('niveles_por_traza', html_d)
        self.assertIn('Ficha de KPIs', html_d)
        self.assertIn('Control de Dimensiones SCD', html_s)
        self.assertIn('Historial SCD Tipo 2', html_s)
        self.assertIn('Dashboard KPI de Inventario por Bodega', html_i)
        self.assertIn('Cruce Ventas + Inventario', html_i)
        self.assertIn('semi-aditivo', html_i)
        self.assertIn('Ficha de KPIs', html_i)
        # Drill down embebido en los 5 dashboards (config + datos de detalle + motor JS)
        for idx, ruta in enumerate(rutas_dashboards(salida)):
            with open(ruta, encoding='utf-8') as f:
                contenido = f.read()
            self.assertIn("id='drill-config'", contenido)
            self.assertIn("id='drill-0-datos'", contenido)
            self.assertIn('Drill down: toca una barra', contenido)
            if idx != 3:  # Los 4 dashboards de negocio incluyen títulos dinámicos por vista
                self.assertIn("id='titulos-dinamicos-config'", contenido)
                self.assertIn('Vista Trimestral', contenido)
                self.assertIn('Vista Anual', contenido)

    def test_inventario_cuadra_con_fact_y_semi_aditividad(self):
        df_inv, df_inv_m, df_cob = cargar_datos_inventario(db_path=self.db)
        with sqlite3.connect(self.db) as con:
            n_fact = con.execute("SELECT COUNT(*) FROM fact_inventario").fetchone()[0]
            stock_ultimo = con.execute(
                "SELECT SUM(stock_disponible) FROM fact_inventario "
                "WHERE sk_tiempo = (SELECT MAX(sk_tiempo) FROM fact_inventario)"
            ).fetchone()[0]
        self.assertEqual(len(df_inv), n_fact)
        self.assertEqual(len(df_inv_m), 36)
        self.assertEqual(set(df_inv_m['anio'].astype(int).unique()), {2023, 2024, 2025})
        self.assertEqual(len(df_cob), 13)
        self.assertEqual(int(df_inv_m.iloc[-1]['stock_total_corte']), stock_ultimo)
        self.assertEqual(int(df_cob['stock_vigente'].sum()), stock_ultimo)


class TestDashboardSeActualizaConCambiosSCD(unittest.TestCase):
    """Modifica Bronze, re-ejecuta el pipeline completo y verifica que Gold y los dashboards cambian."""

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal(
            elementos=('generar_datos.py', 'ejecutar_pipeline.py', 'demo_cambios_scd.py', 'pipeline_ventas',
                       'pipeline_devoluciones', 'pipeline_compras_proveedor', 'pipeline_inventario', 'dashboard'))
        ejecutar(['ejecutar_pipeline.py'], cwd=cls.proyecto)
        ejecutar(['demo_cambios_scd.py'], cwd=cls.proyecto)
        cls.db = os.path.join(cls.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')

    @classmethod
    def tearDownClass(cls):
        eliminar(cls.proyecto)

    def test_bronze_modificado_no_se_regenera(self):
        with sqlite3.connect(self.db) as con:
            n = con.execute("SELECT COUNT(*) FROM fact_ventas WHERE id_transaccion LIKE 'TRX-9000%'").fetchone()[0]
        self.assertEqual(n, 2)

    def test_scd1_y_scd2_visibles_en_dashboards(self):
        df_resumen, df_hist, df_prod, df_bod = cargar_datos_scd(db_path=self.db)
        res = df_resumen.set_index('dimension')
        self.assertEqual(res.loc['dim_cliente', 'entidades_con_historial'], 1)
        self.assertEqual(res.loc['dim_proveedor', 'entidades_con_historial'], 1)
        self.assertEqual(res.loc['dim_producto', 'filas'], 13)
        prod12 = df_prod[df_prod['sku_homologado'] == 'PROD-012'].iloc[0]
        self.assertEqual(prod12['categoria'], 'Accesorios')

        df_dev, _ = cargar_datos_devoluciones(db_path=self.db)
        self.assertNotIn('Sin Categoría', set(df_dev['categoria']))
        self.assertEqual(len(df_dev), 122)

    def test_devoluciones_conservan_version_historica_del_cliente(self):
        with sqlite3.connect(self.db) as con:
            difieren = con.execute(
                "SELECT COUNT(*) FROM fact_devoluciones d JOIN fact_ventas v USING (id_transaccion) "
                "WHERE d.sk_cliente <> v.sk_cliente").fetchone()[0]
            vig = con.execute(
                "SELECT c.es_actual FROM fact_devoluciones d JOIN dim_cliente c USING (sk_cliente) "
                "WHERE d.id_transaccion = 'TRX-900002'").fetchone()[0]
        self.assertEqual(difieren, 0)
        self.assertEqual(vig, 1)


class TestNLQTextToSQL(unittest.TestCase):
    """Valida el catálogo NLQ / Text-to-SQL, casos de alucinación y guardrails de solo lectura."""

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal()
        ejecutar(['ejecutar_pipeline.py'], cwd=cls.proyecto)
        cls.db = os.path.join(cls.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')

    @classmethod
    def tearDownClass(cls):
        eliminar(cls.proyecto)

    def test_todas_las_consultas_nlq_ejecutan_con_resultados(self):
        self.assertGreaterEqual(len(CONSULTAS_NLQ), 8)
        for item in CONSULTAS_NLQ:
            df = ejecutar_sql_solo_lectura(item['sql'], db_path=self.db)
            self.assertFalse(df.empty, f"Consulta NLQ sin resultados: {item['id']}")

    def test_casos_alucinacion_detectan_errores_reales(self):
        por_id = {c['id']: c for c in CASOS_ALUCINACION}

        r_inv = evaluar_caso_alucinacion(por_id['alucinacion_semi_aditividad'], db_path=self.db)
        self.assertIsNone(r_inv['error_sql'])
        self.assertGreater(r_inv['df_erroneo']['stock_total'].iloc[0], r_inv['df_validado']['stock_total'].iloc[0] * 5)

        r_ven = evaluar_caso_alucinacion(por_id['alucinacion_venta_neta_bruta'], db_path=self.db)
        self.assertGreater(r_ven['df_erroneo']['venta_clp'].iloc[0], r_ven['df_validado']['venta_clp'].iloc[0])

        r_dim = evaluar_caso_alucinacion(por_id['alucinacion_columna_dimension'], db_path=self.db)
        self.assertIsNotNone(r_dim['error_sql'])
        self.assertIn('canal_venta', r_dim['error_sql'])
        self.assertEqual(len(r_dim['df_validado']), 3)

        r_scd = evaluar_caso_alucinacion(por_id['alucinacion_scd2_sin_filtro'], db_path=self.db)
        self.assertEqual(int(r_scd['df_validado']['clientes_vigentes'].iloc[0]), 250)

    def test_sql_solo_lectura_rechaza_escritura(self):
        for mala in (
            "DELETE FROM fact_ventas",
            "DROP TABLE fact_ventas",
            "UPDATE dim_producto SET precio_unitario = 0",
            "PRAGMA table_info(fact_ventas)",
            "SELECT 1; SELECT 2",
        ):
            with self.assertRaises(ValueError, msg=mala):
                ejecutar_sql_solo_lectura(mala, db_path=self.db)

    def test_capa_semantica_y_busqueda_nlq(self):
        doc = leer_capa_semantica()
        self.assertIn('fact_inventario', doc)
        self.assertIn('Semi-aditividad', doc)
        res = buscar_consultas_nlq('quiebre rotacion cobertura')
        self.assertEqual(res[0]['id'], 'cobertura_quiebre_baja_rotacion')


if __name__ == '__main__':
    unittest.main()
