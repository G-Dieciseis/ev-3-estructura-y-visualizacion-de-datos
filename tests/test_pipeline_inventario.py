"""Pruebas unitarias e integración para pipeline_inventario (Snapshot Periódico)."""

import os
import sqlite3
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar  # agrega raíz a sys.path
from pipeline_inventario.limpieza import limpiar_inventario_bodegas
from pipeline_inventario.validaciones import validar_fact_inventario, validar_silver_inventario


class TestLimpiezaInventario(unittest.TestCase):

    def test_limpia_skus_fechas_negativos_duplicados_e_incompletos(self):
        raw = pd.DataFrame([
            {'fecha_corte': '31/01/2025', 'sku_producto': 'WEB_0001', 'id_bodega': '  bod-01 ',
             'id_sucursal': None, 'stock_disponible': -5, 'nivel_reorden': None, 'stock_maximo': None},
            {'fecha_corte': '2025/01/31', 'sku_producto': 'PROD-001', 'id_bodega': 'BOD-01',
             'id_sucursal': 101, 'stock_disponible': 2, 'nivel_reorden': 4, 'stock_maximo': 12},
            {'fecha_corte': '2025-02-28', 'sku_producto': 'P_002', 'id_bodega': 'BOD-02',
             'id_sucursal': 102, 'stock_disponible': 20, 'nivel_reorden': 4, 'stock_maximo': 12},
            {'fecha_corte': '2025-02-28', 'sku_producto': None, 'id_bodega': 'BOD-01',
             'id_sucursal': 101, 'stock_disponible': 5, 'nivel_reorden': 4, 'stock_maximo': 12},
        ])
        silver = limpiar_inventario_bodegas(raw)
        validar_silver_inventario(silver)

        # Incompleto descartado + duplicado resuelto conservando la última lectura
        self.assertEqual(len(silver), 2)
        f1 = silver[silver['sku_producto'] == 'PROD-001'].iloc[0]
        self.assertEqual(f1['fecha_corte'], '2025-01-31')
        self.assertEqual(f1['id_bodega'], 'BOD-01')
        self.assertEqual(f1['stock_disponible'], 2)
        self.assertEqual(f1['estado_stock'], 'CRITICO')
        self.assertEqual(f1['unidades_a_reponer'], 10)

        f2 = silver[silver['sku_producto'] == 'PROD-002'].iloc[0]
        self.assertEqual(f2['estado_stock'], 'SOBRESTOCK')
        self.assertEqual(f2['unidades_a_reponer'], 0)

    def test_stock_negativo_se_ajusta_a_cero_y_clasifica_quiebre(self):
        raw = pd.DataFrame([
            {'fecha_corte': '2025-03-31', 'sku_producto': 'SKU0003', 'id_bodega': 'bod-03',
             'id_sucursal': None, 'stock_disponible': -3, 'nivel_reorden': 5, 'stock_maximo': 15},
        ])
        silver = limpiar_inventario_bodegas(raw)
        self.assertEqual(silver.iloc[0]['stock_disponible'], 0)
        self.assertEqual(silver.iloc[0]['id_sucursal'], 103)
        self.assertEqual(silver.iloc[0]['estado_stock'], 'QUIEBRE')
        self.assertEqual(silver.iloc[0]['unidades_a_reponer'], 15)


class TestValidacionesFactInventario(unittest.TestCase):

    def test_rechaza_columna_descriptiva_y_duplicado_de_grano(self):
        df_silver = pd.DataFrame([
            {'fecha_corte': '2025-01-31', 'sku_producto': 'PROD-001', 'id_bodega': 'BOD-01',
             'id_sucursal': 101, 'stock_disponible': 5, 'nivel_reorden': 4, 'stock_maximo': 12,
             'estado_stock': 'OPTIMO', 'unidades_a_reponer': 0},
        ])
        dims = {
            'dim_tiempo': pd.DataFrame({'sk_tiempo': [20250131]}),
            'dim_producto': pd.DataFrame({'sk_producto': [1]}),
            'dim_bodega': pd.DataFrame({'sk_bodega': [1]}),
            'dim_sucursal': pd.DataFrame({'sk_sucursal': [1]}),
            'dim_estado_stock': pd.DataFrame({'sk_estado_stock': [3]}),
        }
        fact_invalida = pd.DataFrame([{
            'sk_inventario': 1, 'sk_tiempo': 20250131, 'sk_producto': 1, 'sk_bodega': 1,
            'sk_sucursal': 1, 'sk_estado_stock': 3, 'estado_stock': 'OPTIMO',
            'stock_disponible': 5, 'nivel_reorden': 4, 'stock_maximo': 12,
            'unidades_a_reponer': 0, 'valor_inventario': 50000, 'fecha_carga': '2025-01-31 00:00:00',
        }])
        with self.assertRaises(ValueError):
            validar_fact_inventario(fact_invalida, df_silver, dims)


