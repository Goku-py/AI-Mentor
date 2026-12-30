"""Keepalive ping for the Render web service.

Render's free web services spin down after 15 minutes without inbound
traffic, and a sleeping service takes a few minutes to wake up again. The
Render cron job defined in render.yaml runs this script every 12 minutes,
so the service always sees inbound traffic inside that window. It targets
/api/v1/health, which is exempt from Flask rate limits.

Render's free-tier edge can still answer 429 for shared/datacenter IPs. A 429
is still an inbound request that reaches Render, so it counts as a successful
keepalive ping rather than a failed run.

Exit codes:
  0 - the endpoint answered 2xx, or Render's edge answered 429
  1 - every attempt failed; Render marks the cron run as failed

Usage:
  python scripts/keepalive.py [--url URL] [--attempts 3]
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "https://ai-mentor-fi37.onrender.com/api/v1/health"
DEFAULT_ATTEMPTS = 3
DEFAULT_TIMEOUT = 90.0
DEFAULT_DELAY = 10.0


def ping(url: str, attempts: int, timeout: float, delay: float) -> bool:
    """Return True once the URL answers, retrying transient failures.

    A sleeping service can take minutes to wake, so each attempt gets a
    generous timeout. Every attempt is itself inbound traffic, which is
    what keeps the service from spinning down.
    """
    for attempt in range(1, attempts + 1):
        started = time.monotonic()
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            elapsed = time.monotonic() - started
            status = exc.code
            exc.close()
            if status == 429:
                print(
                    f"attempt {attempt}/{attempts}: HTTP 429 in {elapsed:.1f}s "
                    "(rate-limited, but the inbound ping was delivered)"
                )
                return True
            print(
                f"attempt {attempt}/{attempts}: HTTP {status} after {elapsed:.1f}s",
                file=sys.stderr,
            )
            if attempt < attempts:
                time.sleep(delay)
            continue
        except (urllib.error.URLError, OSError) as exc:
            elapsed = time.monotonic() - started
            print(f"attempt {attempt}/{attempts}: {exc} after {elapsed:.1f}s", file=sys.stderr)
            if attempt < attempts:
                time.sleep(delay)
            continue
        elapsed = time.monotonic() - started
        print(f"attempt {attempt}/{attempts}: HTTP {status} in {elapsed:.1f}s")
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ping the Render web service to keep it awake.")
    parser.add_argument("--url", default=os.environ.get("KEEPALIVE_URL") or DEFAULT_URL)
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    args = parser.parse_args(argv)

    if ping(args.url, max(1, args.attempts), args.timeout, args.delay):
        print("keepalive OK")
        return 0
    print("keepalive FAILED", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
