"""Pruebas de Slowly Changing Dimensions en pipeline_ventas/02_carga.py.

- SCD Tipo 1: dim_producto (sobrescribe el valor sin historial, preservando sk_producto
  y deduplicando por sku_homologado).
- SCD Tipo 2: dim_cliente (surrogate key, fecha_inicio, fecha_fin, es_actual,
  reactivación sin solapar fechas y preservación histórica en fact_ventas).

Se usan datos Silver de prueba pequeños, escritos en una copia temporal del proyecto.
"""

import os
import sqlite3
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar

CLIENTES = pd.DataFrame([
    {'id_cliente_mkt': 'CLI-0001', 'nombre_completo': 'Ana Soto', 'email': 'ana@mail.cl',
     'rut_cliente': '11.111.111-1', 'fecha_registro': '2024-01-10'},
    {'id_cliente_mkt': 'CLI-0002', 'nombre_completo': 'Juan Díaz', 'email': 'juan@mail.cl',
     'rut_cliente': '22.222.222-2', 'fecha_registro': None},
    {'id_cliente_mkt': 'CLI-0003', 'nombre_completo': 'Sofía Rojas', 'email': 'sofia@mail.cl',
     'rut_cliente': '33.333.333-3', 'fecha_registro': '2023-06-01'},
])

PRODUCTOS = pd.DataFrame([
    {'sku_sistema_tienda': 'P_001', 'sku_sistema_web': 'P-001', 'nombre_producto': 'Notebook',
     'categoria': 'Tecnología', 'precio_unitario': 434000, 'sku_homologado': 'PROD-001'},
    {'sku_sistema_tienda': 'PROD-002', 'sku_sistema_web': 'PROD_002', 'nombre_producto': 'Smartphone',
     'categoria': 'Tecnología', 'precio_unitario': 339000, 'sku_homologado': 'PROD-002'},
    # Mismo producto informado por otro sistema: debe colapsar en una sola fila
    {'sku_sistema_tienda': 'SKU0002', 'sku_sistema_web': 'WEB_0002', 'nombre_producto': 'Smartphone',
     'categoria': 'Tecnología', 'precio_unitario': 339000, 'sku_homologado': 'PROD-002'},
])

VENTAS = pd.DataFrame([
    {'id_transaccion': 'TRX-000001', 'fecha_venta': '2025-03-20 10:00:00', 'id_cliente': 'CLI-0001',
     'sku_producto': 'PROD-001', 'canal_venta': 'Tienda', 'id_sucursal': 101, 'cantidad': 1,
     'monto_total': 434000, 'estado_transaccion': 'COMPLETADA',
     'es_anulacion_o_devolucion': False, 'monto_total_limpio': 434000},
    {'id_transaccion': 'TRX-000002', 'fecha_venta': '2025-04-02 12:30:00', 'id_cliente': 'CLI-0002',
     'sku_producto': 'PROD-002', 'canal_venta': 'Web', 'id_sucursal': -1, 'cantidad': 2,
     'monto_total': -678000, 'estado_transaccion': 'ANULADA',
     'es_anulacion_o_devolucion': True, 'monto_total_limpio': 678000},
])

INVENTARIO = pd.DataFrame([
    {'codigo_producto': 'PROD-001', 'id_sucursal': 101, 'stock_disponible': 10,
     'nivel_reorden': 5, 'fecha_ultima_actualizacion': '2025-10-01'},
])


class BaseCargaGold(unittest.TestCase):
    """Crea una copia temporal con 02_carga.py y datos Silver de prueba."""

    def setUp(self):
        self.proyecto = crear_proyecto_temporal(elementos=('pipeline_ventas',))
        self.silver = os.path.join(self.proyecto, 'data', 'capa_silver')
        self.db = os.path.join(self.proyecto, 'data', 'capa_gold', 'dataretail360_gold.db')
        self.escribir_silver(CLIENTES, PRODUCTOS, VENTAS, INVENTARIO)

    def tearDown(self):
        eliminar(self.proyecto)

    def escribir_silver(self, clientes, productos, ventas, inventario):
        for nombre, df in [('clientes', clientes), ('productos', productos),
                           ('ventas', ventas), ('inventario', inventario)]:
            df.to_csv(os.path.join(self.silver, f'{nombre}_silver.csv'), index=False, encoding='utf-8-sig')

    def cargar_gold(self):
        ejecutar([os.path.join('pipeline_ventas', '02_carga.py')], cwd=self.proyecto)

    def leer(self, consulta):
        with sqlite3.connect(self.db) as con:
            return pd.read_sql(consulta, con)


