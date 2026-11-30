"""Pruebas de pipeline_ventas/01_limpieza.py (Bronze -> Silver) con datos Bronze de prueba.

Cubre: lectura explícita de formatos de fecha, homologación de SKUs (incluyendo WEB_),
deduplicación de clientes por RUT con reasignación de IDs en ventas y la bandera
es_anulacion_o_devolucion. También verifica que 02_carga.py cree la carpeta logs/ si no existe.
"""

import os
import unittest

import pandas as pd

from utilidades import crear_proyecto_temporal, ejecutar, eliminar

CLIENTES = pd.DataFrame([
    {'id_cliente_mkt': 'CLI-0001', 'nombre_completo': 'Carlos Pérez', 'email': 'carlos.pérez@gmail.com',
     'rut_cliente': '11.111.111-1', 'fecha_registro': '2024-01-10'},
    # Persona distinta con el mismo email (mismo nombre): NO es duplicado
    {'id_cliente_mkt': 'CLI-0002', 'nombre_completo': 'Carlos Pérez', 'email': 'carlos.pérez@gmail.com',
     'rut_cliente': '22.222.222-2', 'fecha_registro': '2024-02-10'},
    # Duplicado real de CLI-0001 (mismo RUT, error de digitación)
    {'id_cliente_mkt': 'CLI-0003', 'nombre_completo': 'carlos pérez', 'email': 'carlos.pérez@gmail.com.cl',
     'rut_cliente': '11.111.111-1', 'fecha_registro': '2024-01-10'},
])

PRODUCTOS = pd.DataFrame([
    {'sku_sistema_tienda': 'P_001', 'sku_sistema_web': 'P-001', 'nombre_producto': 'Notebook',
     'categoria': 'Tecnología', 'precio_unitario': 434000},
    {'sku_sistema_tienda': 'WEB_0006', 'sku_sistema_web': 'WEB_0006', 'nombre_producto': 'Cafetera',
     'categoria': None, 'precio_unitario': 71000},
])


def venta(id_trx, fecha, id_cliente, monto, estado):
    return {'id_transaccion': id_trx, 'fecha_venta': fecha, 'id_cliente': id_cliente, 'sku_producto': 'P_001',
            'canal_venta': 'Tienda Física', 'id_sucursal': 101, 'cantidad': 1, 'monto_total': monto,
            'estado_transaccion': estado}


VENTAS = pd.DataFrame([
    venta('TRX-1', '2025-03-20 14:05:00', 'CLI-0001', 1000, 'COMPLETADA'),
    venta('TRX-2', '05/03/2025', 'CLI-0003', -2000, 'COMPLETADA'),   # dd/mm/aaaa, día <= 12
    venta('TRX-3', '25/03/2025', 'CLI-0002', 3000, 'ANULADA'),       # dd/mm/aaaa, día > 12
    venta('TRX-4', '2025/04/07', None, 0, 'COMPLETADA'),             # aaaa/mm/dd, monto cero
    venta('TRX-5', 'fecha-invalida', 'CLI-0002', 4000, 'PENDIENTE'),
])

INVENTARIO = pd.DataFrame([
    {'codigo_producto': 'P_001', 'id_sucursal': 101, 'stock_disponible': -3, 'nivel_reorden': 15,
     'fecha_ultima_actualizacion': '2025-10-01'},
])


