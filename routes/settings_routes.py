"""
Settings & Database Maintenance REST API Routes for Debate Intelligence Hub.

Feature Overview:
    Exposes endpoints for inspecting local SQLite database metrics (sources,
    articles, timelines, debate analyses, topics) and restoring or resetting
    the default sample dataset.

Use Cases:
    1. Settings Dashboard Overview: Displays storage counts and the active
       SQLite file path.
    2. Safe Sample Restoration / Clean Reset: Lets users restore default
       outlets and sample stories or wipe and rebuild a fresh local database.
"""

from flask import Blueprint, jsonify, request

from database.db import get_db_stats
from init_db import seed_database
from services.logging_utils import log_call

settings_bp = Blueprint("settings", __name__, url_prefix="/api/settings")


@settings_bp.route("/stats", methods=["GET"])
@log_call
def api_stats():
    """Return current record counts and metadata for the local SQLite database."""
    return jsonify(get_db_stats())


@settings_bp.route("/reseed", methods=["POST"])
@log_call
def api_reseed():
    """Restore default sample data or reset the SQLite database when `reset=True`."""
    payload = request.get_json(silent=True) or {}
    reset = bool(payload.get("reset", False))
    seed_database(reset=reset)
    return jsonify({"status": "ok", "stats": get_db_stats()})
