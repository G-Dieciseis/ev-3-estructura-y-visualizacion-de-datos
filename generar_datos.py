import os
import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta

# Configuración de rutas (Capa Bronze)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BRONZE_DIR = os.path.abspath(os.path.join(BASE_DIR, 'data', 'capa_bronze'))
os.makedirs(BRONZE_DIR, exist_ok=True)

# Configuración de semilla para reproducibilidad
np.random.seed(42)
random.seed(42)

TOTAL_VENTAS = 1000
TOTAL_CLIENTES = 250
TOTAL_PRODUCTOS = 40

print("Iniciando la generación de datos sintéticos con falencias de calidad...")

# -----------------------------------------------------------------------------
# 1. TABLA CLIENTES (Área Marketing) - Errores: Duplicados, Tipos e Inconsistencias
# -----------------------------------------------------------------------------
nombres = ["Carlos", "María", "Juan", "Ana", "Pedro", "Sofía", "Diego", "Lucía", "Gonzalo", "Valentina"]
apellidos = ["Pérez", "González", "Muñoz", "Rojas", "Díaz", "Soto", "Contreras", "Silva", "Morales", "López"]

clientes_data = []
for i in range(1, TOTAL_CLIENTES + 1):
    nom = random.choice(nombres)
    ape = random.choice(apellidos)
    # Generar algunos correos erróneos o duplicados intencionalmente
    email = f"{nom.lower()}.{ape.lower()}@gmail.com" if random.random() > 0.15 else f"{nom.lower()}123@yahoo.es"
    rut = f"{random.randint(10, 25)}.{random.randint(100, 999)}.{random.randint(100, 999)}-{random.randint(0, 9)}"
    
    clientes_data.append({
        "id_cliente_mkt": f"CLI-{i:04d}",
        "nombre_completo": f"{nom} {ape}",
        "email": email,
        "rut_cliente": rut,
        "fecha_registro": (datetime(2023, 1, 1) + timedelta(days=random.randint(0, 700))).strftime("%Y-%m-%d")
    })

df_clientes = pd.DataFrame(clientes_data)

# Inyectar duplicación de clientes por e-mail/nombre con pequeños cambios de digitación
duplicados = df_clientes.sample(n=30, random_state=42).copy()
duplicados["id_cliente_mkt"] = [f"CLI-{i:04d}" for i in range(TOTAL_CLIENTES + 1, TOTAL_CLIENTES + 31)]
duplicados["nombre_completo"] = duplicados["nombre_completo"].apply(lambda x: x.lower()) # Error digitación (minusculas)
duplicados["email"] = duplicados["email"].apply(lambda x: x.replace(".com", ".com.cl") if ".com" in x else x)

df_clientes_final = pd.concat([df_clientes, duplicados], ignore_index=True)
path_cli_bronze = os.path.join(BRONZE_DIR, "clientes_marketing.csv")
df_clientes_final.to_csv(path_cli_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_cli_bronze}' generado con duplicados y errores de digitación.")

# -----------------------------------------------------------------------------
# 2. TABLA PRODUCTOS (Catálogo) - Errores: Códigos no homologados entre sistemas
# -----------------------------------------------------------------------------
categorias = {
    "Tecnología": ["Notebook Gamer", "Smartphone 5G", "Tablet 10''", "Monitor 27''", "Audífonos Bluetooth"],
    "Hogar": ["Cafetera Espresso", "Aspiradora Robot", "Microondas 25L", "Acondicionador Aire"],
    "Accesorios": ["Teclado Mecánico", "Mouse Inalámbrico", "Cargador Rápido", "Funda Notebook"]
}

productos_data = []
prod_id_counter = 1

