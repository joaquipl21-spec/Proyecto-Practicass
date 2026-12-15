import os
import shutil
import uuid
from datetime import date, datetime

from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
    send_file,
)
from flask_login import login_required, current_user

from app.config import BASE_DIR
from app.extensions import db
from app.models import (
    Personal,
    TipoPrenda,
    Prenda,
    AsignacionPrenda,
    PlanillaControl,
    PlanillaControlItem,
    PlanillaImagen,
)

planillas_bp = Blueprint("planillas", __name__, template_folder="../templates")


def solo_encargado():
    if not current_user.is_authenticated or not current_user.es_encargado:
        flash("Solo el encargado de ropería puede acceder a esta sección.", "warning")
        return redirect(url_for("index"))


def _catalogo():
    """Catálogo de ítems en el orden de la planilla impresa.

    Solo los tipos marcados como "va en la planilla" (en_planilla).
    """
    return (
        TipoPrenda.query.filter(TipoPrenda.en_planilla.is_(True))
        .order_by(TipoPrenda.id)
        .all()
    )


def _leer_items(form, tipos):
    """Lee las filas del formulario (nombres por tipo_id)."""
    items = []
    for i, tipo in enumerate(tipos, 1):
        items.append({
            "orden": i,
            "tipo_id": tipo.id,
            "descripcion": tipo.nombre,
            "control_nro": (form.get(f"control_nro_{tipo.id}") or "").strip(),
            "talle": (form.get(f"talle_{tipo.id}") or "").strip(),
            "observaciones": (form.get(f"obs_{tipo.id}") or "").strip(),
            "propio": "1" in form.getlist(f"propio_{tipo.id}"),
            "del_cuartel": "1" in form.getlist(f"del_cuartel_{tipo.id}"),
        })
    return items


def _valores_desde_form(form):
    """Arma el diccionario de cabecera para re-renderizar el formulario."""
    return {
        "personal_id": form.get("personal_id", type=int),
        "anio": form.get("anio") or str(date.today().year),
        "fecha_control": form.get("fecha_control") or date.today().isoformat(),
        "casillero_nro": (form.get("casillero_nro") or "").strip(),
        "observaciones_generales": form.get("observaciones_generales") or "",
        "aclaracion_conformidad": form.get("aclaracion_conformidad") or "",
    }


# =====================================================================
# LISTA DE PLANILLAS
# =====================================================================
@planillas_bp.route("/")
@login_required
def index():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    filtro_bombero = request.args.get("bombero", type=int)
    filtro_anio = request.args.get("anio", type=int)

    q = PlanillaControl.query.join(Personal)
    if filtro_bombero:
        q = q.filter(PlanillaControl.personal_id == filtro_bombero)
    if filtro_anio:
        q = q.filter(PlanillaControl.anio == filtro_anio)
    planillas = q.order_by(
        PlanillaControl.fecha_control.desc(), Personal.apellido, Personal.nombre
    ).all()

    bomberos = Personal.query.filter_by(activo=True).order_by(Personal.apellido, Personal.nombre).all()

    anios = sorted(
        {a for (a,) in db.session.query(PlanillaControl.anio).distinct().all()}
        | {date.today().year},
        reverse=True,
    )

    return render_template(
        "planillas/index.html",
        planillas=planillas,
        bomberos=bomberos,
        anios=anios,
        filtro_bombero=filtro_bombero,
        filtro_anio=filtro_anio,
    )


# =====================================================================
# NUEVA / EDITAR PLANILLA
# =====================================================================
def _formulario(planilla, tipos, bomberos, valores, items):
    return render_template(
        "planillas/form.html",
        planilla=planilla,
        tipos=tipos,
        bomberos=bomberos,
        valores=valores,
        items=items,
        hoy=date.today().isoformat(),
        anio_actual=date.today().year,
    )


