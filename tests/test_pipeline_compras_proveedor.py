"""Pruebas del paquete pipeline_compras_proveedor.

- Limpieza Bronze -> Silver: fechas mezcladas, SKUs, deduplicación por RUT y bodegas, costos/cantidades.
- SCD Tipo 1: dim_bodega (sobrescritura sin historial, preservación de sk_bodega y deduplicación).
- SCD Tipo 2: dim_proveedor + preservación histórica en fact_compras_proveedor.
- Validaciones: Silver, SCD1/SCD2, cuadratura e integridad referencial en las 6 FKs.
- Extremo a extremo desde cero incluyendo las 12 sentencias SQL de 05_consultas_compras_proveedor.sql.
"""

import os
import sqlite3
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar  # agrega raíz a sys.path

from pipeline_compras_proveedor.limpieza import (
    limpiar_proveedores,
    limpiar_bodegas,
    limpiar_ordenes_compra,
)
from pipeline_compras_proveedor.transformaciones import construir_fact_compras, COLUMNAS_FACT
from pipeline_compras_proveedor.validaciones import (
    validar_silver_compras,
    validar_dimensiones_compras,
    validar_fact_compras,
)


PROVEEDORES_BRUTOS = pd.DataFrame([
    {'id_proveedor_origen': 'PROV-001', 'rut_proveedor': '76.111.111-1', 'razon_social': 'TecnoAndes SpA',
     'email_contacto': 'ventas@tecnoandes.cl', 'region': 'Metropolitana', 'condicion_pago': '30 días',
     'categoria_proveedor': 'Nacional', 'estado_proveedor': 'ACTIVO', 'fecha_registro': '2023-03-01'},
    {'id_proveedor_origen': 'PROV-002', 'rut_proveedor': '77.222.222-2', 'razon_social': 'Importadora Sur',
     'email_contacto': 'contacto@impsur.cl', 'region': 'Biobío', 'condicion_pago': '60 días',
     'categoria_proveedor': 'Importado', 'estado_proveedor': 'ACTIVO', 'fecha_registro': '2023-06-15'},
    # Duplicado real de PROV-001 por mismo RUT con errores de digitación
    {'id_proveedor_origen': 'PROV-003', 'rut_proveedor': '76.111.111-1', 'razon_social': '  tecnoandes spa ',
     'email_contacto': 'VENTAS@TECNOANDES.COM', 'region': 'Metropolitana', 'condicion_pago': '30 días',
     'categoria_proveedor': 'Nacional', 'estado_proveedor': 'ACTIVO', 'fecha_registro': '2023-03-01'},
])

BODEGAS_BRUTAS = pd.DataFrame([
    {'id_bodega_origen': 'BOD-01', 'nombre_bodega': ' bodega central ', 'region': 'Metropolitana',
     'tipo_bodega': 'Centro de Distribución', 'capacidad_unidades': 40000, 'responsable': 'carlos mendieta'},
    {'id_bodega_origen': 'BOD-02', 'nombre_bodega': 'Bodega Sur', 'region': None,
     'tipo_bodega': 'Bodega Regional', 'capacidad_unidades': 15000, 'responsable': 'Paula Herrera'},
    # Duplicado con capacidad actualizada (debe quedar una sola fila con 45000)
    {'id_bodega_origen': 'BOD-01', 'nombre_bodega': 'Bodega Central', 'region': 'Metropolitana',
     'tipo_bodega': 'Centro de Distribución', 'capacidad_unidades': 45000, 'responsable': 'Carlos Mendieta'},
])

