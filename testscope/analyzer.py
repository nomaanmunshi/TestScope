import json
from collections import defaultdict
from statistics import median

from . import common, db


def executions(connection):
    return db.rows(connection, """
        SELECT e.*, p.binary, p.binary_sha, p.status AS process_status,
               r.repo_id, r.run_id, r.commit_sha, r.env_key, r.build_key,
               r.environment, r.started_at, r.selection
        FROM test_executions e JOIN processes p ON e.process_id=p.id
        JOIN runs r USING(run_id) ORDER BY r.started_at, e.id
    """)


def flaky_tests(history):
    groups = defaultdict(list)
    for item in history:
        key = tuple(item[field] for field in (
            "repo_id", "commit_sha", "env_key", "build_key", "binary", "binary_sha", "suite", "name"))
        if item["process_status"] in ("PASS", "FAIL") and item["status"] in ("PASS", "FAIL"):
            groups[key].append(item)
    findings = []
    for key, items in groups.items():
        failed = sum(item["status"] == "FAIL" for item in items)
        if 0 < failed < len(items):
            findings.append({**dict(zip(("repo_id", "commit_sha", "env_key", "build_key", "binary",
                                        "binary_sha", "suite", "name"), key)),
                             "failures": failed, "executions": len(items),
                             "failure_rate": failed / len(items), "classification": "suspected"})
    return sorted(findings, key=lambda item: (-item["failures"], -item["executions"]))


def timing_changes(history, baseline_size=20, recent_size=5):
    try:
        from scipy.stats import mannwhitneyu
    except ImportError:
        mannwhitneyu = None
    groups = defaultdict(list)
    for item in history:
        if item["status"] != "PASS" or item["process_status"] != "PASS" or item["selection"]:
            continue
        key = tuple(item[field] for field in ("repo_id", "env_key", "build_key", "binary", "suite", "name"))
        groups[key].append(item)
    findings = []
    for key, items in groups.items():
        items = list({item["run_id"]: item for item in items}.values())
        if len(items) < baseline_size + recent_size:
            continue
        baseline = [item["duration_ms"] for item in items[-baseline_size-recent_size:-recent_size]]
        recent = [item["duration_ms"] for item in items[-recent_size:]]
        before, after = median(baseline), median(recent)
        p_value = float(mannwhitneyu(recent, baseline, alternative="greater").pvalue) if mannwhitneyu else None
        practical = after >= before * 1.2 and after - before >= 5
        findings.append({**dict(zip(("repo_id", "env_key", "build_key", "binary", "suite", "name"), key)),
                         "baseline_ms": before, "recent_ms": after, "delta_ms": after - before,
                         "baseline_n": len(baseline), "recent_n": len(recent), "p_value": p_value,
                         "flagged": practical and (p_value is None or p_value < 0.01),
                         "method": "mann-whitney-u" if mannwhitneyu else "median-threshold"})
    return sorted(findings, key=lambda item: -item["delta_ms"])


def snapshot(connection):
    history = executions(connection)
    runs = db.rows(connection, "SELECT * FROM runs ORDER BY started_at DESC")
    for run in runs:
        run["environment"] = json.loads(run["environment"])
        run["selection"] = json.loads(run["selection"]) if run["selection"] else None
    processes = db.rows(connection, "SELECT * FROM processes ORDER BY id")
    for process in processes:
        process.pop("raw_report")
        for field in ("stdout", "stderr"):
            text = process[field]
            process[field] = text[:12000] + ("\n[Output truncated in dashboard; full log is in SQLite.]" if len(text) > 12000 else "")
    coverage = db.rows(connection, """
        SELECT c.snapshot_id,c.source_file,c.binary,c.suite,COUNT(*) AS lines
        FROM coverage_index c GROUP BY c.snapshot_id,c.source_file,c.binary,c.suite
        ORDER BY c.source_file,c.binary,c.suite
    """)
    snapshots = db.rows(connection, "SELECT * FROM coverage_snapshots ORDER BY created_at DESC")
    for item in snapshots:
        item["binaries"] = json.loads(item["binaries"])
    # Raw per-process JSON remains in SQLite; exports contain the normalized evidence.
    export_history = [{key: value for key, value in item.items()
                       if key not in ("environment", "selection")} for item in history]
    return {"schema_version": 1, "version": "0.1.0", "generated_at": common.now(),
            "runs": runs, "processes": processes, "executions": export_history,
            "snapshots": snapshots, "coverage": coverage, "flakes": flaky_tests(history),
            "timings": timing_changes(history), "benchmark": None}
