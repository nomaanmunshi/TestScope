import json
import os
import re
import tempfile
import uuid
from pathlib import Path

from . import common, runner


def parse_lcov(text, repo):
    source = None
    lines = set()
    for row in text.splitlines():
        if row.startswith("SF:"):
            path = Path(row[3:])
            path = (repo / path).resolve()
            source = path.relative_to(repo).as_posix() if path.is_relative_to(repo) else None
            if source and any(part in ("_deps", "third_party", "vendor") for part in Path(source).parts):
                source = None
        elif row.startswith("DA:") and source:
            number, count, *_ = row[3:].split(",")
            number, count = int(number), int(count)
            if number <= 0 or count < 0:
                raise ValueError("Invalid LCOV line record.")
            if count > 0:
                lines.add((source, number))
        elif row == "end_of_record":
            source = None
    return lines


def index_coverage(connection, repo, build_dir, binaries, llvm_cov="llvm-cov",
                   llvm_profdata="llvm-profdata", timeout=60):
    repo = common.root_path(repo)
    common.require_clean(repo)
    build_dir = (repo / build_dir).resolve()
    common.command(["cmake", "--build", build_dir], repo, timeout=600)
    paths = common.executable_paths(repo, binaries)
    build_info, build_key = common.build_identity(build_dir)
    flags = " ".join(build_info.values())
    if not all(flag in flags for flag in ("-fcoverage-mapping", "-fprofile-instr-generate")):
        raise ValueError("Coverage build must include -fprofile-instr-generate -fcoverage-mapping.")
    tool_versions = [common.command([tool, "--version"], repo) for tool in (llvm_cov, llvm_profdata)]
    compiler_version = build_info["compiler_version"]
    versions = [re.search(r"version\s+(\d+)", value, re.I) for value in [compiler_version, *tool_versions]]
    if any(value is None for value in versions) or len({value.group(1) for value in versions}) != 1:
        raise ValueError("Clang, llvm-cov, and llvm-profdata must have matching major versions.")
    commit = common.revision(repo, "HEAD")
    snapshot_id = uuid.uuid4().hex
    inventory = {binary.relative_to(repo).as_posix(): {
        "sha256": common.file_hash(binary), "suites": runner.discover(binary, repo),
        "verified_results": True,
    } for binary in paths}
    coverage_rows = set()
    for binary in paths:
        relative = binary.relative_to(repo).as_posix()
        for suite in inventory[relative]["suites"]:
            with tempfile.TemporaryDirectory(prefix="testscope-cov-") as temporary:
                directory = Path(temporary)
                env = {**os.environ, "LLVM_PROFILE_FILE": str(directory / "profile-%p.profraw")}
                report_path = directory / "result.json"
                common.command([binary, f"--gtest_filter={suite}.*", "--gtest_color=no",
                                f"--gtest_output=json:{report_path}"],
                               repo, timeout=timeout, env=env)
                verify_coverage_report(report_path, suite, inventory[relative]["suites"][suite])
                profiles = sorted(directory.glob("*.profraw"))
                if not profiles:
                    raise ValueError(f"No coverage profile was produced for {relative}:{suite}")
                merged = directory / "merged.profdata"
                common.command([llvm_profdata, "merge", "-sparse", *profiles, "-o", merged], repo)
                exported = common.command([llvm_cov, "export", binary,
                                           f"-instr-profile={merged}", "-format=lcov"], repo)
                coverage_rows.update((snapshot_id, source, line, relative, suite)
                                     for source, line in parse_lcov(exported, repo))
    common.require_clean(repo)
    if common.revision(repo, "HEAD") != commit:
        raise ValueError("Repository changed during coverage collection.")
    if not coverage_rows:
        raise ValueError("No executed repository lines found; no snapshot was saved.")
    with connection:
        connection.execute("INSERT INTO coverage_snapshots VALUES (?,?,?,?,?,?,?)", (
            snapshot_id, common.repo_id(repo), commit, build_key, common.now(),
            json.dumps(inventory), 1,
        ))
        connection.executemany("INSERT INTO coverage_index VALUES (?,?,?,?,?)", sorted(coverage_rows))
    return {"snapshot_id": snapshot_id, "commit_sha": commit,
            "files": len({row[1] for row in coverage_rows}), "line_suite_links": len(coverage_rows)}


def verify_coverage_report(path, suite, cases):
    """Require every discovered test to pass before accepting its coverage."""
    if not path.is_file():
        raise ValueError(f"Coverage run did not produce a test report for {suite}.")
    tests = runner.parse_report(path.read_text())
    actual = {(test["suite"], test["name"]) for test in tests}
    if actual != {(suite, case) for case in cases}:
        raise ValueError(f"Coverage report does not match the discovered tests for {suite}.")
    if any(test["status"] != "PASS" for test in tests):
        raise ValueError(f"Coverage run contains skipped or failing tests in {suite}.")
