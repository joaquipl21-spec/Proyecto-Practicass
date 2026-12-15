"""Panel de alertas del encargado: reportes pendientes, stock mínimo,
bomberos sin prendas y respaldos de la base de datos."""
import os

from datetime import date

from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    send_file,
    current_app,
)
from flask_login import login_required, current_user
from sqlalchemy import func

from app.extensions import db
from app.models import (
    Prenda,
    TipoPrenda,
    EstadoPrenda,
    ReporteDanio,
    EstadoReporte,
    EstadoEnvioGarantia,
    EnvioGarantia,
    AsignacionPrenda,
    HistorialEstado,
    Personal,
)
from app.utils import backup as backup_util

panel_bp = Blueprint("panel", __name__, template_folder="../templates")


def solo_encargado():
    if not current_user.is_authenticated or not current_user.es_encargado:
        flash("Solo el encargado de ropería puede acceder a esta sección.", "warning")
        return redirect(url_for("index"))


@panel_bp.route("/")
@login_required
def index():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    # 1) Reportes de daño abiertos (todo lo que no esté resuelto)
    reportes_pendientes = (
        ReporteDanio.query.join(Prenda)
        .filter(ReporteDanio.estado != EstadoReporte.RESUELTO.value)
        .order_by(ReporteDanio.fecha.asc())
        .all()
    )

    # 2) Stock mínimo por tipo de prenda (solo tipos con mínimo cargado)
    stock_minimo_alertas = _alertas_stock()

    # 3) Bomberos activos sin prendas asignadas
    bomberos_sin_prendas = _bomberos_sin_prendas()

    # 4) Garantías y vencimientos
    garantias_vencimientos = _alertas_garantia_vencimiento()

    # 5) Último respaldo
    respaldos = backup_util.listar_backups()
    ultimo_respaldo = respaldos[0] if respaldos else None

    # 6) Últimas novedades (historial de estados de todos los elementos)
    ultimas_novedades = (
        HistorialEstado.query.join(Prenda, HistorialEstado.prenda_id == Prenda.id)
        .order_by(HistorialEstado.fecha_cambio.desc())
        .limit(5)
        .all()
    )

    # 7) Resumen de una línea para la cabecera
    hoy = date.today()
    no_bajas = Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value
    resumen = {
        "total": Prenda.query.filter(no_bajas).count(),
        "danados": Prenda.query.filter(
            no_bajas,
            Prenda.estado.in_(
                [EstadoPrenda.DAÑADA.value, EstadoPrenda.EN_REPARACION.value]
            ),
        ).count(),
        "sin_fecha": Prenda.query.filter(
            no_bajas, Prenda.fecha_fabricacion.is_(None)
        ).count(),
        "garantia_vencida": Prenda.query.filter(
            no_bajas,
            Prenda.garantia_hasta.isnot(None),
            Prenda.garantia_hasta < hoy,
        ).count(),
        "vencidos": len(garantias_vencimientos["vencidos"]),
        "por_vencer": len(garantias_vencimientos["por_vencer"]),
        "reportes": len(reportes_pendientes),
        "bomberos_sin": len(bomberos_sin_prendas),
    }

    # 8) Filas de "Requiere atención": solo lo accionable, en lenguaje llano
    filas_accion = []

    if reportes_pendientes:
        codigos = ", ".join(r.prenda.codigo for r in reportes_pendientes[:4])
        if len(reportes_pendientes) > 4:
            codigos += ", ..."
        filas_accion.append({
            "tono": "peligro",
            "icono": "bi-exclamation-triangle-fill",
            "titulo": (
                f"{len(reportes_pendientes)} reporte(s) de daño sin resolver"
            ),
            "detalle": codigos,
            "url": url_for("roperia.reportes"),
            "accion": "Ver reportes",
        })

    if resumen["vencidos"]:
        filas_accion.append({
            "tono": "peligro",
            "icono": "bi-clock-history",
            "titulo": (
                f"{resumen['vencidos']} elemento(s) vencidos "
                "(vida útil de 10 años)"
            ),
            "detalle": "Hay que darlos de baja o evaluar su uso.",
            "url": url_for("roperia.inventario_imprimir", venc="vencidos"),
            "accion": "Ver vencidos",
        })

    if stock_minimo_alertas:
        detalle_stock = "; ".join(
            f"{a['tipo'].nombre}: quedan {a['actuales']} (mínimo {a['minimo']})"
            for a in stock_minimo_alertas[:3]
        )
        filas_accion.append({
            "tono": "atencion",
            "icono": "bi-box-seam",
            "titulo": (
                f"{len(stock_minimo_alertas)} tipo(s) por debajo del stock mínimo"
            ),
            "detalle": detalle_stock,
            "url": url_for("panel.stock_minimo"),
            "accion": "Configurar",
        })

    if resumen["por_vencer"]:
        filas_accion.append({
            "tono": "atencion",
            "icono": "bi-hourglass-split",
            "titulo": (
                f"{resumen['por_vencer']} elemento(s) por vencer "
                "en los próximos 30 días"
            ),
            "detalle": "",
            "url": url_for("roperia.inventario_imprimir", venc="por_vencer"),
            "accion": "Ver por vencer",
        })

    if resumen["garantia_vencida"]:
        filas_accion.append({
            "tono": "atencion",
            "icono": "bi-shield-x",
            "titulo": f"{resumen['garantia_vencida']} elemento(s) con garantía vencida",
            "detalle": "",
            "url": url_for("roperia.inventario_imprimir", venc="garantia"),
            "accion": "Ver garantías",
        })

    if bomberos_sin_prendas:
        nombres = ", ".join(
            f"{b.apellido}, {b.nombre}" for b in bomberos_sin_prendas[:3]
        )
        if len(bomberos_sin_prendas) > 3:
            nombres += ", ..."
        filas_accion.append({
            "tono": "atencion",
            "icono": "bi-person-x",
            "titulo": (
                f"{len(bomberos_sin_prendas)} bombero(s) activos "
                "sin elementos asignados"
            ),
            "detalle": nombres,
            "url": "#sin-prendas",
            "accion": "Ver quiénes",
        })

    if resumen["sin_fecha"]:
        filas_accion.append({
            "tono": "info",
            "icono": "bi-calendar-x",
            "titulo": (
                f"{resumen['sin_fecha']} elemento(s) sin fecha de fabricación"
            ),
            "detalle": (
                "Sin esa fecha no se puede calcular el vencimiento; "
                "cargala desde el inventario."
            ),
            "url": url_for("roperia.index"),
            "accion": "Cargar fechas",
        })

    total_alertas = (
        len(reportes_pendientes)
        + len(stock_minimo_alertas)
        + len(bomberos_sin_prendas)
        + garantias_vencimientos["total"]
    )

    return render_template(
        "panel/index.html",
        reportes_pendientes=reportes_pendientes,
        stock_minimo_alertas=stock_minimo_alertas,
        bomberos_sin_prendas=bomberos_sin_prendas,
        garantias_vencimientos=garantias_vencimientos,
        ultimo_respaldo=ultimo_respaldo,
        ultimas_novedades=ultimas_novedades,
        resumen=resumen,
        filas_accion=filas_accion,
        total_alertas=total_alertas,
        alertas_configuradas=_hay_stock_configurado(),
    )


