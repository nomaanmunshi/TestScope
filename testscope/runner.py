import json
import math
import os
import subprocess
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

from . import common, db


def parse_listing(output):
    suites = {}
    current = None
    for raw in output.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line[0].isspace() and line.endswith("."):
            current = line[:-1]
            suites[current] = []
        elif current and line[0].isspace():
            case = line.strip()
            if not any(part.startswith("DISABLED_") for part in (current + "/" + case).split("/")):
                suites[current].append(case)
    return {suite: cases for suite, cases in suites.items() if cases}


def discover(binary, repo):
    # Listing an instrumented executable otherwise leaves default.profraw in the checkout.
    if any(key in os.environ for key in ("GTEST_FILTER", "GTEST_TOTAL_SHARDS", "GTEST_SHARD_INDEX")):
        raise ValueError("Unset GoogleTest filters and sharding for complete discovery.")
    suites = parse_listing(common.command([binary, "--gtest_list_tests"], repo,
                                          env={**os.environ, "LLVM_PROFILE_FILE": os.devnull}))
    if not suites:
        raise ValueError(f"No enabled GoogleTest tests discovered in {binary}")
    return suites


def parse_report(text):
    report = json.loads(text)
    executions = []
    for suite in report.get("testsuites", []):
        for case in suite.get("testsuite", []):
            if case.get("status") == "NOTRUN":
                continue
            duration = float(str(case.get("time", "0s")).removesuffix("s")) * 1000
            if not math.isfinite(duration) or duration < 0:
                raise ValueError("Invalid test duration in GoogleTest report.")
            skipped = case.get("result") in ("SKIPPED", "SUPPRESSED")
            status = "SKIPPED" if skipped else "FAIL" if case.get("failures") else "PASS"
            executions.append({"suite": suite["name"], "name": case["name"],
                               "status": status, "duration_ms": duration})
    if not executions:
        raise ValueError("GoogleTest report contains no test executions.")
    identities = [(item["suite"], item["name"]) for item in executions]
    if len(identities) != len(set(identities)):
        raise ValueError("GoogleTest report contains duplicate test identities.")
    return executions


def execute_suite(task, repo, timeout):
    binary, suite, cases = task
    result = {"binary": binary.relative_to(repo).as_posix(), "binary_sha": common.file_hash(binary),
              "suite": suite, "exit_code": None, "stdout": "", "stderr": "",
              "raw_report": None, "error": None, "tests": [], "status": "ERROR"}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="testscope-run-") as temporary:
        report_path = Path(temporary) / "result.json"
        try:
            process = subprocess.run(
                [str(binary), f"--gtest_filter={suite}.*", f"--gtest_output=json:{report_path}",
                 "--gtest_color=no"], cwd=repo, timeout=timeout, capture_output=True,
                text=True, errors="replace", check=False,
                env={**os.environ, "LLVM_PROFILE_FILE": str(Path(temporary) / "profile-%p.profraw")},
            )
            result.update(exit_code=process.returncode, stdout=process.stdout, stderr=process.stderr)
            if report_path.exists():
                result["raw_report"] = report_path.read_text()
                result["tests"] = parse_report(result["raw_report"])
                actual = {(test["suite"], test["name"]) for test in result["tests"]}
                if actual != {(suite, case) for case in cases}:
                    raise ValueError("Report does not match the discovered test list.")
                failed = any(test["status"] == "FAIL" for test in result["tests"])
                if process.returncode == 0 and not failed:
                    result["status"] = "PASS"
                elif process.returncode == 1 and failed:
                    result["status"] = "FAIL"
                else:
                    result["error"] = "Process exit code disagrees with the test report."
            else:
                result["error"] = "Test process did not write a JSON report."
        except subprocess.TimeoutExpired as error:
            result.update(status="TIMEOUT", error=f"Suite exceeded {timeout:g}s.",
                          stdout=as_text(error.stdout), stderr=as_text(error.stderr))
        except (ValueError, KeyError, TypeError, OSError) as error:
            result["status"] = "ERROR"
            result["error"] = str(error)
    result["wall_ms"] = (time.perf_counter() - started) * 1000
    return result


def as_text(value):
    return value.decode(errors="replace") if isinstance(value, bytes) else value or ""


