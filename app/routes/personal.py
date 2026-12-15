import unicodedata

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Personal, Usuario, Rol

personal_bp = Blueprint("personal", __name__, template_folder="../templates")

CLAVE_MINIMA = 6


def solo_encargado():
    if not current_user.is_authenticated or not current_user.es_encargado:
        flash("Solo el encargado de ropería puede acceder a esta sección.", "warning")
        return redirect(url_for("index"))


def _username_sugerido(bombero):
    """Primera inicial del nombre + apellido, sin acentos ni caracteres raros.

    Si ya está ocupado, le agrega un número (juan, juan2, juan3...).
    """
    base = f"{bombero.nombre[:1]}{bombero.apellido}".lower()
    base = "".join(
        c for c in unicodedata.normalize("NFD", base)
        if unicodedata.category(c) != "Mn"
    )
    base = "".join(c for c in base if c.isalnum()) or "bombero"

    sugerido = base
    n = 1
    while Usuario.query.filter(func.lower(Usuario.username) == sugerido).first():
        n += 1
        sugerido = f"{base}{n}"
    return sugerido


@personal_bp.route("/")
@login_required
def index():
    """Lista de personal.

    La columna de accesos y los botones de alta/baja son solo para el encargado.
    `?inactivos=1` muestra las fichas dadas de baja (para poder reactivarlas).
    """
    ver_inactivos = request.args.get("inactivos") == "1"
    consulta = Personal.query
    if not ver_inactivos:
        consulta = consulta.filter_by(activo=True)
    bomberos = consulta.order_by(Personal.apellido, Personal.nombre).all()

    # Una sola query para todas las filas (evita el N+1 de la relación)
    accesos = {
        u.personal_id: u
        for u in Usuario.query.filter(Usuario.personal_id.isnot(None)).all()
    }
    inactivos = Personal.query.filter_by(activo=False).count()

    return render_template(
        "personal/index.html",
        bomberos=bomberos,
        accesos=accesos,
        ver_inactivos=ver_inactivos,
        inactivos=inactivos,
    )


@personal_bp.route("/agregar", methods=["GET", "POST"])
@login_required
def agregar():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    if request.method == "POST":
        legajo = (request.form.get("legajo") or "").strip()
        nombre = (request.form.get("nombre") or "").strip()
        apellido = (request.form.get("apellido") or "").strip()
        cargo = request.form.get("cargo") or ""
        casillero = (request.form.get("casillero") or "").strip() or None

        if not legajo or not nombre or not apellido or not cargo:
            flash("Todos los campos son obligatorios.", "danger")
            return render_template("personal/form.html")

        if Personal.query.filter_by(legajo=legajo).first():
            flash("Ya existe un bombero con ese legajo.", "danger")
            return render_template("personal/form.html")

        bombero = Personal(
            legajo=legajo, nombre=nombre, apellido=apellido,
            cargo=cargo, casillero=casillero, activo=True,
        )
        db.session.add(bombero)
        db.session.commit()
        flash(f"Bombero {apellido}, {nombre} registrado correctamente.", "success")
        return redirect(url_for("personal.index"))

    return render_template("personal/form.html")


