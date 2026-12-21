"""Run-level QA manager and durable observation flag writer."""
from __future__ import annotations
import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import pandas as pd
from tx_fwi.qaqc.models import ComponentResult, RunManifest

class RunManager:
    def __init__(self, *, log_root, requested_start, requested_end,
                 repository_version=None, environment=None):
        started = datetime.now(timezone.utc)
        self.run_id = f'{started:%Y%m%dT%H%M%S%fZ}_{uuid4().hex[:8]}'
        self.run_dir = Path(log_root) / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=False)
        self.logger = logging.getLogger(f'tx_fwi.{self.run_id}')
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        formatter = logging.Formatter('%(asctime)s | %(levelname)s | %(name)s | %(message)s')
        handler = logging.FileHandler(self.run_dir / 'run.log', encoding='utf-8')
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)
        self.manifest = RunManifest(self.run_id, started.isoformat(),
                                    str(pd.Timestamp(requested_start).date()),
                                    str(pd.Timestamp(requested_end).date()),
                                    repository_version, environment)
        self._flag_files = []

    def new_component_result(self, component, requested_start, requested_end, prior_watermark=None):
        return ComponentResult(component=component, requested_start=str(pd.Timestamp(requested_start).date()),
                               requested_end=str(pd.Timestamp(requested_end).date()),
                               prior_watermark=str(pd.Timestamp(prior_watermark).date()) if prior_watermark is not None else None)

    def add_component(self, result: ComponentResult):
        result.finalize()
        self.manifest.components.append(result)
        self.logger.info('%s status=%s output=%s appended=%s', result.component,
                         result.status, result.output_rows, result.appended_rows)

    def write_exception_csv(self, *, component, name, df):
        if df is None or df.empty:
            return None
        folder = self.run_dir / component
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f'{name}.csv'
        df.to_csv(destination, index=False)
        return str(destination.relative_to(self.run_dir))

    def write_observation_flags(self, *, component: str, flags: pd.DataFrame,
                                observation_version: str | None = None) -> str | None:
        """Persist flags as immutable per-run Parquet, suitable for upload to S3."""
        if flags is None or flags.empty:
            return None
        required = {'date', 'id', 'id_type', 'component', 'source', 'flow_role',
                    'rule_id', 'rule_version', 'severity'}
        missing = required - set(flags.columns)
        if missing:
            raise ValueError(f'QC flag columns missing: {sorted(missing)}')
        out = flags.copy()
        out['run_id'] = self.run_id
        out['observation_version'] = observation_version
        out['evaluated_at'] = datetime.now(timezone.utc).isoformat()
        folder = self.run_dir / component / 'flags'
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f'flags_{uuid4().hex}.parquet'
        out.to_parquet(destination, index=False)
        relative = str(destination.relative_to(self.run_dir))
        self._flag_files.append({'component': component, 'path': relative, 'rows': len(out)})
        return relative

    def finalize(self):
        self.manifest.finalize()
        rows = []
        for c in self.manifest.components:
            rows.append({'run_id': self.run_id, 'component': c.component, 'status': c.status,
                         'requested_start': c.requested_start, 'requested_end': c.requested_end,
                         'source_start': c.source_start, 'source_end': c.source_end,
                         'output_start': c.output_start, 'output_end': c.output_end,
                         'expected_dates': c.expected_dates, 'output_rows': c.output_rows,
                         'output_ids': c.output_ids, 'prepared_for_append': c.prepared_for_append,
                         'appended_rows': c.appended_rows, 'append_status': c.append_status,
                         'prior_watermark': c.prior_watermark, 'resulting_watermark': c.resulting_watermark,
                         'blocking_failures': ';'.join(x.check_id for x in c.checks if x.status == 'FAIL' and x.blocking),
                         'warnings': ';'.join(x.check_id for x in c.checks if x.status == 'WARN')})
        pd.DataFrame(rows).to_csv(self.run_dir / 'run_summary.csv', index=False)
        payload = self.manifest.to_dict()
        payload['observation_flag_files'] = self._flag_files
        with (self.run_dir / 'run_manifest.json').open('w', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=2, default=str)
        self.logger.info('Run status=%s', self.manifest.status)
        return self.manifest
