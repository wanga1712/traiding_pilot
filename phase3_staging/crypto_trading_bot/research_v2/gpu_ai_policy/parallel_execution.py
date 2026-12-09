"""Deterministic, resumable parent-checkpointed process execution."""
from __future__ import annotations
import hashlib, json, os
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

SUPPORTED_WORKERS = (1, 2, 4, 6)

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)

def _job_key(job):
    missing = {"state_id", "action", "horizon"} - set(job)
    if missing:
        raise ValueError(f"job missing deterministic key fields: {sorted(missing)}")
    return (str(job["state_id"]), str(job["action"]), int(job["horizon"]))

def run_jobs(jobs, worker, *, workers=1, checkpoint_path, input_hash, max_new_jobs=None, progress_path=None):
    """Run unique jobs, checkpoint only in parent, and return key-sorted records.

    Checkpoint metadata binds reuse to both the full frozen spec and input hashes.
    Worker return values must be JSON serializable and contain the job key fields.
    """
    if workers not in SUPPORTED_WORKERS:
        raise ValueError(f"workers must be one of {SUPPORTED_WORKERS}")
    jobs = list(jobs)
    keyed = {}
    for job in jobs:
        key = _job_key(job)
        if key in keyed:
            raise ValueError(f"duplicate branch job: {key}")
        keyed[key] = job
    path = Path(checkpoint_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta_path = path.with_suffix(path.suffix + ".meta.json")
    metadata = {"schema": "PARALLEL_BRANCH_CHECKPOINT_V2", "input_hash": str(input_hash), "job_keys_sha256": hashlib.sha256(_canonical(sorted(keyed)).encode()).hexdigest()}
    if path.exists() or meta_path.exists():
        if not (path.exists() and meta_path.exists()):
            raise ValueError("incomplete checkpoint metadata/data pair")
        prior = json.loads(meta_path.read_text())
        if prior != metadata:
            raise ValueError("checkpoint specification or input hash mismatch")
    else:
        meta_path.write_text(_canonical(metadata) + "\n")
        path.touch()
    completed = {}
    def write_progress():
        if progress_path is not None:
            pp = Path(progress_path)
            pp.parent.mkdir(parents=True, exist_ok=True)
            tmp = pp.with_suffix(pp.suffix + ".tmp")
            tmp.write_text(_canonical({"total_jobs": len(keyed), "completed_jobs": len(completed), "progress_fraction": (len(completed) / len(keyed) if keyed else 1.0)}))
            os.replace(tmp, pp)
    for line_no, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        key = _job_key(row)
        if key not in keyed:
            raise ValueError(f"checkpoint contains non-requested key at line {line_no}: {key}")
        if key in completed:
            raise ValueError(f"duplicate checkpoint branch: {key}")
        completed[key] = row
    write_progress()
    remaining = [keyed[k] for k in sorted(keyed) if k not in completed]
    if max_new_jobs is not None:
        remaining = remaining[:max(0, int(max_new_jobs))]
    if workers == 1:
        pending = ((job, worker(job)) for job in remaining)
        for job, result in pending:
            row = dict(result)
            if _job_key(row) != _job_key(job):
                raise ValueError("worker result key differs from submitted job")
            with path.open("a") as out:
                out.write(_canonical(row) + "\n")
            completed[_job_key(job)] = row
            write_progress()
    elif remaining:
        # Linux S13 uses fork: inherited market arrays stay shared and read-only.
        ctx = get_context("fork")
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
            futures = {pool.submit(worker, job): job for job in remaining}
            # Completion order is irrelevant; parent serializes each result once.
            for future in as_completed(futures):
                job = futures[future]
                row = dict(future.result())
                if _job_key(row) != _job_key(job):
                    raise ValueError("worker result key differs from submitted job")
                with path.open("a") as out:
                    out.write(_canonical(row) + "\n")
                completed[_job_key(job)] = row
                write_progress()
    write_progress()
    return [completed[k] for k in sorted(completed)]

def deterministic_merge(*result_sets):
    merged = {}
    for rows in result_sets:
        for row in rows:
            key = _job_key(row)
            if key in merged:
                if _canonical(merged[key]) != _canonical(row):
                    raise ValueError(f"conflicting duplicate result: {key}")
                raise ValueError(f"duplicate branch result: {key}")
            merged[key] = row
    return [merged[k] for k in sorted(merged)]