class TestSCDTipo1Producto(BaseCargaGold):

    def test_una_fila_por_producto_con_surrogate_key_unica(self):
        self.cargar_gold()
        dim = self.leer("SELECT * FROM dim_producto")
        self.assertEqual(len(dim), 2)
        self.assertFalse(dim['sku_homologado'].duplicated().any())
        self.assertEqual(sorted(dim['sk_producto']), [1, 2])

    def test_sin_columnas_de_historial(self):
        self.cargar_gold()
        columnas = set(self.leer("SELECT * FROM dim_producto").columns)
        self.assertTrue({'fecha_inicio', 'fecha_fin', 'es_actual'}.isdisjoint(columnas))

    def test_cambio_de_atributo_sobrescribe_sin_historial(self):
        self.cargar_gold()
        sk_antes = self.leer("SELECT sk_producto FROM dim_producto WHERE sku_homologado='PROD-001'")

        productos = PRODUCTOS.copy()
        productos.loc[productos['sku_homologado'] == 'PROD-001', ['precio_unitario', 'categoria']] = \
            [499000, 'Computación']
        self.escribir_silver(CLIENTES, productos, VENTAS, INVENTARIO)
        self.cargar_gold()

        fila = self.leer("SELECT * FROM dim_producto WHERE sku_homologado='PROD-001'")
        self.assertEqual(len(fila), 1, "SCD1 no debe conservar versiones anteriores")
        self.assertEqual(fila['precio_unitario'].iloc[0], 499000)
        self.assertEqual(fila['categoria'].iloc[0], 'Computación')
        self.assertEqual(fila['sk_producto'].iloc[0], sk_antes['sk_producto'].iloc[0])
        self.assertEqual(len(self.leer("SELECT * FROM dim_producto")), 2)

    def test_fact_ventas_apunta_al_valor_actualizado(self):
        productos = PRODUCTOS.copy()
        productos.loc[productos['sku_homologado'] == 'PROD-001', 'precio_unitario'] = 499000
        self.escribir_silver(CLIENTES, productos, VENTAS, INVENTARIO)
        self.cargar_gold()
        precio = self.leer(
            "SELECT p.precio_unitario FROM fact_ventas f JOIN dim_producto p ON f.sk_producto = p.sk_producto "
            "WHERE f.id_transaccion = 'TRX-000001'")
        self.assertEqual(precio['precio_unitario'].iloc[0], 499000)

    def test_preserva_sk_producto_ante_reorden_y_altas(self):
        """SCD1 conserva la sk_producto original incluso si cambia el orden o entran SKUs nuevos."""
        self.cargar_gold()
        antes = self.leer("SELECT sku_homologado, sk_producto FROM dim_producto").set_index('sku_homologado')

        # Invertir orden de productos, actualizar precio de PROD-001 y agregar PROD-003 al principio
        nuevo = pd.DataFrame([
            {'sku_sistema_tienda': 'P_003', 'sku_sistema_web': 'P-003', 'nombre_producto': 'Tablet',
             'categoria': 'Tecnología', 'precio_unitario': 250000, 'sku_homologado': 'PROD-003'},
        ])
        reordenados = pd.concat([nuevo, PRODUCTOS.iloc[::-1].copy()], ignore_index=True)
        reordenados.loc[reordenados['sku_homologado'] == 'PROD-001', 'precio_unitario'] = 510000
        self.escribir_silver(CLIENTES, reordenados, VENTAS, INVENTARIO)
        self.cargar_gold()

        despues = self.leer("SELECT * FROM dim_producto").set_index('sku_homologado')
        self.assertEqual(despues.loc['PROD-001', 'sk_producto'], antes.loc['PROD-001', 'sk_producto'])
        self.assertEqual(despues.loc['PROD-002', 'sk_producto'], antes.loc['PROD-002', 'sk_producto'])
        self.assertEqual(despues.loc['PROD-001', 'precio_unitario'], 510000)
        self.assertEqual(despues.loc['PROD-003', 'sk_producto'], 3)

    def test_deduplica_por_sku_homologado_con_atributos_en_conflicto(self):
        """Si un SKU viene repetido con distinto precio en Silver, queda una sola fila en dim_producto."""
        productos = PRODUCTOS.copy()
        productos.loc[2, 'precio_unitario'] = 359000  # segundo registro de PROD-002 con precio actualizado
        self.escribir_silver(CLIENTES, productos, VENTAS, INVENTARIO)
        self.cargar_gold()

        dim = self.leer("SELECT * FROM dim_producto")
        self.assertEqual(len(dim), 2)
        self.assertFalse(dim['sku_homologado'].duplicated().any())
        self.assertEqual(dim.set_index('sku_homologado').loc['PROD-002', 'precio_unitario'], 359000)
        self.assertEqual(len(self.leer("SELECT * FROM fact_ventas")), len(VENTAS))


