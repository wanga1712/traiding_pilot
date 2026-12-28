#!/usr/bin/env python3
from __future__ import annotations
import gc, hashlib, importlib.util, json, os, pickle, subprocess, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from catboost import CatBoostRegressor, Pool
from sklearn.linear_model import Ridge, SGDClassifier
from sklearn.preprocessing import StandardScaler

PROJECT=Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
SCRIPT=PROJECT/'phase3_staging/scripts/train_stage04f_value_models_v1.py'
RUN=Path('/var/lib/trading-pilot-model-training/artifacts/second_model_experiment_v1')
RUN.mkdir(parents=True,exist_ok=True)
DATA=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
ENTRY_DIR=DATA/'stage04f_full_entry_corrected_v1'
MGMT_DIR=DATA/'stage04f_management_autonomous_full_v1'
ART_OLD=Path('/var/lib/trading-pilot-model-training/artifacts')
LOCK=Path('/run/user/1000/trading-pilot-second-model-experiment.lock')
STOP=RUN/'MANUAL_STOP'
BLOCKED=RUN/'BLOCKED'
PROTOCOL=PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/second_model_experiment_v1/experiment_protocol_v1.json'
REGISTRY=PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/second_model_experiment_v1/feature_registry_v1.json'
FOLDS=[
 ('2020-05-01T00:00:00Z','2020-06-01T00:00:00Z','2020-04-23T00:00:00Z'),
 ('2020-06-01T00:00:00Z','2020-07-01T00:00:00Z','2020-05-24T00:00:00Z')]
CB_A={'task_type':'GPU','devices':'0','iterations':800,'depth':6,'learning_rate':0.03,'l2_leaf_reg':5,'loss_function':'RMSE','random_seed':20261208,'thread_count':2,'verbose':False,'allow_writing_files':False}
CB_C={'task_type':'GPU','devices':'0','iterations':400,'depth':4,'learning_rate':0.03,'l2_leaf_reg':10,'loss_function':'RMSE','random_seed':20261208,'thread_count':2,'verbose':False,'allow_writing_files':False}
CAT_ENTRY=['direction']
CAT_MGMT=['action','protection_status','connectivity_status']
BASE={'Entry':'WAIT','Management':'HOLD'}
GROUP={'Entry':'decision_group_id','Management':'management_state_id'}
TARGET='action_value_bps'

spec=importlib.util.spec_from_file_location('stage04f_v1',SCRIPT)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def write(p,x):
 t=Path(str(p)+'.tmp');t.write_text(json.dumps(x,indent=2,sort_keys=True,default=str)+'\n');os.replace(t,p)
def check():
 if STOP.exists(): raise KeyboardInterrupt('second experiment MANUAL_STOP')
 if BLOCKED.exists(): raise RuntimeError('second experiment BLOCKED')
def weights(d,g):
 n=d.groupby(g,sort=False)[g].transform('size').to_numpy(float)
 w=1/np.maximum(n,1); return w/w.mean()
