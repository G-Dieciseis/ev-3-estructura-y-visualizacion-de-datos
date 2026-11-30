"""
Script orquestador del Pipeline ETL Completo:
1. generar_datos.py              -> Genera datos sintéticos con falencias en data/capa_bronze/
2. pipeline_ventas/01_limpieza.py -> Limpia y estandariza los datos hacia data/capa_silver/
3. pipeline_ventas/02_carga.py    -> Construye dimensiones y fact_ventas en data/capa_gold/
4. pipeline_devoluciones (python -m) -> Construye fact_devoluciones en data/capa_gold/
5. pipeline_compras_proveedor (python -m) -> Construye dim_proveedor (SCD2), dim_bodega (SCD1) y fact_compras_proveedor
6. pipeline_inventario (python -m) -> Construye dim_estado_stock y fact_inventario (Snapshot Periódico)
7. dashboard.generar_dashboards_kpi (python -m) -> Actualiza vistas Gold y genera dashboards KPI
   (Ventas, Compras, Devoluciones, Inventario y Control SCD)
"""

import sys
import subprocess
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BRONZE_DIR = os.path.join(BASE_DIR, "data", "capa_bronze")

# Archivos que genera generar_datos.py. Si ya existen todos, NO se regeneran, para que
# cualquier modificación manual de los datos (p. ej. cambios para probar SCD1/SCD2)
# fluya por Silver -> Gold -> Dashboards al correr el script completo.
ARCHIVOS_BRONZE = [
    "clientes_marketing.csv",
    "productos_catalogo.xlsx",
    "ventas_comercial.csv",
    "inventario_operaciones.csv",
    "proveedores_compras.csv",
    "bodegas_operaciones.csv",
    "ordenes_compra.csv",
    "inventario_bodegas.csv",
]

PASOS = [
    ("1. Generación de Datos (Bronze)", [sys.executable, os.path.join(BASE_DIR, "generar_datos.py")]),
    ("2. Limpieza y Calidad (Silver)", [sys.executable, os.path.join(BASE_DIR, "pipeline_ventas", "01_limpieza.py")]),
    ("3. Carga Dimensional y Fact Ventas (Gold)", [sys.executable, os.path.join(BASE_DIR, "pipeline_ventas", "02_carga.py")]),
    ("4. Carga Fact Devoluciones (Gold)", [sys.executable, "-m", "pipeline_devoluciones"]),
    ("5. Carga Fact Compras Proveedor (Gold)", [sys.executable, "-m", "pipeline_compras_proveedor"]),
    ("6. Carga Fact Inventario por Bodega (Gold)", [sys.executable, "-m", "pipeline_inventario"]),
    ("7. Vistas Gold y Dashboards KPI (Ventas, Compras, Devoluciones, Inventario y SCD)", [sys.executable, "-m", "dashboard.generar_dashboards_kpi"]),
]


def bronze_completo():
    return all(os.path.isfile(os.path.join(BRONZE_DIR, f)) for f in ARCHIVOS_BRONZE)


def main():
    regenerar = "--regenerar" in sys.argv[1:]
    print("==================================================")
    print("INICIANDO EJECUCIÓN DEL PIPELINE ETL END-TO-END")
    print("==================================================")

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for nombre, cmd in PASOS:
        if nombre.startswith("1.") and not regenerar and bronze_completo():
            print(
                f"\n>>> Omitido: {nombre} (Bronze ya existe; se usan los datos actuales, "
                "incluidos cambios manuales. Use --regenerar para recrearlos)."
            )
            continue
        print(f"\n>>> Ejecutando: {nombre}...")
        res = subprocess.run(cmd, cwd=BASE_DIR, env=env)
        if res.returncode != 0:
            print(f"\n[ERROR] Falló el paso '{nombre}' con código {res.returncode}. Abortando pipeline.")
            sys.exit(res.returncode)

    print("\n==================================================")
    print("[OK] PIPELINE ETL COMPLETADO EXITOSAMENTE")
    print("==================================================")


if __name__ == "__main__":
    main()
