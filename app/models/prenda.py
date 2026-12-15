from datetime import date, datetime, timezone
from enum import Enum as PyEnum

from app.extensions import db

# Vida útil de todos los elementos: el vencimiento se calcula como
# fecha de fabricación + VIDA_UTIL_ANIOS.
VIDA_UTIL_ANIOS = 10


class EstadoPrenda(PyEnum):
    DISPONIBLE = "DISPONIBLE"
    RESERVA = "RESERVA"
    DAÑADA = "DAÑADA"
    EN_REPARACION = "EN_REPARACION"
    EN_PROCESO = "EN_PROCESO"
    EN_GARANTIA = "EN_GARANTIA"
    BAJA_DESTRUIDA = "BAJA_DESTRUIDA"


class EstadoReporte(PyEnum):
    PENDIENTE = "PENDIENTE"
    EN_PROCESO = "EN_PROCESO"
    EN_GARANTIA = "EN_GARANTIA"
    RESUELTO = "RESUELTO"


class EstadoEnvioGarantia(PyEnum):
    PENDIENTE = "PENDIENTE"
    RESUELTO = "RESUELTO"
    RECHAZADO = "RECHAZADO"


class TipoPrenda(db.Model):
    __tablename__ = "tipo_prenda"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(50), unique=True, nullable=False)
    descripcion = db.Column(db.String(200))
    # Stock mínimo deseado para este tipo (NULL = sin alerta)
    stock_minimo = db.Column(db.Integer, nullable=True)
    # ¿Aparece en la planilla CONTROL DE ROPA?
    en_planilla = db.Column(db.Boolean, nullable=False, default=True)

    prendas = db.relationship("Prenda", back_populates="tipo", lazy=True)

    def __repr__(self):  # pragma: no cover
        return f"<TipoPrenda {self.nombre}>"


class Prenda(db.Model):
    __tablename__ = "prenda"

    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(50), unique=True, nullable=False)
    talla = db.Column(db.String(20), nullable=False)
    fecha_ingreso = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    estado = db.Column(db.String(20), nullable=False, default=EstadoPrenda.DISPONIBLE.value)

    # Garantía del fabricante/proveedor (opcional)
    garantia_hasta = db.Column(db.Date, nullable=True)
    # Fabricación: el vencimiento (vida útil) se calcula con VIDA_UTIL_ANIOS
    fecha_fabricacion = db.Column(db.Date, nullable=True)

    tipo_id = db.Column(db.Integer, db.ForeignKey("tipo_prenda.id"), nullable=False)
    tipo = db.relationship("TipoPrenda", foreign_keys=[tipo_id], back_populates="prendas")

    # Proveedor opcional (puede quedar vacío)
    proveedor_id = db.Column(db.Integer, db.ForeignKey("proveedor.id"), nullable=True)
    proveedor = db.relationship("Proveedor", foreign_keys=[proveedor_id], back_populates="prendas")

    asignaciones = db.relationship(
        "AsignacionPrenda",
        back_populates="prenda",
        lazy=True,
        cascade="all, delete-orphan",
    )
    reportes_dano = db.relationship(
        "ReporteDanio",
        back_populates="prenda",
        lazy=True,
        cascade="all, delete-orphan",
    )
    historial = db.relationship(
        "HistorialEstado",
        back_populates="prenda",
        lazy=True,
        cascade="all, delete-orphan",
    )
    envios_garantia = db.relationship(
        "EnvioGarantia",
        back_populates="prenda",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="EnvioGarantia.fecha_envio.desc()",
    )

    @property
    def asignacion_vigente(self):
        return next((a for a in self.asignaciones if a.fecha_fin is None), None)

    @property
    def vencimiento(self):
        """Fecha de vencimiento calculada: fabricación + VIDA_UTIL_ANIOS años."""
        if not self.fecha_fabricacion:
            return None
        try:
            return self.fecha_fabricacion.replace(
                year=self.fecha_fabricacion.year + VIDA_UTIL_ANIOS
            )
        except ValueError:  # 29 de febrero
            return self.fecha_fabricacion.replace(
                month=2, day=28, year=self.fecha_fabricacion.year + VIDA_UTIL_ANIOS
            )

    @property
    def en_garantia(self):
        """True si hoy está dentro del período de garantía cargado."""
        return bool(self.garantia_hasta and date.today() <= self.garantia_hasta)

    @property
    def estado_vencimiento(self):
        """'VENCIDO', 'POR_VENCER' o None según la fecha de vencimiento."""
        vence = self.vencimiento
        if not vence:
            return None
        hoy = date.today()
        if vence < hoy:
            return "VENCIDO"
        if (vence - hoy).days <= 30:
            return "POR_VENCER"
        return None

    @property
    def envio_garantia_pendiente(self):
        return next(
            (e for e in self.envios_garantia if e.resultado == EstadoEnvioGarantia.PENDIENTE.value),
            None,
        )

    def __repr__(self):  # pragma: no cover
        return f"<Prenda {self.codigo} ({self.estado})>"