def add_norm(d,task):
 x=pd.DataFrame(index=d.index)
 for pre in ('','4h_','1d_'):
  def col(n):
   z=pre+n
   if z not in d: raise RuntimeError('normalized feature source missing: '+z)
   return pd.to_numeric(d[z],errors='coerce').to_numpy(float)
  close=col('close'); atr=col('atr_14'); eps=1e-12
  for n in ('return_1','return_6','return_24','rsi_14','realized_vol_24','realized_vol_72'): x[pre+n]=col(n)
  for n,ma in [('close_to_sma_20_minus_1','sma_20'),('close_to_sma_50_minus_1','sma_50'),('close_to_ema_12_minus_1','ema_12'),('close_to_ema_26_minus_1','ema_26')]:
   x[pre+n]=close/np.where(np.abs(col(ma))>eps,col(ma),np.nan)-1
  x[pre+'atr_over_close']=atr/np.where(np.abs(close)>eps,close,np.nan)
  for n,src in [('macd_over_atr','macd'),('macd_signal_over_atr','macd_signal'),('macd_histogram_over_atr','macd_histogram')]:
   x[pre+n]=col(src)/np.where(np.abs(atr)>eps,atr,np.nan)
  vol=col('volume'); vma=col('volume_sma_20')
  x[pre+'log_relative_volume']=np.log1p(np.maximum(vol/np.where(vma>eps,vma,np.nan),0))
 ports=['spot_exposure_fraction','futures_equity_fraction','free_collateral_fraction','used_margin_fraction','primary_notional_fraction','primary_unrealized_pnl_fraction','primary_liquidation_distance','hedge_present','hedge_notional_fraction','hedge_unrealized_pnl_fraction','hedge_liquidation_distance','gross_exposure_fraction','net_exposure_fraction','risk_cycle_drawdown','remaining_risk_budget','fees_paid_fraction','funding_paid_fraction']
 for n in ports:
  if n in d: x[n]=pd.to_numeric(d[n],errors='coerce').to_numpy(float)
 for n in ('primary_direction','hedge_direction'):
  if n in d: x[n]=d[n].astype('string').fillna('__MISSING__').astype(str)
 if 'primary_holding_hours' in d: x['log1p_primary_holding_hours']=np.log1p(np.maximum(pd.to_numeric(d.primary_holding_hours,errors='coerce').to_numpy(float),0))
 if 'hedge_holding_hours' in d: x['log1p_hedge_holding_hours']=np.log1p(np.maximum(pd.to_numeric(d.hedge_holding_hours,errors='coerce').to_numpy(float),0))
 if 'funding_paid_fraction' in d:
  dur=np.maximum(np.maximum(d.get('primary_holding_hours',pd.Series(0,index=d.index)).to_numpy(float),d.get('hedge_holding_hours',pd.Series(0,index=d.index)).to_numpy(float))/24,1/24)
  gross=np.maximum(pd.to_numeric(d.get('gross_exposure_fraction',pd.Series(0,index=d.index)),errors='coerce').fillna(0).to_numpy(float),1e-8)
  x['funding_per_24h_exposure']=pd.to_numeric(d.funding_paid_fraction,errors='coerce').to_numpy(float)/(dur*gross)
 if task=='Entry':
  for n in ('direction','stop_distance_atr','take_profit_r'): x[n]=d[n].astype('string').fillna('__MISSING__').astype(str) if n=='direction' else pd.to_numeric(d[n],errors='coerce')
 else:
  x['action']=d.action.astype('string').fillna('__MISSING__').astype(str)
  for n in ('protection_status','connectivity_status'):
   x[n]=d[n].astype('string').fillna('__MISSING__').astype(str)
  x['distance_to_stop_loss_atr']=pd.to_numeric(d.distance_to_stop_loss_atr,errors='coerce')
  x['distance_to_take_profit_atr']=pd.to_numeric(d.distance_to_take_profit_atr,errors='coerce')
  x['current_unrealized_pnl_fraction']=pd.to_numeric(d.current_unrealized_pnl_fraction,errors='coerce')
  x['current_reward_to_risk_ratio']=pd.to_numeric(d.current_reward_to_risk_ratio,errors='coerce')
  x['log1p_holding_duration']=np.log1p(np.maximum(pd.to_numeric(d.holding_duration,errors='coerce').to_numpy(float),0))
  loss=np.maximum(np.abs(pd.to_numeric(d.initial_planned_loss,errors='coerce').to_numpy(float)),1e-8)
  for name in ('maximum_favorable_excursion_so_far','maximum_adverse_excursion_so_far','profit_giveback_so_far'):
   x[name+'_over_initial_planned_loss']=pd.to_numeric(d[name],errors='coerce').to_numpy(float)/loss
  for name in ('stop_loss_update_count','take_profit_update_count','position_reduction_count'):
   x['log1p_'+name]=np.log1p(np.maximum(pd.to_numeric(d[name],errors='coerce').to_numpy(float),0))
 x=x.replace([np.inf,-np.inf],np.nan)
 cats=(['direction','primary_direction','hedge_direction'] if task=='Entry'
       else ['action','protection_status','connectivity_status','primary_direction','hedge_direction'])
 cats=[c for c in cats if c in x.columns]
 for c in cats:x[c]=x[c].astype(object)
 return x,cats
