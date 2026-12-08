from crypto_trading_bot.research_v2.gpu_ai_policy.action_feasibility import enumerate_action_feasibility
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount

def test_flat_action_space():
    a=PolicyAccount(.60,"HOLD")
    e={"futures_open":100.0,"spot_open":100.0,"volume":100000.0}
    rows=enumerate_action_feasibility(a,{},e)
    assert [r["action"] for r in rows]==["SKIP","OPEN_LONG","OPEN_SHORT"]
    assert rows[0]["feasible_at_decision"]

def test_mandatory_exit_vetoes_new_risk():
    a=PolicyAccount(.60,"HOLD")
    rows=enumerate_action_feasibility(a,{"mandatory_risk_exit":"RISK_DRAWDOWN_LIMIT"},{"futures_open":100.,"spot_open":100.,"volume":100000.})
    assert all(not x["feasible_at_decision"] for x in rows if x["action"]!="SKIP")