class AsignacionPrenda(db.Model):
    __tablename__ = "asignacion_prenda"

    id = db.Column(db.Integer, primary_key=True)
    fecha_inicio = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    fecha_fin = db.Column(db.DateTime, nullable=True)
    asignado_por = db.Column(db.String(100), nullable=True)

    prenda_id = db.Column(db.Integer, db.ForeignKey("prenda.id"), nullable=False)
    bombero_id = db.Column(db.Integer, db.ForeignKey("personal.id_bombero"), nullable=False)

    prenda = db.relationship("Prenda", foreign_keys=[prenda_id], back_populates="asignaciones")
    bombero = db.relationship("Personal", foreign_keys=[bombero_id])

    @property
    def vigente(self):
        return self.fecha_fin is None

    def __repr__(self):  # pragma: no cover
        return f"<AsignacionPrenda prenda={self.prenda_id} bombero={self.bombero_id}>"


class ReporteDanio(db.Model):
    __tablename__ = "reporte_dano"

    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    mensaje = db.Column(db.Text, nullable=False)
    estado = db.Column(db.String(20), nullable=False, default=EstadoReporte.PENDIENTE.value)
    fecha_resolucion = db.Column(db.DateTime, nullable=True)
    resuelto_por = db.Column(db.String(100), nullable=True)
    # Desenlace elegido al resolver: REPARADO / NO_REPARABLE / DESTRUIDO
    resultado = db.Column(db.String(20), nullable=True)

    prenda_id = db.Column(db.Integer, db.ForeignKey("prenda.id"), nullable=False)
    bombero_id = db.Column(db.Integer, db.ForeignKey("personal.id_bombero"), nullable=False)

    prenda = db.relationship("Prenda", foreign_keys=[prenda_id], back_populates="reportes_dano")
    bombero = db.relationship("Personal", foreign_keys=[bombero_id])

    def __repr__(self):  # pragma: no cover
        return f"<ReporteDanio id={self.id} estado={self.estado}>"


# Desenlaces posibles al resolver un reporte (y a que estado pasa el elemento)
RESULTADOS_RESOLUCION = {
    "REPARADO": EstadoPrenda.DISPONIBLE.value,
    "NO_REPARABLE": EstadoPrenda.DAÑADA.value,
    "DESTRUIDO": EstadoPrenda.BAJA_DESTRUIDA.value,
}
RESULTADO_ETIQUETAS = {
    "REPARADO": "Se reparó",
    "NO_REPARABLE": "No se pudo reparar",
    "DESTRUIDO": "Totalmente destruido",
}


def resultado_etiqueta(valor):
    """Texto legible de un desenlace (vacío si no tiene)."""
    return RESULTADO_ETIQUETAS.get(valor or "", "")


class HistorialEstado(db.Model):
    __tablename__ = "historial_estado"

    id = db.Column(db.Integer, primary_key=True)
    fecha_cambio = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    estado_anterior = db.Column(db.String(20), nullable=True)
    estado_nuevo = db.Column(db.String(20), nullable=False)
    usuario = db.Column(db.String(100), nullable=True)
    observacion = db.Column(db.String(255), nullable=True)

    prenda_id = db.Column(db.Integer, db.ForeignKey("prenda.id"), nullable=False)

    prenda = db.relationship("Prenda", foreign_keys=[prenda_id], back_populates="historial")

    def __repr__(self):  # pragma: no cover
        return f"<HistorialEstado prenda={self.prenda_id} {self.estado_anterior}->{self.estado_nuevo}>"


class EnvioGarantia(db.Model):
    """Reenvío de un elemento a garantía (historial: puede haber varios)."""

    __tablename__ = "envio_garantia"

    id = db.Column(db.Integer, primary_key=True)
    fecha_envio = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    motivo = db.Column(db.String(255), nullable=False)
    resultado = db.Column(
        db.String(20), nullable=False, default=EstadoEnvioGarantia.PENDIENTE.value
    )
    fecha_regreso = db.Column(db.DateTime, nullable=True)
    resuelto_por = db.Column(db.String(100), nullable=True)
    observaciones = db.Column(db.Text, nullable=True)
    usuario = db.Column(db.String(100), nullable=True)

    prenda_id = db.Column(db.Integer, db.ForeignKey("prenda.id"), nullable=False)
    prenda = db.relationship("Prenda", foreign_keys=[prenda_id], back_populates="envios_garantia")

    proveedor_id = db.Column(db.Integer, db.ForeignKey("proveedor.id"), nullable=True)
    proveedor = db.relationship("Proveedor", foreign_keys=[proveedor_id])

    @property
    def pendiente(self):
        return self.resultado == EstadoEnvioGarantia.PENDIENTE.value

    def __repr__(self):  # pragma: no cover
        return f"<EnvioGarantia id={self.id} prenda={self.prenda_id} {self.resultado}>"