class TestInventarioExtremoAExtremo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal()
        ejecutar(['ejecutar_pipeline.py'], cwd=cls.proyecto)
        cls.db = os.path.join(cls.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')

    @classmethod
    def tearDownClass(cls):
        eliminar(cls.proyecto)

    def test_conteos_grano_y_estructura_fact(self):
        with sqlite3.connect(self.db) as con:
            n_fact = con.execute("SELECT COUNT(*) FROM fact_inventario").fetchone()[0]
            n_est = con.execute("SELECT COUNT(*) FROM dim_estado_stock").fetchone()[0]
            dups = con.execute(
                "SELECT COUNT(*) FROM ("
                "  SELECT sk_tiempo, sk_producto, sk_bodega FROM fact_inventario "
                "  GROUP BY sk_tiempo, sk_producto, sk_bodega HAVING COUNT(*) > 1)"
            ).fetchone()[0]
            huerfanos = con.execute(
                "SELECT SUM(CASE WHEN t.sk_tiempo IS NULL THEN 1 ELSE 0 END) + "
                "       SUM(CASE WHEN p.sk_producto IS NULL THEN 1 ELSE 0 END) + "
                "       SUM(CASE WHEN b.sk_bodega IS NULL THEN 1 ELSE 0 END) + "
                "       SUM(CASE WHEN s.sk_sucursal IS NULL THEN 1 ELSE 0 END) + "
                "       SUM(CASE WHEN e.sk_estado_stock IS NULL THEN 1 ELSE 0 END) "
                "FROM fact_inventario f "
                "LEFT JOIN dim_tiempo t ON f.sk_tiempo = t.sk_tiempo "
                "LEFT JOIN dim_producto p ON f.sk_producto = p.sk_producto "
                "LEFT JOIN dim_bodega b ON f.sk_bodega = b.sk_bodega "
                "LEFT JOIN dim_sucursal s ON f.sk_sucursal = s.sk_sucursal "
                "LEFT JOIN dim_estado_stock e ON f.sk_estado_stock = e.sk_estado_stock"
            ).fetchone()[0]
            cols = {r[1] for r in con.execute("PRAGMA table_info(fact_inventario)").fetchall()}

        # 36 meses (2023-2025) x 5 bodegas x 13 productos = 2.340 snapshots únicos
        self.assertEqual(n_fact, 2340)
        self.assertEqual(n_est, 4)
        self.assertEqual(dups, 0)
        self.assertEqual(huerfanos, 0)
        self.assertTrue({'estado_stock', 'es_quiebre', 'requiere_reposicion'}.isdisjoint(cols))

    def test_idempotencia_pipeline_inventario(self):
        ejecutar(['-m', 'pipeline_inventario'], cwd=self.proyecto)
        with sqlite3.connect(self.db) as con:
            n_fact = con.execute("SELECT COUNT(*) FROM fact_inventario").fetchone()[0]
            n_est = con.execute("SELECT COUNT(*) FROM dim_estado_stock").fetchone()[0]
        self.assertEqual(n_fact, 2340)
        self.assertEqual(n_est, 4)

    def test_consultas_sql_de_inventario(self):
        sql_path = os.path.join(self.proyecto, 'pipeline_inventario', 'sql', 'consultas_validacion.sql')
        with open(sql_path, encoding='utf-8') as f:
            sentencias = [s.strip() for s in f.read().split(';') if s.strip() and not all(
                l.strip().startswith('--') or not l.strip() for l in s.splitlines())]
        with sqlite3.connect(self.db) as con:
            resultados = [con.execute(s).fetchall() for s in sentencias]
        self.assertEqual(len(resultados), 4)
        self.assertEqual(len(resultados[0]), 5)             # 5 bodegas en el último corte
        self.assertEqual(len(resultados[1]), 36)            # 36 cortes mensuales (2023-2025)
        self.assertEqual(resultados[2], [])                 # 0 duplicados de grano
        self.assertEqual(resultados[3], [(0, 0, 0, 0, 0)])  # 0 huérfanos en las 5 FKs


if __name__ == '__main__':
    unittest.main()