def _hay_stock_configurado():
    """True si algún tipo de prenda tiene stock mínimo cargado."""
    return TipoPrenda.query.filter(TipoPrenda.stock_minimo.isnot(None)).count() > 0


def _alertas_stock():
    """Tipos de prenda por debajo del stock mínimo configurado."""
    tipos = TipoPrenda.query.filter(TipoPrenda.stock_minimo.isnot(None)).all()
    if not tipos:
        return []

    # Contar prendas útiles por tipo (no dadas de baja ni destruidas)
    conteo = dict(
        db.session.query(Prenda.tipo_id, func.count(Prenda.id))
        .filter(Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value)
        .group_by(Prenda.tipo_id)
        .all()
    )

    alertas = []
    for tipo in tipos:
        disponibles = conteo.get(tipo.id, 0)
        if disponibles < tipo.stock_minimo:
            alertas.append({
                "tipo": tipo,
                "actuales": disponibles,
                "minimo": tipo.stock_minimo,
                "faltan": tipo.stock_minimo - disponibles,
            })
    return alertas


def _bomberos_sin_prendas():
    """Bomberos activos sin ninguna asignación vigente."""
    con_prenda = (
        db.session.query(AsignacionPrenda.bombero_id)
        .filter(AsignacionPrenda.fecha_fin.is_(None))
        .distinct()
        .subquery()
    )
    return (
        Personal.query.filter(
            Personal.activo.is_(True),
            ~Personal.id_bombero.in_(db.select(con_prenda.c.bombero_id)),
        )
        .order_by(Personal.apellido, Personal.nombre)
        .all()
    )


