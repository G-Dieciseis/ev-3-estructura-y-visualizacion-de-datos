"""Pruebas del paquete pipeline_devoluciones.

- Unitarias: limpieza, transformaciones y validaciones con DataFrames en memoria.
- Extremo a extremo: prueba en blanco del README (Bronze -> Gold) en una copia
  temporal del proyecto, incluyendo las consultas de pipeline_devoluciones/sql.
"""

import os
import sqlite3
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar  # agrega la raíz a sys.path

from pipeline_devoluciones.limpieza import identificar_devoluciones
from pipeline_devoluciones.transformaciones import construir_fact_devoluciones, COLUMNAS_FACT
from pipeline_devoluciones.validaciones import validar_fact_devoluciones, validar_llaves_unicas


def ventas_prueba():
    return pd.DataFrame([
        # devolución con cliente existente
        {'id_transaccion': 'TRX-3', 'fecha_venta': '2025-02-01 10:00:00', 'id_cliente': 'CLI-1',
         'sku_producto': 'PROD-001', 'id_sucursal': 101, 'canal_venta': 'Tienda', 'cantidad': 2,
         'monto_total': -200, 'estado_transaccion': 'ANULADA'},
        # devolución con cliente inexistente -> sk_cliente = -1
        {'id_transaccion': 'TRX-1', 'fecha_venta': '2025-02-02 11:00:00', 'id_cliente': 'CLI-999',
         'sku_producto': 'PROD-001', 'id_sucursal': -1, 'canal_venta': 'Web', 'cantidad': 1,
         'monto_total': -100, 'estado_transaccion': 'COMPLETADA'},
        # monto cero y venta normal: no son devoluciones
        {'id_transaccion': 'TRX-2', 'fecha_venta': '2025-02-03 12:00:00', 'id_cliente': 'CLI-1',
         'sku_producto': 'PROD-001', 'id_sucursal': 101, 'canal_venta': 'Tienda', 'cantidad': 1,
         'monto_total': 0, 'estado_transaccion': 'ANULADA'},
        {'id_transaccion': 'TRX-4', 'fecha_venta': '2025-02-04 12:00:00', 'id_cliente': 'CLI-1',
         'sku_producto': 'PROD-001', 'id_sucursal': 101, 'canal_venta': 'Tienda', 'cantidad': 1,
         'monto_total': 500, 'estado_transaccion': 'COMPLETADA'},
    ])


def dims_prueba():
    return {
        'dim_cliente': pd.DataFrame({'sk_cliente': [1], 'id_cliente_origen': ['CLI-1']}),
        'dim_producto': pd.DataFrame({'sk_producto': [7], 'sku_homologado': ['PROD-001']}),
        'dim_sucursal': pd.DataFrame({'sk_sucursal': [1, 2], 'id_sucursal': [101, -1]}),
        'dim_canal': pd.DataFrame({'sk_canal': [1, 2], 'nombre_canal': ['Tienda', 'Web']}),
        'dim_estado_transaccion': pd.DataFrame({'sk_estado_transaccion': [1, 2], 'codigo_estado': ['ANULADA', 'COMPLETADA']}),
        'dim_tiempo': pd.DataFrame({'sk_tiempo': [20250201, 20250202]}),
    }


class TestLimpieza(unittest.TestCase):

    def test_solo_montos_originales_negativos(self):
        df_dev = identificar_devoluciones(ventas_prueba())
        self.assertEqual(sorted(df_dev['id_transaccion']), ['TRX-1', 'TRX-3'])


class TestTransformaciones(unittest.TestCase):

    def setUp(self):
        self.df_dev = identificar_devoluciones(ventas_prueba())
        self.fact = construir_fact_devoluciones(self.df_dev, dims_prueba(), fecha_carga='2025-01-01 00:00:00')

    def test_columnas_y_orden(self):
        self.assertEqual(list(self.fact.columns), COLUMNAS_FACT)
        self.assertEqual(list(self.fact['id_transaccion']), ['TRX-1', 'TRX-3'])
        self.assertEqual(list(self.fact['sk_devolucion']), [1, 2])

    def test_surrogate_keys_y_valores_por_defecto(self):
        f = self.fact.set_index('id_transaccion')
        self.assertEqual(
            f.loc['TRX-3', ['sk_cliente', 'sk_producto', 'sk_sucursal', 'sk_canal', 'sk_estado_transaccion', 'sk_tiempo']].tolist(),
            [1, 7, 1, 1, 1, 20250201],
        )
        self.assertEqual(f.loc['TRX-1', 'sk_cliente'], -1)
        self.assertEqual(f.loc['TRX-1', 'sk_sucursal'], 2)
        self.assertEqual(f.loc['TRX-1', 'sk_canal'], 2)
        self.assertEqual(f.loc['TRX-1', 'sk_estado_transaccion'], 2)

    def test_metricas_y_estructura_fact(self):
        self.assertTrue({'canal_venta', 'estado_transaccion', 'tipo_movimiento'}.isdisjoint(set(self.fact.columns)))
        self.assertEqual(self.fact['monto_devuelto'].tolist(), [100, 200])
        self.assertEqual(self.fact['cantidad_devuelta'].tolist(), [1, 2])


