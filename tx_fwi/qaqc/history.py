"""Append-only local decision audit log; suitable for staging before S3 upload."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from tx_fwi.qaqc.statistical import KEY


def append_decision(path: str | Path, *, identity: dict, decision: str,
                    decision_version: int, reviewer: str, reason: str,
                    observation_version: str, replacement_value_afday=None,
                    rule_id=None, run_id=None) -> dict:
    if decision not in {'retain', 'remove', 'replace', 'pending'}:
        raise ValueError('Invalid decision')
    if decision == 'replace' and replacement_value_afday is None:
        raise ValueError('Replacement value required')
    if not reviewer or not reason or not observation_version:
        raise ValueError('Reviewer, reason, and observation_version are required')
    if not all(k in identity for k in KEY):
        raise ValueError('Missing canonical identity fields')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {**{k: str(identity[k]) for k in KEY},
           'observation_version': observation_version,
           'decision': decision, 'decision_version': int(decision_version),
           'replacement_value_afday': replacement_value_afday,
           'reviewer': reviewer, 'reason': reason, 'rule_id': rule_id,
           'run_id': run_id, 'reviewed_at': datetime.now(timezone.utc).isoformat()}
    # Use one file per review event to avoid unsafe concurrent JSONL appends on S3.
    import uuid
    destination = path / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}_{uuid.uuid4().hex}.json"
    with destination.open('x', encoding='utf-8') as handle:
        json.dump(row, handle, default=str, indent=2)
    return row
