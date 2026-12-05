"""
Flask Application Factory & Localhost Entry Point for Debate Intelligence Hub.

Feature Overview:
    Bootstraps the local-first Debate Intelligence Hub web application,
    initializes centralized INFO-level application logging, ensures the local
    SQLite database schema and default seed records exist, registers all
    feature blueprints (News Intelligence, Debate Argument Analyzer, Full
    Debate Coach, and Settings), and serves the responsive Bootstrap 5 UI.

Use Cases:
    1. Local Development & Personal Research: Run `python app.py` to launch
       the full-stack app at `http://127.0.0.1:5000` with zero paid APIs.
    2. Automated Testing: Import `create_app()` to instantiate isolated Flask
       test clients without binding a live port.
"""

import os
from flask import Flask, render_template

import config
from database.db import get_db_stats, init_schema
from init_db import seed_database
from routes.debate_routes import debate_bp
from routes.news_routes import news_bp
from routes.settings_routes import settings_bp
from services.logging_utils import get_app_logger, log_call


@log_call
def create_app() -> Flask:
    """Create, configure, and return the Flask application instance."""
    get_app_logger("app")
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["JSON_SORT_KEYS"] = False

    # Ensure SQLite schema exists and seed sample data on first run
    if not os.path.exists(config.DB_PATH):
        seed_database(reset=False)
    else:
        init_schema()
        stats = get_db_stats()
        if stats["sources_total"] == 0:
            seed_database(reset=False)

    app.register_blueprint(news_bp)
    app.register_blueprint(debate_bp)
    app.register_blueprint(settings_bp)

    @app.route("/")
    def index():
        """Render the main single-page Bootstrap 5 interface."""
        return render_template("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=config.FLASK_HOST, port=config.FLASK_PORT, debug=config.DEBUG)
