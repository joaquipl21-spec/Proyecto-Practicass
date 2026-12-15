from app.extensions import db


class Personal(db.Model):
    __tablename__ = "personal"
    id_bombero = db.Column(db.Integer, primary_key=True)
    legajo = db.Column(db.String(50), unique=True, nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    apellido = db.Column(db.String(100), nullable=False)
    cargo = db.Column(db.String(50), nullable=False)
    casillero = db.Column(db.String(20))
    activo = db.Column(db.Boolean, default=True)

    def __repr__(self):  # pragma: no cover
        return f"<Personal {self.apellido}, {self.nombre} ({self.legajo})>"