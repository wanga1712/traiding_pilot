from types import SimpleNamespace
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence


def test_negative_control_detects_duplicate_protective_execution():
    sim = SimpleNamespace(events=[
        {"event": "PROTECTIVE_ORDER_FILLED", "order_id": "sl-1"},
        {"event": "PROTECTIVE_ORDER_FILLED", "order_id": "sl-1"},
    ], account=SimpleNamespace(trades=[]), unprotected_exposure_seconds=0)
    assert measure_safety_evidence(sim)["duplicate_execution_count"] == 1


def test_unmeasurable_safety_is_not_reported_as_zero():
    sim = SimpleNamespace(events=[], account=SimpleNamespace(trades=[]), unprotected_exposure_seconds=0)
    result = measure_safety_evidence(sim)
    assert result["protective_overexecution_count"] == "NOT_EVALUATED"
    assert result["external_recapitalization_count"] == "NOT_EVALUATED"
    assert result["invalid_risk_increase_count"] == "NOT_EVALUATED"


def test_negative_control_detects_failed_replacement():
    sim = SimpleNamespace(events=[{"event": "PROTECTIVE_REPLACEMENT_REJECTED"}], account=SimpleNamespace(trades=[]), unprotected_exposure_seconds=0)
    assert measure_safety_evidence(sim)["failed_replacement_count"] == 1


def test_negative_control_detects_position_reversal():
    sim = SimpleNamespace(events=[], account=SimpleNamespace(trades=[{"reason": "POSITION_REVERSAL"}]), unprotected_exposure_seconds=0)
    assert measure_safety_evidence(sim)["position_reversal_count"] == 1


def test_negative_control_measures_protection_gap():
    sim = SimpleNamespace(events=[], account=SimpleNamespace(trades=[]), unprotected_exposure_seconds=37.5)
    assert measure_safety_evidence(sim)["protection_gap_seconds"] == 37.5
