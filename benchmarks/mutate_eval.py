import argparse
import csv
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from testscope import analyzer, common, coverage, db, report, runner, selector


def configure(repo, compiler, gtest_source=None):
    args = ["cmake", "-S", repo, "-B", repo / "build-cov", "-G", "Ninja",
            f"-DCMAKE_CXX_COMPILER={compiler}", "-DCMAKE_BUILD_TYPE=Debug", "-DTESTSCOPE_COVERAGE=ON"]
    if gtest_source:
        args.append(f"-DFETCHCONTENT_SOURCE_DIR_GOOGLETEST={gtest_source.resolve()}")
    common.command(args, repo, timeout=600)
    common.command(["cmake", "--build", repo / "build-cov", "--parallel", "2"], repo, timeout=600)


def commit(repo, message):
    common.git(repo, "add", ".")
    common.git(repo, "commit", "-m", message)
    return common.revision(repo, "HEAD")


def run_benchmark(args, work):
    project = Path(__file__).resolve().parents[1]
    repo = work / "telemetry-fixture"
    shutil.copytree(project / "examples" / "telemetry", repo)
    common.git(repo, "init", "-b", "main")
    # Stable logical identity for this controlled fixture across independent CI runs.
    # This remote is metadata only; no fetch or push is performed.
    common.git(repo, "remote", "add", "origin", "https://github.com/nomaanmunshi/TestScope/tree/main/examples/telemetry")
    common.git(repo, "config", "user.name", "TestScope benchmark")
    common.git(repo, "config", "user.email", "benchmark@example.invalid")
    base = commit(repo, "add telemetry fixture for measured mutation evaluation")
    configure(repo, args.compiler, args.gtest_source)
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    database = output / "results.sqlite"
    if database.exists():
        raise ValueError(f"Refusing to overwrite an existing benchmark database: {database}")
    connection = db.connect(database)
    binaries = ["build-cov/telemetry_tests"]
    started = time.perf_counter()
    indexed = coverage.index_coverage(connection, repo, Path("build-cov"), binaries,
                                      args.llvm_cov, args.llvm_profdata)
    index_ms = (time.perf_counter() - started) * 1000
    for number in range(args.baseline_runs):
        measured = runner.collect(connection, repo, Path("build-cov"), binaries, args.workers,
                                  runner_id=args.runner_id, rebuild=False)
        if measured["status"] != "PASS":
            raise ValueError("The unmodified fixture failed; mutation evaluation is invalid.")
        print(f"Baseline {number + 1}/{args.baseline_runs}: {measured['wall_ms']:.2f} ms", flush=True)
    manual_map = json.loads((project / "benchmarks" / "manual_map.json").read_text())
    mutations = json.loads((project / "benchmarks" / "mutations.json").read_text())
    results = []
    for index, mutation in enumerate(mutations):
        common.git(repo, "checkout", "--detach", base)
        path = repo / mutation["file"]
        original = path.read_text()
        if original.count(mutation["old"]) != 1:
            raise ValueError(f"Mutation has an ambiguous patch: {mutation['name']}")
        path.write_text(original.replace(mutation["old"], mutation["new"], 1))
        head = commit(repo, f"inject {mutation['name']} for mutation evaluation")
        result = {"name": mutation["name"], "category": mutation["category"],
                  "file": mutation["file"], "base": base, "head": head}
        started = time.perf_counter()
        try:
            common.command(["cmake", "--build", repo / "build-cov", "--parallel", "2"], repo, timeout=600)
        except subprocess.CalledProcessError as error:
            result.update(build_status="ERROR", build_ms=(time.perf_counter()-started)*1000,
                          build_log=error.stdout + error.stderr)
            results.append(result)
            print(f"{mutation['name']}: build failure (excluded from test recall)", flush=True)
            continue
        result.update(build_status="PASS", build_ms=(time.perf_counter()-started)*1000)
        started = time.perf_counter()
        plan = selector.select(connection, repo, Path("build-cov"), binaries, base, head)
        result["selection_ms"] = (time.perf_counter()-started)*1000
        result["plan"] = plan
        suites = manual_map.get(mutation["file"], [])
        manual = {**plan, "full": False,
                  "selected": [{"binary": binaries[0], "suite": suite,
                                "reasons": ["Predeclared manual file map"]} for suite in suites]}
        strategies = [("full", None), ("manual", manual), ("automated", plan)]
        # Rotate execution order so one strategy is not always measured with warmer caches.
        strategies = strategies[index % 3:] + strategies[:index % 3]
        for name, selection in strategies:
            result[name] = runner.collect(connection, repo, Path("build-cov"), binaries,
                                           args.workers, runner_id=args.runner_id,
                                           selection=selection, rebuild=False)
        results.append(result)
        print(f"{mutation['name']}: full={result['full']['status']} "
              f"manual={result['manual']['status']} automated={result['automated']['status']}", flush=True)
    common.git(repo, "checkout", "--detach", base)
    build_info, _ = common.build_identity(repo / "build-cov")
    evidence = {"schema_version": 1, "generated_at": common.now(), "fixture": "included telemetry fixture",
                "google_test": "v1.15.2", "base": base, "workers": args.workers,
                "baseline_runs": args.baseline_runs, "coverage_index_ms": index_ms,
                "environment": common.environment(args.runner_id), "build": build_info,
                "command": args.invocation, "manual_map": manual_map, "mutations": mutations,
                "coverage": indexed, "results": results,
                "limitations": ["Artificial mutations in one small fixture, not historical production bugs.",
                                "One execution per strategy per mutation; timings are noisy.",
                                "Test wall times exclude builds, selection, and coverage indexing; overheads are recorded separately."]}
    (output / "results.json").write_text(json.dumps(evidence, indent=2, allow_nan=False))
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["mutation", "category", "strategy", "status", "test_wall_ms", "suites", "build_ms", "selection_ms"])
        for result in results:
            for name in ("full", "manual", "automated"):
                measured = result.get(name, {})
                writer.writerow([result["name"], result["category"], name,
                                 measured.get("status", "BUILD_ERROR"), measured.get("wall_ms", ""),
                                 measured.get("suites", ""), result["build_ms"], result.get("selection_ms", "")])
    data = analyzer.snapshot(connection)
    data["benchmark"] = evidence
    report.write_report(data, output / "report.html", args.site)
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.close()
    for result in results:
        if result["build_status"] == "ERROR" and result["category"] != "build-failure":
            raise ValueError(f"Unexpected build failure: {result['name']}")
        if result.get("full", {}).get("status") in ("ERROR", "TIMEOUT"):
            raise ValueError(f"Invalid test execution: {result['name']}; inspect retained process logs.")
        if result.get("full", {}).get("status") == "FAIL" and result["automated"]["status"] != "FAIL":
            raise ValueError(f"TestScope missed a mutation detected by the full suite: {result['name']}")
    return evidence


def main():
    import shlex
    import sys
    parser = argparse.ArgumentParser(description="Measure artificial mutations against three selection strategies.")
    parser.add_argument("--compiler", default="clang++")
    parser.add_argument("--llvm-cov", default="llvm-cov")
    parser.add_argument("--llvm-profdata", default="llvm-profdata")
    parser.add_argument("--gtest-source", type=Path)
    parser.add_argument("--out", type=Path, default=Path("benchmarks/results"))
    parser.add_argument("--site", type=Path, default=Path("docs"))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--baseline-runs", type=int, default=25)
    parser.add_argument("--runner-id", default=None)
    args = parser.parse_args()
    if args.baseline_runs < 1:
        parser.error("--baseline-runs must be positive")
    args.invocation = shlex.join([sys.executable, *sys.argv])
    with tempfile.TemporaryDirectory(prefix="testscope-benchmark-") as temporary:
        run_benchmark(args, Path(temporary))


if __name__ == "__main__":
    main()
