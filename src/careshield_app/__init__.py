"""CareShield workflow application (Flask + SQLAlchemy ORM).

Run:  flask --app careshield_app run      (after the SQL scripts and one pipeline run)
"""
import os
from flask import Flask, g
from careshield_core.db import SessionLocal


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("CARESHIELD_SECRET", "dev-only-change-me")
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

    @app.before_request
    def open_session():
        g.db = SessionLocal()              # one session (unit of work) per request

    @app.teardown_request
    def close_session(exc):
        db = g.pop("db", None)
        if db is not None:
            if exc is None:
                db.commit()
            else:
                db.rollback()
            db.close()

    from .views import customer, ops, staff
    app.register_blueprint(customer.bp)
    app.register_blueprint(staff.bp, url_prefix="/staff")
    app.register_blueprint(ops.bp, url_prefix="/ops")

    @app.template_filter("money")
    def money(v):
        return "" if v is None else f"${float(v):,.2f}"

    return app
