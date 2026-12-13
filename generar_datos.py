import os
import calendar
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

# Horizonte histórico multi-año para las tablas de hechos (3 años completos: 2023-2025)
ANIOS_HISTORICOS = [2023, 2024, 2025]
VENTAS_POR_ANIO = {2023: 880, 2024: 960, 2025: 1060}
TOTAL_VENTAS = sum(VENTAS_POR_ANIO.values())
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
        "fecha_registro": (datetime(2021, 1, 1) + timedelta(days=random.randint(0, 700))).strftime("%Y-%m-%d")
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
# 3. TABLA VENTAS (2.700 Registros · 2023-2025) - Calibrada frente a metas KPI
#    Errores: Formatos de fecha, sin sucursal, montos negativos y $0
# -----------------------------------------------------------------------------
sucursales = [101, 102, 103, 104, 105] # IDs de tiendas físicas
canales = ["Tienda Física", "E-Commerce", "App Móvil"]

skus_disponibles = df_productos["sku_sistema_tienda"].tolist()
clientes_disponibles = df_clientes_final["id_cliente_mkt"].tolist()

# Estacionalidad mensual de demanda (alza en Cyber/invierno y fin de año, calma en feb/sep)
pesos_mes_ventas = [0.92, 0.84, 0.94, 0.96, 1.06, 1.02, 1.05, 0.98, 0.88, 1.02, 1.14, 1.19]
# Probabilidad de anulación por año (mejora gradual operativa bajo el umbral de 20%)
prob_anul_anual = {2023: 0.125, 2024: 0.110, 2025: 0.095}
# Probabilidad de devolución monetaria (alrededor de ~3.3%, con peaks post-temporada)
prob_dev_anual = {2023: 0.036, 2024: 0.034, 2025: 0.030}

ventas_data = []
trx_counter = 1

for anio in ANIOS_HISTORICOS:
    n_ventas_anio = VENTAS_POR_ANIO[anio]
    p_anul_base = prob_anul_anual[anio]
    p_dev_base = prob_dev_anual[anio]

    for _ in range(n_ventas_anio):
        mes = random.choices(range(1, 13), weights=pesos_mes_ventas, k=1)[0]
        ultimo_dia = calendar.monthrange(anio, mes)[1]
        fecha_obj = datetime(
            anio, mes, random.randint(1, ultimo_dia),
            random.randint(8, 22), random.randint(0, 59), random.randint(0, 59),
        )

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

        # Estacionalidad puntual de devoluciones y anulaciones (post-fiestas y campañas)
        extra_dev = 0.018 if mes in (1, 6, 12) else 0.0
        extra_anul = 0.045 if mes in (5, 11, 12) else 0.0

        # Inyección de devoluciones o cobros erróneos (montos negativos o $0)
        monto_base = random.randint(40, 480) * 1000
        r_monto = random.random()
        if r_monto < (p_dev_base + extra_dev):
            # Monto devuelto realista (evita distorsión extrema por outliers aislados)
            monto_dev = random.randint(40, 360) * 1000
            monto_final = -monto_dev
        elif r_monto < (p_dev_base + extra_dev + 0.018):
            monto_final = 0 # Error de registro
        else:
            monto_final = monto_base

        r_est = random.random()
        if r_est < (p_anul_base + extra_anul):
            estado_trx = "ANULADA"
        elif r_est < (p_anul_base + extra_anul + 0.10):
            estado_trx = "PENDIENTE"
        else:
            estado_trx = "COMPLETADA"

        ventas_data.append({
            "id_transaccion": f"TRX-{trx_counter:06d}",
            "fecha_venta": fecha_str,
            "id_cliente": random.choice(clientes_disponibles) if random.random() > 0.05 else np.nan,
            "sku_producto": random.choice(skus_disponibles),
            "canal_venta": canal,
            "id_sucursal": sucursal_id,
            "cantidad": random.randint(1, 4),
            "monto_total": monto_final,
            "estado_transaccion": estado_trx,
        })
        trx_counter += 1

df_ventas = pd.DataFrame(ventas_data)
path_ventas_bronze = os.path.join(BRONZE_DIR, "ventas_comercial.csv")
df_ventas.to_csv(path_ventas_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_ventas_bronze}' generado con {len(df_ventas):,} registros ({ANIOS_HISTORICOS[0]}-{ANIOS_HISTORICOS[-1]}) y fallas de calidad.")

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
ORDENES_POR_ANIO = {2023: 270, 2024: 300, 2025: 330}
TOTAL_ORDENES_COMPRA = sum(ORDENES_POR_ANIO.values())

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
        "fecha_registro": (datetime(2021, 1, 1) + timedelta(days=rng_comp.randint(0, 700))).strftime("%Y-%m-%d"),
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
# 7. TABLA ORDENES DE COMPRA A PROVEEDORES (900 Registros · 2023-2025)
#    Calibrada frente a metas de Fill Rate (>= 75%), Presupuesto ($120M/mes) y Margen (>= 30%)
#    Errores: Fechas mezcladas, SKUs no homologados (incl. WEB_), costos negativos,
#    sucursal/bodega nulas, IDs de proveedores duplicados y estados inconsistentes
# -----------------------------------------------------------------------------
proveedores_disponibles = df_proveedores_final["id_proveedor_origen"].tolist()
bodegas_disponibles = ["BOD-01", "BOD-02", "BOD-03", "BOD-04", "BOD-05"]
variantes_recibida = ["RECIBIDA", "recibida", "RECIBIDA "]
variantes_parcial = ["PARCIAL", " parcial"]