def dense_pair(train_x,val_x,cats):
 a=train_x.copy();b=val_x.copy()
 for c in cats:
  a[c]=a[c].astype('string').fillna('__MISSING__').astype(str);b[c]=b[c].astype('string').fillna('__MISSING__').astype(str)
 a=pd.get_dummies(a,columns=cats,dtype=np.float32);b=pd.get_dummies(b,columns=cats,dtype=np.float32)
 b=b.reindex(columns=a.columns,fill_value=0)
 med=a.median(axis=0,numeric_only=True).fillna(0)
 a=a.fillna(med).fillna(0);b=b.fillna(med).fillna(0)
 scaler=StandardScaler(); xa=scaler.fit_transform(a.to_numpy(np.float32)).astype(np.float32); xb=scaler.transform(b.to_numpy(np.float32)).astype(np.float32)
 return xa,xb,scaler,list(a.columns)
def fold_rows(d,parent,g):
 start,end,cut=FOLDS[g]
 start=pd.Timestamp(start);end=pd.Timestamp(end);cut=pd.Timestamp(cut)
 rr=d.groupby(parent).decision_at.agg(['min','max'])
 trp=set(rr.index[rr['max']<cut]);vap=set(rr.index[(rr['min']>=start)&(rr['max']<end)])
 ts=d.groupby('decision_at')[parent].agg(lambda z:set(z))
 trts=set(ts.index[ts.map(lambda z:z<=trp)])
 vats=set(ts.index[(ts.index>=start)&(ts.index<end)&ts.map(lambda z:z<=vap)])
 tr=d[d.decision_at.isin(trts)].copy();va=d[d.decision_at.isin(vats)].copy()
 if not len(tr) or not len(va): raise RuntimeError('empty atomic temporal fold '+str(g))
 if set(tr[parent])&set(va[parent]): raise RuntimeError('parent crossed fold')
 if set(tr.decision_at)&set(va.decision_at): raise RuntimeError('timestamp crossed fold')
 return tr,va
def old_pool(x,y,features,cats):
 z=x[features].copy()
 for c in cats:z[c]=z[c].astype('string').fillna('__MISSING__').astype(str)
 return Pool(z,label=y,cat_features=cats,feature_names=features)
def fit_cat(d,features,cats,params,group,X=None):
 model=CatBoostRegressor(**params)
 if X is None:
  pool=old_pool(d,d[TARGET].to_numpy(np.float32),features,cats)
 else:
  z=X[features].copy()
  for c in cats:z[c]=z[c].astype('string').fillna('__MISSING__').astype(str)
  pool=Pool(z,label=d[TARGET].to_numpy(np.float32),weight=weights(d,group),cat_features=cats,feature_names=features)
 if X is None:pool.set_weight(weights(d,group))
 model.fit(pool)
 return model
def baseline_mean(train,val,task):
 key=['direction','stop_distance_atr','take_profit_r'] if task=='Entry' else ['action']
 base=BASE[task]; active_train=train[train.action.ne(base)]
 # Equalize state contribution before averaging identical semantic actions.
 state=GROUP[task]
 per_state=active_train.groupby([state]+key,dropna=False,sort=False)[TARGET].mean().reset_index()
 means=per_state.groupby(key,dropna=False,sort=False)[TARGET].mean()
 idx=pd.MultiIndex.from_frame(val[key]) if len(key)>1 else pd.Index(val[key[0]])
 pred=means.reindex(idx).fillna(0).to_numpy(dtype=float,copy=True)
 is_active=val.action.ne(base).to_numpy()
 pred[~is_active]=0
 unknown=int((is_active & ~idx.isin(means.index)).sum())
 return pred,unknown
def anchored(d,pred,task):
 p=np.asarray(pred,float).copy();p[d.action.eq(BASE[task]).to_numpy()]=0
 return p
def calibrate(oof,task):
 z=oof[oof.action.ne(BASE[task])].copy()
 group=GROUP[task]
 if group not in z and 'state' in z:z[group]=z.state
 w=weights(z,group);x=z.raw.to_numpy(float);y=z[TARGET].to_numpy(float)
 a=np.column_stack([x,np.ones(len(x))]); aw=a*np.sqrt(w[:,None]);yw=y*np.sqrt(w)
 slope,inter=np.linalg.lstsq(aw,yw,rcond=None)[0]
 if slope<0:slope=0.0
 return {'slope':float(slope),'intercept':float(inter),'rows':int(len(z)),'training_only':True}
def apply_cal(d,p,c,task):
 x=np.asarray(p,float)*c['slope']+c['intercept'];x[d.action.eq(BASE[task]).to_numpy()]=0
 return x