for cat, subcat_list in categorias.items():
    for prod in subcat_list:
        # Generar código no homologado (algunos con formato 'PROD-XXX', otros 'P_XXX', otros 'WEB-XXX')
        rand_val = random.random()
        if rand_val < 0.4:
            sku_comercial = f"PROD-{prod_id_counter:03d}"
            sku_web = f"PROD_{prod_id_counter:03d}"
        elif rand_val < 0.7:
            sku_comercial = f"P_{prod_id_counter:03d}"
            sku_web = f"P-{prod_id_counter:03d}"
        else:
            sku_comercial = f"SKU{prod_id_counter:04d}"
            sku_web = f"WEB_{prod_id_counter:04d}"

        precio = random.randint(15, 800) * 1000

        productos_data.append({
            "sku_sistema_tienda": sku_comercial,
            "sku_sistema_web": sku_web,
            "nombre_producto": prod,
            "categoria": cat if random.random() > 0.1 else None, # Inyectar categorías nulas
            "precio_unitario": precio
        })
        prod_id_counter += 1

df_productos = pd.DataFrame(productos_data)
path_prod_bronze = os.path.join(BRONZE_DIR, "productos_catalogo.xlsx")
df_productos.to_excel(path_prod_bronze, index=False)
print(f"[OK] '{path_prod_bronze}' generado con SKUs no homologados y vacíos.")

# -----------------------------------------------------------------------------
# 3. TABLA VENTAS (1.000 Registros) - Errores: Formatos de fecha, sin sucursal, montos negativos
# -----------------------------------------------------------------------------
sucursales = [101, 102, 103, 104, 105] # IDs de tiendas físicas
canales = ["Tienda Física", "E-Commerce", "App Móvil"]

skus_disponibles = df_productos["sku_sistema_tienda"].tolist()
clientes_disponibles = df_clientes_final["id_cliente_mkt"].tolist()

ventas_data = []
fecha_base = datetime(2025, 1, 1)

for i in range(1, TOTAL_VENTAS + 1):
    fecha_obj = fecha_base + timedelta(days=random.randint(0, 360), minutes=random.randint(0, 1400))
    
    # Formatos de fecha inconsistentes
    rand_fmt = random.random()
    if rand_fmt < 0.5:
        fecha_str = fecha_obj.strftime("%Y-%m-%d %H:%M:%S")
    elif rand_fmt < 0.8:
        fecha_str = fecha_obj.strftime("%d/%m/%Y")
    else:
        fecha_str = fecha_obj.strftime("%Y/%m/%d")

    canal = random.choice(canales)
    
    # Sucursales nulas o no asignadas (común en e-commerce sin reglas clarificadas)
    if canal in ["E-Commerce", "App Móvil"] or random.random() < 0.12:
        sucursal_id = np.nan
    else:
        sucursal_id = random.choice(sucursales)

    # Inyección de devoluciones o cobros erróneos (montos negativos o $0)
    monto_base = random.randint(10, 500) * 1000
    if random.random() < 0.05:
        monto_final = -monto_base # Anulación / Devolución sin estándar
    elif random.random() < 0.02:
        monto_final = 0 # Error de registro
    else:
        monto_final = monto_base

    ventas_data.append({
        "id_transaccion": f"TRX-{i:06d}",
        "fecha_venta": fecha_str,
        "id_cliente": random.choice(clientes_disponibles) if random.random() > 0.05 else np.nan,
        "sku_producto": random.choice(skus_disponibles),
        "canal_venta": canal,
        "id_sucursal": sucursal_id,
        "cantidad": random.randint(1, 4),
        "monto_total": monto_final,
        "estado_transaccion": random.choice(["COMPLETADA", "COMPLETADA", "COMPLETADA", "ANULADA", "PENDIENTE"])
    })

df_ventas = pd.DataFrame(ventas_data)
path_ventas_bronze = os.path.join(BRONZE_DIR, "ventas_comercial.csv")
df_ventas.to_csv(path_ventas_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_ventas_bronze}' generado con 1.000 registros y fallas de calidad.")

# -----------------------------------------------------------------------------
# 4. TABLA INVENTARIO (Área Operaciones) - Errores: Registros incompletos y stock negativo
# -----------------------------------------------------------------------------
inventario_data = []

for idx, row in df_productos.iterrows():
    # Inyectar desactualización / incoherencias de inventario
    stock = random.randint(-5, 120) # Stock negativo simulated por error de sincronización
    
    inventario_data.append({
        "codigo_producto": row["sku_sistema_tienda"],
        "id_sucursal": random.choice(sucursales),
        "stock_disponible": stock,
        "nivel_reorden": 15,
        "fecha_ultima_actualizacion": (datetime(2025, 12, 1) - timedelta(days=random.randint(0, 60))).strftime("%Y-%m-%d")
    })

