import os
import sys
import logging
import pandas as pd
import numpy as np

# =============================================================================
# 1. CONFIGURACIÓN DE RUTAS Y LOGGING
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from validaciones import validar_silver

BRONZE_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'data', 'capa_bronze'))
SILVER_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'data', 'capa_silver'))
LOG_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'logs'))

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(SILVER_DIR, exist_ok=True)

LOG_FILE = os.path.join(LOG_DIR, 'etl_process.log')

# Configurar logger
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

logging.info("==================================================")
logging.info("INICIANDO PROCESO ETL - CAPA SILVER (LIMPIEZA & CALIDAD)")
logging.info("==================================================")

# Formatos de fecha presentes en ventas_comercial.csv (en orden de prueba)
FORMATOS_FECHA_VENTA = ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d']

# =============================================================================
# FUNCION AUXILIAR: HOMOLOGACIÓN DE SKUS DE PRODUCTO
# =============================================================================
def estandarizar_sku(sku):
    """Estandariza SKUs no homologados (ej: P_001, PROD_001, SKU0001, WEB_0001) a 'PROD-XXX'."""
    if pd.isna(sku):
        return "PROD-999"  # Valor por defecto para SKUs nulos

    sku_str = str(sku).upper().strip().replace('_', '-')

    if "SKU" in sku_str or sku_str.startswith(("P-", "WEB-", "PROD-")):
        num = ''.join(filter(str.isdigit, sku_str))
        return f"PROD-{int(num):03d}" if num else sku_str

    return sku_str

# =============================================================================
# 2. LECTURA Y LIMPIEZA DE CLIENTES
# =============================================================================
try:
    path_cli = os.path.join(BRONZE_DIR, 'clientes_marketing.csv')
    df_clientes = pd.read_csv(path_cli)
    logging.info(f"Cargado 'clientes_marketing.csv' ({len(df_clientes)} registros).")

    # Limpieza de textos
    df_clientes['nombre_completo'] = df_clientes['nombre_completo'].astype(str).str.strip().str.title()
    df_clientes['email'] = df_clientes['email'].astype(str).str.strip().str.lower()
    df_clientes['rut_cliente'] = df_clientes['rut_cliente'].astype(str).str.strip()

    # Eliminación de duplicados por RUT (identificador único de la persona).
    # No se usa el email: personas distintas con el mismo nombre comparten email.
    filas_ini = len(df_clientes)
    # Mapa id duplicado -> id conservado (primer registro de cada RUT), para reasignar ventas
    id_conservado_por_rut = df_clientes.groupby('rut_cliente', sort=False)['id_cliente_mkt'].transform('first')
    mapa_ids_clientes = dict(zip(df_clientes['id_cliente_mkt'], id_conservado_por_rut))
    df_clientes = df_clientes.drop_duplicates(subset=['rut_cliente'], keep='first')
    duplicados_eliminados = filas_ini - len(df_clientes)

    logging.info(f"CLIENTES: Se eliminaron {duplicados_eliminados} registros duplicados (RUT).")

    # Exportar a Capa Silver
    path_cli_out = os.path.join(SILVER_DIR, 'clientes_silver.csv')
    df_clientes.to_csv(path_cli_out, index=False, encoding='utf-8-sig')
    logging.info(f"CLIENTES: Guardado en '{path_cli_out}'.")

except Exception as e:
    logging.error(f"Error al procesar Clientes: {str(e)}", exc_info=True)
    raise e

# =============================================================================
# 3. LECTURA Y LIMPIEZA DE PRODUCTOS
# =============================================================================
try:
    path_prod = os.path.join(BRONZE_DIR, 'productos_catalogo.xlsx')
    df_productos = pd.read_excel(path_prod)
    logging.info(f"Cargado 'productos_catalogo.xlsx' ({len(df_productos)} registros).")

    # Rellenar categorías nulas
    df_productos['categoria'] = df_productos['categoria'].fillna("Sin Categoría")

    # Homologación de SKU usando la función auxiliar
    df_productos['sku_homologado'] = df_productos['sku_sistema_tienda'].apply(estandarizar_sku)

    logging.info("PRODUCTOS: Relleno de categorías nulas y homologación de SKUs completado.")

    # Exportar a Capa Silver
    path_prod_out = os.path.join(SILVER_DIR, 'productos_silver.csv')
    df_productos.to_csv(path_prod_out, index=False, encoding='utf-8-sig')
    logging.info(f"PRODUCTOS: Guardado en '{path_prod_out}'.")

except Exception as e:
    logging.error(f"Error al procesar Productos: {str(e)}", exc_info=True)
    raise e

