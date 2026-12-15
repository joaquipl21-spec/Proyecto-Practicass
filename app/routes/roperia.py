from datetime import date, datetime, timezone
from io import BytesIO

from flask import Blueprint, render_template, redirect, url_for, flash, request, send_file
from flask_login import login_required, current_user
from sqlalchemy import func
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl import load_workbook

from app.extensions import db
from app.models import (
    Prenda,
    TipoPrenda,
    EstadoPrenda,
    AsignacionPrenda,
    ReporteDanio,
    EstadoReporte,
    EstadoEnvioGarantia,
    EnvioGarantia,
    HistorialEstado,
    Personal,
    Proveedor,
    VIDA_UTIL_ANIOS,
    RESULTADOS_RESOLUCION,
    resultado_etiqueta,
)

roperia_bp = Blueprint("roperia", __name__, template_folder="../templates")


def solo_encargado():
    if not current_user.is_authenticated or not current_user.es_encargado:
        flash("Solo el encargado de ropería puede acceder a esta sección.", "warning")
        return redirect(url_for("index"))


def _parse_fecha(valor):
    """Convierte 'dd/mm/aaaa', 'aaaa-mm-dd' o 'aaaa' en date. Vacío -> None."""
    valor = (valor or "").strip()
    if not valor:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y"):
        try:
            return datetime.strptime(valor, fmt).date()
        except ValueError:
            continue
    raise ValueError("fecha_inválida")


def registrar_historial(prenda, estado_anterior, estado_nuevo, observacion=None):
    historial = HistorialEstado(
        prenda_id=prenda.id,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        usuario=current_user.username,
        observacion=observacion,
    )
    db.session.add(historial)


# =====================================================================
# INVENTARIO
# =====================================================================
@roperia_bp.route("/")
@login_required
def index():
    estado_filtro = request.args.get("estado")
    query = Prenda.query.join(TipoPrenda).order_by(Prenda.codigo)

    if estado_filtro:
        query = query.filter(Prenda.estado == estado_filtro)

    prendas = query.all()
    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    estados = [e.value for e in EstadoPrenda]

    return render_template(
        "roperia/index.html",
        prendas=prendas,
        tipos=tipos,
        estados=estados,
        filtro=estado_filtro,
    )


@roperia_bp.route("/detalle/<int:prenda_id>")
@login_required
def detalle(prenda_id):
    """Detalle de una prenda con su historial de estados, asignaciones y reportes."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    historial = sorted(
        prenda.historial,
        key=lambda h: h.fecha_cambio or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    asignaciones = sorted(
        prenda.asignaciones,
        key=lambda a: a.fecha_inicio or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    reportes = sorted(
        prenda.reportes_dano,
        key=lambda r: r.fecha or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )

    return render_template(
        "roperia/detalle.html",
        prenda=prenda,
        historial=historial,
        asignaciones=asignaciones,
        reportes=reportes,
    )


@roperia_bp.route("/agregar", methods=["GET", "POST"])
@login_required
def agregar():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    proveedores = (
        Proveedor.query.filter_by(activo=True).order_by(Proveedor.nombre).all()
    )

    if request.method == "POST":
        codigo = (request.form.get("codigo") or "").strip().upper()
        talla = (request.form.get("talla") or "").strip().upper()
        tipo_id = request.form.get("tipo_id")
        proveedor_id = request.form.get("proveedor_id", type=int)
        garantia_raw = request.form.get("garantia_hasta") or ""
        fabricacion_raw = request.form.get("fecha_fabricacion") or ""

        def _re_render():
            return render_template(
                "roperia/form.html",
                tipos=tipos,
                proveedores=proveedores,
                valores={
                    "codigo": codigo,
                    "talla": talla,
                    "tipo_id": tipo_id,
                    "proveedor_id": proveedor_id,
                    "garantia_hasta": garantia_raw,
                    "fecha_fabricacion": fabricacion_raw,
                },
            )

        if not codigo or not talla or not tipo_id:
            flash("Todos los campos son obligatorios.", "danger")
            return _re_render()

        if Prenda.query.filter_by(codigo=codigo).first():
            flash("Ya existe un elemento con ese código.", "danger")
            return _re_render()

        # Proveedor opcional: si viene, tiene que existir y estar activo
        if proveedor_id:
            proveedor = db.session.get(Proveedor, proveedor_id)
            if not proveedor or not proveedor.activo:
                flash("El proveedor seleccionado no es válido.", "danger")
                return _re_render()
        else:
            proveedor_id = None

        # Garantía y fabricación (opcionales)
        try:
            garantia_hasta = _parse_fecha(garantia_raw)
            fecha_fabricacion = _parse_fecha(fabricacion_raw)
        except ValueError:
            flash("Las fechas deben tener el formato dd/mm/aaaa (o solo el año).", "danger")
            return _re_render()

        prenda = Prenda(
            codigo=codigo,
            talla=talla,
            tipo_id=int(tipo_id),
            estado=EstadoPrenda.DISPONIBLE.value,
            proveedor_id=proveedor_id,
            garantia_hasta=garantia_hasta,
            fecha_fabricacion=fecha_fabricacion,
        )
        db.session.add(prenda)
        db.session.commit()
        registrar_historial(prenda, None, EstadoPrenda.DISPONIBLE.value, "Alta de elemento")
        db.session.commit()

        flash(f"Elemento {codigo} ({talla}) dado de alta correctamente.", "success")
        return redirect(url_for("roperia.index"))

    return render_template(
        "roperia/form.html",
        tipos=tipos,
        proveedores=proveedores,
        valores={},
    )


# =====================================================================
# EDICIÓN DE UN ELEMENTO
# =====================================================================
@roperia_bp.route("/<int:prenda_id>/editar", methods=["GET", "POST"])
@login_required
def editar(prenda_id):
    """Edita los datos de un elemento (código, talla, proveedor, garantía, fabricación)."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    proveedores = (
        Proveedor.query.filter_by(activo=True).order_by(Proveedor.nombre).all()
    )

    def _re_render(valores):
        return render_template(
            "roperia/form.html",
            tipos=tipos,
            proveedores=proveedores,
            valores=valores,
            prenda=prenda,
        )

    if request.method == "POST":
        codigo = (request.form.get("codigo") or "").strip().upper()
        talla = (request.form.get("talla") or "").strip().upper()
        tipo_id = request.form.get("tipo_id", type=int)
        proveedor_id = request.form.get("proveedor_id", type=int)
        garantia_raw = request.form.get("garantia_hasta") or ""
        fabricacion_raw = request.form.get("fecha_fabricacion") or ""

        valores = {
            "codigo": codigo,
            "talla": talla,
            "tipo_id": tipo_id,
            "proveedor_id": proveedor_id,
            "garantia_hasta": garantia_raw,
            "fecha_fabricacion": fabricacion_raw,
        }

        if not codigo or not talla or not tipo_id:
            flash("Código, talla y tipo son obligatorios.", "danger")
            return _re_render(valores)

        repetido = Prenda.query.filter(
            Prenda.codigo == codigo, Prenda.id != prenda.id
        ).first()
        if repetido:
            flash("Ya existe otro elemento con ese código.", "danger")
            return _re_render(valores)

        if proveedor_id:
            proveedor = db.session.get(Proveedor, proveedor_id)
            if not proveedor or not proveedor.activo:
                flash("El proveedor seleccionado no es válido.", "danger")
                return _re_render(valores)
        else:
            proveedor_id = None

        try:
            garantia_hasta = _parse_fecha(garantia_raw)
            fecha_fabricacion = _parse_fecha(fabricacion_raw)
        except ValueError:
            flash("Las fechas deben tener el formato dd/mm/aaaa (o solo el año).", "danger")
            return _re_render(valores)

        prenda.codigo = codigo
        prenda.talla = talla
        prenda.tipo_id = tipo_id
        prenda.proveedor_id = proveedor_id
        prenda.garantia_hasta = garantia_hasta
        prenda.fecha_fabricacion = fecha_fabricacion
        db.session.commit()
        flash(f"Elemento {codigo} actualizado correctamente.", "success")
        return redirect(url_for("roperia.detalle", prenda_id=prenda.id))

    valores = {
        "codigo": prenda.codigo,
        "talla": prenda.talla,
        "tipo_id": prenda.tipo_id,
        "proveedor_id": prenda.proveedor_id,
        "garantia_hasta": prenda.garantia_hasta.strftime("%d/%m/%Y") if prenda.garantia_hasta else "",
        "fecha_fabricacion": prenda.fecha_fabricacion.strftime("%d/%m/%Y") if prenda.fecha_fabricacion else "",
    }
    return _re_render(valores)


