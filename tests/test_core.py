import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from testscope import analyzer, coverage, db, report, runner, selector, static_deps


class ParserTests(unittest.TestCase):
    def test_discovery_isolates_instrumented_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary).resolve()
            profiles = []

            def listing(args, cwd, timeout=60, env=None):
                profile = Path((env or {}).get("LLVM_PROFILE_FILE", "default.profraw"))
                profile = cwd / profile
                profile.write_text("simulated LLVM profile")
                profiles.append(profile)
                return "Suite.\n  Case\n"

            with patch("testscope.runner.common.command", side_effect=listing):
                self.assertEqual(runner.discover(repo / "tests", repo), {"Suite": ["Case"]})
            self.assertFalse(profiles[0].is_relative_to(repo))
            self.assertFalse(profiles[0].exists())
            self.assertEqual(list(repo.iterdir()), [])

    def test_parameterized_listing_and_disabled_cases(self):
        output = """Running main() from gtest_main.cc
Ordinary.
  Works
  DISABLED_Broken
Typed/0.  # TypeParam = int
  Computes
Values/Parser.
  Rejects/0  # GetParam() = "bad"
DISABLED_Group.
  Hidden
"""
        self.assertEqual(runner.parse_listing(output), {
            "Ordinary": ["Works"], "Typed/0": ["Computes"], "Values/Parser": ["Rejects/0"]})

    def test_report_distinguishes_failure_skip_and_disabled(self):
        payload = {"testsuites": [{"name": "Parser", "testsuite": [
            {"name": "Pass", "time": "0.002s", "status": "RUN", "result": "COMPLETED"},
            {"name": "Fail", "time": "0.003s", "status": "RUN", "failures": [{"failure": "bad"}]},
            {"name": "Skip", "time": "0s", "status": "RUN", "result": "SKIPPED"},
            {"name": "DISABLED_Case", "time": "0s", "status": "NOTRUN"},
        ]}]}
        result = runner.parse_report(json.dumps(payload))
        self.assertEqual([item["status"] for item in result], ["PASS", "FAIL", "SKIPPED"])
        self.assertEqual(result[0]["duration_ms"], 2)

    def test_empty_report_is_not_success(self):
        with self.assertRaises(ValueError):
            runner.parse_report('{"testsuites": []}')

    def test_nonfinite_and_negative_durations_rejected(self):
        for duration in ("NaNs", "infs", "-1s"):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                runner.parse_report(json.dumps({"testsuites": [{"name": "S", "testsuite": [
                    {"name": "T", "time": duration}]}]}))

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            runner.parse_report('{"testsuites":[{"name":"S","testsuite":[{"name":"T"},{"name":"T"}]}]}')

    def test_lcov_tracks_lines_across_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            text = f"SF:{root}/src/a.cpp\nDA:1,0\nDA:2,3\nDA:3,2,checksum\nend_of_record\nSF:{root}/include/a.hpp\nDA:4,1\nend_of_record\n"
            self.assertEqual(coverage.parse_lcov(text, root), {("src/a.cpp",2),("src/a.cpp",3),("include/a.hpp",4)})

    def test_lcov_excludes_outside_and_dependency_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            text = f"SF:/usr/include/vector\nDA:1,5\nend_of_record\nSF:{root}/build/_deps/gtest/a.h\nDA:2,1\nend_of_record\n"
            self.assertEqual(coverage.parse_lcov(text, root), set())

    def test_lcov_rejects_invalid_line(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            with self.assertRaises(ValueError):
                coverage.parse_lcov(f"SF:{root}/a.cpp\nDA:0,1\n", root)


class CoverageVerificationTests(unittest.TestCase):
    def test_only_complete_passing_report_is_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "result.json"
            def write(result, name="Case"):
                path.write_text(json.dumps({"testsuites": [{"name": "Suite", "testsuite": [
                    {"name": name, "status": "RUN", "result": result, "time": "0s"}]}]}))
            write("COMPLETED")
            coverage.verify_coverage_report(path, "Suite", ["Case"])
            write("SKIPPED")
            with self.assertRaisesRegex(ValueError, "skipped or failing"):
                coverage.verify_coverage_report(path, "Suite", ["Case"])
            write("COMPLETED", "Different")
            with self.assertRaisesRegex(ValueError, "does not match"):
                coverage.verify_coverage_report(path, "Suite", ["Case"])
            path.unlink()
            with self.assertRaisesRegex(ValueError, "did not produce"):
                coverage.verify_coverage_report(path, "Suite", ["Case"])

    def test_unverified_snapshots_cannot_be_used_for_selection(self):
        inventory = {"build/tests": {"suites": {"Suite": ["Case"]}}}
        expected = {"build/tests": {"Suite": ["Case"]}}
        self.assertFalse(selector.verified_inventory(json.dumps(inventory), expected))
        inventory["build/tests"]["verified_results"] = True
        self.assertTrue(selector.verified_inventory(json.dumps(inventory), expected))
        self.assertFalse(selector.verified_inventory(json.dumps(inventory),
                         {"build/tests": {"Suite": ["Case", "NewCase"]}}))


@unittest.skipIf(os.name == "nt", "Executable script fixtures require POSIX")
class ProcessFailureTests(unittest.TestCase):
    def execute_script(self, body, timeout=1):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary).resolve()
            binary = repo / "process-test"
            binary.write_text(f"#!{sys.executable}\n" + body)
            binary.chmod(0o755)
            return runner.execute_suite((binary,"Suite",["Case"]),repo,timeout)

    def test_exit_without_report_is_error(self):
        result=self.execute_script("raise SystemExit(7)\n")
        self.assertEqual((result["status"],result["exit_code"]),("ERROR",7))
        self.assertIn("did not write",result["error"])

    def test_timeout_is_not_reported_as_pass(self):
        result=self.execute_script("import time\ntime.sleep(2)\n",timeout=0.03)
        self.assertEqual(result["status"],"TIMEOUT")
        self.assertEqual(result["tests"],[])

    def test_corrupt_json_is_error(self):
        body="import pathlib,sys\np=next(x.split('json:',1)[1] for x in sys.argv if x.startswith('--gtest_output='))\npathlib.Path(p).write_text('{broken')\n"
        self.assertEqual(self.execute_script(body)["status"],"ERROR")


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.connection = db.connect(Path(self.temporary.name) / "results.sqlite")

    def tearDown(self):
        self.connection.close()
        self.temporary.cleanup()

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute("INSERT INTO coverage_index VALUES ('missing','a.cpp',1,'tests','Suite')")

    def test_snapshot_identity_isolates_coverage(self):
        for snapshot in ("base-debug", "base-release"):
            self.connection.execute("INSERT INTO coverage_snapshots VALUES (?,?,?,?,?,?,?)",
                                    (snapshot,"repo","base",snapshot,"today","{}",1))
            self.connection.execute("INSERT INTO coverage_index VALUES (?,?,?,?,?)",
                                    (snapshot,"a.cpp",10,"tests",snapshot))
        result = db.rows(self.connection, "SELECT suite FROM coverage_index WHERE snapshot_id=?", ("base-debug",))
        self.assertEqual(result, [{"suite":"base-debug"}])

    def test_failed_transaction_does_not_leave_partial_snapshot(self):
        with self.assertRaises(sqlite3.IntegrityError), self.connection:
            self.connection.execute("INSERT INTO coverage_snapshots VALUES ('x','r','s','b','t','{}',1)")
            self.connection.execute("INSERT INTO coverage_index VALUES ('x','a.cpp',0,'t','s')")
        self.assertEqual(self.connection.execute("SELECT count(*) FROM coverage_snapshots").fetchone()[0],0)


