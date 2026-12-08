from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crypto_trading_bot.research_v2.gpu_ai_policy.feature_causality import (
    aggregate_closed_bars, build_registry, calculate_causal_features,
    select_model_features, verified_allowlist,
)


def bars(n=220):
    t = pd.date_range("2020-01-01", periods=n, freq="h", tz="UTC")
    close = 100 + np.arange(n) * 0.03 + np.sin(np.arange(n) / 5)
    return pd.DataFrame({"close_time_utc": t, "open": close-.1, "high": close+.5, "low": close-.5, "close": close, "volume": 10+np.arange(n)%7})


def test_prefix_and_future_mutation_invariance():
    x = bars()
    t = x.close_time_utc.iloc[150]
    a = calculate_causal_features(x.loc[:150], decision_at=t).iloc[-1]
    b = calculate_causal_features(x, decision_at=t).iloc[-1]
    mutated = x.copy()
    mutated.loc[151:, ["open", "high", "low", "close", "volume"]] *= 19
    c = calculate_causal_features(mutated, decision_at=t).iloc[-1]
    pd.testing.assert_series_equal(a, b)
    pd.testing.assert_series_equal(a, c)


def test_higher_timeframe_emits_only_closed_complete_candles():
    x = bars(60)
    t = x.close_time_utc.iloc[9]  # 10 hourly closes; two complete 4H candles.
    result = aggregate_closed_bars(x, "4H", decision_at=t)
    assert result.close_time_utc.tolist() == [x.close_time_utc.iloc[4], x.close_time_utc.iloc[8]]
    assert result.iloc[-1].close == x.iloc[8].close


def test_gaps_and_insufficient_warmup_do_not_fill_future():
    x = bars(100).drop(index=[30, 31]).reset_index(drop=True)
    short = calculate_causal_features(x.iloc[:10])
    assert short.sma_20.isna().all()
    assert short.atr_14.isna().all()
    t = x.close_time_utc.iloc[40]
    feat = calculate_causal_features(x, decision_at=t)
    assert feat.available_at.max() <= t
    # Missing bars remain missing rather than being forward-filled into a fabricated candle.
    assert len(feat) == 41


def test_strict_registry_and_forward_semantics():
    names = ["close", "mfe_24h", "future_liquidation", "oracle_action", "mystery_indicator"]
    reg = build_registry(names)
    reg.loc[reg.feature_id.eq("close"), "verdict"] = "VERIFIED_CAUSAL"
    allowed = verified_allowlist(reg)
    assert allowed == ["close"]
    assert reg.loc[reg.feature_id.eq("mfe_24h"), "verdict"].item() == "EXCLUDED_FORWARD_MEASUREMENT"
    assert reg.loc[reg.feature_id.eq("mystery_indicator"), "verdict"].item() == "EXCLUDED_UNVERIFIED"
    with pytest.raises(ValueError, match="INTERSECT_TARGETS"):
        select_model_features(pd.DataFrame({"close": [1.]}), ["close"], ["close"])
    with pytest.raises(ValueError, match="forbidden"):
        select_model_features(pd.DataFrame({"future_return": [1.]}), ["future_return"])


def test_indicator_values_match_closed_prefix_at_boundary():
    x = bars()
    for i in (49, 71, 95, 119):
        t = x.close_time_utc.iloc[i]
        short = calculate_causal_features(x.iloc[:i+1]).iloc[-1]
        full = calculate_causal_features(x).loc[x.close_time_utc.eq(t)].iloc[-1]
        pd.testing.assert_series_equal(short, full)
