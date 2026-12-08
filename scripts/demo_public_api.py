"""Print what an anonymous caller sees, through the real ASGI app."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def main() -> int:
    client = TestClient(app)
    for path in ("/api/public/ref/rules", "/api/public/ref/rules/history"):
        response = client.get(path)
        payload = response.json()
        print(path, "->", response.status_code)
        if "items" in payload:
            slim = {
                "total": payload["total"],
                "items": [
                    {
                        "version_code": item["version_code"],
                        "status": item["status"],
                        "effective_from": item["effective_from"],
                        "is_effective": item["is_effective"],
                    }
                    for item in payload["items"]
                ],
            }
        else:
            slim = {
                "active": None if payload["active"] is None else payload["active"]["version_code"],
                "scheduled": [item["version_code"] for item in payload["scheduled"]],
                "notice_period_days": payload["notice_period_days"],
            }
        print(json.dumps(slim, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
