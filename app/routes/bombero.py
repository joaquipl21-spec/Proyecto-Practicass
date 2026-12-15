from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Prenda, ReporteDanio, EstadoReporte, EstadoPrenda, AsignacionPrenda

bombero_bp = Blueprint("bombero", __name__, template_folder="../templates")


@bombero_bp.route("/")
@login_required
def index():
    """Mis prendas asignadas y mis reportes de daño."""
    asignaciones_vigentes = AsignacionPrenda.query.filter_by(
        bombero_id=current_user.personal_id, fecha_fin=None
    ).all()
    prendas = [a.prenda for a in asignaciones_vigentes]
    prendas.sort(key=lambda p: p.codigo)

    mis_reportes = (
        ReporteDanio.query.filter_by(bombero_id=current_user.personal_id)
        .order_by(ReporteDanio.fecha.desc())
        .all()
    )

    return render_template(
        "bombero/index.html",
        prendas=prendas,
        reportes=mis_reportes,
    )


@bombero_bp.route("/reportar-dano", methods=["GET", "POST"])
@login_required
def reportar_dano():
    """Reportar daño sobre una prenda asignada al bombero."""
    asignaciones_vigentes = AsignacionPrenda.query.filter_by(
        bombero_id=current_user.personal_id, fecha_fin=None
    ).all()
    prendas_asignadas = [a.prenda for a in asignaciones_vigentes]
    prendas_asignadas.sort(key=lambda p: p.codigo)

    if request.method == "POST":
        prenda_id = request.form.get("prenda_id")
        mensaje = (request.form.get("mensaje") or "").strip()

        if not prenda_id or not mensaje:
            flash("Seleccioná un elemento y escribí el mensaje.", "danger")
            return render_template("bombero/reportar_dano.html", prendas=prendas_asignadas)

        prenda = db.session.get(Prenda, int(prenda_id))
        if not prenda:
            flash("Elemento no encontrado.", "danger")
            return redirect(url_for("bombero.reportar_dano"))

        asignacion_vigente = prenda.asignacion_vigente
        if not asignacion_vigente or asignacion_vigente.bombero_id != current_user.personal_id:
            flash("No podés reportar daño sobre un elemento que no te está asignado.", "danger")
            return redirect(url_for("bombero.reportar_dano"))

        reporte = ReporteDanio(
            prenda_id=prenda.id,
            bombero_id=current_user.personal_id,
            mensaje=mensaje,
            estado=EstadoReporte.PENDIENTE.value,
        )
        db.session.add(reporte)
        db.session.commit()
        flash(f"Reporte de daño enviado para el elemento {prenda.codigo}.", "success")
        return redirect(url_for("bombero.index"))

    return render_template("bombero/reportar_dano.html", prendas=prendas_asignadas)