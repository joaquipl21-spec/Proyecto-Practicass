"""Script de siembra inicial: crea el encargado de ropería y tipos de prenda."""
from app import create_app
from app.extensions import db
from app.models import Usuario, Rol, TipoPrenda


def main():
    app = create_app()
    with app.app_context():
        db.create_all()

        # Tipos de prenda del PDF de ropería
        tipos = [
            "Traje de gala", "Gorra de gala", "Corbata", "Pantalón 1/2 gala",
            "Camisa 1/2 gala", "Par de borceguíes", "Zapatos", "Campera 1/2 gala",
            "Oberol de fajina", "Casco de incendio", "Casco de rescate",
            "Campera azul", "Cinto de combate", "Cinto 1/2 gala", "Botas de incendio",
            "Bolsa de lona", "Mochila", "Antiparras", "Guantes comunes",
            "Guantes de incendio", "Monja", "Handy", "Chaquetón estruct",
            "Pantalón estruct", "Caramagnola", "Carnet de bombero", "Carnet de IOMA",
            "Gorra", "Insignia de chofer", "Jerarquía de pecho", "Jerarquía de hombros",
            "Insignias especiales", "Chomba", "Pantalón de ripstop", "Tricota",
            "Remera de gimnasia",
        ]
        for nombre in tipos:
            if not TipoPrenda.query.filter_by(nombre=nombre).first():
                db.session.add(TipoPrenda(nombre=nombre))
        db.session.commit()

        # Usuario encargado de ropería (credenciales por defecto)
        if not Usuario.query.filter_by(username="roperia").first():
            encargado = Usuario(
                username="roperia",
                rol=Rol.ENCARGADO_ROPERIA.value,
                activo=True,
            )
            encargado.set_password("roperia123")
            db.session.add(encargado)
            db.session.commit()
            print("Usuario encargado creado: roperia / roperia123")

        print("Siembra completada.")


if __name__ == "__main__":
    main()