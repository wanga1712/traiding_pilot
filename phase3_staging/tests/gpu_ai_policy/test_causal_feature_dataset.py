import numpy as np
import pandas as pd

from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import (
    hourly_bars, build_market_features, portfolio_feature_row, PORTFOLIO_FEATURES,
)

def synthetic_minutes(hours=120):
    ts=pd.date_range("2020-01-01",periods=hours*60,freq="min",tz="UTC")
    close=100+np.arange(len(ts))*0.001
    d={"open_time":ts,"open":close,"high":close+0.1,"low":close-0.1,"close":close,"volume":np.ones(len(ts)),"futures_open":close,"futures_high":close+0.1,"futures_low":close-0.1,"futures_close":close,"mark_open":close,"mark_high":close+0.1,"mark_low":close-0.1,"mark_close":close}
    return pd.DataFrame(d)

def test_hourly_requires_complete_contiguous_bars():
    m=synthetic_minutes(3).drop(index=range(60,61))
    h=hourly_bars(m)
    assert len(h)==2
    assert h.close_time_utc.iloc[0]==pd.Timestamp("2020-01-01T01:00Z")

def test_market_prefix_invariance_and_future_mutation():
    m=synthetic_minutes(200); h=hourly_bars(m); full=build_market_features(h)
    i=120; t=h.close_time_utc.iloc[i]
    a=build_market_features(h.iloc[:i+1]).iloc[-1]
    mutated=h.copy(); mutated.loc[i+1:,['open','high','low','close','volume']]*=2
    b=build_market_features(mutated).query('decision_at == @t').iloc[0]
    for c in [x for x in full if x not in ('market_row_id','decision_at','available_at')]:
        assert (pd.isna(a[c]) and pd.isna(b[c])) or np.isclose(a[c],b[c],rtol=0,atol=1e-10,equal_nan=True)

def test_portfolio_feature_schema_and_safe_flat_state():
    row={'decision_at':pd.Timestamp('2020-01-01T01:00Z'),'serialized_account_state':'{"spot":{"cash":0,"eth":0,"fees_paid":0},"futures":{"free_collateral":100,"primary":null,"hedge":null,"funding_costs":0},"scalars":{}}','serialized_execution_context':'{"spot_mark":100,"futures_mark":100,"execution_config":{"leverage":10}}'}
    f=portfolio_feature_row(row)
    assert set(f)==set(PORTFOLIO_FEATURES)
    assert f['primary_direction']==0 and f['hedge_present']==0
    assert all(np.isfinite(v) for v in f.values())




def test_state_market_join_uses_only_available_rows_and_marks_gaps():
    from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import causal_state_market_join
    portfolio = pd.DataFrame({
        "state_id": ["s0", "s1", "s2"],
        "decision_at": pd.to_datetime(["2020-01-01T00:30Z", "2020-01-01T03:00Z", "2020-01-01T04:30Z"], utc=True),
        "available_at": pd.to_datetime(["2020-01-01T00:30Z", "2020-01-01T03:00Z", "2020-01-01T04:30Z"], utc=True),
        "portfolio_x": [1.0, 2.0, 3.0],
    })
    market = pd.DataFrame({
        "market_row_id": [0, 1],
        "decision_at": pd.to_datetime(["2020-01-01T00:00Z", "2020-01-01T04:00Z"], utc=True),
        "available_at": pd.to_datetime(["2020-01-01T00:00Z", "2020-01-01T04:00Z"], utc=True),
        "close": [100.0, 400.0],
    })
    joined, forward = causal_state_market_join(portfolio, market, ["close"])
    assert forward == 0
    assert joined.state_id.tolist() == ["s0", "s1", "s2"]
    assert joined.close.iloc[0] == 100.0
    assert joined.market_join_status.tolist() == ["MATCHED", "MARKET_DATA_GAP", "MATCHED"]
    assert pd.isna(joined.close.iloc[1])
    assert joined.close.iloc[2] == 400.0
    available = pd.to_datetime(joined.market_feature_available_at_original, utc=True)
    decisions = pd.to_datetime(joined.decision_at, utc=True)
    mask = available.notna()
    assert (available[mask] <= decisions[mask]).all()


def test_state_market_join_rejects_duplicate_state_feature_keys():
    import pytest
    from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import causal_state_market_join
    portfolio = pd.DataFrame({
        "state_id": ["s", "s"],
        "decision_at": pd.to_datetime(["2020-01-01T00:00Z"] * 2, utc=True),
    })
    market = pd.DataFrame({
        "decision_at": pd.to_datetime(["2020-01-01T00:00Z"], utc=True),
        "available_at": pd.to_datetime(["2020-01-01T00:00Z"], utc=True),
        "close": [1.0],
    })
    with pytest.raises(ValueError, match="duplicate state ids"):
        causal_state_market_join(portfolio, market, ["close"])