def execution(status, **changes):
    item = {"repo_id":"repo", "commit_sha":"same", "env_key":"runner", "build_key":"debug",
            "binary":"build/tests", "binary_sha":"sha", "suite":"Suite", "name":"Test",
            "process_status":status, "status":status, "run_id":"1", "duration_ms":10,
            "selection":None}
    item.update(changes)
    return item


class AnalysisTests(unittest.TestCase):
    def test_flake_requires_both_outcomes(self):
        self.assertEqual(analyzer.flaky_tests([execution("PASS"),execution("PASS")]), [])
        self.assertEqual(analyzer.flaky_tests([execution("FAIL"),execution("FAIL")]), [])
        self.assertEqual(analyzer.flaky_tests([execution("PASS"),execution("FAIL")])[0]["failures"], 1)

    def test_flakes_do_not_cross_identity_boundaries(self):
        for field in ("repo_id","commit_sha","env_key","build_key","binary","binary_sha","suite","name"):
            with self.subTest(field=field):
                self.assertEqual(analyzer.flaky_tests([execution("PASS"),execution("FAIL",**{field:"other"})]), [])

    def test_incomplete_process_not_classified_as_flake(self):
        history = [execution("PASS"), execution("FAIL",process_status="ERROR")]
        self.assertEqual(analyzer.flaky_tests(history), [])

    def test_timing_needs_enough_distinct_runs(self):
        history = [execution("PASS",run_id=str(i)) for i in range(24)]
        self.assertEqual(analyzer.timing_changes(history), [])
        history = [execution("PASS",run_id="duplicate") for _ in range(30)]
        self.assertEqual(analyzer.timing_changes(history), [])

    def test_large_sustained_slowdown_is_flagged(self):
        history = [execution("PASS",run_id=str(i),duration_ms=10 if i<20 else 30) for i in range(25)]
        result = analyzer.timing_changes(history)
        self.assertTrue(result[0]["flagged"])
        self.assertEqual(result[0]["delta_ms"],20)

    def test_small_absolute_slowdown_is_ignored(self):
        history = [execution("PASS",run_id=str(i),duration_ms=1 if i<20 else 2) for i in range(25)]
        self.assertFalse(analyzer.timing_changes(history)[0]["flagged"])

    def test_selected_runs_do_not_enter_timing_analysis(self):
        history = [execution("PASS",run_id=str(i),selection="{}") for i in range(30)]
        self.assertEqual(analyzer.timing_changes(history), [])