df_inventario = pd.DataFrame(inventario_data)
# Eliminar algunos registros para simular inventarios incompletos
df_inventario = df_inventario.sample(frac=0.85, random_state=42)
path_inv_bronze = os.path.join(BRONZE_DIR, "inventario_operaciones.csv")
df_inventario.to_csv(path_inv_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_inv_bronze}' generado con datos incompletos y desactualizados.")

# -----------------------------------------------------------------------------
# 5. TABLA PROVEEDORES (Área Compras) - Errores: Duplicados por RUT y digitación
# -----------------------------------------------------------------------------
# Se usa un generador independiente (semilla 101) para no alterar los datos previos.
rng_comp = random.Random(101)

TOTAL_PROVEEDORES = 20
TOTAL_ORDENES_COMPRA = 300

razones_base = [
    "TecnoAndes SpA", "Importadora Pacífico Ltda.", "Distribuidora Sur S.A.",
    "ElectroGlobal Chile", "HogarPlus Mayorista", "Accesorios Express SpA",
    "Soluciones Digitales S.A.", "Logística Retail Norte", "Componentes del Valle",
    "Proveedora Metropolitana", "Insumos Tech Chile", "Comercializadora Austral",
    "Redes y Periféricos Ltda.", "SmartHome Distribuciones", "Bodega Mayorista Central",
    "Equipamiento Moderno SpA", "Innovación Hogar S.A.", "Suministros Cordillera",
    "Importaciones Biobío", "Alianza Comercial Chile",
]
regiones_prov = ["Metropolitana", "Valparaíso", "Biobío", "Antofagasta", "Maule", "Los Lagos"]
condiciones_pago = ["Contado", "30 días", "60 días", "90 días"]
categorias_prov = ["Nacional", "Importado"]

proveedores_data = []
for i, razon in enumerate(razones_base, start=1):
    rut_prov = f"{rng_comp.randint(76, 99)}.{rng_comp.randint(100, 999)}.{rng_comp.randint(100, 999)}-{rng_comp.randint(0, 9)}"
    slug = razon.lower().split()[0].replace("ó", "o").replace("í", "i").replace("á", "a")
    proveedores_data.append({
        "id_proveedor_origen": f"PROV-{i:03d}",
        "rut_proveedor": rut_prov,
        "razon_social": razon,
        "email_contacto": f"ventas@{slug}{i}.cl",
        "region": rng_comp.choice(regiones_prov),
        "condicion_pago": rng_comp.choice(condiciones_pago),
        "categoria_proveedor": rng_comp.choice(categorias_prov),
        "estado_proveedor": "ACTIVO" if rng_comp.random() > 0.1 else "SUSPENDIDO",
        "fecha_registro": (datetime(2022, 1, 1) + timedelta(days=rng_comp.randint(0, 900))).strftime("%Y-%m-%d"),
    })

df_proveedores = pd.DataFrame(proveedores_data)

# Inyectar 5 duplicados con mismo RUT pero distinta digitación / ID
dup_prov = df_proveedores.sample(n=5, random_state=101).copy()
dup_prov["id_proveedor_origen"] = [f"PROV-{i:03d}" for i in range(TOTAL_PROVEEDORES + 1, TOTAL_PROVEEDORES + 6)]
dup_prov["razon_social"] = dup_prov["razon_social"].apply(lambda x: f"  {x.lower()}  ")
dup_prov["email_contacto"] = dup_prov["email_contacto"].apply(lambda x: x.upper().replace(".CL", ".COM"))

df_proveedores_final = pd.concat([df_proveedores, dup_prov], ignore_index=True)
path_prov_bronze = os.path.join(BRONZE_DIR, "proveedores_compras.csv")
df_proveedores_final.to_csv(path_prov_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_prov_bronze}' generado ({len(df_proveedores_final)} registros con duplicados por RUT).")