def select(d,p,task,gate=None,threshold=0.0,require_positive=True):
 group=GROUP[task];base=BASE[task];w=d[[group,'action',TARGET]].copy();w['p']=np.asarray(p,float);w['i']=np.arange(len(w))
 out=[]
 for _,z in w.groupby(group,sort=False):
  b=z[z.action.eq(base)]
  if len(b)!=1:raise RuntimeError('baseline row missing or duplicated')
  a=z[z.action.ne(base)&(z.p.gt(0) if require_positive else np.ones(len(z),dtype=bool))]
  if gate is not None:
   a=a[np.asarray(gate)[a.i.to_numpy()]>=threshold]
  if len(a):out.append(a.sort_values(['p','i'],ascending=[False,True]).iloc[0].i)
  else:out.append(b.iloc[0].i)
 return np.asarray(out,int)
def metrics(d,p,task,gate=None,threshold=0.0,require_positive=True):
 group=GROUP[task];y=d[TARGET].to_numpy(float);err=np.asarray(p)-y
 chosen=select(d,p,task,gate,threshold,require_positive=require_positive);s=d.iloc[chosen]
 oracle=d.groupby(group,sort=False)[TARGET].max()
 chosen_y=s.set_index(group)[TARGET].reindex(oracle.index)
 active=s.action.ne(BASE[task])
 liqcol='liquidation' if task=='Entry' else 'liquidated'
 return {'mae':float(np.mean(np.abs(err))),'rmse':float(np.sqrt(np.mean(err*err))),'same_state_ranking_accuracy':old.ranking_accuracy(d,group,p,y),'top_action_realized_utility_bps':float(chosen_y.mean()),'oracle_regret_bps':float((oracle-chosen_y).mean()),'intervention_rate':float(active.mean()),'abstention_rate':float(1-active.mean()),'liquidation_rate':float(s.loc[active,liqcol].astype(bool).mean()) if active.any() else 0.0,'partial_rate':float(s.loc[active,'execution_status'].eq('PARTIALLY_EXECUTED').mean()) if active.any() else 0.0,'rejection_rate':float(s.loc[active,'execution_status'].eq('REJECTED').mean()) if active.any() else 0.0,'selected_action_counts':{str(k):int(v) for k,v in s.action.value_counts().to_dict().items()},'selected_state_count':int(len(s))}
def positive_gate_fit(x,y,w):
 m=SGDClassifier(loss='log_loss',penalty='l2',alpha=1e-4,max_iter=1000,tol=1e-4,random_state=20261208)
 m.fit(x,(y>0).astype(np.int8),sample_weight=w);return m
def pair_rank_fit(x,df,group):
 model=SGDClassifier(loss='log_loss',penalty='l2',alpha=1e-4,fit_intercept=False,max_iter=1,tol=None,random_state=20261208)
 y=df[TARGET].to_numpy(float);g=df[group].to_numpy()
 by=df.groupby(group,sort=False).indices
 rng=np.random.default_rng(20261208)
 first=True
 for epoch in range(10):
  keys=np.array(list(by),dtype=object);rng.shuffle(keys)
  bx=[];byy=[];bw=[];n=0
  for key in keys:
   ids=np.asarray(by[key],int); a,b=np.triu_indices(len(ids),1);diff=y[ids[a]]-y[ids[b]];ok=diff!=0
   if not ok.any():continue
   ids1=ids[a[ok]];ids2=ids[b[ok]];pairs=len(ids1)
   bx.extend(x[ids1]-x[ids2]);byy.extend((y[ids1]>y[ids2]).astype(np.int8));bw.extend([1.0/pairs]*pairs);n+=pairs
   if n>=10000:
    xx=np.asarray(bx,np.float32);yy=np.asarray(byy,np.int8);ww=np.asarray(bw,np.float32)
    if first:model.partial_fit(xx,yy,classes=np.array([0,1]),sample_weight=ww);first=False
    else:model.partial_fit(xx,yy,sample_weight=ww)
    bx=[];byy=[];bw=[];n=0
  if bx:
   xx=np.asarray(bx,np.float32);yy=np.asarray(byy,np.int8);ww=np.asarray(bw,np.float32)
   if first:model.partial_fit(xx,yy,classes=np.array([0,1]),sample_weight=ww);first=False
   else:model.partial_fit(xx,yy,sample_weight=ww)
  print('rank epoch',epoch+1,flush=True)
 return model