class TestValidaciones(unittest.TestCase):

    def setUp(self):
        self.dims = dims_prueba()
        self.df_dev = identificar_devoluciones(ventas_prueba())
        self.fact = construir_fact_devoluciones(self.df_dev, self.dims)

    def test_fact_valida_no_lanza_error(self):
        validar_fact_devoluciones(self.fact, self.df_dev, self.dims)

    def test_detecta_duplicados_y_conteo(self):
        duplicada = pd.concat([self.fact, self.fact.iloc[[0]]], ignore_index=True)
        with self.assertRaises(ValueError):
            validar_fact_devoluciones(duplicada, self.df_dev, self.dims)

    def test_detecta_descuadre_de_monto(self):
        alterada = self.fact.copy()
        alterada.loc[0, 'monto_devuelto'] += 1
        with self.assertRaises(ValueError):
            validar_fact_devoluciones(alterada, self.df_dev, self.dims)

    def test_detecta_llave_huerfana(self):
        alterada = self.fact.copy()
        alterada.loc[0, 'sk_producto'] = 999
        with self.assertRaises(ValueError):
            validar_fact_devoluciones(alterada, self.df_dev, self.dims)

    def test_detecta_llave_natural_duplicada_en_dimension(self):
        dims = dims_prueba()
        dims['dim_producto'] = pd.DataFrame({'sk_producto': [7, 8], 'sku_homologado': ['PROD-001', 'PROD-001']})
        with self.assertRaises(ValueError):
            validar_llaves_unicas(dims)


