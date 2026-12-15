from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Proveedor

proveedores_bp = Blueprint("proveedores", __name__, template_folder="../templates")


def solo_encargado():
    if not current_user.is_authenticated or not current_user.es_encargado:
        flash("Solo el encargado de ropería puede acceder a esta sección.", "warning")
        return redirect(url_for("index"))


@proveedores_bp.route("/")
@login_required
def index():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    proveedores = Proveedor.query.order_by(Proveedor.activo.desc(), Proveedor.nombre).all()
    return render_template("proveedores/index.html", proveedores=proveedores)


@proveedores_bp.route("/agregar", methods=["GET", "POST"])
@login_required
def agregar():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    if request.method == "POST":
        datos = _leer_form(request.form)

        if not datos["nombre"]:
            flash("El nombre del proveedor es obligatorio.", "danger")
            return render_template("proveedores/form.html", proveedor=None, valores=datos)

        if Proveedor.query.filter_by(nombre=datos["nombre"]).first():
            flash(f"Ya existe un proveedor llamado '{datos['nombre']}'.", "danger")
            return render_template("proveedores/form.html", proveedor=None, valores=datos)

        proveedor = Proveedor(**datos, activo=True)
        db.session.add(proveedor)
        db.session.commit()
        flash(f"Proveedor '{proveedor.nombre}' agregado correctamente.", "success")
        return redirect(url_for("proveedores.index"))

    return render_template("proveedores/form.html", proveedor=None, valores=_vacio())


@proveedores_bp.route("/<int:proveedor_id>/editar", methods=["GET", "POST"])
@login_required
def editar(proveedor_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    proveedor = db.session.get(Proveedor, proveedor_id)
    if not proveedor:
        flash("Proveedor no encontrado.", "danger")
        return redirect(url_for("proveedores.index"))

    if request.method == "POST":
        datos = _leer_form(request.form)

        if not datos["nombre"]:
            flash("El nombre del proveedor es obligatorio.", "danger")
            return render_template(
                "proveedores/form.html", proveedor=proveedor, valores=datos
            )

        duplicado = (
            Proveedor.query.filter_by(nombre=datos["nombre"])
            .filter(Proveedor.id != proveedor.id)
            .first()
        )
        if duplicado:
            flash(f"Ya existe otro proveedor llamado '{datos['nombre']}'.", "danger")
            return render_template(
                "proveedores/form.html", proveedor=proveedor, valores=datos
            )

        for campo, valor in datos.items():
            setattr(proveedor, campo, valor)
        db.session.commit()
        flash(f"Proveedor '{proveedor.nombre}' actualizado.", "success")
        return redirect(url_for("proveedores.index"))

    valores = {
        "nombre": proveedor.nombre or "",
        "telefono": proveedor.telefono or "",
        "email": proveedor.email or "",
        "direccion": proveedor.direccion or "",
        "observaciones": proveedor.observaciones or "",
    }
    return render_template(
        "proveedores/form.html", proveedor=proveedor, valores=valores
    )


@proveedores_bp.route("/<int:proveedor_id>/borrar", methods=["POST"])
@login_required
def borrar(proveedor_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    proveedor = db.session.get(Proveedor, proveedor_id)
    if not proveedor:
        flash("Proveedor no encontrado.", "danger")
        return redirect(url_for("proveedores.index"))

    if proveedor.prendas:
        # No se borra si tiene prendas asociadas: se da de baja para
        # conservar el vínculo con el inventario existente.
        proveedor.activo = False
        db.session.commit()
        flash(
            f"'{proveedor.nombre}' tiene {len(proveedor.prendas)} elemento(s) asociado(s): "
            "se dio de baja en lugar de eliminarlo.",
            "info",
        )
    else:
        nombre = proveedor.nombre
        db.session.delete(proveedor)
        db.session.commit()
        flash(f"Proveedor '{nombre}' eliminado.", "info")

    return redirect(url_for("proveedores.index"))


def _leer_form(form):
    return {
        "nombre": (form.get("nombre") or "").strip(),
        "telefono": (form.get("telefono") or "").strip(),
        "email": (form.get("email") or "").strip(),
        "direccion": (form.get("direccion") or "").strip(),
        "observaciones": (form.get("observaciones") or "").strip(),
    }


def _vacio():
    return {
        "nombre": "",
        "telefono": "",
        "email": "",
        "direccion": "",
        "observaciones": "",
    }
