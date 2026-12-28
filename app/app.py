import os
from flask import Flask, jsonify, request
from dotenv import load_dotenv
from app.db import get_db_connection
from app.routes.auth import auth_bp
from app.routes.products import products_bp
from app.routes.orders import orders_bp
from app.routes.pages import pages_bp

load_dotenv()


def create_app():
    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
    )

    debug_mode = os.getenv("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        if debug_mode or app.testing:
            secret_key = "dev-secret-change-me"
        else:
            raise RuntimeError("SECRET_KEY must be set when not in debug/testing mode")

    app.secret_key = secret_key
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
    )

    @app.before_request
    def require_ajax_header_for_api_mutations():
        if request.path.startswith("/api/") and request.method in ("POST", "PATCH", "PUT", "DELETE"):
            if request.headers.get("X-Requested-With") != "XMLHttpRequest":
                return jsonify({"error": "Missing or invalid X-Requested-With header"}), 403

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(orders_bp)

    @app.get("/health")
    def health():
        try:
            with get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok;")
                    row = cur.fetchone()
            return jsonify({"status": "ok", "db": row["ok"]}), 200
        except Exception as exc:
            return jsonify({"status": "error", "detail": str(exc)}), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)