def d_gate_threshold(oof,task):
 group=GROUP[task];base=BASE[task];best=(float('-inf'),1.0)
 # OOF rows store the state identifier under the compact state field.
 oof=oof.rename(columns={'state':group})
 prob=oof.gate.to_numpy(float)
 qs=np.unique(np.quantile(prob,np.linspace(0,1,101)))
 for th in qs:
  p=oof['raw'].to_numpy(float);chosen=select(oof,p,task,gate=prob,threshold=float(th),require_positive=False)
  val=float(oof.iloc[chosen][TARGET].mean())
  if val>best[0]+1e-12 or (abs(val-best[0])<=1e-12 and th>best[1]):best=(val,float(th))
 return {'threshold':best[1],'oof_utility_bps':best[0],'training_only':True}
def distribution_shift(d,newx,task):
 train=d.split.eq('TRAIN').to_numpy();dev=d.split.eq('DEVELOPMENT_VALIDATION').to_numpy()
 raw=[c for c in d.columns if c not in {'action_value_bps'} and (any(k in c.lower() for k in ('close','open','high','low','price','volume','funding')))]
 derived=[c for c in newx.columns if any(k in c.lower() for k in ('atr_over_close','close_to_','relative_volume','funding'))]
 result={}
 for c,src in [(c,d[c]) for c in raw]+[(c,newx[c]) for c in derived]:
  try:
   a=pd.to_numeric(src.iloc[np.flatnonzero(train)],errors='coerce').replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float)
   b=pd.to_numeric(src.iloc[np.flatnonzero(dev)],errors='coerce').replace([np.inf,-np.inf],np.nan).dropna().to_numpy(float)
  except Exception:continue
  if not len(a) or not len(b):continue
  pooled=np.sqrt((np.var(a)+np.var(b))/2)
  result[c]={'train_n':len(a),'dev_n':len(b),'train_median':float(np.median(a)),'dev_median':float(np.median(b)),'train_p05_p95':[float(x) for x in np.quantile(a,[.05,.95])],'dev_p05_p95':[float(x) for x in np.quantile(b,[.05,.95])],'standardized_mean_difference':float((np.mean(b)-np.mean(a))/pooled) if pooled>0 else None}
 return result
