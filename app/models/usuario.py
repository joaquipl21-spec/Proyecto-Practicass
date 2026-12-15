from enum import Enum as PyEnum

from app.extensions import db
from flask_login import UserMixin


class Rol(PyEnum):
    BOMBERO = "BOMBERO"
    ENCARGADO_ROPERIA = "ENCARGADO_ROPERIA"


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuario"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(30), nullable=False, default=Rol.BOMBERO.value)
    activo = db.Column(db.Boolean, default=True)

    # Relación opcional con personal (uno a uno)
    personal_id = db.Column(db.Integer, db.ForeignKey("personal.id_bombero"), nullable=True)
    personal = db.relationship("Personal", backref="usuario", uselist=False)

    def set_password(self, password: str) -> None:
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        from werkzeug.security import check_password_hash

        return check_password_hash(self.password_hash, password)

    @property
    def es_encargado(self) -> bool:
        return self.rol == Rol.ENCARGADO_ROPERIA.value

    def __repr__(self):  # pragma: no cover
        return f"<Usuario {self.username} ({self.rol})>"