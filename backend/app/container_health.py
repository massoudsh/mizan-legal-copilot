"""Check both the API and the bundled frontend in the Docker image."""

import argparse
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ORIGIN = "http://127.0.0.1:8000"
EXPECTED_TYPES = {
    "/health": {"application/json"},
    "/": {"text/html"},
    "/dashboard.html": {"text/html"},
    "/rehearsal.html": {"text/html"},
    "/styles.css": {"text/css"},
    "/rehearsal.css": {"text/css"},
    "/dashboard.js": {"text/javascript", "application/javascript"},
    "/intake.js": {"text/javascript", "application/javascript"},
    "/rehearsal.js": {"text/javascript", "application/javascript"},
    "/scenario-lab.html": {"text/html"},
    "/scenario-lab.css": {"text/css"},
    "/scenario-lab.js": {"text/javascript", "application/javascript"},
}


class StartupPending(RuntimeError):
    """The API socket is not listening yet."""


def check() -> None:
    for path, content_types in EXPECTED_TYPES.items():
        try:
            with urlopen(ORIGIN + path, timeout=2) as response:
                if response.status != 200 or response.headers.get_content_type() not in content_types or not response.read(1):
                    raise RuntimeError(f"Unexpected response for {path}")
        except HTTPError as exc:
            raise RuntimeError(f"{path}: HTTP {exc.code}") from exc
        except URLError as exc:
            error = StartupPending if path == "/health" and isinstance(exc.reason, ConnectionRefusedError) else RuntimeError
            raise error(f"{path}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"{path}: request timed out") from exc


def wait_for_startup(seconds: int) -> None:
    deadline = monotonic() + seconds
    while True:
        try:
            check()
            return
        except StartupPending:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise
            sleep(min(1, remaining))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="retry while the API socket is not listening")
    args = parser.parse_args()
    if args.wait < 0:
        parser.error("--wait must be nonnegative")
    try:
        wait_for_startup(args.wait)
    except RuntimeError as exc:
        raise SystemExit(f"Health check failed: {exc}") from None
    if args.wait:
        print("API and frontend checks passed.")


if __name__ == "__main__":
    main()