# -----------------------------------------------------------------------------
# 6. TABLA BODEGAS (Área Operaciones/Abastecimiento) - Errores: Duplicado, espacios, nulos
# -----------------------------------------------------------------------------
bodegas_data = [
    {"id_bodega_origen": "BOD-01", "nombre_bodega": "  bodega central santiago ", "region": "Metropolitana",
     "tipo_bodega": "Centro de Distribución", "capacidad_unidades": 50000, "responsable": "carlos mendieta"},
    {"id_bodega_origen": "BOD-02", "nombre_bodega": "Bodega Norte Antofagasta", "region": "Antofagasta",
     "tipo_bodega": "Bodega Regional", "capacidad_unidades": 18000, "responsable": "Paula Herrera"},
    {"id_bodega_origen": "BOD-03", "nombre_bodega": "Bodega Costa Valparaíso", "region": "Valparaíso",
     "tipo_bodega": "Cross-Docking", "capacidad_unidades": 22000, "responsable": "Jorge Fuentes"},
    {"id_bodega_origen": "BOD-04", "nombre_bodega": "Bodega Sur Concepción", "region": "Biobío",
     "tipo_bodega": "Bodega Regional", "capacidad_unidades": 25000, "responsable": "marcela vega"},
    {"id_bodega_origen": "BOD-05", "nombre_bodega": "Bodega Austral Puerto Montt", "region": None,
     "tipo_bodega": "Bodega Regional", "capacidad_unidades": 12000, "responsable": "Andrés Paredes"},
    # Duplicado con dato actualizado de capacidad para validar deduplicación SCD1
    {"id_bodega_origen": "BOD-01", "nombre_bodega": "Bodega Central Santiago", "region": "Metropolitana",
     "tipo_bodega": "Centro de Distribución", "capacidad_unidades": 52000, "responsable": "Carlos Mendieta"},
]
df_bodegas = pd.DataFrame(bodegas_data)
path_bod_bronze = os.path.join(BRONZE_DIR, "bodegas_operaciones.csv")
df_bodegas.to_csv(path_bod_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_bod_bronze}' generado ({len(df_bodegas)} registros con impurezas y duplicado).")

# -----------------------------------------------------------------------------
# 7. TABLA ORDENES DE COMPRA A PROVEEDORES (300 Registros)
#    Errores: Fechas mezcladas, SKUs no homologados (incl. WEB_), costos negativos,
#    sucursal/bodega nulas, IDs de proveedores duplicados y estados inconsistentes
# -----------------------------------------------------------------------------
proveedores_disponibles = df_proveedores_final["id_proveedor_origen"].tolist()
bodegas_disponibles = ["BOD-01", "BOD-02", "BOD-03", "BOD-04", "BOD-05"]
estados_oc_sucios = ["RECIBIDA", "recibida", "RECIBIDA ", "PARCIAL", " parcial", "PENDIENTE", "CANCELADA"]

# Mapa SKU tienda/web -> precio de venta para derivar un costo de compra realista (55%-75%)
catalogo_rows = df_productos.to_dict("records")

