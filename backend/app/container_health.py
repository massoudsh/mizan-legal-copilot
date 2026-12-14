"""Check both the API and the bundled frontend in the Docker image."""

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
    "/rehearsal.js": {"text/javascript", "application/javascript"},
}


def check() -> None:
    for path, content_types in EXPECTED_TYPES.items():
        with urlopen(ORIGIN + path, timeout=2) as response:
            if response.status != 200 or response.headers.get_content_type() not in content_types or not response.read(1):
                raise RuntimeError(f"Unexpected response for {path}")


if __name__ == "__main__":
    check()
