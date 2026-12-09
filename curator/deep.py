from __future__ import annotations

from typing import Any

from curator.staging import ApplyReport, Proposal


def run(client: Any, cfg: Any, target_io: Any, staging_io: Any) -> tuple[list[Proposal], ApplyReport]:
    return [], ApplyReport(run_id=cfg.run_id, scope=cfg.scope, target_store_id=cfg.target_store_id, dry_run=cfg.dry_run)