ordenes_data = []
for i in range(1, TOTAL_ORDENES_COMPRA + 1):
    prod_row = rng_comp.choice(catalogo_rows)
    # Mezclar SKU tienda y SKU web (incluye WEB_XXXX, SKUXXXX, P_XXX, PROD-XXX)
    sku_bruto = prod_row["sku_sistema_web"] if rng_comp.random() < 0.35 else prod_row["sku_sistema_tienda"]

    fecha_ped = fecha_base + timedelta(days=rng_comp.randint(0, 345))
    fmt_ped = rng_comp.random()
    if fmt_ped < 0.45:
        fecha_ped_str = fecha_ped.strftime("%Y-%m-%d %H:%M:%S")
    elif fmt_ped < 0.80:
        fecha_ped_str = fecha_ped.strftime("%d/%m/%Y")
    else:
        fecha_ped_str = fecha_ped.strftime("%Y/%m/%d")

    estado = rng_comp.choice(estados_oc_sucios)
    estado_norm = estado.strip().upper()

    cantidad_pedida = rng_comp.randint(5, 60)
    if estado_norm == "RECIBIDA":
        cantidad_recibida = cantidad_pedida
        dias_lead = rng_comp.randint(2, 15)
        fecha_rec = fecha_ped + timedelta(days=dias_lead)
    elif estado_norm == "PARCIAL":
        cantidad_recibida = rng_comp.randint(1, cantidad_pedida - 1)
        dias_lead = rng_comp.randint(4, 20)
        fecha_rec = fecha_ped + timedelta(days=dias_lead)
    else:
        cantidad_recibida = 0
        fecha_rec = None

    # Inyectar error puntual de cantidad recibida negativa
    if estado_norm == "RECIBIDA" and rng_comp.random() < 0.03:
        cantidad_recibida = -cantidad_recibida

    if fecha_rec is not None:
        fecha_rec_str = fecha_rec.strftime("%d/%m/%Y") if rng_comp.random() < 0.5 else fecha_rec.strftime("%Y-%m-%d")
    else:
        fecha_rec_str = np.nan

    # Costo unitario realista (55%-75% del precio de venta, redondeado a miles)
    factor_costo = rng_comp.uniform(0.55, 0.75)
    costo_unit = int(round((prod_row["precio_unitario"] * factor_costo) / 1000.0) * 1000)
    # Inyectar error de signo en costo unitario
    if rng_comp.random() < 0.04:
        costo_unit = -costo_unit

    sucursal_dest = rng_comp.choice(sucursales) if rng_comp.random() > 0.06 else np.nan
    bodega_dest = rng_comp.choice(bodegas_disponibles) if rng_comp.random() > 0.04 else np.nan
    prov_id = rng_comp.choice(proveedores_disponibles) if rng_comp.random() > 0.03 else np.nan

    ordenes_data.append({
        "id_orden_compra": f"OC-{i:06d}",
        "fecha_pedido": fecha_ped_str,
        "fecha_recepcion": fecha_rec_str,
        "id_proveedor": prov_id,
        "id_bodega": bodega_dest,
        "sku_producto": sku_bruto,
        "id_sucursal": sucursal_dest,
        "cantidad_pedida": cantidad_pedida,
        "cantidad_recibida": cantidad_recibida,
        "costo_unitario": costo_unit,
        "estado_orden": estado,
    })

df_ordenes = pd.DataFrame(ordenes_data)
path_oc_bronze = os.path.join(BRONZE_DIR, "ordenes_compra.csv")
df_ordenes.to_csv(path_oc_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_oc_bronze}' generado ({len(df_ordenes)} órdenes de compra con fallas de calidad).")

# -----------------------------------------------------------------------------
# 8. TABLA INVENTARIO BODEGAS - SNAPSHOTS MENSUALES (Área Operaciones)
#    Errores: Stocks negativos, SKUs no homologados, fechas mezcladas,
#    nivel_reorden nulos, cortes duplicados y registros incompletos
# -----------------------------------------------------------------------------
# Generador independiente (semilla 202) para no alterar Ventas, Devoluciones ni Compras.
rng_inv = random.Random(202)

cortes_mensuales_2025 = [
    datetime(2025, 1, 31), datetime(2025, 2, 28), datetime(2025, 3, 31),
    datetime(2025, 4, 30), datetime(2025, 5, 31), datetime(2025, 6, 30),
    datetime(2025, 7, 31), datetime(2025, 8, 31), datetime(2025, 9, 30),
    datetime(2025, 10, 31), datetime(2025, 11, 30), datetime(2025, 12, 31),
]
bodega_a_sucursal = {
    "BOD-01": 101,
    "BOD-02": 102,
    "BOD-03": 103,
    "BOD-04": 104,
    "BOD-05": 105,
}

# Parámetros operativos por producto (calibrados con la demanda anual por bodega)
parametros_prod = {}
for idx_p, prod_row in enumerate(catalogo_rows):
    # Inyectar perfiles variados: productos tensos (riesgo quiebre) y lentos (sobrestock / baja rotación)
    if idx_p in (1, 5, 10):
        perfil = "riesgo"
        reorden_base = rng_inv.choice([2, 3])
    elif idx_p in (3, 7, 11):
        perfil = "lento"
        reorden_base = rng_inv.choice([5, 6])
    else:
        perfil = "normal"
        reorden_base = rng_inv.choice([3, 4, 5])
    parametros_prod[prod_row["sku_sistema_tienda"]] = (reorden_base, reorden_base * 3, perfil)