class SafetyTests(unittest.TestCase):
    def test_headers_builds_and_unmapped_types_fall_back(self):
        for path in ("include/x.hpp","CMakeLists.txt","cmake/flags.cmake","data/config.json",
                     "scripts/build.py","tests/unit.cpp","src/x.tpp"):
            with self.subTest(path=path):
                self.assertTrue(static_deps.safety_reason("M",path))

    def test_additions_and_deletions_fall_back(self):
        self.assertTrue(static_deps.safety_reason("A","src/new.cpp"))
        self.assertTrue(static_deps.safety_reason("D","src/old.cpp"))

    def test_existing_cpp_edit_uses_coverage(self):
        self.assertIsNone(static_deps.safety_reason("M","src/existing.cpp"))

    def test_cmake_txt_is_not_treated_as_documentation_first(self):
        self.assertTrue(static_deps.safety_reason("M","CMakeLists.txt"))

    def test_html_report_cannot_be_closed_by_embedded_data(self):
        data={"schema_version":1,"generated_at":"today","runs":[],"flakes":[],"timings":[],
              "malicious":"</script><script>alert('injection')</script>"}
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/"report.html"
            report.write_report(data,path)
            html=path.read_text()
            self.assertNotIn(data["malicious"],html)
            self.assertIn("\\u003c/script>",html)
            self.assertNotIn('src="./app.js"',html)
            self.assertNotIn('href="./style.css"',html)

    def test_asset_versions_change_when_exported_code_changes(self):
        source = Path(report.__file__).with_name("web")
        snapshot = json.loads((Path(__file__).parents[1] / "docs/data.json").read_text())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(source, root / "web")
            site = root / "site"
            with patch.object(report, "__file__", str(root / "report.py")):
                report.write_report(snapshot, site=site)
                before = re.findall(r'(?:src|href)="(\./(?:app\.js|style\.css)[^"]*)"',
                                    (site / "index.html").read_text())
                self.assertEqual(len(before), 2)
                self.assertTrue(all("?v=" in url for url in before))
                script = root / "web/app.js"
                script.write_text(script.read_text() + "\n")
                report.write_report(snapshot, site=site)
                after = re.findall(r'(?:src|href)="(\./(?:app\.js|style\.css)[^"]*)"',
                                   (site / "index.html").read_text())
                self.assertEqual(before[0], after[0])
                self.assertNotEqual(before[1], after[1])
                self.assertEqual((site / "app.js").read_bytes(), script.read_bytes())


if __name__ == "__main__":
    unittest.main()
