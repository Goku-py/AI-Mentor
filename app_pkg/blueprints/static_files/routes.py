"""app_pkg/blueprints/static_files/routes.py — Frontend SPA serving + legacy redirects."""

import re
from pathlib import Path

from flask import Blueprint, abort, current_app, redirect, send_from_directory

from app_pkg.extensions import csrf

static_bp = Blueprint("static_files", __name__)

# Vite emits content-hashed filenames like "index-DgRg5HQ0.js".
# Match an 8+ char hex hash between a dot and file extension.
_HASHED_FILE_RE = re.compile(r"\.[a-fA-F0-9]{8,}\.")


def _dist_path() -> str:
    """Absolute path to the built frontend.

    Flask resolves a relative send_from_directory() against app_pkg/, so the
    default must be resolved explicitly. Tests may override static_folder.
    """
    configured = current_app.static_folder
    if configured:
        return str(Path(configured).resolve())
    return str((Path(current_app.root_path).parent / "dist").resolve())


# ---------------------------------------------------------------------------
# Legacy redirects (permanent — external clients keep working)
# ---------------------------------------------------------------------------
@static_bp.route("/health")
def legacy_health():
    return redirect("/api/v1/health", code=301)


@static_bp.route("/tools")
def legacy_tools():
    return redirect("/api/v1/tools", code=301)


@static_bp.route("/debug/gemini-status")
def legacy_debug_gemini_status():
    return redirect("/api/v1/debug/groq-status", code=301)


@static_bp.route("/debug/groq-status")
def legacy_debug_groq_status():
    return redirect("/api/v1/debug/groq-status", code=301)


@static_bp.route("/analyze", methods=["POST"])
@csrf.exempt
def legacy_analyze():
    return redirect("/api/v1/analyze", code=308)


# ---------------------------------------------------------------------------
# SPA catch-all
# ---------------------------------------------------------------------------
@static_bp.route("/")
def index():
    dist_path = _dist_path()
    resp = send_from_directory(dist_path, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@static_bp.route("/<path:filename>")
def serve_static(filename):
    dist_path = _dist_path()

    # Client-side routes (/foo) must boot the SPA, not a Flask 404. Real API
    # paths and missing assets still 404 so /api/typo never returns HTML 200.
    if not filename.startswith("api/"):
        candidate = Path(dist_path) / filename
        if not candidate.is_file() and "." not in Path(filename).name:
            resp = send_from_directory(dist_path, "index.html")
            resp.headers["Cache-Control"] = "no-cache"
            return resp
    if filename.startswith("api/"):
        abort(404)

    resp = send_from_directory(dist_path, filename)
    if _HASHED_FILE_RE.search(filename):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        resp.headers["Cache-Control"] = "no-cache"
    return resp