class TestPruebaEnBlancoExtremoAExtremo(unittest.TestCase):
    """Reproduce el 'PASO A PASO DESDE CERO' del README en una copia temporal."""

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal()
        cls.salida = ejecutar(['ejecutar_pipeline.py'], cwd=cls.proyecto).stdout
        cls.con = sqlite3.connect(os.path.join(cls.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db'))

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        eliminar(cls.proyecto)

    def contar(self, tabla):
        return self.con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]

    def test_pipeline_completo(self):
        self.assertIn('PIPELINE ETL COMPLETADO EXITOSAMENTE', self.salida)

    def leer_csv(self, capa, archivo):
        return pd.read_csv(os.path.join(self.proyecto, 'data', capa, archivo))

    def test_conteos_esperados_del_readme(self):
        self.assertEqual(self.contar('dim_cliente'), 250)
        self.assertEqual(self.contar('dim_producto'), 13)
        self.assertEqual(self.contar('dim_sucursal'), 6)
        self.assertEqual(self.contar('fact_ventas'), 2900)
        self.assertEqual(self.contar('fact_devoluciones'), 121)

    def test_monto_devuelto_total(self):
        total = self.con.execute("SELECT SUM(monto_devuelto) FROM fact_devoluciones").fetchone()[0]
        self.assertEqual(total, 23914000)

    def test_fechas_silver_coinciden_con_origen(self):
        bronze = self.leer_csv('capa_bronze', 'ventas_comercial.csv')['fecha_venta']
        esperado = pd.Series(pd.NaT, index=bronze.index, dtype='datetime64[ns]')
        for formato in ['%Y-%m-%d %H:%M:%S', '%d/%m/%Y', '%Y/%m/%d']:
            esperado = esperado.fillna(pd.to_datetime(bronze, format=formato, errors='coerce'))
        silver = pd.to_datetime(self.leer_csv('capa_silver', 'ventas_silver.csv')['fecha_venta'])
        self.assertFalse(esperado.isna().any())
        self.assertTrue((silver == esperado).all())

    def test_clientes_unicos_por_rut(self):
        bronze = self.leer_csv('capa_bronze', 'clientes_marketing.csv')
        dim = pd.read_sql("SELECT rut_cliente FROM dim_cliente WHERE es_actual = 1", self.con)
        self.assertTrue(dim['rut_cliente'].is_unique)
        self.assertEqual(len(dim), bronze['rut_cliente'].nunique())

    def test_sk_cliente_por_defecto_solo_sin_id_cliente(self):
        ventas = self.leer_csv('capa_silver', 'ventas_silver.csv').set_index('id_transaccion')
        for tabla in ('fact_ventas', 'fact_devoluciones'):
            fact = pd.read_sql(f"SELECT id_transaccion, sk_cliente FROM {tabla}", self.con)
            sin_cliente = set(fact.loc[fact['sk_cliente'] == -1, 'id_transaccion'])
            ids = ventas.loc[list(fact['id_transaccion']), 'id_cliente']
            self.assertEqual(sin_cliente, set(ids[ids.isna()].index), tabla)

    def test_llaves_foraneas_fact_ventas(self):
        for col, dim, default in [
            ('sk_cliente', 'dim_cliente', -1), ('sk_producto', 'dim_producto', -1),
            ('sk_sucursal', 'dim_sucursal', -1), ('sk_canal', 'dim_canal', -1),
            ('sk_estado_transaccion', 'dim_estado_transaccion', -1), ('sk_tiempo', 'dim_tiempo', 19000101),
        ]:
            huerfanos = self.con.execute(
                f"SELECT COUNT(*) FROM fact_ventas f LEFT JOIN {dim} d ON f.{col} = d.{col} "
                f"WHERE d.{col} IS NULL AND f.{col} <> {default}").fetchone()[0]
            self.assertEqual(huerfanos, 0, col)

    def test_bandera_anulacion_o_devolucion(self):
        ventas = self.leer_csv('capa_silver', 'ventas_silver.csv')
        esperado = (ventas['monto_total'] < 0) | (ventas['estado_transaccion'] == 'ANULADA')
        self.assertTrue((ventas['es_anulacion_o_devolucion'] == esperado).all())
        ceros_no_anulados = (ventas['monto_total'] == 0) & (ventas['estado_transaccion'] != 'ANULADA')
        self.assertFalse(ventas.loc[ceros_no_anulados, 'es_anulacion_o_devolucion'].any())

    def test_consultas_sql_de_devoluciones(self):
        ruta = os.path.join(self.proyecto, 'pipeline_devoluciones', 'sql', '04_consultas_devoluciones.sql')
        with open(ruta, encoding='utf-8') as f:
            sin_comentarios = '\n'.join(l for l in f.read().splitlines() if not l.strip().startswith('--'))
        sentencias = [s for s in sin_comentarios.split(';') if s.strip()]
        resultados = [pd.read_sql(s, self.con) for s in sentencias]
        self.assertEqual(len(resultados), 13)
        # A2: sin duplicados
        self.assertTrue(resultados[1].empty and resultados[2].empty)
        # A3: 0 huérfanos en las 6 dimensiones
        self.assertEqual(resultados[3].iloc[0].tolist(), [0, 0, 0, 0, 0, 0])
        # A6: trazabilidad completa contra fact_ventas
        self.assertTrue(resultados[6].empty)

    def test_consultas_sql_de_ventas(self):
        ruta = os.path.join(os.path.dirname(__file__), '..', 'data', 'capa_gold', '03_consultas_validacion.sql')
        with open(ruta, encoding='utf-8') as f:
            sin_comentarios = '\n'.join(l for l in f.read().splitlines() if not l.strip().startswith('--'))
        sentencias = [s for s in sin_comentarios.split(';') if s.strip()]
        resultados = [pd.read_sql(s, self.con) for s in sentencias]
        self.assertEqual(len(resultados), 7)
        # Consulta 5: sin duplicados de id_transaccion
        self.assertTrue(resultados[4].empty)
        # Consulta 6: 0 huérfanos en las 6 dimensiones
        self.assertEqual(resultados[5].iloc[0].tolist(), [0, 0, 0, 0, 0, 0])
        # Consulta 7: máximo una versión vigente por cliente en SCD2
        self.assertTrue(resultados[6].empty)


if __name__ == '__main__':
    unittest.main()
