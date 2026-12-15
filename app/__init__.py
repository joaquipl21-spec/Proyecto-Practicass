import os
from flask import Flask, redirect, url_for
from flask_login import current_user

from app.config import Config, BASE_DIR
from app.extensions import db, login_manager


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)

    # Asegurar que la carpeta instance exista
    os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)

    # Registrar blueprints
    from app.routes.auth import auth_bp
    from app.routes.personal import personal_bp
    from app.routes.roperia import roperia_bp
    from app.routes.bombero import bombero_bp
    from app.routes.planillas import planillas_bp
    from app.routes.proveedores import proveedores_bp
    from app.routes.panel import panel_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(personal_bp, url_prefix="/personal")
    app.register_blueprint(roperia_bp, url_prefix="/ropa")
    app.register_blueprint(bombero_bp, url_prefix="/bombero")
    app.register_blueprint(planillas_bp, url_prefix="/planillas")
    app.register_blueprint(proveedores_bp, url_prefix="/proveedores")
    app.register_blueprint(panel_bp, url_prefix="/panel")

    # Ruta raíz
    @app.route("/")
    def index():
        if current_user.is_authenticated:
            if current_user.es_encargado:
                return redirect(url_for("roperia.index"))
            return redirect(url_for("bombero.index"))
        return redirect(url_for("auth.login"))

    # User loader para Flask-Login
    @login_manager.user_loader
    def load_user(user_id):
        from app.models import Usuario
        return db.session.get(Usuario, int(user_id))

    # Etiqueta legible del desenlace de un reporte, disponible en toda plantilla
    @app.context_processor
    def _inyectar_helpers():
        from app.models.prenda import resultado_etiqueta
        return {"resultado_etiqueta": resultado_etiqueta}

    # Crear tablas si no existen
    with app.app_context():
        db.create_all()
        _migraciones_livianas()
        _respaldo_automatico(app)

    return app


def _respaldo_automatico(app):
    """Crea un respaldo al arrancar si el último tiene más de 24h."""
    try:
        from app.utils import backup as backup_util

        backup_util.backup_automatico(app.config["SQLALCHEMY_DATABASE_URI"])
    except Exception as exc:  # pragma: no cover - nunca frenar el arranque
        print(f"Respaldo automático omitido: {exc}")


def _migraciones_livianas():
    """Migraciones livianas para SQLite.

    db.create_all() crea tablas nuevas pero NO agrega columnas a tablas
    existentes. Acá se agregan las columnas que falten sin tocar datos.
    """
    from sqlalchemy import text

    filas = db.session.execute(text("PRAGMA table_info(personal)")).fetchall()
    columnas = [f[1] for f in filas]
    if columnas and "casillero" not in columnas:
        db.session.execute(text("ALTER TABLE personal ADD COLUMN casillero VARCHAR(20)"))
        db.session.commit()

    filas = db.session.execute(text("PRAGMA table_info(prenda)")).fetchall()
    columnas = [f[1] for f in filas]
    if columnas and "proveedor_id" not in columnas:
        db.session.execute(
            text("ALTER TABLE prenda ADD COLUMN proveedor_id INTEGER REFERENCES proveedor(id)")
        )
    if columnas and "garantia_hasta" not in columnas:
        db.session.execute(text("ALTER TABLE prenda ADD COLUMN garantia_hasta DATE"))
    if columnas and "fecha_fabricacion" not in columnas:
        db.session.execute(text("ALTER TABLE prenda ADD COLUMN fecha_fabricacion DATE"))
    db.session.commit()

    filas = db.session.execute(text("PRAGMA table_info(tipo_prenda)")).fetchall()
    columnas = [f[1] for f in filas]
    if columnas and "stock_minimo" not in columnas:
        db.session.execute(text("ALTER TABLE tipo_prenda ADD COLUMN stock_minimo INTEGER"))
    if "esencial" in columnas:
        # Se eliminó la función "equipo esencial": se borra la columna vieja.
        db.session.execute(text("ALTER TABLE tipo_prenda DROP COLUMN esencial"))
    if columnas and "en_planilla" not in columnas:
        db.session.execute(
            text("ALTER TABLE tipo_prenda ADD COLUMN en_planilla BOOLEAN NOT NULL DEFAULT 1")
        )
    db.session.commit()

    filas = db.session.execute(text("PRAGMA table_info(reporte_dano)")).fetchall()
    columnas = [f[1] for f in filas]
    if columnas and "resultado" not in columnas:
        # Desenlace al resolver: REPARADO / NO_REPARABLE / DESTRUIDO
        db.session.execute(text("ALTER TABLE reporte_dano ADD COLUMN resultado VARCHAR(20)"))
    db.session.commit()