# Mapa SKU tienda/web -> precio de venta para derivar un costo de compra realista
catalogo_rows = df_productos.to_dict("records")
# Perfil de margen por producto (la mayoría sobre meta 30%, algunos tensos < 30% para gestión)
rango_costo_prod = {}
for idx_p, p_row in enumerate(catalogo_rows):
    if idx_p in (2, 6, 11):
        rango_costo_prod[p_row["sku_sistema_tienda"]] = (0.71, 0.78)  # margen ~22%-29% (bajo meta)
    else:
        rango_costo_prod[p_row["sku_sistema_tienda"]] = (0.55, 0.70)  # margen ~30%-45% (en meta)

# Estacionalidad de aprovisionamiento (alza previa a Cyber y Navidad)
pesos_mes_compras = [0.90, 0.88, 0.96, 1.04, 1.12, 0.96, 0.94, 0.96, 1.02, 1.14, 1.16, 0.92]
# Mejora progresiva de Fill Rate (2023 -> 2025) con meses de tensión logística
prob_recibida_anual = {2023: 0.64, 2024: 0.69, 2025: 0.73}

ordenes_data = []
oc_counter = 1
for anio in ANIOS_HISTORICOS:
    p_rec_base = prob_recibida_anual[anio]
    for _ in range(ORDENES_POR_ANIO[anio]):
        prod_row = rng_comp.choice(catalogo_rows)
        # Mezclar SKU tienda y SKU web (incluye WEB_XXXX, SKUXXXX, P_XXX, PROD-XXX)
        sku_bruto = prod_row["sku_sistema_web"] if rng_comp.random() < 0.35 else prod_row["sku_sistema_tienda"]

        mes_ped = rng_comp.choices(range(1, 13), weights=pesos_mes_compras, k=1)[0]
        ultimo_dia = calendar.monthrange(anio, mes_ped)[1]
        # En diciembre del último año limitamos al día 10 para que fecha_recepcion no pase a 2026
        max_dia = 10 if (anio == ANIOS_HISTORICOS[-1] and mes_ped == 12) else ultimo_dia
        fecha_ped = datetime(anio, mes_ped, rng_comp.randint(1, max_dia))

        fmt_ped = rng_comp.random()
        if fmt_ped < 0.45:
            fecha_ped_str = fecha_ped.strftime("%Y-%m-%d %H:%M:%S")
        elif fmt_ped < 0.80:
            fecha_ped_str = fecha_ped.strftime("%d/%m/%Y")
        else:
            fecha_ped_str = fecha_ped.strftime("%Y/%m/%d")

        # Tensión puntual de proveedores en algunos meses pico (caída de Fill Rate bajo 75%)
        penal_mes = 0.14 if (anio, mes_ped) in {
            (2023, 3), (2023, 8), (2023, 11),
            (2024, 5), (2024, 9), (2024, 11),
            (2025, 4), (2025, 11),
        } else 0.0
        p_rec = max(0.45, p_rec_base - penal_mes)
        p_parc = 0.18 + penal_mes * 0.4
        p_pend = 0.07 + penal_mes * 0.3

        r_est = rng_comp.random()
        if r_est < p_rec:
            estado = rng_comp.choice(variantes_recibida)
        elif r_est < p_rec + p_parc:
            estado = rng_comp.choice(variantes_parcial)
        elif r_est < p_rec + p_parc + p_pend:
            estado = "PENDIENTE"
        else:
            estado = "CANCELADA"
        estado_norm = estado.strip().upper()

        cantidad_pedida = rng_comp.randint(6, 32)
        if estado_norm == "RECIBIDA":
            cantidad_recibida = cantidad_pedida
            dias_lead = rng_comp.randint(2, 14)
            fecha_rec = fecha_ped + timedelta(days=dias_lead)
        elif estado_norm == "PARCIAL":
            frac = rng_comp.uniform(0.50, 0.85)
            cantidad_recibida = max(1, min(cantidad_pedida - 1, int(round(cantidad_pedida * frac))))
            dias_lead = rng_comp.randint(4, 18)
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

        c_min, c_max = rango_costo_prod[prod_row["sku_sistema_tienda"]]
        factor_costo = rng_comp.uniform(c_min, c_max)
        costo_unit = int(round((prod_row["precio_unitario"] * factor_costo) / 1000.0) * 1000)
        # Inyectar error de signo en costo unitario
        if rng_comp.random() < 0.04:
            costo_unit = -costo_unit

        sucursal_dest = rng_comp.choice(sucursales) if rng_comp.random() > 0.06 else np.nan
        bodega_dest = rng_comp.choice(bodegas_disponibles) if rng_comp.random() > 0.04 else np.nan
        prov_id = rng_comp.choice(proveedores_disponibles) if rng_comp.random() > 0.03 else np.nan

        ordenes_data.append({
            "id_orden_compra": f"OC-{oc_counter:06d}",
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
        oc_counter += 1

df_ordenes = pd.DataFrame(ordenes_data)
path_oc_bronze = os.path.join(BRONZE_DIR, "ordenes_compra.csv")
df_ordenes.to_csv(path_oc_bronze, index=False, encoding="utf-8-sig")
print(f"[OK] '{path_oc_bronze}' generado ({len(df_ordenes)} órdenes de compra {ANIOS_HISTORICOS[0]}-{ANIOS_HISTORICOS[-1]} con fallas de calidad).")

# -----------------------------------------------------------------------------
# 8. TABLA INVENTARIO BODEGAS - SNAPSHOTS MENSUALES (Área Operaciones · 2023-2025)
#    Calibrada frente a umbral de riesgo (<= 25%) y cobertura saludable (30-120 días)
#    Errores: Stocks negativos, SKUs no homologados, fechas mezcladas,
#    nivel_reorden nulos, cortes duplicados y registros incompletos
# -----------------------------------------------------------------------------
# Generador independiente (semilla 202) para no alterar Ventas, Devoluciones ni Compras.
rng_inv = random.Random(202)

cortes_mensuales = [
    datetime(anio, mes, calendar.monthrange(anio, mes)[1])
    for anio in ANIOS_HISTORICOS
    for mes in range(1, 13)
]
# Mejora progresiva de control de inventario entre 2023 y 2025 (en torno al umbral 25%)
ajuste_riesgo_anual = {2023: 0.045, 2024: 0.015, 2025: -0.015}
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
    # Inyectar perfiles variados: 2 productos tensos (riesgo quiebre <30d), 3 lentos (>120d), 8 saludables (30-120d)
    if idx_p in (1, 10):
        perfil = "riesgo"
        reorden_base = 2
        max_base = 6
    elif idx_p in (3, 7, 11):
        perfil = "lento"
        reorden_base = 5
        max_base = 16
    else:
        perfil = "normal"
        reorden_base = 4
        max_base = 12
    parametros_prod[prod_row["sku_sistema_tienda"]] = (reorden_base, max_base, perfil)

inventario_bodegas_data = []
for fecha_corte in cortes_mensuales:
    # Presión estacional en Cyber/invierno (jun) y temporada navideña (nov-dic)
    if fecha_corte.month in (11, 12):
        presion_estacional = 0.09
    elif fecha_corte.month in (6, 7):
        presion_estacional = 0.04
    else:
        presion_estacional = 0.0
    presion_anual = ajuste_riesgo_anual.get(fecha_corte.year, 0.0)
    for bod_id, suc_id in bodega_a_sucursal.items():
        for prod_row in catalogo_rows:
            reorden, stock_max, perfil = parametros_prod[prod_row["sku_sistema_tienda"]]
            r_estado = rng_inv.random()

            if perfil == "riesgo":
                p_quiebre = max(0.05, 0.14 + presion_estacional * 0.5 + presion_anual * 0.5)
                p_critico = min(0.85, p_quiebre + 0.34 + presion_estacional * 0.6 + presion_anual)
                p_sobre = 0.02
            elif perfil == "lento":
                p_quiebre = 0.01
                p_critico = 0.04
                p_sobre = 0.58
            else:
                p_quiebre = max(0.01, 0.02 + presion_estacional * 0.35 + max(0.0, presion_anual * 0.3))
                p_critico = max(p_quiebre + 0.04, p_quiebre + 0.08 + presion_estacional * 0.8 + presion_anual)
                p_sobre = 0.06

            if r_estado < p_quiebre:
                # Algunos quiebres llegan como stock negativo por desfase de sincronización
                stock = rng_inv.randint(-4, -1) if rng_inv.random() < 0.40 else 0
            elif r_estado < p_critico:
                stock = rng_inv.randint(1, reorden)
            elif r_estado > (1.0 - p_sobre):
                stock = rng_inv.randint(stock_max + 3, stock_max + 12)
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

# Inyectar 36 duplicados del mismo corte (12 por año; la última lectura corrige el conteo físico)
for idx_dup in rng_inv.sample(range(len(inventario_bodegas_data)), 36):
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
print(f"[OK] '{path_inv_bod_bronze}' generado ({len(df_inv_bodegas)} registros de snapshots mensuales {ANIOS_HISTORICOS[0]}-{ANIOS_HISTORICOS[-1]} con fallas de calidad).")

print(f"\n--- ¡Proceso finalizado con éxito! Todos los archivos de prueba están listos en la capa bronze ({BRONZE_DIR}). ---")