ORDENES_BRUTAS = pd.DataFrame([
    {'id_orden_compra': 'OC-000001', 'fecha_pedido': '05/03/2025', 'fecha_recepcion': '10/03/2025',
     'id_proveedor': 'PROV-003', 'id_bodega': 'BOD-01', 'sku_producto': 'WEB_0001', 'id_sucursal': 101,
     'cantidad_pedida': 10, 'cantidad_recibida': -10, 'costo_unitario': -250000, 'estado_orden': ' recibida '},
    {'id_orden_compra': 'OC-000002', 'fecha_pedido': '2025/04/07', 'fecha_recepcion': None,
     'id_proveedor': 'PROV-002', 'id_bodega': 'BOD-02', 'sku_producto': 'P_002', 'id_sucursal': None,
     'cantidad_pedida': 20, 'cantidad_recibida': 5, 'costo_unitario': 180000, 'estado_orden': 'CANCELADA'},
])

CLIENTES_MIN = pd.DataFrame([
    {'id_cliente_mkt': 'CLI-0001', 'nombre_completo': 'Ana Soto', 'email': 'ana@mail.cl',
     'rut_cliente': '11.111.111-1', 'fecha_registro': '2024-01-10'},
])

PRODUCTOS_MIN = pd.DataFrame([
    {'sku_sistema_tienda': 'P_001', 'sku_sistema_web': 'WEB_0001', 'nombre_producto': 'Notebook',
     'categoria': 'Tecnología', 'precio_unitario': 434000, 'sku_homologado': 'PROD-001'},
    {'sku_sistema_tienda': 'P_002', 'sku_sistema_web': 'WEB_0002', 'nombre_producto': 'Smartphone',
     'categoria': 'Tecnología', 'precio_unitario': 339000, 'sku_homologado': 'PROD-002'},
])

VENTAS_MIN = pd.DataFrame([
    {'id_transaccion': 'TRX-000001', 'fecha_venta': '2025-03-05 10:00:00', 'id_cliente': 'CLI-0001',
     'sku_producto': 'PROD-001', 'canal_venta': 'Tienda', 'id_sucursal': 101, 'cantidad': 1,
     'monto_total': 434000, 'estado_transaccion': 'COMPLETADA',
     'es_anulacion_o_devolucion': False, 'monto_total_limpio': 434000},
    {'id_transaccion': 'TRX-000002', 'fecha_venta': '2025-04-07 11:00:00', 'id_cliente': 'CLI-0001',
     'sku_producto': 'PROD-002', 'canal_venta': 'Web', 'id_sucursal': -1, 'cantidad': 1,
     'monto_total': 339000, 'estado_transaccion': 'COMPLETADA',
     'es_anulacion_o_devolucion': False, 'monto_total_limpio': 339000},
])

INVENTARIO_MIN = pd.DataFrame([
    {'codigo_producto': 'PROD-001', 'id_sucursal': 101, 'stock_disponible': 10,
     'nivel_reorden': 5, 'fecha_ultima_actualizacion': '2025-10-01'},
])


class TestLimpiezaCompras(unittest.TestCase):

    def test_limpieza_proveedores_bodegas_y_ordenes(self):
        df_prov, mapa_ids = limpiar_proveedores(PROVEEDORES_BRUTOS)
        df_bod = limpiar_bodegas(BODEGAS_BRUTAS)
        df_oc = limpiar_ordenes_compra(ORDENES_BRUTAS, mapa_ids).set_index('id_orden_compra')

        # Deduplicación proveedores por RUT y reasignación en OC-000001
        self.assertEqual(sorted(df_prov['id_proveedor_origen']), ['PROV-001', 'PROV-002'])
        self.assertEqual(df_oc.loc['OC-000001', 'id_proveedor'], 'PROV-001')

        # Bodegas: deduplicación keep='last' e imputación de región nula
        bod_idx = df_bod.set_index('id_bodega_origen')
        self.assertEqual(len(df_bod), 2)
        self.assertEqual(bod_idx.loc['BOD-01', 'capacidad_unidades'], 45000)
        self.assertEqual(bod_idx.loc['BOD-02', 'region'], 'Sin Región')

        # Fechas dd/mm/aaaa sin inversión + lead time
        self.assertEqual(df_oc.loc['OC-000001', 'fecha_pedido'], '2025-03-05 00:00:00')
        self.assertEqual(df_oc.loc['OC-000001', 'fecha_recepcion'], '2025-03-10 00:00:00')
        self.assertEqual(df_oc.loc['OC-000001', 'dias_entrega'], 5)

        # SKU WEB_0001 -> PROD-001, costos/cantidades negativos limpiados, CANCELADA con recepción 0
        self.assertEqual(df_oc.loc['OC-000001', 'sku_producto'], 'PROD-001')
        self.assertEqual(df_oc.loc['OC-000001', 'cantidad_recibida'], 10)
        self.assertEqual(df_oc.loc['OC-000001', 'costo_unitario'], 250000)
        self.assertEqual(df_oc.loc['OC-000001', 'monto_total_compra'], 2500000)
        self.assertEqual(df_oc.loc['OC-000002', 'cantidad_recibida'], 0)
        self.assertEqual(df_oc.loc['OC-000002', 'monto_total_compra'], 0)
        self.assertTrue(df_oc.loc['OC-000002', 'es_orden_cancelada'])
        self.assertEqual(df_oc.loc['OC-000002', 'id_sucursal'], -1)


