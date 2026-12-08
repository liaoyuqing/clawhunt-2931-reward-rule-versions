"""Seed a fictional active + scheduled version pair for manual demos."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.db import get_sessionmaker  # noqa: E402
from app.models import RewardRuleVersion  # noqa: E402
from app.schemas import RuleVersionCreate  # noqa: E402
from app.service import activate_due_versions, create_version, publish_version  # noqa: E402
from sqlalchemy import delete  # noqa: E402


def load_json(name: str) -> dict:
    with (PROJECT_ROOT / "samples" / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_text(name: str) -> str:
    with (PROJECT_ROOT / "samples" / name).open("r", encoding="utf-8") as handle:
        return handle.read()


def main() -> int:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    session = get_sessionmaker()()
    try:
        session.execute(delete(RewardRuleVersion))
        session.commit()

        older = RuleVersionCreate(
            version_code="RR-2027-01",
            title="2027 年度转介绍奖励规则 v1（示例）",
            rule_json=load_json("rule_v1.json"),
            summary_md=load_text("summary_v1.md"),
            effective_from=now - timedelta(days=1),
            created_by="seed:demo",
        )
        version = create_version(session, older, "seed:demo")
        version, _ = publish_version(session, version.id, "seed:demo", now - timedelta(days=8))

        newer = RuleVersionCreate(
            version_code="RR-2027-02",
            title="2027 年度转介绍奖励规则 v2（示例）",
            rule_json=load_json("rule_v2.json"),
            summary_md=load_text("summary_v2.md"),
            effective_from=now + timedelta(days=10),
            created_by="seed:demo",
        )
        version2 = create_version(session, newer, "seed:demo")
        publish_version(session, version2.id, "seed:demo", now)

        activated, retired = activate_due_versions(session, now)
        print(json.dumps({
            "seeded_at": now.isoformat(),
            "activated": activated,
            "retired": retired,
        }, ensure_ascii=False, indent=2))
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
