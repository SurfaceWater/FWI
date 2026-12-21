"""Pure, non-mutating component-level validation checks."""
from __future__ import annotations
import numpy as np
import pandas as pd
from tx_fwi.qaqc.models import CheckResult


def check_required_fields(df: pd.DataFrame, *, required_cols: list[str], check_id: str,
                          nonnull_cols: list[str] | None = None) -> CheckResult:
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        return CheckResult(check_id, 'FAIL', 'Required columns are absent',
                           expected=required_cols, actual={'missing_columns': missing})
    nonnull = required_cols if nonnull_cols is None else nonnull_cols
    missing_nonnull = [c for c in nonnull if c not in df.columns]
    if missing_nonnull:
        return CheckResult(check_id, 'FAIL', 'Non-null columns are absent',
                           actual={'missing_columns': missing_nonnull})
    null_counts = df[nonnull].isna().sum()
    null_counts = {k: int(v) for k, v in null_counts.items() if v > 0}
    return CheckResult(check_id, 'FAIL' if null_counts else 'PASS',
                       'Required fields contain null values' if null_counts else 'Required fields populated',
                       expected={'null_values': 0}, actual={'null_counts': null_counts})


def check_duplicate_keys(df: pd.DataFrame, *, key_cols: list[str],
                         check_id: str = 'duplicate_keys') -> tuple[CheckResult, pd.DataFrame]:
    missing = [c for c in key_cols if c not in df]
    if missing:
        return CheckResult(check_id, 'FAIL', 'Missing key columns', actual={'missing_columns': missing}), pd.DataFrame()
    duplicates = df.loc[df.duplicated(subset=key_cols, keep=False)].sort_values(key_cols).copy()
    return CheckResult(check_id, 'FAIL' if len(duplicates) else 'PASS',
                       f'{len(duplicates)} rows participate in duplicate keys',
                       expected={'duplicate_rows': 0, 'key': key_cols},
                       actual={'duplicate_rows': len(duplicates),
                               'duplicate_keys': len(duplicates[key_cols].drop_duplicates())}), duplicates


def check_date_coverage(df: pd.DataFrame, *, start, end, date_col='date',
                        group_cols: list[str] | None = None, allow_missing_dates=0,
                        check_id='date_coverage', expected_groups: pd.DataFrame | None = None
                        ) -> tuple[CheckResult, pd.DataFrame]:
    """Report individual missing dates; optional expected_groups detects entirely absent groups."""
    group_cols = list(group_cols or [])
    if date_col not in df or any(c not in df for c in group_cols):
        return CheckResult(check_id, 'FAIL', 'Missing coverage columns'), pd.DataFrame()
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if start > end:
        raise ValueError('start must be <= end')
    expected = pd.date_range(start, end, freq='D')
    work = df.copy()
    work[date_col] = pd.to_datetime(work[date_col], errors='coerce').dt.normalize()
    if expected_groups is not None and group_cols:
        keys = expected_groups[group_cols].drop_duplicates()
    elif group_cols:
        keys = work[group_cols].drop_duplicates()
    else:
        keys = pd.DataFrame([{}])
    failures = []
    for _, key in keys.iterrows():
        subset = work
        identity = {}
        for col in group_cols:
            value = key[col]
            identity[col] = value
            subset = subset.loc[subset[col].isna() if pd.isna(value) else subset[col].eq(value)]
        missing = expected.difference(pd.DatetimeIndex(subset[date_col].dropna().unique()))
        if len(missing) > allow_missing_dates:
            failures.extend([{**identity, 'missing_date': day} for day in missing])
    details = pd.DataFrame(failures, columns=group_cols + ['missing_date'])
    groups_failed = (len(details[group_cols].drop_duplicates()) if group_cols and not details.empty
                     else int(not details.empty))
    return CheckResult(check_id, 'FAIL' if groups_failed else 'PASS',
                       f'{groups_failed} groups have incomplete date coverage',
                       expected={'start': str(start.date()), 'end': str(end.date()),
                                 'dates_per_group': len(expected)},
                       actual={'groups_checked': len(keys), 'groups_incomplete': groups_failed,
                               'missing_date_rows': len(details)}, blocking=False), details


def check_numeric_values(df: pd.DataFrame, *, value_col='value_afday',
                         allow_negative=False, allow_missing=True,
                         check_id='numeric_values') -> tuple[CheckResult, pd.DataFrame]:
    if value_col not in df:
        return CheckResult(check_id, 'FAIL', f'Missing column: {value_col}'), pd.DataFrame()
    raw = df[value_col]
    numeric = pd.to_numeric(raw, errors='coerce')
    nonnumeric = numeric.isna() & raw.notna()
    missing = numeric.isna() & raw.isna() & (not allow_missing)
    infinite = pd.Series(np.isinf(numeric.to_numpy(dtype=float, na_value=np.nan)), index=df.index)
    negative = numeric.lt(0).fillna(False) if not allow_negative else pd.Series(False, index=df.index)
    bad = df.loc[nonnumeric | missing | infinite | negative].copy()
    return CheckResult(check_id, 'FAIL' if not bad.empty else 'PASS',
                       f'{len(bad)} invalid numeric rows',
                       expected={'finite': True, 'negative_allowed': allow_negative,
                                 'missing_allowed': allow_missing},
                       actual={'invalid_rows': len(bad), 'nonnumeric': int(nonnumeric.sum()),
                               'missing': int(missing.sum()), 'infinite': int(infinite.sum()),
                               'negative': int(negative.sum())}), bad

# Compatibility with older imports.
check_flow_values = check_numeric_values


def check_volume_conservation(*, input_total, assigned_total, unresolved_total=0.0,
                              tolerance=1e-6, check_id='volume_conservation') -> CheckResult:
    accounted = float(assigned_total) + float(unresolved_total)
    difference = float(input_total) - accounted
    allowed = max(float(tolerance), abs(float(input_total)) * 1e-10)
    valid = np.isfinite([input_total, assigned_total, unresolved_total, difference]).all()
    passed = bool(valid and abs(difference) <= allowed)
    return CheckResult(check_id, 'PASS' if passed else 'FAIL',
                       'Input volume is conserved' if passed else 'Input and output volumes differ',
                       expected={'difference': 0.0, 'tolerance': allowed},
                       actual={'input_total': float(input_total), 'assigned_total': float(assigned_total),
                               'unresolved_total': float(unresolved_total), 'difference': difference})
