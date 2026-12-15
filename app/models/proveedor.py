from app.extensions import db


class Proveedor(db.Model):
    """Proveedor de prendas/equipamiento. Opcional para cada prenda."""

    __tablename__ = "proveedor"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), unique=True, nullable=False)
    telefono = db.Column(db.String(50))
    email = db.Column(db.String(100))
    direccion = db.Column(db.String(200))
    observaciones = db.Column(db.String(255))
    activo = db.Column(db.Boolean, default=True)

    prendas = db.relationship("Prenda", back_populates="proveedor", lazy=True)

    @property
    def cantidad_prendas(self):
        return len(self.prendas)

    def __repr__(self):  # pragma: no cover
        return f"<Proveedor {self.nombre}>"
