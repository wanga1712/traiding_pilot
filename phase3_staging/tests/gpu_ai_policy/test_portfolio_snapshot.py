import pandas as pd
import pytest
from crypto_trading_bot.research_v2.capital_growth.accounting import Position
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state, clone_execution_state, deserialize_execution_state, execution_state_sha256, field_coverage, restore_execution_state, serialize_execution_state, validate_execution_state

def make_account(): return PolicyAccount(0.4, "HOLD")
def test_flat_capture_json_restore_is_canonical_and_does_not_reset_capital():
 a=make_account(); a.spot.cash=37.25; a.futures.free_collateral=61.5; a.cycle_id=9
 snap=capture_execution_state(a,{"pending_action":"OPEN_LONG","pending_decision_at":pd.Timestamp("2020-02-01T00:00Z"),"market_cursor":12}); raw=serialize_execution_state(snap); b,ctx=restore_execution_state(deserialize_execution_state(raw))
 assert b.spot.cash==37.25 and b.futures.free_collateral==61.5 and b.equity(1000)==pytest.approx(a.equity(1000),abs=1e-8) and b.cycle_id==9
 assert ctx["pending_decision_at"]==pd.Timestamp("2020-02-01T00:00Z") and serialize_execution_state(snap)==raw and execution_state_sha256(snap)==execution_state_sha256(deserialize_execution_state(raw))
def test_position_and_nested_metadata_roundtrip_and_clone_isolation():
 a=make_account(); a.futures.primary=Position("PRIMARY",1,pd.Timestamp("2020-03-01T00:00Z"),.2,20,1000,metadata={"tags":["x"],"nested":{"v":1}}); a.futures.hedge=Position("HEDGE",-1,pd.Timestamp("2020-03-02T00:00Z"),.1,10,1010)
 snap=capture_execution_state(a,{"controller_state":{"sequence":[1,2]}}); left,lc=clone_execution_state(snap); right,rc=clone_execution_state(snap); left.futures.primary.quantity*=.5; left.futures.primary.metadata["nested"]["v"]=99; lc["controller_state"]["sequence"].append(3)
 assert right.futures.primary.quantity==.2 and right.futures.primary.metadata["nested"]["v"]==1 and rc["controller_state"]["sequence"]==[1,2] and snap["account_state"]["futures"]["primary"]["metadata"]["nested"]["v"]==1
def test_journals_are_offsets_and_require_matching_external_prefix():
 a=make_account(); a.trades.append({"n":1}); snap=capture_execution_state(a)
 with pytest.raises(ValueError,match="journal prefix required"): restore_execution_state(snap)
 b,_=restore_execution_state(snap,journal_prefixes={"trades":[{"n":1}]}); assert b.trades==[{"n":1}]
def test_unknown_account_field_fails_coverage_gate(monkeypatch):
 import types
 import crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot as module
 a=make_account(); real_fields=module.fields
 def altered_fields(cls):
  found=real_fields(cls); return (*found,types.SimpleNamespace(name="future_mutable")) if cls is PolicyAccount else found
 monkeypatch.setattr(module,"fields",altered_fields)
 with pytest.raises(ValueError,match="field coverage changed"): capture_execution_state(a)
def test_snapshot_schema_rejects_unknown_field():
 snap=capture_execution_state(make_account()); snap["future_target"]=1
 with pytest.raises(ValueError,match="snapshot schema mismatch"): validate_execution_state(snap)
def test_field_inventory_classifies_dataclass_fields():
 cov=field_coverage(); assert {r["classification"] for rows in cov.values() for r in rows}<={"SERIALIZED","OUTPUT_ONLY"}; assert "risk_cycle_started_at" in {r["field"] for r in cov["PolicyAccount"]}

def test_direct_account_and_restored_account_continue_identically():
 a=make_account(); snap=capture_execution_state(a); b,ctx=restore_execution_state(deserialize_execution_state(serialize_execution_state(snap)))
 t=pd.Timestamp("2020-04-01T12:00:00Z")
 kwargs={"time":t,"mark":2000.0,"volume":10000.0,"spot_mark":2000.0,"execution_reason":"parity-test"}
 ra=a.execute("OPEN_LONG",**kwargs); rb=b.execute("OPEN_LONG",**kwargs)
 assert ra==rb
 assert a.futures.primary.quantity==pytest.approx(b.futures.primary.quantity,abs=1e-12)
 assert a.futures.free_collateral==pytest.approx(b.futures.free_collateral,abs=1e-8)
 assert a.order_trace==b.order_trace and a.trades==b.trades
