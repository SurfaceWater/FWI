import pandas as pd
from tx_fwi.qaqc.checks import check_numeric_values, check_date_coverage, check_required_fields
from tx_fwi.qaqc.hydrologic import check_hydrologic_rules
from tx_fwi.qaqc.decisions import apply_decisions
from tx_fwi.qaqc.manager import RunManager


def sample():
    return pd.DataFrame([{'date':'2026-01-01', 'id':'001', 'id_type':'watershed',
        'estuary':'A', 'component':'gaged', 'source':'usgs', 'value_afday':-2.,
        'flow_role':'direct', 'count_in_basin_sum':1, 'note':None}])


def test_nullable_note_and_negative():
    df = sample()
    result = check_required_fields(df, required_cols=list(df), nonnull_cols=['id','date'], check_id='required')
    assert result.status == 'PASS'
    numeric, bad = check_numeric_values(df)
    assert numeric.status == 'FAIL' and len(bad) == 1
    flags = check_hydrologic_rules(df)
    assert flags.iloc[0]['rule_id'] == 'HYD_NEGATIVE'


def test_missing_dates():
    result, missing = check_date_coverage(sample(), start='2026-01-01', end='2026-01-02', group_cols=['id'])
    assert result.status == 'FAIL' and len(missing) == 1


def test_decisions():
    df = sample()
    flags = check_hydrologic_rules(df)
    pending = apply_decisions(df, pd.DataFrame(), flags)
    assert not bool(pending.iloc[0]['publishable'])
    decision = df[['date','id','id_type','component','source','flow_role']].copy()
    decision['decision'] = 'retain'
    decision['reviewed_at'] = '2026-01-03'
    decision['decision_version'] = 1
    decision['replacement_value_afday'] = None
    accepted = apply_decisions(df, decision, flags)
    assert bool(accepted.iloc[0]['publishable'])


def test_manager_flags(tmp_path):
    manager = RunManager(log_root=tmp_path, requested_start='2026-01-01', requested_end='2026-01-02')
    path = manager.write_observation_flags(component='gaged', flags=check_hydrologic_rules(sample()))
    assert path and (manager.run_dir / path).exists()
    manager.finalize()
    assert (manager.run_dir / 'run_manifest.json').exists()
