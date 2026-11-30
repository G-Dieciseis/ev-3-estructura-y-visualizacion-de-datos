"""Utilidades de prueba: crean una copia aislada del proyecto en un directorio temporal.

Los scripts calculan sus rutas relativas a su propia ubicación, por lo que al
ejecutarlos desde la copia leen y escriben solo dentro de ella. Los datos reales
del proyecto (data/, logs/) nunca se tocan.
"""

import os
import sys
import shutil
import subprocess
import tempfile

PROYECTO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

if PROYECTO_DIR not in sys.path:
    sys.path.insert(0, PROYECTO_DIR)

_IGNORAR = shutil.ignore_patterns('__pycache__', '*.pyc')


def crear_proyecto_temporal(elementos=('generar_datos.py', 'ejecutar_pipeline.py',
                                       'pipeline_ventas', 'pipeline_devoluciones',
                                       'pipeline_compras_proveedor', 'pipeline_inventario',
                                       'dashboard')):
    """Copia solo código (sin datos) a un directorio temporal y crea las carpetas de datos vacías."""
    destino = tempfile.mkdtemp(prefix='dataretail360_test_')
    for elemento in elementos:
        origen = os.path.join(PROYECTO_DIR, elemento)
        if os.path.isdir(origen):
            shutil.copytree(origen, os.path.join(destino, elemento), ignore=_IGNORAR)
        else:
            shutil.copy2(origen, os.path.join(destino, elemento))
    for sub in ('data/capa_bronze', 'data/capa_silver', 'data/capa_gold', 'logs'):
        os.makedirs(os.path.join(destino, sub), exist_ok=True)
    return destino


def ejecutar(args, cwd):
    """Ejecuta un comando Python en la copia y falla con la salida completa si termina con error."""
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    res = subprocess.run([sys.executable] + list(args), cwd=cwd, env=env,
                         capture_output=True, text=True, encoding='utf-8')
    if res.returncode != 0:
        raise AssertionError(f"Falló {args} (código {res.returncode}):\n{res.stdout}\n{res.stderr}")
    return res


def eliminar(directorio):
    shutil.rmtree(directorio, ignore_errors=True)
