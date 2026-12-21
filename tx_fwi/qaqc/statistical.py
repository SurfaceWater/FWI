"""Non-destructive, per-series robust anomaly screening."""
from __future__ import annotations
import numpy as np
import pandas as pd

KEY = ['date', 'id', 'id_type', 'component', 'source', 'flow_role']
FLAG_COLS = KEY + ['rule_id', 'rule_version', 'severity', 'observed_value', 'test_statistic', 'threshold', 'message']
GROUP = ['id', 'id_type', 'component', 'source', 'flow_role']


def detect_outliers(df: pd.DataFrame, *, z_threshold=6.0, min_observations=30,
                    seasonal=True, rule_version='1.0') -> pd.DataFrame:
    """Flag robust MAD anomalies. Zero-MAD groups are skipped, not silently removed."""
    flags = []
    work = df.copy()
    work['date'] = pd.to_datetime(work['date'], errors='coerce')
    work['_value'] = pd.to_numeric(work['value_afday'], errors='coerce')
    if seasonal:
        work['_month'] = work['date'].dt.month
    grouping = GROUP + (['_month'] if seasonal else [])
    for _, group in work.groupby(grouping, dropna=False):
        values = group['_value'].replace([np.inf, -np.inf], np.nan)
        valid = values.dropna()
        if len(valid) < min_observations:
            continue
        median = valid.median()
        mad = (valid - median).abs().median()
        if not np.isfinite(mad) or mad <= 0:
            continue
        scores = 0.6745 * (values - median) / mad
        for idx in scores.index[scores.abs() > z_threshold]:
            row = group.loc[idx]
            flags.append({**{k: row[k] for k in KEY}, 'rule_id': 'STAT_ROBUST_MAD',
                          'rule_version': rule_version, 'severity': 'WARN',
                          'observed_value': float(row['_value']),
                          'test_statistic': float(scores.loc[idx]),
                          'threshold': float(z_threshold),
                          'message': 'Unusually large robust deviation; review before disposition'})
    return pd.DataFrame(flags, columns=FLAG_COLS)