def train_task(task,d,oldfeatures,oldcats):
 group=GROUP[task];parent='cycle_id' if task=='Entry' else 'parent_state_id';d=d.copy();d['decision_at']=pd.to_datetime(d.decision_at,utc=True)
 if task=='Entry':d['action']=d.direction.astype(str)
 counts=d.groupby(group).action.apply(lambda z:int(z.eq(BASE[task]).sum()))
 if not counts.eq(1).all():raise RuntimeError(f'{task} requires exactly one baseline row per state')
 train=d[d.split.eq('TRAIN')].copy().reset_index(drop=True);dev=d[d.split.eq('DEVELOPMENT_VALIDATION')].copy().reset_index(drop=True)
 newx,newcats=add_norm(d,task);newx.index=d.index;trainx=newx.loc[train.index] if False else newx.loc[train.index]
 # d is reset only after train/dev extracts, so rebuild consistent positional features.
 train_indices=d.index[d.split.eq('TRAIN')];dev_indices=d.index[d.split.eq('DEVELOPMENT_VALIDATION')]
 trainx=newx.iloc[train_indices].reset_index(drop=True);devx=newx.iloc[dev_indices].reset_index(drop=True)
 train=train.reset_index(drop=True);dev=dev.reset_index(drop=True)
 # Corrected action-mean baseline; no validation feedback enters construction.
 meanpred,unknown=baseline_mean(train,dev,task)
 shift=distribution_shift(d,newx,task)
 fold_results={'A':[],'B':[],'C':[],'D':[]}
 for fi in range(2):
  check();tr,va=fold_rows(train,parent,fi);tr=tr.reset_index(drop=True);va=va.reset_index(drop=True)
  trpos=train.index[train.decision_at.isin(tr.decision_at.unique())].to_numpy();vapos=train.index[train.decision_at.isin(va.decision_at.unique())].to_numpy()
  # Timestamp selection is atomic and both sets contain all actions for included states.
  tx=trainx.iloc[trpos].reset_index(drop=True);vx=trainx.iloc[vapos].reset_index(drop=True)
  for label,features,cats,params in [('A',oldfeatures,oldcats,CB_A),('C',list(newx.columns),newcats,CB_C)]:
   m=fit_cat(tr,features,cats,params,group,X=tx if label=='C' else None)
   if label=='A': raw=m.predict(Pool(va[features].assign(**{c:va[c].astype('string').fillna('__MISSING__').astype(str) for c in cats}),cat_features=cats,feature_names=features))
   else: raw=m.predict(Pool(vx,cat_features=cats,feature_names=list(newx.columns)))
   fold_results[label].append(pd.DataFrame({'state':va[group].to_numpy(),'action':va.action.to_numpy(),TARGET:va[TARGET].to_numpy(float),'raw':raw}))
   del m;gc.collect()
  xa,xv,scaler,cols=dense_pair(tx,vx,newcats)
  mb=Ridge(alpha=10.0);mb.fit(xa,tr[TARGET].to_numpy(float),sample_weight=weights(tr,group))
  fold_results['B'].append(pd.DataFrame({'state':va[group].to_numpy(),'action':va.action.to_numpy(),TARGET:va[TARGET].to_numpy(float),'raw':mb.predict(xv)}))
  del mb
  mdm=pair_rank_fit(xa,tr,group);gate=positive_gate_fit(xa,tr[TARGET].to_numpy(float),weights(tr,group))
  fold_results['D'].append(pd.DataFrame({'state':va[group].to_numpy(),'action':va.action.to_numpy(),TARGET:va[TARGET].to_numpy(float),'raw':np.asarray(xv@mdm.coef_.ravel()),'gate':gate.predict_proba(xv)[:,1]}))
  del mdm,gate,xa,xv,scaler;gc.collect()
  print(task,'fold',fi+1,'train states',tr[group].nunique(),'val states',va[group].nunique(),flush=True)
 oof={k:pd.concat(v,ignore_index=True) for k,v in fold_results.items()}
 cals={k:calibrate(v,task) for k,v in oof.items() if k!='D'}
 threshold=d_gate_threshold(oof['D'],task)
 # Fit final B/C/D only after the fixed fold definitions; development remains unopened by fitting.
 Xtrain=newx.iloc[train_indices].reset_index(drop=True);Xdev=newx.iloc[dev_indices].reset_index(drop=True)
 xa,xv,scaler,cols=dense_pair(Xtrain,Xdev,newcats)
 b=Ridge(alpha=10.0);b.fit(xa,train[TARGET].to_numpy(float),sample_weight=weights(train,group));braw=b.predict(xv)
 c=fit_cat(train,list(newx.columns),newcats,CB_C,group,X=Xtrain);craw=c.predict(Pool(Xdev,cat_features=newcats,feature_names=list(newx.columns)))
 rank=pair_rank_fit(xa,train,group);gate=positive_gate_fit(xa,train[TARGET].to_numpy(float),weights(train,group));draw=np.asarray(xv@rank.coef_.ravel());dprob=gate.predict_proba(xv)[:,1]
 # A is the immutable first model, reused without retraining for development evaluation.
 orig=CatBoostRegressor();orig.load_model(str(ART_OLD/(task.lower()+'_catboost_v1.cbm')))
 Xold=dev[oldfeatures].copy()
 for ccat in oldcats:Xold[ccat]=Xold[ccat].astype('string').fillna('__MISSING__').astype(str)
 araw=orig.predict(Pool(Xold,cat_features=oldcats,feature_names=oldfeatures))
 predictions={'A':apply_cal(dev,araw,cals['A'],task),'B':apply_cal(dev,braw,cals['B'],task),'C':apply_cal(dev,craw,cals['C'],task),'D':draw}
 gates={'D':dprob}
 results={}
 for k,p in predictions.items():
  results[k]=metrics(dev,p,task,gate=gates.get(k),threshold=threshold['threshold'] if k=='D' else 0,require_positive=(k!='D'))
 if 'D' in results:
  # Pairwise scores have rank meaning only; do not report them as bps-valued forecasts.
  results['D']['mae']=None;results['D']['rmse']=None;results['D']['calibration']='rank-only; no utility calibration'
 results['semantic_train_action_mean']=metrics(dev,meanpred,task)
 results['deterministic_wait_hold']=metrics(dev,np.zeros(len(dev)),task)
 results['unknown_action_mean_fallback_count']=unknown
 results['calibration']=cals;results['D_gate_threshold']=threshold
 results['training_fold_oof']={k:{'rows':int(len(v)),'states':int(v.state.nunique())} for k,v in oof.items()}
 results['feature_counts']={'original':len(oldfeatures),'normalized':len(newx.columns)}
 results['train_to_development_distribution_shift']=shift
 # Save models and hashes; A remains at the original immutable path.
 for name,obj in [('B',b),('D_ranker',rank),('D_gate',gate),('D_scaler',scaler)]:
  with open(RUN/f'{task.lower()}_{name}.pkl','wb') as f:pickle.dump(obj,f)
 c.save_model(str(RUN/f'{task.lower()}_C_catboost.cbm'))
 manifest={'task':task,'dataset_sha256':old.input_manifest()['files']['management_outcomes']['sha256'] if task=='Management' else old.input_manifest()['files']['entry_outcomes']['sha256'],'original_model_sha256':sha(ART_OLD/(task.lower()+'_catboost_v1.cbm')),'model_sha256':{p.name:sha(p) for p in RUN.glob(task.lower()+'_*.pkl')}|{(RUN/f'{task.lower()}_C_catboost.cbm').name:sha(RUN/f'{task.lower()}_C_catboost.cbm')},'results':results,'parameters':{'A':CB_A,'B':{'Ridge_alpha':10.0},'C':CB_C,'D':{'ranker':'SGD logistic pairwise','alpha':1e-4,'epochs':10,'gate':'SGD logistic alpha=1e-4'}},'normalized_feature_columns':list(newx.columns),'folds':[{'train_state_count':int(fold_rows(train,parent,i)[0][group].nunique()),'validation_state_count':int(fold_rows(train,parent,i)[1][group].nunique())} for i in range(2)]}
 write(RUN/f'{task.lower()}_results_v1.json',manifest)
 return manifest,dev,predictions,{'D':dprob},threshold,meanpred