# =====================================================================
# ASIGNACIÓN / DEVOLUCIÓN
# =====================================================================
def _elementos_sin_asignar():
    """Elementos sin asignación vigente y no dados de baja.

    Es la lista de /ropa/asignar: se muestra en cualquier estado (salvo
    BAJA_DESTRUIDA) para que se pueda filtrar por estado y talla; solo los
    DISPONIBLE se pueden marcar (el POST lo valida igual).
    """
    return (
        Prenda.query.filter(Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value)
        .filter(
            ~db.session.query(AsignacionPrenda.id)
            .filter(
                AsignacionPrenda.prenda_id == Prenda.id,
                AsignacionPrenda.fecha_fin.is_(None),
            )
            .exists()
        )
        .join(TipoPrenda)
        .order_by(TipoPrenda.nombre, Prenda.codigo)
        .all()
    )


def _asignar(prenda, bombero):
    """Crea la asignación vigente y registra el historial. No commitea."""
    db.session.add(
        AsignacionPrenda(
            prenda_id=prenda.id,
            bombero_id=bombero.id_bombero,
            fecha_inicio=datetime.now(timezone.utc),
            asignado_por=current_user.username,
        )
    )
    registrar_historial(
        prenda,
        EstadoPrenda.DISPONIBLE.value,
        EstadoPrenda.DISPONIBLE.value,
        f"Asignada a {bombero.apellido}, {bombero.nombre}",
    )


@roperia_bp.route("/asignar", methods=["GET", "POST"])
@login_required
def asignar():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    bomberos = (
        Personal.query.filter_by(activo=True)
        .order_by(Personal.apellido, Personal.nombre)
        .all()
    )
    if request.method == "POST":
        bombero_id = request.form.get("bombero_id", type=int)
        bombero = db.session.get(Personal, bombero_id) if bombero_id else None
        if not bombero or not bombero.activo:
            flash("Elegí un bombero activo válido.", "danger")
            return redirect(url_for("roperia.asignar"))

        # Selección múltiple
        prenda_ids = request.form.getlist("prenda_ids", type=int)
        if not prenda_ids:
            flash("Seleccioná al menos un elemento para asignar.", "warning")
            return redirect(url_for("roperia.asignar"))

        asignadas = 0
        rechazadas = []
        for pid in prenda_ids:
            prenda = db.session.get(Prenda, pid)
            if not prenda:
                rechazadas.append(f"#{pid} (no existe)")
                continue
            if prenda.estado != EstadoPrenda.DISPONIBLE.value:
                rechazadas.append(f"{prenda.codigo} (no está DISPONIBLE)")
                continue
            if prenda.asignacion_vigente:
                rechazadas.append(f"{prenda.codigo} (ya está asignado)")
                continue
            _asignar(prenda, bombero)
            asignadas += 1

        if asignadas:
            db.session.commit()
            msg = f"{asignadas} elemento(s) asignado(s) a {bombero.apellido}, {bombero.nombre}."
            if rechazadas:
                msg += " No se asignaron: " + ", ".join(rechazadas) + "."
            flash(msg, "success" if not rechazadas else "warning")
        else:
            flash("Ningún elemento pudo asignarse: " + ", ".join(rechazadas), "danger")
        return redirect(url_for("roperia.por_bombero"))

    prendas = _elementos_sin_asignar()
    estados = sorted({p.estado for p in prendas})
    tallas = sorted({p.talla.strip() for p in prendas if p.talla and p.talla.strip()})

    return render_template(
        "roperia/asignar.html",
        prendas=prendas,
        estados=estados,
        tallas=tallas,
        bomberos=bomberos,
    )


@roperia_bp.route("/<int:prenda_id>/devolver", methods=["POST"])
@login_required
def devolver(prenda_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    asignacion = prenda.asignacion_vigente
    if not asignacion:
        flash("Este elemento no tiene asignación vigente.", "warning")
        return redirect(url_for("roperia.index"))

    asignacion.fecha_fin = datetime.now(timezone.utc)
    registrar_historial(
        prenda,
        EstadoPrenda.DISPONIBLE.value,
        EstadoPrenda.DISPONIBLE.value,
        "Devuelta al depósito",
    )
    db.session.commit()
    flash(f"Elemento {prenda.codigo} devuelto y disponible.", "info")
    return redirect(url_for("roperia.index"))


# =====================================================================
# CAMBIO DE ESTADO
# =====================================================================
@roperia_bp.route("/<int:prenda_id>/cambiar-estado", methods=["GET", "POST"])
@login_required
def cambiar_estado(prenda_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    estados = [e.value for e in EstadoPrenda]

    if request.method == "POST":
        nuevo_estado = request.form.get("estado")
        observacion = (request.form.get("observacion") or "").strip()

        if nuevo_estado not in [e.value for e in EstadoPrenda]:
            flash("Estado no válido.", "danger")
            return redirect(url_for("roperia.cambiar_estado", prenda_id=prenda_id))

        estado_anterior = prenda.estado
        prenda.estado = nuevo_estado
        registrar_historial(prenda, estado_anterior, nuevo_estado, observacion or None)
        db.session.commit()
        flash(f"Estado de {prenda.codigo} actualizado a {nuevo_estado}.", "success")
        return redirect(url_for("roperia.index"))

    return render_template("roperia/cambiar_estado.html", prenda=prenda, estados=estados)


@roperia_bp.route("/<int:prenda_id>/nota", methods=["POST"])
@login_required
def agregar_nota(prenda_id):
    """Novedad en el historial sin cambiar el estado del elemento (solo encargado)."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    nota = (request.form.get("nota") or "").strip()
    if not nota:
        flash("La novedad no puede estar vacía.", "warning")
        return redirect(url_for("roperia.detalle", prenda_id=prenda_id))

    # estado_anterior == estado_nuevo: es un comentario, no un cambio de estado
    registrar_historial(prenda, prenda.estado, prenda.estado, nota[:255])
    db.session.commit()
    flash(f"Novedad registrada en {prenda.codigo}.", "success")
    return redirect(url_for("roperia.detalle", prenda_id=prenda_id))


@roperia_bp.route("/historial")
@login_required
def historial():
    """Novedades: historial de estados de todos los elementos (solo encargado)."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    q = (request.args.get("q") or "").strip()
    query = (
        HistorialEstado.query.join(Prenda, HistorialEstado.prenda_id == Prenda.id)
        .order_by(HistorialEstado.fecha_cambio.desc())
    )
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Prenda.codigo.ilike(like),
                HistorialEstado.observacion.ilike(like),
            )
        )
    entradas = query.limit(200).all()

    return render_template(
        "roperia/historial.html", entradas=entradas, q=q, total=len(entradas)
    )


