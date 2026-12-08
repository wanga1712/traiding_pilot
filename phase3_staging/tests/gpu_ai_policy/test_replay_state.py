import pandas as pd
import pytest

from crypto_trading_bot.research_v2.gpu_ai_policy.replay_state import (
    assert_development_only, development_filter, deterministic_sample_indices,
)


def test_filter_is_half_open_2020_only():
    f = pd.DataFrame({"time": pd.to_datetime(["2019-12-31T23:00Z", "2020-01-01T00:00Z", "2020-12-31T23:00Z", "2021-01-01T00:00Z"]), "x": range(4)})
    got = development_filter(f)
    assert got.x.tolist() == [1, 2]
    assert_development_only(got.time)


def test_out_of_period_replay_is_rejected():
    with pytest.raises(ValueError, match="outside authorized"):
        assert_development_only(["2021-01-01T00:00Z"])


def test_deterministic_sample_is_outcome_independent_and_bounded():
    assert deterministic_sample_indices(10) == list(range(10))
    a = deterministic_sample_indices(10000)
    assert a == deterministic_sample_indices(10000)
    assert len(a) == 256 and a[0] == 0 and a[-1] == 9999