def uncertainty(d,task,prediction,gate=None,threshold=0.0,require_positive=True,baseline_prediction=None):
 group=GROUP[task];parent='cycle_id' if task=='Entry' else 'parent_state_id'
 chosen=select(d,prediction,task,require_positive=True);x=d.iloc[chosen][[group,parent,'decision_at',TARGET]].copy()
 rng=np.random.default_rng(20261208);out={'point':float(x[TARGET].mean()),'parent_cluster_95ci':None,'seven_day_block_95ci':None}
 def boot(labels,key):
  keys=pd.unique(labels);vals=[]
  if len(keys)<2:return None
  groups={k:x.loc[labels==k,TARGET].to_numpy(float) for k in keys}
  for _ in range(2000):
   draw=rng.choice(keys,size=len(keys),replace=True);vals.append(np.concatenate([groups[k] for k in draw]).mean())
  return [float(v) for v in np.quantile(vals,[.025,.975])]
 out['parent_cluster_95ci']=boot(x[parent].to_numpy(),'parent')
 weeks=pd.to_datetime(x.decision_at,utc=True).dt.floor('7D').astype(str).to_numpy()
 out['seven_day_block_95ci']=boot(weeks,'week')
 if baseline_prediction is not None:
  base_i=select(d,baseline_prediction,task)
  base=d.iloc[base_i].set_index(group)[TARGET].reindex(x[group]).to_numpy(float)
  diff=x[TARGET].to_numpy(float)-base
  def boot_diff(labels):
   keys=pd.unique(labels);vals=[]
   if len(keys)<2:return None
   groups={k:diff[labels==k] for k in keys}
   for _ in range(2000):
    draw=rng.choice(keys,size=len(keys),replace=True);vals.append(np.concatenate([groups[k] for k in draw]).mean())
   return [float(v) for v in np.quantile(vals,[.025,.975])]
  out['paired_vs_semantic_train_action_mean']={'point':float(diff.mean()),'parent_cluster_95ci':boot_diff(x[parent].to_numpy()),'seven_day_block_95ci':boot_diff(weeks)}
 return out