# =====================================================================
# REPORTES DE DAÑO (bandeja de ropería)
# =====================================================================
@roperia_bp.route("/reportes")
@login_required
def reportes():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    reportes = (
        ReporteDanio.query.join(Prenda)
        .order_by(ReporteDanio.estado.asc(), ReporteDanio.fecha.desc())
        .all()
    )
    return render_template("roperia/reportes.html", reportes=reportes)


@roperia_bp.route("/reportes/<int:reporte_id>/resolver", methods=["POST"])
@login_required
def resolver_reporte(reporte_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    reporte = db.session.get(ReporteDanio, reporte_id)
    if not reporte:
        flash("Reporte no encontrado.", "danger")
        return redirect(url_for("roperia.reportes"))

    resultado = (request.form.get("resultado") or "").strip()
    return _cambiar_estado_reporte(
        reporte, EstadoReporte.RESUELTO.value, resultado=resultado
    )


# Transiciones válidas del ciclo de vida de un reporte de daño
TRANSICIONES_REPORTE = {
    EstadoReporte.PENDIENTE.value: [
        EstadoReporte.EN_PROCESO.value,
        EstadoReporte.EN_GARANTIA.value,
        EstadoReporte.RESUELTO.value,
    ],
    EstadoReporte.EN_PROCESO.value: [
        EstadoReporte.EN_GARANTIA.value,
        EstadoReporte.RESUELTO.value,
    ],
    EstadoReporte.EN_GARANTIA.value: [
        EstadoReporte.EN_PROCESO.value,
        EstadoReporte.RESUELTO.value,
    ],
    EstadoReporte.RESUELTO.value: [],
}


def _cambiar_estado_reporte(reporte, nuevo_estado, observacion="", resultado=""):
    """Mueve un reporte a otro estado y sincroniza el estado del elemento.

    `observacion` es un mensaje libre del encargado (ej: "se rajo") que queda
    guardado en el historial de estados junto con el cambio.

    `resultado` solo aplica al pasar a RESUELTO: qué pasó con el elemento
    (REPARADO / NO_REPARABLE / DESTRUIDO). Si no viene o no es válido,
    se asume REPARADO (el comportamiento histórico).
    """
    permitidos = TRANSICIONES_REPORTE.get(reporte.estado, [])
    if nuevo_estado not in permitidos:
        flash(f"No se puede pasar de {reporte.estado} a {nuevo_estado}.", "danger")
        return redirect(url_for("roperia.reportes"))

    estado_anterior = reporte.estado
    reporte.estado = nuevo_estado

    if nuevo_estado == EstadoReporte.RESUELTO.value:
        reporte.fecha_resolucion = datetime.now(timezone.utc)
        reporte.resuelto_por = current_user.username
        # Desenlace: si viene raro o vacío, se asume que se reparó
        if resultado not in RESULTADOS_RESOLUCION:
            resultado = "REPARADO"
        reporte.resultado = resultado

    texto = f"Reporte #{reporte.id}: {estado_anterior} -> {nuevo_estado}"
    obs = (observacion or "").strip()
    if nuevo_estado == EstadoReporte.RESUELTO.value:
        texto = f"{texto} ({resultado_etiqueta(reporte.resultado)})"
    if obs:
        texto = f"{texto} - {obs}"

    # Sincronizar el estado del elemento (salvo que esté dado de baja)
    prenda = reporte.prenda
    if prenda and prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value:
        estado_prenda = prenda.estado
        if nuevo_estado == EstadoReporte.EN_PROCESO.value:
            prenda.estado = EstadoPrenda.EN_PROCESO.value
        elif nuevo_estado == EstadoReporte.EN_GARANTIA.value:
            prenda.estado = EstadoPrenda.EN_GARANTIA.value
        elif nuevo_estado == EstadoReporte.RESUELTO.value:
            # El desenlace elegido define a qué estado vuelve el elemento
            prenda.estado = RESULTADOS_RESOLUCION[reporte.resultado]

        # Registra si cambió el estado del elemento o si hay mensaje nuevo
        if prenda.estado != estado_prenda or obs:
            registrar_historial(
                prenda,
                estado_prenda,
                prenda.estado,
                texto,
            )

        # Si el desenlace deja el elemento sin uso (DAÑADA / BAJA_DESTRUIDA),
        # se cierra la asignación vigente: no puede seguir "entregado" al bombero.
        if (
            nuevo_estado == EstadoReporte.RESUELTO.value
            and prenda.estado != EstadoPrenda.DISPONIBLE.value
        ):
            asignacion = prenda.asignacion_vigente
            if asignacion:
                asignacion.fecha_fin = datetime.now(timezone.utc)
                registrar_historial(
                    prenda,
                    prenda.estado,
                    prenda.estado,
                    f"Devuelta al depósito: {texto}",
                )

    db.session.commit()
    if nuevo_estado == EstadoReporte.RESUELTO.value:
        flash(
            f"Reporte #{reporte.id} resuelto: {resultado_etiqueta(reporte.resultado)}. "
            f"Elemento {prenda.codigo if prenda else ''} → "
            f"{RESULTADOS_RESOLUCION[reporte.resultado]}.",
            "success",
        )
    else:
        flash(f"Reporte #{reporte.id} ahora está en estado {nuevo_estado}.", "success")
    return redirect(url_for("roperia.reportes"))


@roperia_bp.route("/reportes/<int:reporte_id>/estado", methods=["POST"])
@login_required
def reporte_estado(reporte_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    reporte = db.session.get(ReporteDanio, reporte_id)
    if not reporte:
        flash("Reporte no encontrado.", "danger")
        return redirect(url_for("roperia.reportes"))

    nuevo_estado = request.form.get("estado") or ""
    if nuevo_estado not in [e.value for e in EstadoReporte]:
        flash("Estado no válido.", "danger")
        return redirect(url_for("roperia.reportes"))

    observacion = (request.form.get("observacion") or "").strip()
    resultado = (request.form.get("resultado") or "").strip()
    return _cambiar_estado_reporte(reporte, nuevo_estado, observacion, resultado)


# =====================================================================
# LISTADO: QUÉ TIENE CADA BOMBERO (imprimible)
# =====================================================================
@roperia_bp.route("/por-bombero")
@login_required
def por_bombero():
    """Listado de todos los bomberos activos y las prendas que tienen asignadas."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    bomberos = (
        Personal.query.filter_by(activo=True)
        .order_by(Personal.apellido, Personal.nombre)
        .all()
    )

    # Prendas vigentes agrupadas por bombero (una sola query)
    asignaciones = (
        AsignacionPrenda.query.filter(AsignacionPrenda.fecha_fin.is_(None))
        .join(Prenda)
        .order_by(Prenda.codigo)
        .all()
    )
    por_bombero = {}
    for a in asignaciones:
        por_bombero.setdefault(a.bombero_id, []).append(a.prenda)

    filas = [
        {"bombero": b, "prendas": por_bombero.get(b.id_bombero, [])}
        for b in bomberos
    ]

    return render_template(
        "roperia/por_bombero.html",
        filas=filas,
        total_prendas=sum(len(f["prendas"]) for f in filas),
        sin_asignar=sum(1 for f in filas if not f["prendas"]),
        hoy=datetime.now().strftime("%d/%m/%Y %H:%M"),
    )


# =====================================================================
# CARGA MASIVA DE PRENDAS
# =====================================================================
MAX_FILAS_CARGA = 500


def _normalizar_codigo(valor):
    """Normaliza el código: str, quita espacios y pone mayúsculas."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip().upper()


def _normalizar_texto(valor):
    if valor is None:
        return ""
    return str(valor).strip()


def validar_filas(filas):
    """
    Valida una lista de filas
    [{codigo, tipo_id, tipo_nombre, talla, fabricacion, garantia, fila}].
    Devuelve (validas, errores) donde cada error es {fila, codigo, mensaje}.
    """
    tipos_por_nombre = {
        t.nombre.strip().lower(): t.id for t in TipoPrenda.query.all()
    }
    codigos_existentes = {
        p.codigo.upper() for p in Prenda.query.with_entities(Prenda.codigo).all()
    }

    validas = []
    errores = []
    vistos_en_lote = set()

    for item in filas:
        fila_num = item.get("fila")
        codigo = item.get("codigo", "")
        talla = item.get("talla", "")
        tipo_nombre = item.get("tipo_nombre", "")
        tipo_id = item.get("tipo_id")

        if not codigo:
            errores.append({"fila": fila_num, "codigo": "-", "mensaje": "Falta el código."})
            continue
        if not talla:
            errores.append({"fila": fila_num, "codigo": codigo, "mensaje": "Falta la talla."})
            continue
        if not tipo_nombre and not tipo_id:
            errores.append({"fila": fila_num, "codigo": codigo, "mensaje": "Falta el tipo de elemento."})
            continue

        # Resolver tipo por nombre si no viene el id
        if not tipo_id:
            tipo_id = tipos_por_nombre.get(tipo_nombre.strip().lower())
            if not tipo_id:
                errores.append({
                    "fila": fila_num, "codigo": codigo,
                    "mensaje": f"Tipo de elemento inexistente: '{tipo_nombre}'.",
                })
                continue

        # Fechas opcionales (fabricación y garantía)
        try:
            fabricacion = _parse_fecha(item.get("fabricacion"))
            garantia = _parse_fecha(item.get("garantia"))
        except ValueError:
            errores.append({
                "fila": fila_num, "codigo": codigo,
                "mensaje": "Fecha inválida: usá dd/mm/aaaa (o solo el año).",
            })
            continue

        if codigo in codigos_existentes:
            errores.append({
                "fila": fila_num, "codigo": codigo,
                "mensaje": "Ya existe un elemento con ese código en el inventario.",
            })
            continue

        if codigo in vistos_en_lote:
            errores.append({
                "fila": fila_num, "codigo": codigo,
                "mensaje": "Código repetido dentro de esta carga.",
            })
            continue

        vistos_en_lote.add(codigo)
        validas.append({
            "fila": fila_num,
            "codigo": codigo,
            "talla": talla.upper(),
            "tipo_id": tipo_id,
            "tipo_nombre": tipo_nombre,
            "fabricacion": fabricacion,
            "garantia": garantia,
        })

    return validas, errores


@roperia_bp.route("/carga-masiva", methods=["GET", "POST"])
@login_required
def carga_masiva():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()

    def _filas_vacias():
        return [
            {"fila": i, "codigo": "", "talla": "", "tipo_nombre": "",
             "fabricacion": "", "garantia": ""}
            for i in range(1, 4)
        ]

    if request.method == "GET":
        # Fila inicial vacía para el formulario
        return render_template(
            "roperia/carga_masiva.html",
            tipos=tipos,
            filas=_filas_vacias(),
            modo="formulario",
        )

    modo = request.form.get("modo", "formulario")

    if modo == "confirmar":
        # Segundo paso: confirmar lo que se previsualizó
        filas = _leer_filas_ocultas(request.form)
        validas, errores = validar_filas(filas)
        guardadas = _guardar_filas(validas)
        mensaje = f"Se dieron de alta {guardadas} elemento(s)."
        if errores:
            mensaje += f" Se descartaron {len(errores)} fila(s) con error."
        flash(mensaje, "success" if guardadas else "warning")
        return redirect(url_for("roperia.index"))

    # Primer paso: leer datos (formulario o excel)
    if modo == "excel":
        filas, error_archivo = _leer_excel(request.files.get("archivo"))
        if error_archivo:
            flash(error_archivo, "danger")
            return render_template(
                "roperia/carga_masiva.html",
                tipos=tipos,
                filas=[],
                modo="excel",
            )
    else:
        filas = _leer_formulario(request.form)

    if not filas:
        flash("No se cargaron filas. Completá al menos un elemento.", "warning")
        return render_template(
            "roperia/carga_masiva.html",
            tipos=tipos,
            filas=_filas_vacias(),
            modo=modo,
        )

    if len(filas) > MAX_FILAS_CARGA:
        flash(f"Se superó el máximo de {MAX_FILAS_CARGA} filas por carga.", "danger")
        return redirect(url_for("roperia.carga_masiva"))

    validas, errores = validar_filas(filas)
    return render_template(
        "roperia/carga_preview.html",
        tipos=tipos,
        validas=validas,
        errores=errores,
        filas_originales=filas,
    )


def _leer_formulario(form):
    """Lee las filas del formulario dinámico."""
    codigos = form.getlist("codigo")
    tallas = form.getlist("talla")
    tipo_nombres = form.getlist("tipo_nombre")
    fabricaciones = form.getlist("fabricacion")
    garantias = form.getlist("garantia")

    filas = []
    for i in range(max(len(codigos), len(tallas), len(tipo_nombres))):
        filas.append({
            "fila": i + 1,
            "codigo": _normalizar_codigo(codigos[i] if i < len(codigos) else ""),
            "talla": _normalizar_texto(tallas[i] if i < len(tallas) else "").upper(),
            "tipo_nombre": _normalizar_texto(tipo_nombres[i] if i < len(tipo_nombres) else ""),
            "fabricacion": _normalizar_texto(
                fabricaciones[i] if i < len(fabricaciones) else ""
            ),
            "garantia": _normalizar_texto(
                garantias[i] if i < len(garantias) else ""
            ),
        })
    # Descartar filas completamente vacías
    return [f for f in filas if f["codigo"] or f["talla"] or f["tipo_nombre"]]


def _leer_filas_ocultas(form):
    """Lee las filas desde los campos ocultos del paso de previsualización."""
    filas = []
    idx = 0
    while True:
        codigo = form.get(f"filas[{idx}][codigo]")
        if codigo is None:
            break
        filas.append({
            "fila": form.get(f"filas[{idx}][fila]", str(idx + 1)),
            "codigo": _normalizar_codigo(codigo),
            "talla": _normalizar_texto(form.get(f"filas[{idx}][talla]")).upper(),
            "tipo_id": form.get(f"filas[{idx}][tipo_id]"),
            "tipo_nombre": _normalizar_texto(form.get(f"filas[{idx}][tipo_nombre]")),
            "fabricacion": _normalizar_texto(form.get(f"filas[{idx}][fabricacion]")),
            "garantia": _normalizar_texto(form.get(f"filas[{idx}][garantia]")),
        })
        idx += 1
    return filas


def _leer_excel(archivo):
    """Lee el archivo Excel de carga masiva. Devuelve (filas, error)."""
    if not archivo or not archivo.filename:
        return None, "Seleccioná un archivo Excel (.xlsx)."

    if not archivo.filename.lower().endswith((".xlsx", ".xlsm")):
        return None, "El archivo debe ser .xlsx. Descargá la plantilla oficial."

    try:
        wb = load_workbook(archivo, data_only=True)
    except Exception:
        return None, "No se pudo leer el archivo. Usá la plantilla descargada del sistema."

    ws = wb.active

    # Buscar fila de encabezados
    fila_header = None
    cols = {}
    columnas_validas = (
        "codigo", "talla", "tipo", "tipo de prenda", "tipo_prenda",
        "tipo de elemento", "fabricacion", "garantia",
    )
    for row_idx in range(1, min(ws.max_row or 1, 15) + 1):
        valores = [
            str(ws.cell(row=row_idx, column=c).value or "").strip().lower()
            for c in range(1, min(ws.max_column or 1, 15) + 1)
        ]
        if "codigo" in valores:
            fila_header = row_idx
            for c, v in enumerate(valores, 1):
                if v in columnas_validas:
                    cols[v] = c
            break

    if fila_header is None:
        return None, (
            "No se encontró la columna 'codigo'. "
            "Descargá la plantilla oficial y respetá los encabezados."
        )

    col_codigo = cols.get("codigo")
    col_talla = cols.get("talla")
    col_tipo = (
        cols.get("tipo") or cols.get("tipo de prenda")
        or cols.get("tipo de elemento")
    )
    col_fabricacion = cols.get("fabricacion")  # opcional
    col_garantia = cols.get("garantia")  # opcional

    if not col_talla or not col_tipo:
        return None, "Faltan las columnas 'talla' o 'tipo' en el archivo."

    filas = []
    for row_idx in range(fila_header + 1, (ws.max_row or fila_header) + 1):
        codigo = _normalizar_codigo(ws.cell(row=row_idx, column=col_codigo).value)
        talla = _normalizar_texto(ws.cell(row=row_idx, column=col_talla).value).upper()
        tipo_nombre = _normalizar_texto(ws.cell(row=row_idx, column=col_tipo).value)
        fabricacion = (
            _normalizar_texto(ws.cell(row=row_idx, column=col_fabricacion).value)
            if col_fabricacion
            else ""
        )
        garantia = (
            _normalizar_texto(ws.cell(row=row_idx, column=col_garantia).value)
            if col_garantia
            else ""
        )

        if not codigo and not talla and not tipo_nombre:
            continue  # fila vacía

        filas.append({
            "fila": row_idx,
            "codigo": codigo,
            "talla": talla,
            "tipo_nombre": tipo_nombre,
            "fabricacion": fabricacion,
            "garantia": garantia,
        })

    if not filas:
        return None, "El archivo no tiene datos para cargar."

    return filas, None


def _guardar_filas(validas):
    """Da de alta los elementos válidos. Devuelve cuántos guardó."""
    guardadas = 0
    for item in validas:
        prenda = Prenda(
            codigo=item["codigo"],
            talla=item["talla"],
            tipo_id=item["tipo_id"],
            estado=EstadoPrenda.DISPONIBLE.value,
            fecha_fabricacion=item.get("fabricacion"),
            garantia_hasta=item.get("garantia"),
        )
        db.session.add(prenda)
        db.session.flush()
        registrar_historial(prenda, None, EstadoPrenda.DISPONIBLE.value, "Alta masiva")
        guardadas += 1
    db.session.commit()
    return guardadas


@roperia_bp.route("/carga-masiva/plantilla")
@login_required
def descargar_plantilla():
    """Descarga la plantilla Excel para carga masiva."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    wb = Workbook()

    # Hoja de instrucciones
    ws0 = wb.active
    ws0.title = "Instrucciones"
    instrucciones = [
        "PLANTILLA DE CARGA MASIVA - INVENTARIO BOMBEROS",
        "",
        "1. Completá una fila por elemento a dar de alta.",
        "2. Respetá los encabezados: codigo | tipo | talla | fabricacion | garantia.",
        "3. 'codigo' debe ser único en todo el inventario.",
        "4. 'tipo' debe coincidir con un tipo existente (ver hoja Tipos).",
        "5. 'talla' puede ser M, L, 42, etc.",
        "6. 'fabricacion' es OPCIONAL: año (ej. 2019) o fecha dd/mm/aaaa.",
        "   El vencimiento se calcula automáticamente (10 años de vida útil).",
        "7. 'garantia' es OPCIONAL: fecha de fin de garantía dd/mm/aaaa.",
        "",
        "La asignación a bomberos NO se hace en la carga: se hace después",
        "desde 'Asignar' en el sistema.",
        "",
        "Guardá el archivo como .xlsx y subilo al sistema.",
        "El sistema validará todo antes de dar de alta.",
    ]
    for i, texto in enumerate(instrucciones, 1):
        ws0.cell(row=i, column=1, value=texto)
    ws0.column_dimensions["A"].width = 75
    ws0.cell(row=1, column=1).font = Font(bold=True, size=14, color="DC3545")

    # Hoja de datos
    ws = wb.create_sheet("Carga")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="DC3545", end_color="DC3545", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )

    for col, header in enumerate(["codigo", "tipo", "talla", "fabricacion", "garantia"], 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border

    # Filas de ejemplo
    ejemplos = [
        ("CAS-001", "Casco de incendio", "M", "2019", ""),
        ("PAN-001", "Pantalón de ripstop", "42", "2022", ""),
        ("BOT-001", "Botas de incendio", "41", "", "31/12/2027"),
    ]
    for r, (cod, tipo, talla, fabricacion, garantia) in enumerate(ejemplos, 2):
        ws.cell(row=r, column=1, value=cod).border = thin_border
        ws.cell(row=r, column=2, value=tipo).border = thin_border
        ws.cell(row=r, column=3, value=talla).border = thin_border
        ws.cell(row=r, column=4, value=fabricacion).border = thin_border
        ws.cell(row=r, column=5, value=garantia).border = thin_border

    # Filas vacías con borde
    for r in range(5, 105):
        for c in range(1, 6):
            ws.cell(row=r, column=c).border = thin_border

    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 14
    ws.column_dimensions["E"].width = 14

    # Hoja con tipos válidos + lista desplegable
    ws_tipos = wb.create_sheet("Tipos")
    ws_tipos.cell(row=1, column=1, value="tipos válidos").font = Font(bold=True)
    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    for i, t in enumerate(tipos, 2):
        ws_tipos.cell(row=i, column=1, value=t.nombre)
    ws_tipos.column_dimensions["A"].width = 30

    # Lista desplegable para la columna tipo (B) en la hoja Carga
    rango = f"=Tipos!$A$2:$A${len(tipos) + 1}"
    dv = DataValidation(type="list", formula1=rango, allow_blank=True, showErrorMessage=True)
    dv.error = "Elegí un tipo de la lista desplegable."
    dv.errorTitle = "Tipo no válido"
    ws.add_data_validation(dv)
    dv.add(f"B2:B101")

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="plantilla_carga_masiva.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# =====================================================================
# EXPORTACIÓN A EXCEL
# =====================================================================
@roperia_bp.route("/exportar-excel")
@login_required
def exportar_excel():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    wb = Workbook()

    # ---- Hoja 1: Inventario completo ----
    ws1 = wb.active
    ws1.title = "Inventario"

    # Estilos
    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="DC3545", end_color="DC3545", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )

    # Encabezados
    headers = ["Código", "Tipo", "Talla", "Proveedor", "Estado", "Fecha Ingreso", "Asignada a", "Legajo"]
    for col, header in enumerate(headers, 1):
        cell = ws1.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border

    # Datos
    prendas = Prenda.query.join(TipoPrenda).order_by(Prenda.codigo).all()
    for row_idx, prenda in enumerate(prendas, 2):
        ws1.cell(row=row_idx, column=1, value=prenda.codigo).border = thin_border
        ws1.cell(row=row_idx, column=2, value=prenda.tipo.nombre).border = thin_border
        ws1.cell(row=row_idx, column=3, value=prenda.talla).border = thin_border
        ws1.cell(
            row=row_idx, column=4,
            value=prenda.proveedor.nombre if prenda.proveedor else "-",
        ).border = thin_border
        ws1.cell(row=row_idx, column=5, value=prenda.estado.replace("_", " ")).border = thin_border
        ws1.cell(
            row=row_idx,
            column=6,
            value=prenda.fecha_ingreso.strftime("%d/%m/%Y") if prenda.fecha_ingreso else "-",
        ).border = thin_border

        asignacion = prenda.asignacion_vigente
        if asignacion:
            ws1.cell(
                row=row_idx, column=7,
                value=f"{asignacion.bombero.apellido}, {asignacion.bombero.nombre}"
            ).border = thin_border
            ws1.cell(row=row_idx, column=8, value=asignacion.bombero.legajo).border = thin_border
        else:
            ws1.cell(row=row_idx, column=7, value="-").border = thin_border
            ws1.cell(row=row_idx, column=8, value="-").border = thin_border

    # Ancho de columnas
    col_widths = [15, 25, 10, 25, 15, 15, 30, 15]
    for col, width in enumerate(col_widths, 1):
        ws1.column_dimensions[chr(64 + col)].width = width

    # ---- Hoja 2: Resumen por estado ----
    ws2 = wb.create_sheet("Resumen por Estado")

    ws2.cell(row=1, column=1, value="Estado").font = header_font
    ws2.cell(row=1, column=1).fill = header_fill
    ws2.cell(row=1, column=2, value="Cantidad").font = header_font
    ws2.cell(row=1, column=2).fill = header_fill

    # Contar por estado
    estados_count = {}
    for prenda in prendas:
        estado = prenda.estado.replace("_", " ")
        estados_count[estado] = estados_count.get(estado, 0) + 1

    for row_idx, (estado, cantidad) in enumerate(sorted(estados_count.items()), 2):
        ws2.cell(row=row_idx, column=1, value=estado).border = thin_border
        ws2.cell(row=row_idx, column=2, value=cantidad).border = thin_border

    ws2.column_dimensions["A"].width = 20
    ws2.column_dimensions["B"].width = 15

    # ---- Hoja 3: Asignaciones vigentes ----
    ws3 = wb.create_sheet("Asignaciones Vigentes")

    headers3 = ["Código", "Tipo", "Talla", "Bombero", "Legajo", "Cargo", "Fecha Asignación"]
    for col, header in enumerate(headers3, 1):
        cell = ws3.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border

    asignaciones = AsignacionPrenda.query.filter_by(fecha_fin=None).all()
    for row_idx, asig in enumerate(asignaciones, 2):
        prenda = asig.prenda
        bombero = asig.bombero
        ws3.cell(row=row_idx, column=1, value=prenda.codigo).border = thin_border
        ws3.cell(row=row_idx, column=2, value=prenda.tipo.nombre).border = thin_border
        ws3.cell(row=row_idx, column=3, value=prenda.talla).border = thin_border
        ws3.cell(row=row_idx, column=4, value=f"{bombero.apellido}, {bombero.nombre}").border = thin_border
        ws3.cell(row=row_idx, column=5, value=bombero.legajo).border = thin_border
        ws3.cell(row=row_idx, column=6, value=bombero.cargo).border = thin_border
        ws3.cell(
            row=row_idx, column=7,
            value=asig.fecha_inicio.strftime("%d/%m/%Y") if asig.fecha_inicio else "-"
        ).border = thin_border

    col_widths3 = [15, 25, 10, 30, 15, 15, 18]
    for col, width in enumerate(col_widths3, 1):
        ws3.column_dimensions[chr(64 + col)].width = width

    # Guardar en memoria
    output = BytesIO()
    wb.save(output)
    output.seek(0)

    fecha_str = datetime.now().strftime("%Y%m%d")
    filename = f"ventario_bomberos_{fecha_str}.xlsx"

    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# =====================================================================
# TIPOS DE ELEMENTO (alta / edición / baja)
# =====================================================================
def _datos_tipo_form(form):
    return {
        "nombre": (form.get("nombre") or "").strip(),
        "descripcion": (form.get("descripcion") or "").strip(),
        "stock_minimo": (form.get("stock_minimo") or "").strip(),
        "en_planilla": "1" in form.getlist("en_planilla"),
    }


def _aplicar_tipo_form(tipo, datos):
    tipo.nombre = datos["nombre"]
    tipo.descripcion = datos["descripcion"] or None
    if datos["stock_minimo"] == "":
        tipo.stock_minimo = None
    else:
        tipo.stock_minimo = int(datos["stock_minimo"])
    tipo.en_planilla = datos["en_planilla"]


@roperia_bp.route("/tipos")
@login_required
def tipos_index():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipos = TipoPrenda.query.order_by(TipoPrenda.nombre).all()
    conteo = dict(
        db.session.query(Prenda.tipo_id, func.count(Prenda.id))
        .filter(Prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value)
        .group_by(Prenda.tipo_id)
        .all()
    )
    return render_template(
        "roperia/tipos.html", tipos=tipos, conteo=conteo
    )


@roperia_bp.route("/tipos/nueva", methods=["GET", "POST"])
@login_required
def tipo_nuevo():
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    if request.method == "POST":
        datos = _datos_tipo_form(request.form)
        if not datos["nombre"]:
            flash("El nombre del tipo es obligatorio.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=None)
        if TipoPrenda.query.filter_by(nombre=datos["nombre"]).first():
            flash("Ya existe un tipo con ese nombre.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=None)
        try:
            tipo = TipoPrenda()
            _aplicar_tipo_form(tipo, datos)
        except ValueError:
            flash("El stock mínimo debe ser un número mayor o igual a 0.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=None)

        db.session.add(tipo)
        db.session.commit()
        flash(f"Tipo de elemento '{tipo.nombre}' creado.", "success")
        return redirect(url_for("roperia.tipos_index"))

    return render_template(
        "roperia/tipo_form.html",
        datos={
            "nombre": "", "descripcion": "", "stock_minimo": "",
            "en_planilla": True,
        },
        tipo=None,
    )


@roperia_bp.route("/tipos/<int:tipo_id>/editar", methods=["GET", "POST"])
@login_required
def tipo_editar(tipo_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipo = db.session.get(TipoPrenda, tipo_id)
    if not tipo:
        flash("Tipo no encontrado.", "danger")
        return redirect(url_for("roperia.tipos_index"))

    if request.method == "POST":
        datos = _datos_tipo_form(request.form)
        if not datos["nombre"]:
            flash("El nombre del tipo es obligatorio.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=tipo)
        repetido = TipoPrenda.query.filter(
            TipoPrenda.nombre == datos["nombre"], TipoPrenda.id != tipo.id
        ).first()
        if repetido:
            flash("Ya existe otro tipo con ese nombre.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=tipo)
        try:
            _aplicar_tipo_form(tipo, datos)
        except ValueError:
            flash("El stock mínimo debe ser un número mayor o igual a 0.", "danger")
            return render_template("roperia/tipo_form.html", datos=datos, tipo=tipo)

        db.session.commit()
        flash(f"Tipo '{tipo.nombre}' actualizado.", "success")
        return redirect(url_for("roperia.tipos_index"))

    datos = {
        "nombre": tipo.nombre,
        "descripcion": tipo.descripcion or "",
        "stock_minimo": tipo.stock_minimo if tipo.stock_minimo is not None else "",
        "en_planilla": bool(tipo.en_planilla),
    }
    return render_template("roperia/tipo_form.html", datos=datos, tipo=tipo)


@roperia_bp.route("/tipos/<int:tipo_id>/borrar", methods=["POST"])
@login_required
def tipo_borrar(tipo_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipo = db.session.get(TipoPrenda, tipo_id)
    if not tipo:
        flash("Tipo no encontrado.", "danger")
        return redirect(url_for("roperia.tipos_index"))

    en_uso = Prenda.query.filter_by(tipo_id=tipo.id).count()
    if en_uso:
        flash(
            f"No se puede borrar '{tipo.nombre}': tiene {en_uso} elemento(s) "
            "asociado(s). Editá el tipo en su lugar.",
            "danger",
        )
        return redirect(url_for("roperia.tipos_index"))

    nombre = tipo.nombre
    db.session.delete(tipo)
    db.session.commit()
    flash(f"Tipo '{nombre}' eliminado.", "info")
    return redirect(url_for("roperia.tipos_index"))


# =====================================================================
# ETIQUETAS IMPRIMIBLES
# =====================================================================
@roperia_bp.route("/etiquetas")
@login_required
def etiquetas():
    """Vista previa e impresión de etiquetas con el código de cada elemento."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    tipo_id = request.args.get("tipo_id", type=int)
    estado = request.args.get("estado")
    asignado = request.args.get("asignado")
    buscar = (request.args.get("q") or "").strip().upper()
    ids_preseleccionados = set(request.args.getlist("ids", type=int))

    query = Prenda.query.join(TipoPrenda).order_by(TipoPrenda.nombre, Prenda.codigo)
    if tipo_id:
        query = query.filter(Prenda.tipo_id == tipo_id)
    if estado:
        query = query.filter(Prenda.estado == estado)
    if buscar:
        query = query.filter(Prenda.codigo.like(f"%{buscar}%"))
    prendas = query.all()

    if asignado == "si":
        prendas = [p for p in prendas if p.asignacion_vigente]
    elif asignado == "no":
        prendas = [p for p in prendas if not p.asignacion_vigente]

    # Sin ids en la URL, todos los filtrados vienen seleccionados
    seleccionados = (
        [p for p in prendas if p.id in ids_preseleccionados]
        if ids_preseleccionados
        else prendas
    )
    ids_seleccionados = {p.id for p in seleccionados}

    return render_template(
        "roperia/etiquetas.html",
        prendas=prendas,
        ids_seleccionados=ids_seleccionados,
        tipos=TipoPrenda.query.order_by(TipoPrenda.nombre).all(),
        estados=[e.value for e in EstadoPrenda],
        filtros={
            "tipo_id": tipo_id,
            "estado": estado or "",
            "asignado": asignado or "",
            "q": buscar,
        },
        hoy=date.today().strftime("%d/%m/%Y"),
    )


# =====================================================================
# INVENTARIO IMPRIMIBLE (PDF vía window.print())
# =====================================================================
@roperia_bp.route("/inventario-imprimir")
@login_required
def inventario_imprimir():
    """Listado del inventario con filtros, listo para imprimir o guardar como PDF."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    estados_sel = [
        e
        for e in request.args.getlist("estado")
        if e in [x.value for x in EstadoPrenda]
    ]
    venc_sel = [
        v
        for v in request.args.getlist("venc")
        if v in ("vencidos", "por_vencer", "garantia")
    ]
    tipo_id = request.args.get("tipo_id", type=int)
    asignado = request.args.get("asignado")  # si | no | None
    bombero_id = request.args.get("bombero_id", type=int)
    buscar = (request.args.get("q") or "").strip().upper()

    query = Prenda.query.join(TipoPrenda).order_by(Prenda.codigo)
    if estados_sel:
        query = query.filter(Prenda.estado.in_(estados_sel))
    if tipo_id:
        query = query.filter(Prenda.tipo_id == tipo_id)
    if buscar:
        like = f"%{buscar}%"
        query = query.filter(
            db.or_(Prenda.codigo.like(like), TipoPrenda.nombre.like(like))
        )
    prendas = query.all()

    # Asignación: misma lógica que en etiquetas (los datos viven en el historial)
    if asignado == "si":
        prendas = [p for p in prendas if p.asignacion_vigente]
    elif asignado == "no":
        prendas = [p for p in prendas if not p.asignacion_vigente]
    if bombero_id:
        prendas = [
            p
            for p in prendas
            if p.asignacion_vigente and p.asignacion_vigente.bombero_id == bombero_id
        ]

    # Vencimientos: son propiedades calculadas (no columnas) -> se filtran en Python
    hoy = date.today()
    if venc_sel:
        def _marca_vencimiento(p):
            marca = p.estado_vencimiento
            if "vencidos" in venc_sel and marca == "VENCIDO":
                return True
            if "por_vencer" in venc_sel and marca == "POR_VENCER":
                return True
            if (
                "garantia" in venc_sel
                and p.garantia_hasta
                and p.garantia_hasta < hoy
            ):
                return True
            return False

        prendas = [p for p in prendas if _marca_vencimiento(p)]

    resumen = {
        "total": len(prendas),
        "danados": sum(
            1
            for p in prendas
            if p.estado
            in (EstadoPrenda.DAÑADA.value, EstadoPrenda.EN_REPARACION.value)
        ),
        "en_proceso": sum(
            1
            for p in prendas
            if p.estado
            in (EstadoPrenda.EN_PROCESO.value, EstadoPrenda.EN_GARANTIA.value)
        ),
        "vencidos": sum(
            1 for p in prendas if p.estado_vencimiento == "VENCIDO"
        ),
        "por_vencer": sum(
            1 for p in prendas if p.estado_vencimiento == "POR_VENCER"
        ),
        "garantia_vencida": sum(
            1 for p in prendas if p.garantia_hasta and p.garantia_hasta < hoy
        ),
        "sin_fecha": sum(1 for p in prendas if not p.fecha_fabricacion),
    }

    # Descripción legible de los filtros aplicados (va en el encabezado impreso)
    partes = []
    if estados_sel:
        partes.append(
            "Estado: " + ", ".join(e.replace("_", " ") for e in estados_sel)
        )
    if tipo_id:
        tipo = db.session.get(TipoPrenda, tipo_id)
        if tipo:
            partes.append(f"Tipo: {tipo.nombre}")
    if venc_sel:
        etiquetas_venc = {
            "vencidos": "vencidos",
            "por_vencer": "por vencer",
            "garantia": "garantía vencida",
        }
        partes.append(
            "Vencimiento: " + ", ".join(etiquetas_venc[v] for v in venc_sel)
        )
    if asignado == "si":
        partes.append("Solo asignados")
    elif asignado == "no":
        partes.append("Solo sin asignar")
    if bombero_id:
        bom = db.session.get(Personal, bombero_id)
        if bom:
            partes.append(f"Bombero: {bom.apellido}, {bom.nombre}")
    if buscar:
        partes.append(f'Texto: "{buscar}"')

    return render_template(
        "roperia/inventario_imprimir.html",
        prendas=prendas,
        tipos=TipoPrenda.query.order_by(TipoPrenda.nombre).all(),
        estados=[e.value for e in EstadoPrenda],
        bomberos=(
            Personal.query.filter_by(activo=True)
            .order_by(Personal.apellido, Personal.nombre)
            .all()
        ),
        resumen=resumen,
        filtros={
            "estados": estados_sel,
            "venc": venc_sel,
            "tipo_id": tipo_id,
            "asignado": asignado or "",
            "bombero_id": bombero_id,
            "q": buscar,
        },
        filtro_desc="; ".join(partes) if partes else "Sin filtros (inventario completo)",
        hoy=hoy.strftime("%d/%m/%Y"),
    )


# =====================================================================
# GARANTÍAS: ENVIOS Y REGRESOS
# =====================================================================
@roperia_bp.route("/garantias")
@login_required
def garantias():
    """Bandeja de envíos a garantía (pendientes e histórico)."""
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    filtro = request.args.get("estado", "PENDIENTE")
    q = EnvioGarantia.query.join(Prenda)
    if filtro in [e.value for e in EstadoEnvioGarantia]:
        q = q.filter(EnvioGarantia.resultado == filtro)
    envios = q.order_by(EnvioGarantia.fecha_envio.desc()).all()

    pendientes = EnvioGarantia.query.filter_by(
        resultado=EstadoEnvioGarantia.PENDIENTE.value
    ).count()

    return render_template(
        "roperia/garantias.html",
        envios=envios,
        filtro=filtro,
        pendientes=pendientes,
    )


@roperia_bp.route("/<int:prenda_id>/garantia/enviar", methods=["POST"])
@login_required
def garantia_enviar(prenda_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    prenda = db.session.get(Prenda, prenda_id)
    if not prenda:
        flash("Elemento no encontrado.", "danger")
        return redirect(url_for("roperia.index"))

    motivo = (request.form.get("motivo") or "").strip()
    if not motivo:
        flash("Contá el motivo del envío a garantía.", "danger")
        return redirect(url_for("roperia.detalle", prenda_id=prenda.id))

    if prenda.envio_garantia_pendiente:
        flash("Este elemento ya tiene un envío a garantía pendiente.", "warning")
        return redirect(url_for("roperia.detalle", prenda_id=prenda.id))

    envio = EnvioGarantia(
        prenda_id=prenda.id,
        motivo=motivo,
        proveedor_id=prenda.proveedor_id,
        usuario=current_user.username,
    )
    db.session.add(envio)

    estado_anterior = prenda.estado
    if prenda.estado != EstadoPrenda.BAJA_DESTRUIDA.value:
        prenda.estado = EstadoPrenda.EN_GARANTIA.value
        registrar_historial(
            prenda,
            estado_anterior,
            EstadoPrenda.EN_GARANTIA.value,
            f"Envío a garantía: {motivo}",
        )

    db.session.commit()
    flash(f"Elemento {prenda.codigo} enviado a garantía.", "success")
    return redirect(url_for("roperia.detalle", prenda_id=prenda.id))


@roperia_bp.route("/garantia/<int:envio_id>/regresar", methods=["POST"])
@login_required
def garantia_regresar(envio_id):
    bloqueo = solo_encargado()
    if bloqueo:
        return bloqueo

    envio = db.session.get(EnvioGarantia, envio_id)
    if not envio:
        flash("Envío no encontrado.", "danger")
        return redirect(url_for("roperia.garantias"))

    if not envio.pendiente:
        flash("Este envío ya fue cerrado.", "warning")
        return redirect(url_for("roperia.garantias"))

    resultado = request.form.get("resultado")
    if resultado not in (
        EstadoEnvioGarantia.RESUELTO.value,
        EstadoEnvioGarantia.RECHAZADO.value,
    ):
        flash("Elegí el resultado del envío.", "danger")
        return redirect(url_for("roperia.garantias"))

    observaciones = (request.form.get("observaciones") or "").strip()
    envio.resultado = resultado
    envio.fecha_regreso = datetime.now(timezone.utc)
    envio.resuelto_por = current_user.username
    envio.observaciones = observaciones or envio.observaciones

    # Estado del elemento al regreso
    prenda = envio.prenda
    if prenda and prenda.estado == EstadoPrenda.EN_GARANTIA.value:
        if resultado == EstadoEnvioGarantia.RESUELTO.value:
            nuevo = EstadoPrenda.DISPONIBLE.value
            obs = "Regreso de garantía: resuelto"
        else:
            nuevo = EstadoPrenda.DAÑADA.value
            obs = "Regreso de garantía: rechazado"
        registrar_historial(prenda, EstadoPrenda.EN_GARANTIA.value, nuevo, obs)
        prenda.estado = nuevo

    db.session.commit()
    flash(f"Envío #{envio.id} cerrado como {resultado}.", "success")
    return redirect(url_for("roperia.garantias"))