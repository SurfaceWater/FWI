"""Apply latest review decisions without altering the canonical source records."""
from __future__ import annotations
import pandas as pd
from tx_fwi.qaqc.statistical import KEY

DECISIONS = {'retain', 'remove', 'replace', 'pending'}


def apply_decisions(observations: pd.DataFrame, decisions: pd.DataFrame,
                    flags: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return effective records. Pending/unreviewed flagged records are not publishable.

    Decisions must refer to a specific observation version if source revisions are possible;
    pass that field in the key for production version-aware use.
    """
    result = observations.copy()
    if result.duplicated(KEY).any():
        raise ValueError('Canonical observations have duplicate keys')
    result['effective_value_afday'] = result['value_afday']
    result['decision'] = pd.NA
    result['publishable'] = True
    if flags is not None and not flags.empty:
        flagged = flags[KEY].drop_duplicates().assign(_flagged=True)
        result = result.merge(flagged, on=KEY, how='left', validate='one_to_one')
        result['publishable'] = ~result['_flagged'].fillna(False).astype(bool)
        result = result.drop(columns=['_flagged'])
    if decisions is None or decisions.empty:
        return result
    required = KEY + ['decision', 'reviewed_at', 'decision_version', 'replacement_value_afday']
    missing = [c for c in required if c not in decisions]
    if missing:
        raise ValueError(f'Decision columns missing: {missing}')
    if not decisions['decision'].isin(DECISIONS).all():
        raise ValueError('Unknown QA decision')
    latest = (decisions.sort_values(['decision_version', 'reviewed_at'])
              .drop_duplicates(KEY, keep='last'))
    # Disallow ambiguous versions at the same key/version/time.
    if decisions.duplicated(KEY + ['decision_version']).any():
        raise ValueError('Duplicate decision versions for one observation')
    result = result.merge(latest[KEY + ['decision', 'replacement_value_afday']].rename(
        columns={'decision': '_decision', 'replacement_value_afday': '_replacement'}),
        on=KEY, how='left', validate='one_to_one')
    replace = result['_decision'].eq('replace').fillna(False)
    if result.loc[replace, '_replacement'].isna().any():
        raise ValueError('Replacement decision requires replacement_value_afday')
    if replace.any():
        result.loc[replace, 'effective_value_afday'] = pd.to_numeric(result.loc[replace, '_replacement'], errors='raise').astype(float)
    result.loc[result['_decision'].eq('remove').fillna(False), 'effective_value_afday'] = float('nan')
    result.loc[result['_decision'].isin(['remove', 'pending']), 'publishable'] = False
    result.loc[result['_decision'].isin(['retain', 'replace']), 'publishable'] = True
    result['decision'] = result['_decision'].combine_first(result['decision'])
    return result.drop(columns=['_decision', '_replacement'])
