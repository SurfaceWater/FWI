"""Conservative hydrologic screening; sign policy is configurable."""
from __future__ import annotations
import numpy as np
import pandas as pd
from tx_fwi.qaqc.statistical import KEY, FLAG_COLS


def check_hydrologic_rules(df: pd.DataFrame, *, nonnegative_roles=('direct', 'adjusted', 'system_counted', 'addition', 'loss'),
                           rule_version='1.0') -> pd.DataFrame:
    """Flag negative values only for explicitly nonnegative roles.

    'removal' and 'return' are intentionally not assumed to have a sign convention.
    """
    flags = []
    numeric = pd.to_numeric(df['value_afday'], errors='coerce')
    for idx, row in df.iterrows():
        value = numeric.loc[idx]
        issue = None
        if pd.notna(row['value_afday']) and pd.isna(value):
            issue = ('HYD_NONNUMERIC', 'FAIL', 'Non-numeric observation')
        elif pd.notna(value) and not np.isfinite(value):
            issue = ('HYD_NONFINITE', 'FAIL', 'Non-finite observation')
        elif pd.notna(value) and value < 0 and row['flow_role'] in nonnegative_roles:
            issue = ('HYD_NEGATIVE', 'WARN', 'Negative value for a nonnegative flow role')
        if issue:
            rule, severity, message = issue
            flags.append({**{k: row[k] for k in KEY}, 'rule_id': rule,
                          'rule_version': rule_version, 'severity': severity,
                          'observed_value': row['value_afday'], 'test_statistic': None,
                          'threshold': 0 if rule == 'HYD_NEGATIVE' else None, 'message': message})
    return pd.DataFrame(flags, columns=FLAG_COLS)