def main():
 check()
 f=open(LOCK,'w');import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 protocol=json.loads(PROTOCOL.read_text());registry=json.loads(REGISTRY.read_text())
 im=old.input_manifest();write(RUN/'input_manifest_v1.json',im)
 if old.sha256(ART_OLD/'entry_catboost_v1.cbm')!='6c7d2047134a150d562f5b682ad337784fdbf0d47103abca96955ec9c8b6c445':raise RuntimeError('Entry original model SHA mismatch')
 if old.sha256(ART_OLD/'management_catboost_v1.cbm')!='9cdf95ae0a7de4ffb3ee456bf469ccb6cb8cf728b484831cc46bc247e0324eed':raise RuntimeError('Management original model SHA mismatch')
 if '--preflight' in sys.argv:
  e,_,_=old.load_entry();e['action']=e.direction.astype(str)
  states=pq.read_table(ENTRY_DIR/'entry_states_v3.parquet',columns=['decision_group_id','cycle_id']).to_pandas();e=e.merge(states,on='decision_group_id',validate='many_to_one')
  m,_,_=old.load_management();m['decision_at']=pd.to_datetime(m.decision_at,utc=True)
  if not e.groupby('decision_group_id').action.apply(lambda z:int(z.eq('WAIT').sum())).eq(1).all():raise RuntimeError('Entry baseline row contract mismatch')
  if not m.groupby('management_state_id').action.apply(lambda z:int(z.eq('HOLD').sum())).eq(1).all():raise RuntimeError('Management baseline row contract mismatch')
  out={'entry_rows':len(e),'entry_states':e.decision_group_id.nunique(),'entry_train_baseline':baseline_mean(e[e.split.eq('TRAIN')],e[e.split.eq('DEVELOPMENT_VALIDATION')],'Entry')[1],
       'entry_folds':[{'train_states':int(fold_rows(e[e.split.eq('TRAIN')],'cycle_id',i)[0].decision_group_id.nunique()),'validation_states':int(fold_rows(e[e.split.eq('TRAIN')],'cycle_id',i)[1].decision_group_id.nunique())} for i in range(2)],
       'management_rows':len(m),'management_states':m.management_state_id.nunique(),
       'management_folds':[{'train_states':int(fold_rows(m[m.split.eq('TRAIN')],'parent_state_id',i)[0].management_state_id.nunique()),'validation_states':int(fold_rows(m[m.split.eq('TRAIN')],'parent_state_id',i)[1].management_state_id.nunique())} for i in range(2)]}
  print(json.dumps(out,indent=2),flush=True);return
 allout={}
 for task in ('Entry','Management'):
  check()
  d,features,cats=(old.load_entry() if task=='Entry' else old.load_management())
  if task=='Entry':
   states=pq.read_table(ENTRY_DIR/'entry_states_v3.parquet',columns=['decision_group_id','cycle_id']).to_pandas()
   d=d.merge(states,on='decision_group_id',validate='many_to_one')
  manifest,dev,pred,gates,threshold,meanpred=train_task(task,d,features,cats)
  for name,p in pred.items():
   allout.setdefault(name,{})[task]=uncertainty(dev,task,p,gate=gates.get(name),threshold=threshold['threshold'] if name=='D' else 0,require_positive=(name!='D'),baseline_prediction=meanpred)
  write(RUN/f'{task.lower()}_results_v1.json',manifest)
  del d,dev,manifest;gc.collect()
 summary={'status':'COMPLETE','completed_at':pd.Timestamp.utcnow().isoformat(),'protocol_sha256':sha(PROTOCOL),'feature_registry_sha256':sha(REGISTRY),'reference_commit':'242abcd9334031712d188f865cd355a572d7001d','dataset_inputs':im,'development_validation_uncertainty':allout,'notes':['DEVELOPMENT_VALIDATION is previously viewed development evidence, not OOS','No dataset outcomes were regenerated','No policy simulation was run']}
 gpu=subprocess.run(['nvidia-smi','--query-gpu=memory.used','--format=csv,noheader,nounits'],capture_output=True,text=True).stdout.strip()
 summary['gpu_memory_at_completion_mib']=gpu
 summary['peak_rss_kib']=int(__import__('resource').getrusage(__import__('resource').RUSAGE_SELF).ru_maxrss)
 write(RUN/'experiment_summary_v1.json',summary)
 print(json.dumps({'status':'COMPLETE','artifact_dir':str(RUN),'peak_rss_kib':summary['peak_rss_kib']},indent=2),flush=True)
if __name__=='__main__':main()