@personal_bp.route("/<int:bombero_id>/acceso", methods=["GET", "POST"])
@login_required
def acceso(bombero_id):
    """Alta y edición del acceso al sistema de un bombero (solo encargado).

    - Alta: usuario + contraseña (mínimo CLAVE_MINIMA), rol fijo BOMBERO.
    - Edición: se puede cambiar el usuario, dejar la contraseña vacía para
      no tocarla, y activar/desactivar el acceso con el checkbox.
    """
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    bombero = db.session.get(Personal, bombero_id)
    if not bombero:
        flash("Bombero no encontrado.", "danger")
        return redirect(url_for("personal.index"))

    usuario = Usuario.query.filter_by(personal_id=bombero.id_bombero).first()

    if request.method == "POST":
        username = (request.form.get("username") or "").strip().lower()
        clave = request.form.get("clave") or ""
        clave2 = request.form.get("clave2") or ""
        acceso_activo = "1" in request.form.getlist("acceso_activo")

        def error(msg):
            flash(msg, "danger")
            return render_template(
                "personal/acceso.html",
                bombero=bombero,
                usuario=usuario,
                username_ingresado=username,
            )

        if len(username) < 3:
            return error("El usuario debe tener al menos 3 caracteres.")

        repetido = (
            Usuario.query
            .filter(func.lower(Usuario.username) == username)
            .filter(Usuario.id != (usuario.id if usuario else -1))
            .first()
        )
        if repetido:
            return error(f"El usuario '{username}' ya está en uso. Elegí otro.")

        if clave or clave2:
            if clave != clave2:
                return error("Las contraseñas no coinciden.")
            if len(clave) < CLAVE_MINIMA:
                return error(
                    f"La contraseña debe tener al menos {CLAVE_MINIMA} caracteres."
                )
        elif not usuario:
            return error(
                f"Ingresá una contraseña de al menos {CLAVE_MINIMA} caracteres."
            )

        if usuario:
            usuario.username = username
            if clave:
                usuario.set_password(clave)
            usuario.activo = acceso_activo
            accion = "Actualizado"
        else:
            usuario = Usuario(
                username=username,
                rol=Rol.BOMBERO.value,
                activo=acceso_activo,
                personal_id=bombero.id_bombero,
            )
            usuario.set_password(clave)
            db.session.add(usuario)
            accion = "Creado"

        db.session.commit()

        estado = "" if usuario.activo else " (acceso desactivado)"
        flash(
            f"{accion} el acceso de {bombero.apellido}, {bombero.nombre}: "
            f"{username}{estado}.",
            "success",
        )
        return redirect(url_for("personal.index"))

    # GET: formulario precargado (usuario sugerido si aún no tiene acceso)
    return render_template(
        "personal/acceso.html",
        bombero=bombero,
        usuario=usuario,
        username_ingresado=usuario.username if usuario else _username_sugerido(bombero),
    )


@personal_bp.route("/<int:bombero_id>/desactivar", methods=["POST"])
@login_required
def desactivar(bombero_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    bombero = db.session.get(Personal, bombero_id)
    if not bombero:
        flash("Bombero no encontrado.", "danger")
        return redirect(url_for("personal.index"))

    bombero.activo = False

    # Baja la ficha = baja también el acceso (no puede seguir entrando)
    usuario = Usuario.query.filter_by(personal_id=bombero.id_bombero).first()
    acceso_bloqueado = bool(usuario and usuario.activo)
    if acceso_bloqueado:
        usuario.activo = False

    db.session.commit()
    mensaje = f"Bombero {bombero.apellido}, {bombero.nombre} desactivado"
    mensaje += " y su acceso bloqueado." if acceso_bloqueado else "."
    flash(mensaje, "info")
    return redirect(url_for("personal.index"))


@personal_bp.route("/<int:bombero_id>/reactivar", methods=["POST"])
@login_required
def reactivar(bombero_id):
    """Reactiva una ficha dada de baja (solo encargado, desde ?inactivos=1)."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    bombero = db.session.get(Personal, bombero_id)
    if not bombero:
        flash("Bombero no encontrado.", "danger")
        return redirect(url_for("personal.index"))

    bombero.activo = True
    db.session.commit()

    usuario = Usuario.query.filter_by(personal_id=bombero.id_bombero).first()
    if usuario and not usuario.activo:
        flash(
            f"{bombero.apellido}, {bombero.nombre} reactivado. Su acceso sigue "
            "bloqueado: activalo desde 'Editar acceso'.",
            "warning",
        )
    else:
        flash(f"{bombero.apellido}, {bombero.nombre} reactivado.", "success")
    return redirect(url_for("personal.index", inactivos=1))
