from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user

from app.extensions import db
from app.models import Usuario

auth_bp = Blueprint("auth", __name__, template_folder="../templates")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        usuario = Usuario.query.filter_by(username=username).first()
        if not usuario or not usuario.check_password(password):
            flash("Usuario o contraseña incorrectos.", "danger")
            return render_template("auth/login.html")

        if not usuario.activo:
            flash("Tu usuario está desactivado.", "danger")
            return render_template("auth/login.html")

        # Ficha dada de baja = no entra, aunque el usuario esté activo
        if usuario.personal is not None and not usuario.personal.activo:
            flash(
                "Tu ficha de personal está desactivada. Consultá con el encargado "
                "de ropería.",
                "danger",
            )
            return render_template("auth/login.html")

        login_user(usuario)
        flash(f"Bienvenido, {usuario.username}.", "success")
        next_page = request.args.get("next")
        return redirect(next_page or url_for("index"))

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Sesión cerrada.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/cambiar-clave", methods=["GET", "POST"])
@login_required
def cambiar_clave():
    if request.method == "POST":
        clave_actual = request.form.get("clave_actual") or ""
        clave_nueva = request.form.get("clave_nueva") or ""

        if not current_user.check_password(clave_actual):
            flash("La contraseña actual es incorrecta.", "danger")
            return render_template("auth/cambiar_clave.html")

        current_user.set_password(clave_nueva)
        db.session.commit()
        flash("Contraseña actualizada correctamente.", "success")
        return redirect(url_for("index"))

    return render_template("auth/cambiar_clave.html")