def _guardar_cabecera(planilla, form, bombero):
    """Actualiza (o crea) la cabecera de la planilla desde el formulario."""
    anio = form.get("anio", type=int) or date.today().year
    fecha_s = form.get("fecha_control") or date.today().isoformat()
    try:
        fecha = datetime.strptime(fecha_s, "%Y-%m-%d").date()
    except ValueError:
        fecha = date.today()

    planilla.anio = anio
    planilla.fecha_control = fecha
    planilla.casillero_nro = (form.get("casillero_nro") or "").strip() or bombero.casillero
    planilla.observaciones_generales = (form.get("observaciones_generales") or "").strip()
    planilla.aclaracion_conformidad = (form.get("aclaracion_conformidad") or "").strip()
    planilla.firma_encargado = current_user.username
    planilla.creado_por = planilla.creado_por or current_user.username
    planilla.personal_id = bombero.id_bombero


def _sincronizar_items(planilla, datos_items):
    """Actualiza los ítems existentes, crea los nuevos y borra los obsoletos."""
    existentes = {it.tipo_id: it for it in planilla.items}
    for data in datos_items:
        item = existentes.pop(data["tipo_id"], None)
        if item:
            for campo, valor in data.items():
                setattr(item, campo, valor)
        else:
            planilla.items.append(PlanillaControlItem(**data))
    for item in existentes.values():
        db.session.delete(item)


@planillas_bp.route("/nueva", methods=["GET", "POST"])
@login_required
def nueva():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipos = _catalogo()
    bomberos = Personal.query.filter_by(activo=True).order_by(Personal.apellido, Personal.nombre).all()

    if request.method == "POST":
        bombero = db.session.get(Personal, request.form.get("personal_id", type=int) or 0)
        if not bombero:
            flash("Elegí un bombero para la planilla.", "danger")
            valores = _valores_desde_form(request.form)
            items = _leer_items(request.form, tipos)
            return _formulario(None, tipos, bomberos, valores, items)

        planilla = PlanillaControl()
        _guardar_cabecera(planilla, request.form, bombero)
        db.session.add(planilla)
        for data in _leer_items(request.form, tipos):
            planilla.items.append(PlanillaControlItem(**data))
        db.session.commit()

        flash(
            f"Planilla de {bombero.apellido}, {bombero.nombre} creada correctamente.",
            "success",
        )
        return redirect(url_for("planillas.editar", planilla_id=planilla.id))

    valores = {
        "personal_id": request.args.get("bombero", type=int),
        "anio": str(date.today().year),
        "fecha_control": date.today().isoformat(),
        "casillero_nro": "",
        "observaciones_generales": "",
        "aclaracion_conformidad": "",
    }
    items = [
        {
            "tipo_id": t.id,
            "descripcion": t.nombre,
            "control_nro": "",
            "talla": "",
            "observaciones": "",
            "propio": False,
            "del_cuartel": False,
        }
        for t in tipos
    ]
    return _formulario(None, tipos, bomberos, valores, items)