def task_estimates(connection, repository, env_key, build_key):
    history = db.rows(connection, """
        SELECT p.binary, p.suite, p.wall_ms FROM processes p
        JOIN runs r USING(run_id)
        WHERE r.repo_id=? AND r.env_key=? AND r.build_key=? AND p.status='PASS'
        ORDER BY r.started_at DESC LIMIT 2000
    """, (repository, env_key, build_key))
    durations = {}
    for item in history:
        durations.setdefault((item["binary"], item["suite"]), []).append(item["wall_ms"])
    return {key: median(values[:30]) for key, values in durations.items()}


def collect(connection, repo, build_dir, binaries, workers=1, timeout=60, runner_id=None,
            selection=None, rebuild=True):
    repo = common.root_path(repo)
    common.require_clean(repo)
    if workers < 1 or timeout <= 0 or not math.isfinite(timeout):
        raise ValueError("Workers and timeout must be positive.")
    build_dir = (repo / build_dir).resolve()
    if rebuild:
        common.command(["cmake", "--build", build_dir, "--parallel", str(workers)], repo, timeout=600)
    paths = common.executable_paths(repo, binaries)
    build_info, build_key = common.build_identity(build_dir)
    env = common.environment(runner_id)
    env.update(build=build_info, workers=workers)
    env_key = common.digest(env)
    repository = common.repo_id(repo)
    commit = common.revision(repo, "HEAD")
    if selection and selection["head"] != commit:
        raise ValueError("Selection head does not match the checked-out revision.")
    inventory = {binary.relative_to(repo).as_posix(): discover(binary, repo) for binary in paths}
    if selection and "inventory_key" in selection:
        if (selection["inventory_key"] != common.digest(inventory)
                or selection["build_key"] != build_key or selection["repo_id"] != repository):
            raise ValueError("Build or inventory changed after selection. Select again.")
    tasks = [(repo / binary, suite, cases) for binary, suites in inventory.items()
             for suite, cases in suites.items()]
    if selection and not selection["full"]:
        selected = {(item["binary"], item["suite"]) for item in selection["selected"]}
        tasks = [task for task in tasks if (task[0].relative_to(repo).as_posix(), task[1]) in selected]
        found = {(task[0].relative_to(repo).as_posix(), task[1]) for task in tasks}
        if found != selected:
            raise ValueError("Selected suites no longer exist; run the full suite.")
    if not tasks:
        raise ValueError("No suites selected. No test run was recorded.")
    estimates = task_estimates(connection, repository, env_key, build_key)
    tasks.sort(key=lambda task: -estimates.get((task[0].relative_to(repo).as_posix(), task[1]), 50))
    started_at = common.now()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda task: execute_suite(task, repo, timeout), tasks))
    wall_ms = (time.perf_counter() - started) * 1000
    common.require_clean(repo)
    if common.revision(repo, "HEAD") != commit:
        raise ValueError("Repository revision changed during collection; results were not saved.")
    status = "ERROR" if any(item["status"] in ("ERROR", "TIMEOUT") for item in results) else (
        "FAIL" if any(item["status"] == "FAIL" for item in results) else "PASS")
    run_id = uuid.uuid4().hex
    with connection:
        connection.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            run_id, repository, commit, common.git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
            json.dumps(env), env_key, build_key, workers, started_at, wall_ms, status,
            json.dumps(selection) if selection else None,
        ))
        for result in results:
            cursor = connection.execute("""
                INSERT INTO processes(run_id,binary,binary_sha,suite,status,exit_code,wall_ms,
                                      stdout,stderr,raw_report,error) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (run_id, *[result[key] for key in (
                "binary", "binary_sha", "suite", "status", "exit_code", "wall_ms",
                "stdout", "stderr", "raw_report", "error")]))
            connection.executemany("""
                INSERT INTO test_executions(process_id,suite,name,status,duration_ms) VALUES (?,?,?,?,?)
            """, [(cursor.lastrowid, test["suite"], test["name"], test["status"], test["duration_ms"])
                  for test in result["tests"]])
    return {"run_id": run_id, "status": status, "wall_ms": wall_ms,
            "suites": len(results), "tests": sum(len(item["tests"]) for item in results)}