# =============================================================================
# 4. LECTURA Y LIMPIEZA DE VENTAS
# =============================================================================
try:
    path_ventas = os.path.join(BRONZE_DIR, 'ventas_comercial.csv')
    df_ventas = pd.read_csv(path_ventas)
    logging.info(f"Cargado 'ventas_comercial.csv' ({len(df_ventas)} registros).")

    # Estandarización de fechas a YYYY-MM-DD HH:MM:SS.
    # Cada formato de origen se lee de forma explícita: con format='mixed' pandas
    # interpretaba '05/03/2025' (dd/mm/aaaa) como 3 de mayo.
    fechas_txt = df_ventas['fecha_venta'].astype(str).str.strip()
    fechas = pd.Series(pd.NaT, index=df_ventas.index, dtype='datetime64[ns]')
    for formato in FORMATOS_FECHA_VENTA:
        fechas = fechas.fillna(pd.to_datetime(fechas_txt, format=formato, errors='coerce'))
    df_ventas['fecha_venta'] = fechas
    fechas_nulas = df_ventas['fecha_venta'].isna().sum()
    df_ventas['fecha_venta'] = df_ventas['fecha_venta'].dt.strftime('%Y-%m-%d %H:%M:%S')
    df_ventas['fecha_venta'] = df_ventas['fecha_venta'].fillna("1900-01-01 00:00:00")

    # Estandarizar SKU en ventas para asegurar la futura unión (JOIN)
    df_ventas['sku_producto'] = df_ventas['sku_producto'].apply(estandarizar_sku)

    # Reasignar ventas de clientes duplicados al ID conservado (evita sk_cliente = -1 injustificados)
    ids_reasignados = df_ventas['id_cliente'].isin(
        [id_dup for id_dup, id_ok in mapa_ids_clientes.items() if id_dup != id_ok]).sum()
    df_ventas['id_cliente'] = df_ventas['id_cliente'].replace(mapa_ids_clientes)

    # Imputar sucursal nula (-1 = Canal Digital / Sin Asignar)
    df_ventas['id_sucursal'] = df_ventas['id_sucursal'].fillna(-1).astype(int)

    # Marcado de anulaciones y devoluciones: monto negativo (devolución) o estado ANULADA.
    # Los montos en cero son errores de registro y no se marcan.
    es_devolucion = df_ventas['monto_total'] < 0
    es_anulada = df_ventas['estado_transaccion'].astype(str).str.strip().str.upper() == 'ANULADA'
    df_ventas['es_anulacion_o_devolucion'] = es_devolucion | es_anulada
    df_ventas['monto_total_limpio'] = df_ventas['monto_total'].abs()  # Monto absoluto para métricas

    logging.info(f"VENTAS: Fechas corregidas ({fechas_nulas} nulas corregidas). Sucursales imputadas y montos validados.")
    logging.info(
        f"VENTAS: {ids_reasignados} ventas reasignadas desde IDs de clientes duplicados. "
        f"{int(es_devolucion.sum())} devoluciones, {int(es_anulada.sum())} anuladas, "
        f"{int((df_ventas['monto_total'] == 0).sum())} montos en cero (no marcados)."
    )

    # Exportar a Capa Silver
    path_ventas_out = os.path.join(SILVER_DIR, 'ventas_silver.csv')
    df_ventas.to_csv(path_ventas_out, index=False, encoding='utf-8-sig')
    logging.info(f"VENTAS: Guardado en '{path_ventas_out}'.")

except Exception as e:
    logging.error(f"Error al procesar Ventas: {str(e)}", exc_info=True)
    raise e

# =============================================================================
# 5. LECTURA Y LIMPIEZA DE INVENTARIOS
# =============================================================================
try:
    path_inv = os.path.join(BRONZE_DIR, 'inventario_operaciones.csv')
    df_inventario = pd.read_csv(path_inv)
    logging.info(f"Cargado 'inventario_operaciones.csv' ({len(df_inventario)} registros).")

    # Filtrar registros sin clave primaria básica
    filas_inv_ini = len(df_inventario)
    df_inventario = df_inventario.dropna(subset=['codigo_producto', 'id_sucursal'])
    incompletos = filas_inv_ini - len(df_inventario)

    # Homologar SKU en inventarios
    df_inventario['codigo_producto'] = df_inventario['codigo_producto'].apply(estandarizar_sku)

    # Ajustar stock negativo a 0
    df_inventario['stock_disponible'] = df_inventario['stock_disponible'].apply(lambda x: max(0, x) if pd.notna(x) else 0)

    logging.info(f"INVENTARIO: Eliminados {incompletos} registros incompletos. Stocks negativos ajustados a 0.")

    # Exportar a Capa Silver
    path_inv_out = os.path.join(SILVER_DIR, 'inventario_silver.csv')
    df_inventario.to_csv(path_inv_out, index=False, encoding='utf-8-sig')
    logging.info(f"INVENTARIO: Guardado en '{path_inv_out}'.")

except Exception as e:
    logging.error(f"Error al procesar Inventarios: {str(e)}", exc_info=True)
    raise e

# =============================================================================
# 6. VALIDACIÓN DE CALIDAD CAPA SILVER
# =============================================================================
validar_silver(df_clientes, df_productos, df_ventas, df_inventario)

logging.info("==================================================")
logging.info("PROCESO ETL CAPA SILVER FINALIZADO EXITOSAMENTE")
logging.info("==================================================")
