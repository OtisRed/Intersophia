"""Flask application factory and service entry points."""
import os
from pathlib import Path

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from backend import accounts, annotations, panel, profiles, topics
from database.database import check_schema, close_db, get_db as db, initialize_db


def create_app(settings=None):
    templates = Path(__file__).resolve().parents[1] / "frontend" / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=None)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("INTERSOPHIA_SESSION_KEY"),
        DATABASE=os.environ.get("INTERSOPHIA_DB"),
        POSTGRES_DSN=os.environ.get("INTERSOPHIA_POSTGRES_DSN"),
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID"),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET"),
        PUBLIC_ORIGIN=os.environ.get("INTERSOPHIA_ORIGIN", "https://dev.intersophia.pl"),
        ANNOTATION_GITHUB_APP_ID=os.environ.get("INTERSOPHIA_GITHUB_APP_ID"),
        ANNOTATION_GITHUB_INSTALLATION_ID=os.environ.get("INTERSOPHIA_GITHUB_INSTALLATION_ID"),
        ANNOTATION_GITHUB_KEY_FILE=os.environ.get("INTERSOPHIA_GITHUB_KEY_FILE"),
        SESSION_COOKIE_NAME="intersophia_accounts",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=28800,
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if settings:
        app.config.update(settings)
    if not app.secret_key or len(app.secret_key) < 32 or not (app.config["DATABASE"] or app.config["POSTGRES_DSN"]):
        raise RuntimeError("Configure a private session key (32+ characters) and database path")
    annotations.configure(app)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)
    accounts.configure(app)

    app.teardown_appcontext(close_db)
    for feature in (accounts, profiles, topics, annotations, panel):
        app.register_blueprint(feature.blueprint)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/auth/health")
    def health():
        check_schema(db())
        return {"status": "ok", "google_configured": bool(
            app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"])}

    @app.cli.command("init-db")
    def init_db():
        initialize_db()

    return app
