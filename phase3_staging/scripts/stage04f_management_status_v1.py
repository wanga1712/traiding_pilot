#!/usr/bin/env python3
import json,glob,os,time
p='/var/lib/stage04f-management/progress.json'
try: d=json.load(open(p))
except Exception as e: d={'status':'NOT_STARTED','error':str(e)}
base='/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints'
files=glob.glob(base+'/*.json'); d['checkpoint_files']=len(files); d['checkpoint_bytes']=sum(os.path.getsize(x.replace('.json','.parquet')) for x in files if os.path.exists(x.replace('.json','.parquet')))
for root in ('/sys/fs/cgroup/system.slice/stage04f-management.service','/sys/fs/cgroup/memory/system.slice/stage04f-management.service'):
 if os.path.isdir(root):
  for n in ('memory.current','memory.usage_in_bytes','cpu.stat','cpuacct.usage'):
   f=root+'/'+n
   if os.path.exists(f):
    try: d['live_'+n]=open(f).read().strip()
    except: pass
print(json.dumps(d,sort_keys=True,indent=2))
