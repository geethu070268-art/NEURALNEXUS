"""Application factory. Registers config, the DB teardown hook and all blueprints."""
import os
import sqlite3

from flask import Flask


def create_app(config_object: str = "app.config.DevConfig") -> Flask:
    """Build and return the Flask app.

    config_object: dotted path of a class in app/config.py, e.g. "app.config.TestConfig".
    """
    app = Flask(__name__, instance_relative_config=True)

    # 1. Agreed defaults from app/config.py ...
    app.config.from_object(config_object)
    # 2. ... then optional local overrides from instance/config.py (git-ignored, may not exist).
    #    Tests skip this so a developer's local settings can't leak into the test run.
    if not app.config.get("TESTING"):
        app.config.from_pyfile("config.py", silent=True)

    # instance/ holds the SQLite file; make sure the folder exists.
    os.makedirs(app.instance_path, exist_ok=True)

    from . import db
    db.init_app(app)

    @app.context_processor
    def inject_dataset_label():
        """Show a visible warning on every page when this is an isolated demo database."""
        try:
            row = db.get_db().execute(
                "SELECT dataset_kind FROM dataset_info WHERE id = 1"
            ).fetchone()
        except sqlite3.Error:
            row = None  # The database may not have been initialized yet.
        return {"is_demo_dataset": bool(row and row["dataset_kind"] == "demo")}

    from .blueprints.auth.routes import bp as auth_bp
    from .blueprints.student.routes import bp as student_bp
    from .blueprints.canteen.routes import bp as canteen_bp
    from .blueprints.canteen.pages import bp as canteen_pages_bp
    from .blueprints.forecast.routes import bp as forecast_bp
    from .blueprints.pages import bp as pages_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(student_bp, url_prefix="/api/student")
    app.register_blueprint(canteen_bp, url_prefix="/api/canteen")
    app.register_blueprint(canteen_pages_bp)
    app.register_blueprint(forecast_bp, url_prefix="/api/forecast")
    app.register_blueprint(pages_bp)
    return app