class TestLimpieza(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.proyecto = crear_proyecto_temporal(elementos=('pipeline_ventas',))
        bronze = os.path.join(cls.proyecto, 'data', 'capa_bronze')
        CLIENTES.to_csv(os.path.join(bronze, 'clientes_marketing.csv'), index=False, encoding='utf-8-sig')
        PRODUCTOS.to_excel(os.path.join(bronze, 'productos_catalogo.xlsx'), index=False)
        VENTAS.to_csv(os.path.join(bronze, 'ventas_comercial.csv'), index=False, encoding='utf-8-sig')
        INVENTARIO.to_csv(os.path.join(bronze, 'inventario_operaciones.csv'), index=False, encoding='utf-8-sig')
        ejecutar([os.path.join('pipeline_ventas', '01_limpieza.py')], cwd=cls.proyecto)
        silver = os.path.join(cls.proyecto, 'data', 'capa_silver')
        cls.clientes = pd.read_csv(os.path.join(silver, 'clientes_silver.csv'))
        cls.productos = pd.read_csv(os.path.join(silver, 'productos_silver.csv'))
        cls.ventas = pd.read_csv(os.path.join(silver, 'ventas_silver.csv')).set_index('id_transaccion')

    @classmethod
    def tearDownClass(cls):
        eliminar(cls.proyecto)

    # --- Fechas ---
    def test_fechas_por_formato(self):
        self.assertEqual(self.ventas.loc['TRX-1', 'fecha_venta'], '2025-03-20 14:05:00')
        self.assertEqual(self.ventas.loc['TRX-2', 'fecha_venta'], '2025-03-05 00:00:00')  # no 2025-05-03
        self.assertEqual(self.ventas.loc['TRX-3', 'fecha_venta'], '2025-03-25 00:00:00')
        self.assertEqual(self.ventas.loc['TRX-4', 'fecha_venta'], '2025-04-07 00:00:00')

    def test_fecha_invalida_se_imputa(self):
        self.assertEqual(self.ventas.loc['TRX-5', 'fecha_venta'], '1900-01-01 00:00:00')

    # --- Clientes ---
    def test_deduplicacion_solo_por_rut(self):
        self.assertEqual(sorted(self.clientes['id_cliente_mkt']), ['CLI-0001', 'CLI-0002'])
        self.assertTrue(self.clientes['rut_cliente'].is_unique)

    def test_ventas_de_duplicados_reasignadas(self):
        self.assertEqual(self.ventas.loc['TRX-2', 'id_cliente'], 'CLI-0001')
        self.assertEqual(self.ventas.loc['TRX-3', 'id_cliente'], 'CLI-0002')
        self.assertTrue(pd.isna(self.ventas.loc['TRX-4', 'id_cliente']))

    # --- Productos ---
    def test_homologacion_sku_incluye_web_y_categoria_nula(self):
        prods = self.productos.set_index('sku_sistema_tienda')
        self.assertEqual(prods.loc['P_001', 'sku_homologado'], 'PROD-001')
        self.assertEqual(prods.loc['WEB_0006', 'sku_homologado'], 'PROD-006')
        self.assertEqual(prods.loc['WEB_0006', 'categoria'], 'Sin Categoría')

    # --- Anulaciones / devoluciones ---
    def test_bandera_anulacion_o_devolucion(self):
        bandera = self.ventas['es_anulacion_o_devolucion']
        self.assertTrue(bandera['TRX-2'])    # monto negativo
        self.assertTrue(bandera['TRX-3'])    # estado ANULADA con monto positivo
        self.assertFalse(bandera['TRX-4'])   # monto cero: error de registro, no anulación
        self.assertFalse(bandera['TRX-1'])
        self.assertFalse(bandera['TRX-5'])


class TestCargaCreaLogs(unittest.TestCase):

    def test_02_carga_crea_carpeta_logs(self):
        proyecto = crear_proyecto_temporal()
        try:
            ejecutar(['generar_datos.py'], cwd=proyecto)
            ejecutar([os.path.join('pipeline_ventas', '01_limpieza.py')], cwd=proyecto)
            eliminar(os.path.join(proyecto, 'logs'))
            ejecutar([os.path.join('pipeline_ventas', '02_carga.py')], cwd=proyecto)
            self.assertTrue(os.path.isfile(os.path.join(proyecto, 'logs', 'etl_process.log')))
        finally:
            eliminar(proyecto)


if __name__ == '__main__':
    unittest.main()