class TestSCDTipo2Cliente(BaseCargaGold):

    def test_columnas_scd2_presentes(self):
        self.cargar_gold()
        columnas = set(self.leer("SELECT * FROM dim_cliente").columns)
        self.assertTrue({'sk_cliente', 'id_cliente_origen', 'fecha_inicio', 'fecha_fin', 'es_actual'} <= columnas)

    def test_surrogate_key_unica_y_una_version_vigente_por_cliente(self):
        self.cargar_gold()
        dim = self.leer("SELECT * FROM dim_cliente")
        self.assertFalse(dim['sk_cliente'].duplicated().any())
        vigentes = dim[dim['es_actual'] == 1]
        self.assertFalse(vigentes['id_cliente_origen'].duplicated().any())
        self.assertEqual(set(vigentes['id_cliente_origen']), set(CLIENTES['id_cliente_mkt']))

    def test_version_vigente_sin_fecha_fin(self):
        self.cargar_gold()
        vigentes = self.leer("SELECT * FROM dim_cliente WHERE es_actual = 1")
        self.assertTrue(vigentes['fecha_fin'].isna().all())

    def test_fecha_inicio_desde_registro_o_valor_por_defecto(self):
        self.cargar_gold()
        dim = self.leer("SELECT id_cliente_origen, fecha_inicio FROM dim_cliente").set_index('id_cliente_origen')
        self.assertEqual(dim.loc['CLI-0001', 'fecha_inicio'], '2024-01-10')
        self.assertEqual(dim.loc['CLI-0002', 'fecha_inicio'], '2025-01-01')

    def test_recarga_sin_cambios_es_idempotente(self):
        self.cargar_gold()
        antes = self.leer("SELECT * FROM dim_cliente ORDER BY sk_cliente")
        self.cargar_gold()
        despues = self.leer("SELECT * FROM dim_cliente ORDER BY sk_cliente")
        pd.testing.assert_frame_equal(antes, despues)

    def cambiar_email_ana(self):
        self.cargar_gold()
        clientes = CLIENTES.copy()
        clientes.loc[clientes['id_cliente_mkt'] == 'CLI-0001', 'email'] = 'ana.nuevo@mail.cl'
        self.escribir_silver(clientes, PRODUCTOS, VENTAS, INVENTARIO)
        self.cargar_gold()

    def test_cambio_de_atributo_conserva_historial(self):
        """Un cambio de atributo cierra la versión vigente y abre una nueva."""
        self.cambiar_email_ana()

        versiones = self.leer(
            "SELECT * FROM dim_cliente WHERE id_cliente_origen = 'CLI-0001' ORDER BY sk_cliente")
        self.assertEqual(len(versiones), 2, "Debe existir la versión histórica y la vigente")
        historica, vigente = versiones.iloc[0], versiones.iloc[1]
        self.assertEqual((historica['email'], historica['es_actual']), ('ana@mail.cl', 0))
        self.assertIsNotNone(historica['fecha_fin'])
        self.assertEqual((vigente['email'], vigente['es_actual']), ('ana.nuevo@mail.cl', 1))
        self.assertTrue(pd.isna(vigente['fecha_fin']))
        self.assertEqual(historica['fecha_fin'], vigente['fecha_inicio'])
        # Los demás clientes no se versionan
        self.assertEqual(len(self.leer("SELECT * FROM dim_cliente")), len(CLIENTES) + 1)

    def test_cliente_que_desaparece_de_silver_se_cierra(self):
        """Un ID que deja de existir (p. ej. duplicado fusionado por RUT) no debe quedar vigente."""
        self.cargar_gold()
        clientes = CLIENTES[CLIENTES['id_cliente_mkt'] != 'CLI-0003']
        self.escribir_silver(clientes, PRODUCTOS, VENTAS, INVENTARIO)
        self.cargar_gold()
        fila = self.leer("SELECT * FROM dim_cliente WHERE id_cliente_origen = 'CLI-0003'")
        self.assertEqual(len(fila), 1, "La versión histórica se conserva")
        self.assertEqual(fila['es_actual'].iloc[0], 0)
        self.assertIsNotNone(fila['fecha_fin'].iloc[0])
        vigentes = self.leer("SELECT id_cliente_origen FROM dim_cliente WHERE es_actual = 1")
        self.assertEqual(sorted(vigentes['id_cliente_origen']), ['CLI-0001', 'CLI-0002'])

    def test_hechos_historicos_conservan_sk_y_nuevos_usan_vigente(self):
        """SCD2: ventas previas conservan su versión histórica; ventas nuevas usan la versión vigente."""
        self.cargar_gold()
        sk_historica = self.leer(
            "SELECT sk_cliente FROM dim_cliente WHERE id_cliente_origen='CLI-0001' AND es_actual=1"
        )['sk_cliente'].iloc[0]

        # Ana cambia de email y realiza una nueva compra (TRX-000003)
        clientes = CLIENTES.copy()
        clientes.loc[clientes['id_cliente_mkt'] == 'CLI-0001', 'email'] = 'ana.nuevo@mail.cl'
        nueva_venta = pd.DataFrame([{
            'id_transaccion': 'TRX-000003', 'fecha_venta': '2025-05-10 09:00:00', 'id_cliente': 'CLI-0001',
            'sku_producto': 'PROD-001', 'canal_venta': 'Web', 'id_sucursal': -1, 'cantidad': 1,
            'monto_total': 434000, 'estado_transaccion': 'COMPLETADA',
            'es_anulacion_o_devolucion': False, 'monto_total_limpio': 434000,
        }])
        ventas_con_nueva = pd.concat([VENTAS, nueva_venta], ignore_index=True)
        self.escribir_silver(clientes, PRODUCTOS, ventas_con_nueva, INVENTARIO)
        self.cargar_gold()

        fact = self.leer("SELECT * FROM fact_ventas").set_index('id_transaccion')
        self.assertEqual(len(fact), len(ventas_con_nueva), "El historial no debe duplicar filas de hechos")
        sk_vigente = self.leer(
            "SELECT sk_cliente FROM dim_cliente WHERE id_cliente_origen='CLI-0001' AND es_actual=1"
        )['sk_cliente'].iloc[0]
        self.assertNotEqual(sk_historica, sk_vigente)
        self.assertEqual(fact.loc['TRX-000001', 'sk_cliente'], sk_historica)
        self.assertEqual(fact.loc['TRX-000003', 'sk_cliente'], sk_vigente)

    def test_reactivacion_cliente_cerrado_no_solapa_vigencia(self):
        """Si un cliente cerrado vuelve a aparecer en Silver, abre vigencia desde fecha_proceso."""
        self.cargar_gold()
        sin_sofia = CLIENTES[CLIENTES['id_cliente_mkt'] != 'CLI-0003']
        self.escribir_silver(sin_sofia, PRODUCTOS, VENTAS, INVENTARIO)
        self.cargar_gold()

        # Reaparece Sofía en una carga posterior
        self.escribir_silver(CLIENTES, PRODUCTOS, VENTAS, INVENTARIO)
        self.cargar_gold()

        versiones = self.leer(
            "SELECT * FROM dim_cliente WHERE id_cliente_origen = 'CLI-0003' ORDER BY sk_cliente")
        self.assertEqual(len(versiones), 2)
        cerrada, reactivada = versiones.iloc[0], versiones.iloc[1]
        self.assertEqual(cerrada['es_actual'], 0)
        self.assertEqual(reactivada['es_actual'], 1)
        self.assertEqual(reactivada['fecha_inicio'], cerrada['fecha_fin'])
        self.assertTrue(pd.isna(reactivada['fecha_fin']))


if __name__ == '__main__':
    unittest.main()
