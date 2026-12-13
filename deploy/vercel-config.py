"""Generate the Vercel project config for the deployed HTTPS backend."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("backend_origin", help="HTTPS URL of the persistent FastAPI backend")
    parsed = urlsplit(parser.parse_args().backend_origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        parser.error("Provide an HTTPS origin without credentials, a path, or a query")
    origin = f"https://{parsed.netloc}"
    config = {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "framework": "vite",
        "buildCommand": "npm run build",
        "outputDirectory": "dist",
        "rewrites": [
            {"source": "/api/:path*", "destination": origin + "/api/:path*"},
            {"source": "/:path((?!assets/|mark\\.svg).*)", "destination": "/index.html"},
        ],
    }
    path = Path(__file__).resolve().parents[1] / "web" / "vercel.json"
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