@planillas_bp.route("/<int:planilla_id>/editar", methods=["GET", "POST"])
@login_required
def editar(planilla_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    planilla = db.session.get(PlanillaControl, planilla_id)
    if not planilla:
        flash("Planilla no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    tipos = _catalogo()
    bomberos = Personal.query.filter_by(activo=True).order_by(Personal.apellido, Personal.nombre).all()

    if request.method == "POST":
        bombero = db.session.get(Personal, request.form.get("personal_id", type=int) or 0)
        if not bombero:
            flash("La planilla debe tener un bombero.", "danger")
            valores = _valores_desde_form(request.form)
            items = _leer_items(request.form, tipos)
            return _formulario(planilla, tipos, bomberos, valores, items)

        _guardar_cabecera(planilla, request.form, bombero)
        datos_items = _leer_items(request.form, tipos)
        # Preservar los ítems existentes que hoy están fuera del catálogo
        # (p. ej. un tipo que se marcó "no va en planilla" después de creada
        # la planilla): no deben borrarse.
        conocidos = {d["tipo_id"] for d in datos_items}
        for it in planilla.items:
            if it.tipo_id not in conocidos:
                datos_items.append({
                    "orden": it.orden,
                    "tipo_id": it.tipo_id,
                    "descripcion": it.descripcion,
                    "control_nro": it.control_nro or "",
                    "talle": it.talle or "",
                    "observaciones": it.observaciones or "",
                    "propio": bool(it.propio),
                    "del_cuartel": bool(it.del_cuartel),
                })
        # Renumerar para evitar órdenes duplicados (catálogo + preservados)
        for i, data in enumerate(datos_items, 1):
            data["orden"] = i
        _sincronizar_items(planilla, datos_items)
        db.session.commit()

        flash("Planilla guardada.", "success")
        return redirect(url_for("planillas.editar", planilla_id=planilla.id))

    valores = {
        "personal_id": planilla.personal_id,
        "anio": str(planilla.anio),
        "fecha_control": planilla.fecha_control.isoformat(),
        "casillero_nro": planilla.casillero_nro or "",
        "observaciones_generales": planilla.observaciones_generales or "",
        "aclaracion_conformidad": planilla.aclaracion_conformidad or "",
    }
    items = [
        {
            "tipo_id": it.tipo_id,
            "descripcion": it.descripcion,
            "control_nro": it.control_nro or "",
            "talla": it.talle or "",
            "observaciones": it.observaciones or "",
            "propio": bool(it.propio),
            "del_cuartel": bool(it.del_cuartel),
        }
        for it in sorted(planilla.items, key=lambda x: x.orden)
    ]
    # Si el catálogo creció, agregar las filas que falten
    conocidos = {i["tipo_id"] for i in items}
    for t in tipos:
        if t.id not in conocidos:
            items.append({
                "tipo_id": t.id,
                "descripcion": t.nombre,
                "control_nro": "",
                "talla": "",
                "observaciones": "",
                "propio": False,
                "del_cuartel": False,
            })
    return _formulario(planilla, tipos, bomberos, valores, items)


@planillas_bp.route("/<int:planilla_id>/borrar", methods=["POST"])
@login_required
def borrar(planilla_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    planilla = db.session.get(PlanillaControl, planilla_id)
    if not planilla:
        flash("Planilla no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    nombre = planilla.nombre_bombero
    carpeta_fotos = os.path.join(IMG_DIR, str(planilla.id))
    db.session.delete(planilla)
    db.session.commit()
    # Las fotos de la planilla también se borran del disco
    shutil.rmtree(carpeta_fotos, ignore_errors=True)
    flash(f"Planilla de {nombre} eliminada.", "info")
    return redirect(url_for("planillas.index"))


# =====================================================================
# IMÁGENES DE LA PLANILLA (evidencia de devolución de material)
# =====================================================================
IMG_DIR = os.path.join(BASE_DIR, "instance", "planillas_img")
IMG_EXTENSIONES = {"jpg", "jpeg", "png", "webp", "gif"}
IMG_MAX_BYTES = 8 * 1024 * 1024  # 8 MB por archivo
IMG_MAX_POR_PLANILLA = 10  # fotos por planilla


def _carpeta_planilla(planilla_id, crear=False):
    """Carpeta de fotos de una planilla (se crea solo si se pide)."""
    ruta = os.path.join(IMG_DIR, str(planilla_id))
    if crear:
        os.makedirs(ruta, exist_ok=True)
    return ruta


def _ruta_imagen(img):
    """Ruta en disco de una imagen; None si el nombre es raro o no existe."""
    if os.path.basename(img.archivo) != img.archivo:
        return None
    ruta = os.path.join(_carpeta_planilla(img.planilla_id), img.archivo)
    return ruta if os.path.isfile(ruta) else None


def _extension_de(nombre):
    if "." not in (nombre or ""):
        return ""
    return nombre.rsplit(".", 1)[-1].lower()


@planillas_bp.route("/<int:planilla_id>/imagenes", methods=["GET", "POST"])
@login_required
def imagenes(planilla_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    planilla = db.session.get(PlanillaControl, planilla_id)
    if not planilla:
        flash("Planilla no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    if request.method == "POST":
        archivos = [f for f in request.files.getlist("imagenes") if f and f.filename]
        if not archivos:
            flash("Elegí al menos una imagen para subir.", "warning")
            return redirect(url_for("planillas.imagenes", planilla_id=planilla.id))

        subidas = 0
        rechazadas = []
        for archivo in archivos:
            usadas = len(planilla.imagenes) + subidas
            if usadas >= IMG_MAX_POR_PLANILLA:
                rechazadas.append(
                    f"{archivo.filename} (máximo {IMG_MAX_POR_PLANILLA} imágenes por planilla)"
                )
                continue

            ext = _extension_de(archivo.filename)
            if ext not in IMG_EXTENSIONES:
                rechazadas.append(f"{archivo.filename} (formato no permitido)")
                continue

            archivo.seek(0, os.SEEK_END)
            tam = archivo.tell()
            archivo.seek(0)
            if tam == 0:
                rechazadas.append(f"{archivo.filename} (archivo vacío)")
                continue
            if tam > IMG_MAX_BYTES:
                rechazadas.append(f"{archivo.filename} (supera los 8 MB)")
                continue

            nombre = f"{uuid.uuid4().hex}.{ext}"
            archivo.save(os.path.join(_carpeta_planilla(planilla.id, crear=True), nombre))
            db.session.add(
                PlanillaImagen(
                    planilla_id=planilla.id,
                    archivo=nombre,
                    original=archivo.filename,
                    subido_por=current_user.username,
                )
            )
            subidas += 1

        db.session.commit()

        if subidas:
            msg = f"{subidas} imagen(es) subida(s)."
            if rechazadas:
                msg += " No se subieron: " + "; ".join(rechazadas) + "."
            flash(msg, "success" if not rechazadas else "warning")
        else:
            flash("Ninguna imagen pudo subirse: " + "; ".join(rechazadas), "danger")
        return redirect(url_for("planillas.imagenes", planilla_id=planilla.id))

    lista = sorted(planilla.imagenes, key=lambda i: i.id or 0, reverse=True)
    return render_template(
        "planillas/imagenes.html",
        planilla=planilla,
        imagenes=lista,
        max_imagenes=IMG_MAX_POR_PLANILLA,
        max_mb=IMG_MAX_BYTES // (1024 * 1024),
        restantes=max(0, IMG_MAX_POR_PLANILLA - len(lista)),
    )


@planillas_bp.route("/<int:planilla_id>/imagenes/<int:imagen_id>")
@login_required
def ver_imagen(planilla_id, imagen_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    img = db.session.get(PlanillaImagen, imagen_id)
    if not img or img.planilla_id != planilla_id:
        flash("Imagen no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    ruta = _ruta_imagen(img)
    if not ruta:
        flash("El archivo de la imagen ya no existe en disco.", "warning")
        return redirect(url_for("planillas.imagenes", planilla_id=planilla_id))
    return send_file(ruta)


@planillas_bp.route("/<int:planilla_id>/imagenes/<int:imagen_id>/borrar", methods=["POST"])
@login_required
def borrar_imagen(planilla_id, imagen_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    img = db.session.get(PlanillaImagen, imagen_id)
    if not img or img.planilla_id != planilla_id:
        flash("Imagen no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    ruta = _ruta_imagen(img)
    db.session.delete(img)
    db.session.commit()
    if ruta:
        try:
            os.remove(ruta)
        except OSError:
            pass

    flash("Imagen eliminada.", "info")
    return redirect(url_for("planillas.imagenes", planilla_id=planilla_id))


# =====================================================================
# API: asignaciones vigentes (para precargar la planilla)
# =====================================================================
@planillas_bp.route("/api/asignaciones")
@login_required
def api_asignaciones():
    if not current_user.is_authenticated or not current_user.es_encargado:
        return jsonify({"error": "no autorizado"}), 403

    bombero_id = request.args.get("bombero_id", type=int)
    if not bombero_id:
        return jsonify([])

    asignaciones = (
        AsignacionPrenda.query
        .filter_by(bombero_id=bombero_id, fecha_fin=None)
        .all()
    )
    datos = []
    for a in asignaciones:
        prenda = a.prenda
        if not prenda or not prenda.tipo_id:
            continue
        datos.append({
            "tipo_id": prenda.tipo_id,
            "control_nro": prenda.codigo,
            "talle": prenda.talla or "",
        })
    return jsonify(datos)


# =====================================================================
# IMPRESIÓN
# =====================================================================
@planillas_bp.route("/<int:planilla_id>/imprimir")
@login_required
def imprimir(planilla_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    planilla = db.session.get(PlanillaControl, planilla_id)
    if not planilla:
        flash("Planilla no encontrada.", "danger")
        return redirect(url_for("planillas.index"))

    items = sorted(planilla.items, key=lambda x: x.orden)
    return render_template("planillas/imprimir.html", planilla=planilla, items=items)
