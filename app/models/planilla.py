from datetime import datetime, timezone

from app.extensions import db


class PlanillaControl(db.Model):
    """Planilla 'CONTROL DE ROPA' de un bombero en una fecha/año determinado."""

    __tablename__ = "planilla_control"

    id = db.Column(db.Integer, primary_key=True)
    anio = db.Column(db.Integer, nullable=False)
    casillero_nro = db.Column(db.String(20))
    fecha_control = db.Column(db.Date, nullable=False)
    observaciones_generales = db.Column(db.Text)
    firma_encargado = db.Column(db.String(100))
    aclaracion_conformidad = db.Column(db.String(100))
    creado_por = db.Column(db.String(50))
    fecha_creacion = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    personal_id = db.Column(db.Integer, db.ForeignKey("personal.id_bombero"), nullable=False)
    personal = db.relationship("Personal", backref="planillas")

    items = db.relationship(
        "PlanillaControlItem",
        back_populates="planilla",
        cascade="all, delete-orphan",
        order_by="PlanillaControlItem.orden",
        lazy=True,
    )
    imagenes = db.relationship(
        "PlanillaImagen",
        back_populates="planilla",
        cascade="all, delete-orphan",
        lazy=True,
    )

    @property
    def nombre_bombero(self):
        p = self.personal
        return f"{p.apellido}, {p.nombre}" if p else "-"

    def __repr__(self):  # pragma: no cover
        return f"<PlanillaControl {self.anio} {self.nombre_bombero}>"


class PlanillaControlItem(db.Model):
    """Fila de ítem de la planilla (catálogo de 36 prendas)."""

    __tablename__ = "planilla_control_item"

    id = db.Column(db.Integer, primary_key=True)
    orden = db.Column(db.Integer, nullable=False)
    descripcion = db.Column(db.String(100), nullable=False)
    control_nro = db.Column(db.String(50))
    talle = db.Column(db.String(20))
    observaciones = db.Column(db.String(255))
    propio = db.Column(db.Boolean, default=False)
    del_cuartel = db.Column(db.Boolean, default=False)

    planilla_id = db.Column(db.Integer, db.ForeignKey("planilla_control.id"), nullable=False)
    planilla = db.relationship("PlanillaControl", back_populates="items")

    # Snapshot del catálogo: la descripción queda guardada aunque cambie el tipo
    tipo_id = db.Column(db.Integer, db.ForeignKey("tipo_prenda.id"), nullable=True)
    tipo = db.relationship("TipoPrenda")

    def __repr__(self):  # pragma: no cover
        return f"<PlanillaControlItem {self.orden} {self.descripcion}>"


class PlanillaImagen(db.Model):
    """Foto de respaldo de una planilla (evidencia de devolución de material).

    El archivo vive en instance/planillas_img/<planilla_id>/<uuid>.<ext>;
    acá solo se guarda el nombre generado, nunca la ruta del cliente.
    """

    __tablename__ = "planilla_imagen"

    id = db.Column(db.Integer, primary_key=True)
    archivo = db.Column(db.String(200), nullable=False)
    original = db.Column(db.String(200))
    fecha = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    subido_por = db.Column(db.String(100))

    planilla_id = db.Column(db.Integer, db.ForeignKey("planilla_control.id"), nullable=False)
    planilla = db.relationship("PlanillaControl", back_populates="imagenes")

    @property
    def fecha_local(self):
        return self.fecha.strftime("%d/%m/%Y %H:%M") if self.fecha else "—"

    def __repr__(self):  # pragma: no cover
        return f"<PlanillaImagen {self.archivo} planilla={self.planilla_id}>"