def _alertas_garantia_vencimiento():
    """Elementos en garantía, vencidos, por vencer y envíos a garantía pendientes."""
    hoy = date.today()
    utilitarios = (
        Prenda.query.filter(
            Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value,
            db.or_(
                Prenda.garantia_hasta.isnot(None),
                Prenda.fecha_fabricacion.isnot(None),
            ),
        )
        .all()
    )

    en_garantia = [p for p in utilitarios if p.en_garantia]
    vencidos = [p for p in utilitarios if p.estado_vencimiento == "VENCIDO"]
    por_vencer = [p for p in utilitarios if p.estado_vencimiento == "POR_VENCER"]
    envios_pendientes = (
        EnvioGarantia.query.filter_by(resultado=EstadoEnvioGarantia.PENDIENTE.value)
        .count()
    )

    return {
        "en_garantia": en_garantia,
        "vencidos": vencidos,
        "por_vencer": por_vencer,
        "envios_pendientes": envios_pendientes,
        "total": len(en_garantia) + len(vencidos) + len(por_vencer) + envios_pendientes,
    }


# =====================================================================
# STOCK MÍNIMO (configuración)
# =====================================================================
@panel_bp.route("/stock-minimo", methods=["GET", "POST"])
@login_required
def stock_minimo():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    if request.method == "POST":
        tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
        errores = 0
        for tipo in tipos:
            valor = (request.form.get(f"stock_{tipo.id}") or "").strip()
            if valor == "":
                tipo.stock_minimo = None
                continue
            try:
                numero = int(valor)
                if numero < 0:
                    raise ValueError
                tipo.stock_minimo = numero
            except ValueError:
                errores += 1
        db.session.commit()
        if errores:
            flash(f"Stock mínimo guardado. {errores} valor(es) inválidos ignorados.", "warning")
        else:
            flash("Stock mínimo guardado correctamente.", "success")
        return redirect(url_for("panel.stock_minimo"))

    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    inventario = dict(
        db.session.query(Prenda.tipo_id, func.count(Prenda.id))
        .filter(Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value)
        .group_by(Prenda.tipo_id)
        .all()
    )
    return render_template(
        "panel/stock_minimo.html",
        tipos=tipos,
        inventario=inventario,
        alertas=_alertas_stock(),
    )


# =====================================================================
# RESPALDOS DE LA BASE DE DATOS
# =====================================================================
@panel_bp.route("/respaldos")
@login_required
def respaldos():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    return render_template(
        "panel/respaldos.html",
        respaldos=backup_util.listar_backups(),
        dir_backups=backup_util.get_backup_dir(),
        dir_default=backup_util.BACKUP_DIR,
        max_backups=backup_util.MAX_BACKUPS,
    )


@panel_bp.route("/respaldos/ubicacion", methods=["POST"])
@login_required
def ubicacion_respaldo():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    if request.form.get("accion") == "restablecer":
        ok, msg = backup_util.reset_backup_dir()
    else:
        ok, msg = backup_util.set_backup_dir(request.form.get("backup_dir"))
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("panel.respaldos"))


@panel_bp.route("/respaldos/crear", methods=["POST"])
@login_required
def crear_respaldo():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    uri = current_app.config["SQLALCHEMY_DATABASE_URI"]
    ruta = backup_util.crear_backup(uri)
    if ruta:
        flash(f"Respaldo creado: {os.path.basename(ruta)}", "success")
    else:
        flash(
            "No se pudo crear el respaldo (base no encontrada o carpeta "
            f"inaccesible: {backup_util.get_backup_dir()}).",
            "danger",
        )
    return redirect(url_for("panel.respaldos"))


@panel_bp.route("/respaldos/descargar/<nombre>")
@login_required
def descargar_respaldo(nombre):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    # Validar que el nombre pertenezca a los respaldos existentes (evita path traversal)
    valido = next(
        (r for r in backup_util.listar_backups() if r["nombre"] == nombre), None
    )
    if not valido:
        flash("Respaldo no encontrado.", "danger")
        return redirect(url_for("panel.respaldos"))

    return send_file(
        valido["ruta"],
        as_attachment=True,
        download_name=nombre,
        mimetype="application/octet-stream",
    )