inventario_bodegas_data = []
for fecha_corte in cortes_mensuales_2025:
    presion_estacional = 0.08 if fecha_corte.month in (11, 12) else (0.04 if fecha_corte.month in (6, 7) else 0.0)
    for bod_id, suc_id in bodega_a_sucursal.items():
        for prod_row in catalogo_rows:
            reorden, stock_max, perfil = parametros_prod[prod_row["sku_sistema_tienda"]]
            r_estado = rng_inv.random()
            p_quiebre = 0.04 + presion_estacional * 0.4 + (0.28 if perfil == "riesgo" else 0.0)
            p_critico = p_quiebre + 0.09 + presion_estacional + (0.40 if perfil == "riesgo" else 0.0)
            p_sobre = 0.65 if perfil == "lento" else 0.08

            if r_estado < p_quiebre:
                # Algunos quiebres llegan como stock negativo por desfase de sincronización
                stock = rng_inv.randint(-4, -1) if rng_inv.random() < 0.45 else 0
            elif r_estado < p_critico:
                stock = rng_inv.randint(1, reorden)
            elif r_estado > (1.0 - p_sobre):
                stock = rng_inv.randint(stock_max + 4, stock_max + 18)
            else:
                stock = rng_inv.randint(reorden + 1, stock_max)

            sku_bruto = prod_row["sku_sistema_web"] if rng_inv.random() < 0.35 else prod_row["sku_sistema_tienda"]
            fmt_f = rng_inv.random()
            if fmt_f < 0.50:
                fecha_str = fecha_corte.strftime("%Y-%m-%d")
            elif fmt_f < 0.80:
                fecha_str = fecha_corte.strftime("%d/%m/%Y")
            else:
                fecha_str = fecha_corte.strftime("%Y/%m/%d")

            bod_bruto = f"  {bod_id.lower()} " if rng_inv.random() < 0.10 else bod_id
            reorden_bruto = np.nan if rng_inv.random() < 0.04 else reorden
            max_bruto = np.nan if rng_inv.random() < 0.03 else stock_max
            suc_bruta = np.nan if rng_inv.random() < 0.05 else suc_id

            inventario_bodegas_data.append({
                "fecha_corte": fecha_str,
                "sku_producto": sku_bruto,
                "id_bodega": bod_bruto,
                "id_sucursal": suc_bruta,
                "stock_disponible": stock,
                "nivel_reorden": reorden_bruto,
                "stock_maximo": max_bruto,
            })

# Inyectar 12 duplicados del mismo corte (la última lectura corrige el conteo físico)
for idx_dup in rng_inv.sample(range(len(inventario_bodegas_data)), 12):
    fila_dup = dict(inventario_bodegas_data[idx_dup])
    fila_dup["stock_disponible"] = max(0, int(fila_dup["stock_disponible"]) + rng_inv.randint(1, 5))
    inventario_bodegas_data.append(fila_dup)

# Inyectar 5 registros incompletos (sin SKU o sin bodega) para validar limpieza Silver
for i_inc in range(5):
    inventario_bodegas_data.append({
        "fecha_corte": "2025-12-31",
        "sku_producto": np.nan if i_inc % 2 == 0 else catalogo_rows[0]["sku_sistema_tienda"],
        "id_bodega": "BOD-01" if i_inc % 2 == 0 else np.nan,
        "id_sucursal": 101,
        "stock_disponible": 10,
        "nivel_reorden": 15,
        "stock_maximo": 60,
    })

df_inv_bodegas = pd.DataFrame(inventario_bodegas_data)
path_inv_bod_bronze = os.path.join(BRONZE_DIR, "inventario_bodegas.csv")
df_inv_bodegas.to_csv(path_inv_bod_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_inv_bod_bronze}' generado ({len(df_inv_bodegas)} registros de snapshots mensuales con fallas de calidad).")

print(f"\n--- ¡Proceso finalizado con éxito! Todos los archivos de prueba están listos en la capa bronze ({BRONZE_DIR}). ---")