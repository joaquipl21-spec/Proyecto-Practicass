"""Respaldo de la base de datos SQLite.

Los respaldos se guardan en una carpeta (por defecto instance/backups/,
configurable desde /panel/respaldos) con timestamp en el nombre.
Se crea uno automáticamente al arrancar la app si el último tiene más de 24h.
Se conservan solo los últimos MAX_BACKUPS.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timedelta

from app.config import BASE_DIR

BACKUP_DIR = os.path.join(BASE_DIR, "instance", "backups")
MAX_BACKUPS = 10
HORAS_ENTRE_BACKUPS = 24
_CONFIG_FILE = os.path.join(BASE_DIR, "instance", "respaldos_config.json")


def get_backup_dir():
    """Carpeta activa de respaldos: la configurada o la predeterminada."""
    try:
        with open(_CONFIG_FILE, encoding="utf-8") as fh:
            ruta = ((json.load(fh) or {}).get("backup_dir") or "").strip()
        if ruta:
            return ruta
    except (OSError, ValueError):
        pass
    return BACKUP_DIR


def set_backup_dir(ruta):
    """
    Cambia la carpeta de respaldos. Devuelve (ok, mensaje).
    Crea la carpeta si no existe, verifica que se pueda escribir y
    mueve los respaldos existentes a la nueva ubicación.
    """
    ruta = (ruta or "").strip().strip('"')
    if not ruta:
        return False, "Ingresá una ruta de carpeta."

    if os.path.isfile(ruta):
        return False, "La ruta es un archivo, debe ser una carpeta."

    try:
        os.makedirs(ruta, exist_ok=True)
    except OSError as exc:
        return False, f"No se pudo crear la carpeta: {exc}"

    # Prueba de escritura real
    prueba = os.path.join(ruta, ".prueba_escritura")
    try:
        with open(prueba, "w", encoding="utf-8"):
            pass
        os.remove(prueba)
    except OSError as exc:
        return False, f"No se puede escribir en esa carpeta: {exc}"

    movidos = _mover_respaldos(ruta)
    try:
        with open(_CONFIG_FILE, "w", encoding="utf-8") as fh:
            json.dump({"backup_dir": ruta}, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        return False, f"No se pudo guardar la configuración: {exc}"

    if movidos:
        return True, f"Carpeta actualizada: se movieron {movidos} respaldo(s)."
    return True, "Carpeta actualizada."


def reset_backup_dir():
    """Vuelve a la carpeta predeterminada (instance/backups/)."""
    movidos = _mover_respaldos(BACKUP_DIR)
    try:
        if os.path.exists(_CONFIG_FILE):
            os.remove(_CONFIG_FILE)
    except OSError as exc:
        return False, f"No se pudo restablecer la configuración: {exc}"
    if movidos:
        return True, f"Carpeta predeterminada restablecida: se movieron {movidos} respaldo(s)."
    return True, "Carpeta predeterminada restablecida."


def _mover_respaldos(destino):
    """Mueve los respaldos de la carpeta actual a destino (best effort)."""
    origen = get_backup_dir()
    if os.path.abspath(origen) == os.path.abspath(destino):
        return 0
    movidos = 0
    for item in listar_backups():
        try:
            os.makedirs(destino, exist_ok=True)
            shutil.move(item["ruta"], os.path.join(destino, item["nombre"]))
            movidos += 1
        except OSError:
            pass
    return movidos


def ruta_base_datos(uri):
    """Devuelve la ruta del archivo SQLite desde la URI de Flask, o None."""
    if uri and uri.startswith("sqlite:///"):
        return uri[len("sqlite:///"):]
    return None


def crear_backup(uri, max_backups=MAX_BACKUPS):
    """Copia consistente de la base a la carpeta de respaldos. Devuelve la ruta o None."""
    origen = ruta_base_datos(uri)
    if not origen or not os.path.exists(origen):
        return None

    carpeta = get_backup_dir()
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = os.path.join(carpeta, f"inventario_{marca}.db")

    # Evitar colisión si se crean dos en el mismo segundo
    n = 1
    while os.path.exists(destino):
        destino = os.path.join(carpeta, f"inventario_{marca}_{n}.db")
        n += 1

    try:
        os.makedirs(carpeta, exist_ok=True)
        # API de backup de sqlite3: copia consistente aunque haya escrituras
        origen_con = sqlite3.connect(origen)
        destino_con = sqlite3.connect(destino)
        try:
            origen_con.backup(destino_con)
        finally:
            destino_con.close()
            origen_con.close()
    except Exception:
        # Fallback: copia de archivo plano
        try:
            shutil.copy2(origen, destino)
        except OSError:
            # Carpeta inaccesible: no frenar el sistema
            return None

    _podar(max_backups)
    return destino


def listar_backups():
    """Lista los respaldos de la carpeta activa, del más reciente al más viejo."""
    carpeta = get_backup_dir()
    if not os.path.isdir(carpeta):
        return []

    items = []
    for nombre in os.listdir(carpeta):
        if not nombre.endswith(".db"):
            continue
        ruta = os.path.join(carpeta, nombre)
        if not os.path.isfile(ruta):
            continue
        items.append({
            "nombre": nombre,
            "ruta": ruta,
            "fecha": datetime.fromtimestamp(os.path.getmtime(ruta)),
            "tamano": os.path.getsize(ruta),
        })
    items.sort(key=lambda i: i["fecha"], reverse=True)
    return items


def backup_automatico(uri, max_backups=MAX_BACKUPS):
    """Crea un respaldo si el último tiene más de 24h (o no hay ninguno)."""
    existentes = listar_backups()
    if existentes and datetime.now() - existentes[0]["fecha"] < timedelta(
        hours=HORAS_ENTRE_BACKUPS
    ):
        return None
    return crear_backup(uri, max_backups)


def _podar(max_backups):
    """Conserva solo los últimos max_backups respaldos."""
    if not max_backups:
        return
    for item in listar_backups()[max_backups:]:
        try:
            os.remove(item["ruta"])
        except OSError:
            pass
