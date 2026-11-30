"""Pruebas unitarias de pipeline_ventas/validaciones.py."""

import unittest
import pandas as pd

import utilidades  # agrega la raíz del proyecto a sys.path

from pipeline_ventas.validaciones import (
    validar_silver,
    validar_dimensiones,
    validar_fact_ventas,
)


def datos_silver_validos():
    clientes = pd.DataFrame([
        {'id_cliente_mkt': 'CLI-1', 'nombre_completo': 'Ana Soto', 'email': 'ana@mail.cl',
         'rut_cliente': '11.111.111-1', 'fecha_registro': '2024-01-10'},
    ])
    productos = pd.DataFrame([
        {'sku_homologado': 'PROD-001', 'nombre_producto': 'Notebook',
         'categoria': 'Tecnología', 'precio_unitario': 434000},
    ])
    ventas = pd.DataFrame([
        {'id_transaccion': 'TRX-1', 'fecha_venta': '2025-03-20 10:00:00', 'id_cliente': 'CLI-1',
         'sku_producto': 'PROD-001', 'canal_venta': 'Tienda Física', 'id_sucursal': 101, 'cantidad': 1,
         'monto_total': 434000, 'estado_transaccion': 'COMPLETADA',
         'es_anulacion_o_devolucion': False, 'monto_total_limpio': 434000},
    ])
    inventario = pd.DataFrame([
        {'codigo_producto': 'PROD-001', 'id_sucursal': 101, 'stock_disponible': 10},
    ])
    return clientes, productos, ventas, inventario


def dims_validas():
    return {
        'dim_cliente': pd.DataFrame([
            {'sk_cliente': 1, 'id_cliente_origen': 'CLI-1', 'nombre_completo': 'Ana Soto',
             'email': 'ana@mail.cl', 'rut_cliente': '11.111.111-1',
             'fecha_inicio': '2024-01-10', 'fecha_fin': None, 'es_actual': 1},
        ]),
        'dim_producto': pd.DataFrame([
            {'sk_producto': 1, 'sku_homologado': 'PROD-001', 'nombre_producto': 'Notebook',
             'categoria': 'Tecnología', 'precio_unitario': 434000},
        ]),
        'dim_sucursal': pd.DataFrame([
            {'sk_sucursal': 1, 'id_sucursal': 101, 'nombre_sucursal': 'Sucursal Centro #101'},
        ]),
        'dim_canal': pd.DataFrame([
            {'sk_canal': 1, 'nombre_canal': 'Tienda Física', 'tipo_canal': 'Físico'},
        ]),
        'dim_estado_transaccion': pd.DataFrame([
            {'sk_estado_transaccion': 1, 'codigo_estado': 'COMPLETADA', 'descripcion_estado': 'Transacción completada'},
        ]),
        'dim_tiempo': pd.DataFrame([
            {'fecha': pd.Timestamp('2025-03-20'), 'sk_tiempo': 20250320},
        ]),
    }


def fact_valida():
    return pd.DataFrame([
        {'id_transaccion': 'TRX-1', 'sk_cliente': 1, 'sk_producto': 1, 'sk_sucursal': 1,
         'sk_canal': 1, 'sk_estado_transaccion': 1, 'sk_tiempo': 20250320,
         'cantidad': 1, 'monto_total': 434000, 'es_anulacion_o_devolucion': False},
    ])


class TestValidacionesVentas(unittest.TestCase):

    def test_silver_valido_no_lanza_error(self):
        validar_silver(*datos_silver_validos())

    def test_silver_detecta_rut_duplicado_y_stock_negativo(self):
        cli, prod, vta, inv = datos_silver_validos()
        cli_dup = pd.concat([cli, cli.assign(id_cliente_mkt='CLI-2')], ignore_index=True)
        with self.assertRaises(ValueError):
            validar_silver(cli_dup, prod, vta, inv)

        inv_neg = inv.assign(stock_disponible=-1)
        with self.assertRaises(ValueError):
            validar_silver(cli, prod, vta, inv_neg)

    def test_dimensiones_validas_no_lanzan_error(self):
        d = dims_validas()
        validar_dimensiones(
            d['dim_cliente'], d['dim_producto'], d['dim_sucursal'],
            d['dim_tiempo'], d['dim_canal'], d['dim_estado_transaccion'],
        )

    def test_dimensiones_detecta_doble_vigente_scd2(self):
        d = dims_validas()
        d['dim_cliente'] = pd.concat([
            d['dim_cliente'],
            d['dim_cliente'].assign(sk_cliente=2),
        ], ignore_index=True)
        with self.assertRaises(ValueError):
            validar_dimensiones(
                d['dim_cliente'], d['dim_producto'], d['dim_sucursal'],
                d['dim_tiempo'], d['dim_canal'], d['dim_estado_transaccion'],
            )

    def test_dimensiones_detecta_sku_duplicado_scd1(self):
        d = dims_validas()
        d['dim_producto'] = pd.concat([
            d['dim_producto'],
            d['dim_producto'].assign(sk_producto=2),
        ], ignore_index=True)
        with self.assertRaises(ValueError):
            validar_dimensiones(
                d['dim_cliente'], d['dim_producto'], d['dim_sucursal'],
                d['dim_tiempo'], d['dim_canal'], d['dim_estado_transaccion'],
            )

    def test_fact_ventas_valida_no_lanza_error(self):
        _, _, vta, _ = datos_silver_validos()
        validar_fact_ventas(fact_valida(), vta, dims_validas())

    def test_fact_ventas_detecta_duplicado_descuadre_huerfano_y_columna_extra(self):
        _, _, vta, _ = datos_silver_validos()
        d = dims_validas()

        dup = pd.concat([fact_valida(), fact_valida()], ignore_index=True)
        with self.assertRaises(ValueError):
            validar_fact_ventas(dup, vta, d)

        descuadre = fact_valida().assign(monto_total=434001)
        with self.assertRaises(ValueError):
            validar_fact_ventas(descuadre, vta, d)

        huerfano = fact_valida().assign(sk_canal=999)
        with self.assertRaises(ValueError):
            validar_fact_ventas(huerfano, vta, d)

        con_texto = fact_valida().assign(canal_venta='Tienda Física')
        with self.assertRaises(ValueError):
            validar_fact_ventas(con_texto, vta, d)


if __name__ == '__main__':
    unittest.main()