class BaseCargaCompras(unittest.TestCase):
    """Prepara una copia temporal con las dimensiones conformadas cargadas en Gold."""

    def setUp(self):
        self.proyecto = crear_proyecto_temporal(elementos=('pipeline_ventas', 'pipeline_compras_proveedor'))
        self.bronze = os.path.join(self.proyecto, 'data', 'capa_bronze')
        self.silver = os.path.join(self.proyecto, 'data', 'capa_silver')
        self.db = os.path.join(self.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')

        # Cargar dimensiones conformadas mínimas via pipeline_ventas/02_carga.py
        for nombre, df in [('clientes', CLIENTES_MIN), ('productos', PRODUCTOS_MIN),
                           ('ventas', VENTAS_MIN), ('inventario', INVENTARIO_MIN)]:
            df.to_csv(os.path.join(self.silver, f'{nombre}_silver.csv'), index=False, encoding='utf-8-sig')
        ejecutar([os.path.join('pipeline_ventas', '02_carga.py')], cwd=self.proyecto)

        # Escribir datos Bronze iniciales de compras
        self.escribir_bronze_compras(PROVEEDORES_BRUTOS, BODEGAS_BRUTAS, ORDENES_BRUTAS)

    def tearDown(self):
        eliminar(self.proyecto)

    def escribir_bronze_compras(self, proveedores, bodegas, ordenes):
        proveedores.to_csv(os.path.join(self.bronze, 'proveedores_compras.csv'), index=False, encoding='utf-8-sig')
        bodegas.to_csv(os.path.join(self.bronze, 'bodegas_operaciones.csv'), index=False, encoding='utf-8-sig')
        ordenes.to_csv(os.path.join(self.bronze, 'ordenes_compra.csv'), index=False, encoding='utf-8-sig')

    def ejecutar_compras(self):
        ejecutar(['-m', 'pipeline_compras_proveedor'], cwd=self.proyecto)

    def leer(self, consulta):
        with sqlite3.connect(self.db) as con:
            return pd.read_sql(consulta, con)


class TestSCDTipo1Bodega(BaseCargaCompras):

    def test_una_fila_por_bodega_sin_columnas_historial(self):
        self.ejecutar_compras()
        dim = self.leer("SELECT * FROM dim_bodega")
        self.assertEqual(len(dim), 2)
        self.assertFalse(dim['id_bodega_origen'].duplicated().any())
        self.assertTrue({'fecha_inicio', 'fecha_fin', 'es_actual'}.isdisjoint(set(dim.columns)))

    def test_sobrescribe_atributos_preservando_sk_bodega_ante_reorden_y_altas(self):
        self.ejecutar_compras()
        antes = self.leer("SELECT id_bodega_origen, sk_bodega FROM dim_bodega").set_index('id_bodega_origen')

        nueva = pd.DataFrame([{
            'id_bodega_origen': 'BOD-03', 'nombre_bodega': 'Bodega Norte', 'region': 'Antofagasta',
            'tipo_bodega': 'Cross-Docking', 'capacidad_unidades': 20000, 'responsable': 'Luis Mora',
        }])
        reordenadas = pd.concat([nueva, BODEGAS_BRUTAS.iloc[::-1].copy()], ignore_index=True)
        reordenadas.loc[reordenadas['id_bodega_origen'] == 'BOD-01', 'capacidad_unidades'] = 60000
        self.escribir_bronze_compras(PROVEEDORES_BRUTOS, reordenadas, ORDENES_BRUTAS)
        self.ejecutar_compras()

        despues = self.leer("SELECT * FROM dim_bodega").set_index('id_bodega_origen')
        self.assertEqual(len(despues), 3)
        self.assertEqual(despues.loc['BOD-01', 'sk_bodega'], antes.loc['BOD-01', 'sk_bodega'])
        self.assertEqual(despues.loc['BOD-02', 'sk_bodega'], antes.loc['BOD-02', 'sk_bodega'])
        self.assertEqual(despues.loc['BOD-01', 'capacidad_unidades'], 60000)
        self.assertEqual(despues.loc['BOD-03', 'sk_bodega'], 3)


class TestSCDTipo2Proveedor(BaseCargaCompras):

    def test_recarga_sin_cambios_es_idempotente(self):
        self.ejecutar_compras()
        antes = self.leer("SELECT * FROM dim_proveedor ORDER BY sk_proveedor")
        self.ejecutar_compras()
        despues = self.leer("SELECT * FROM dim_proveedor ORDER BY sk_proveedor")
        pd.testing.assert_frame_equal(antes, despues)

    def test_cambio_condicion_pago_versiona_y_preserva_historial_en_fact(self):
        self.ejecutar_compras()
        sk_hist = self.leer(
            "SELECT sk_proveedor FROM dim_proveedor WHERE id_proveedor_origen='PROV-001' AND es_actual=1"
        )['sk_proveedor'].iloc[0]

        # PROV-001 cambia condición de pago (30 días -> 90 días) y llega una nueva OC-000003
        prov_mod = PROVEEDORES_BRUTOS.copy()
        prov_mod.loc[prov_mod['rut_proveedor'] == '76.111.111-1', 'condicion_pago'] = '90 días'
        nueva_oc = pd.DataFrame([{
            'id_orden_compra': 'OC-000003', 'fecha_pedido': '2025-05-12', 'fecha_recepcion': '2025-05-16',
            'id_proveedor': 'PROV-001', 'id_bodega': 'BOD-01', 'sku_producto': 'PROD-001', 'id_sucursal': 101,
            'cantidad_pedida': 15, 'cantidad_recibida': 15, 'costo_unitario': 240000, 'estado_orden': 'RECIBIDA',
        }])
        ordenes_nuevas = pd.concat([ORDENES_BRUTAS, nueva_oc], ignore_index=True)
        self.escribir_bronze_compras(prov_mod, BODEGAS_BRUTAS, ordenes_nuevas)
        self.ejecutar_compras()

        versiones = self.leer(
            "SELECT * FROM dim_proveedor WHERE id_proveedor_origen='PROV-001' ORDER BY sk_proveedor"
        )
        self.assertEqual(len(versiones), 2)
        antigua, vigente = versiones.iloc[0], versiones.iloc[1]
        self.assertEqual((antigua['condicion_pago'], antigua['es_actual']), ('30 días', 0))
        self.assertIsNotNone(antigua['fecha_fin'])
        self.assertEqual((vigente['condicion_pago'], vigente['es_actual']), ('90 días', 1))
        self.assertTrue(pd.isna(vigente['fecha_fin']))
        self.assertEqual(antigua['fecha_fin'], vigente['fecha_inicio'])

        # OC-000001 (histórica) conserva sk_hist; OC-000003 (nueva) apunta a vigente['sk_proveedor']
        fact = self.leer("SELECT * FROM fact_compras_proveedor").set_index('id_orden_compra')
        self.assertEqual(len(fact), 3)
        self.assertEqual(fact.loc['OC-000001', 'sk_proveedor'], sk_hist)
        self.assertEqual(fact.loc['OC-000003', 'sk_proveedor'], vigente['sk_proveedor'])

    def test_baja_y_reactivacion_proveedor_sin_solapar_fechas(self):
        self.ejecutar_compras()
        sin_prov2 = PROVEEDORES_BRUTOS[PROVEEDORES_BRUTOS['id_proveedor_origen'] != 'PROV-002']
        self.escribir_bronze_compras(sin_prov2, BODEGAS_BRUTAS, ORDENES_BRUTAS)
        self.ejecutar_compras()

        cerrado = self.leer("SELECT * FROM dim_proveedor WHERE id_proveedor_origen='PROV-002'")
        self.assertEqual(cerrado['es_actual'].iloc[0], 0)
        self.assertIsNotNone(cerrado['fecha_fin'].iloc[0])

        # Reaparece PROV-002
        self.escribir_bronze_compras(PROVEEDORES_BRUTOS, BODEGAS_BRUTAS, ORDENES_BRUTAS)
        self.ejecutar_compras()
        versiones = self.leer(
            "SELECT * FROM dim_proveedor WHERE id_proveedor_origen='PROV-002' ORDER BY sk_proveedor"
        )
        self.assertEqual(len(versiones), 2)
        self.assertEqual(versiones.iloc[0]['fecha_fin'], versiones.iloc[1]['fecha_inicio'])
        self.assertEqual(versiones.iloc[1]['es_actual'], 1)


class TestValidacionesCompras(unittest.TestCase):

    def setUp(self):
        self.df_prov, mapa = limpiar_proveedores(PROVEEDORES_BRUTOS)
        self.df_bod = limpiar_bodegas(BODEGAS_BRUTAS)
        self.df_oc = limpiar_ordenes_compra(ORDENES_BRUTAS, mapa)
        self.dims = {
            'dim_proveedor': pd.DataFrame([
                {'sk_proveedor': 1, 'id_proveedor_origen': 'PROV-001', 'fecha_inicio': '2023-03-01',
                 'fecha_fin': None, 'es_actual': 1},
                {'sk_proveedor': 2, 'id_proveedor_origen': 'PROV-002', 'fecha_inicio': '2023-06-15',
                 'fecha_fin': None, 'es_actual': 1},
            ]),
            'dim_bodega': pd.DataFrame([
                {'sk_bodega': 1, 'id_bodega_origen': 'BOD-01'},
                {'sk_bodega': 2, 'id_bodega_origen': 'BOD-02'},
            ]),
            'dim_producto': pd.DataFrame([
                {'sk_producto': 1, 'sku_homologado': 'PROD-001'},
                {'sk_producto': 2, 'sku_homologado': 'PROD-002'},
            ]),
            'dim_sucursal': pd.DataFrame([
                {'sk_sucursal': 1, 'id_sucursal': 101},
                {'sk_sucursal': 2, 'id_sucursal': -1},
            ]),
            'dim_estado_orden': pd.DataFrame([
                {'sk_estado_orden': 1, 'codigo_estado': 'CANCELADA', 'descripcion_estado': 'Orden cancelada', 'es_cancelada': 1},
                {'sk_estado_orden': 2, 'codigo_estado': 'RECIBIDA', 'descripcion_estado': 'Orden recibida completa', 'es_cancelada': 0},
            ]),
            'dim_tiempo': pd.DataFrame([
                {'sk_tiempo': 20250305}, {'sk_tiempo': 20250310}, {'sk_tiempo': 20250407},
            ]),
        }
        self.fact = construir_fact_compras(self.df_oc, self.dims, fecha_carga='2025-01-01 00:00:00')

    def test_validaciones_ok(self):
        self.assertEqual(list(self.fact.columns), COLUMNAS_FACT)
        self.assertTrue({'estado_orden', 'es_orden_cancelada'}.isdisjoint(set(self.fact.columns)))
        validar_silver_compras(self.df_prov, self.df_bod, self.df_oc)
        validar_dimensiones_compras(
            self.dims['dim_proveedor'], self.dims['dim_bodega'], self.dims,
            dim_estado_orden=self.dims['dim_estado_orden'],
        )
        validar_fact_compras(self.fact, self.df_oc, self.dims)

    def test_detecta_errores_en_fact_y_dimensiones(self):
        # Descuadre de monto
        with self.assertRaises(ValueError):
            validar_fact_compras(self.fact.assign(monto_total_compra=1), self.df_oc, self.dims)
        # Llave huérfana en sk_bodega
        with self.assertRaises(ValueError):
            validar_fact_compras(self.fact.assign(sk_bodega=999), self.df_oc, self.dims)
        # Doble versión vigente SCD2
        prov_mal = pd.concat([self.dims['dim_proveedor'], self.dims['dim_proveedor'].iloc[[0]].assign(sk_proveedor=9)],
                             ignore_index=True)
        with self.assertRaises(ValueError):
            validar_dimensiones_compras(prov_mal, self.dims['dim_bodega'], self.dims)
        # Duplicado en SCD1
        bod_mal = pd.concat([self.dims['dim_bodega'], self.dims['dim_bodega'].iloc[[0]].assign(sk_bodega=9)],
                            ignore_index=True)
        with self.assertRaises(ValueError):
            validar_dimensiones_compras(self.dims['dim_proveedor'], bod_mal, self.dims)


class TestComprasExtremoAExtremo(unittest.TestCase):
    """Prueba en blanco completa del proyecto verificando fact_compras_proveedor y sus SQL."""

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

    def test_conteos_y_pipeline_completo(self):
        self.assertIn('PIPELINE ETL COMPLETADO EXITOSAMENTE', self.salida)
        self.assertEqual(self.contar('dim_proveedor'), 20)
        self.assertEqual(self.contar('dim_bodega'), 5)
        self.assertEqual(self.contar('fact_compras_proveedor'), 900)
        # Los datos previos de ventas y devoluciones mantienen consistencia multi-año
        self.assertEqual(self.contar('fact_ventas'), 2900)
        self.assertEqual(self.contar('fact_devoluciones'), 121)

    def test_consultas_sql_de_compras_proveedor(self):
        ruta = os.path.join(
            self.proyecto, 'pipeline_compras_proveedor', 'sql', '05_consultas_compras_proveedor.sql'
        )
        with open(ruta, encoding='utf-8') as f:
            sin_comentarios = '\n'.join(l for l in f.read().splitlines() if not l.strip().startswith('--'))
        sentencias = [s for s in sin_comentarios.split(';') if s.strip()]
        resultados = [pd.read_sql(s, self.con) for s in sentencias]
        self.assertEqual(len(resultados), 12)
        # A1: 900 órdenes (2023-2025)
        self.assertEqual(resultados[0].iloc[0, 0], 900)
        # A2: sin duplicados de id_orden_compra ni sk_compra
        self.assertTrue(resultados[1].empty and resultados[2].empty)
        # A3: 0 huérfanos en las 7 llaves foráneas
        self.assertEqual(resultados[3].iloc[0].tolist(), [0, 0, 0, 0, 0, 0, 0])
        # A4 y A5: unicidad SCD2 y SCD1
        self.assertTrue(resultados[4].empty and resultados[5].empty)
        # A6: 0 cantidades/montos inválidos
        self.assertEqual(resultados[6].iloc[0].tolist(), [0, 0, 0, 0])


if __name__ == '__main__':
    unittest.main()
