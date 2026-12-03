"""In-process security/cost counters.

Lives in ``analyzer`` (not ``app_pkg``) so the standalone execution runner can
import the analyzer without pulling in the whole Flask application package.
"""

from __future__ import annotations

import threading

SECURITY_METRICS: dict = {
    "blocked_automated_clients": 0,
    "auth_failures": 0,
    "abuse_pattern_rejections": 0,
    "concurrency_rejections": 0,
    "sandbox_failures": 0,
    "ai_mentor_calls_made": 0,
    "ai_mentor_tokens_used": 0,
}

_metrics_lock = threading.Lock()


def _add_metric(key: str, delta: int = 1) -> None:
    """Thread-safe increment of a SECURITY_METRICS counter."""
    with _metrics_lock:
        SECURITY_METRICS[key] = SECURITY_METRICS.get(key, 0) + delta
