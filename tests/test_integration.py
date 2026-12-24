import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from testscope import common, coverage, db, runner, selector


COMPILER = os.environ.get("TESTSCOPE_COMPILER", "clang++")
LLVM_COV = os.environ.get("TESTSCOPE_LLVM_COV", "llvm-cov")
LLVM_PROFDATA = os.environ.get("TESTSCOPE_LLVM_PROFDATA", "llvm-profdata")
TOOLS_AVAILABLE = all(shutil.which(tool) for tool in ("cmake", "ninja", COMPILER, LLVM_COV, LLVM_PROFDATA))


@unittest.skipUnless(TOOLS_AVAILABLE, "Clang, LLVM coverage tools, CMake, and Ninja are required")
class CompiledIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="testscope-integration-")
        cls.repo = Path(cls.temporary.name) / "fixture"
        source = Path(__file__).resolve().parents[1] / "examples" / "telemetry"
        shutil.copytree(source, cls.repo)
        common.git(cls.repo, "init", "-b", "main")
        common.git(cls.repo, "config", "user.name", "TestScope integration")
        common.git(cls.repo, "config", "user.email", "test@example.invalid")
        common.git(cls.repo, "add", ".")
        common.git(cls.repo, "commit", "-m", "add integration fixture")
        cls.base = common.revision(cls.repo, "HEAD")
        args = ["cmake", "-S", cls.repo, "-B", cls.repo / "build-cov", "-G", "Ninja",
                f"-DCMAKE_CXX_COMPILER={COMPILER}", "-DCMAKE_BUILD_TYPE=Debug", "-DTESTSCOPE_COVERAGE=ON"]
        if os.environ.get("TESTSCOPE_GTEST_SOURCE"):
            args.append("-DFETCHCONTENT_SOURCE_DIR_GOOGLETEST=" + os.environ["TESTSCOPE_GTEST_SOURCE"])
        common.command(args, cls.repo, timeout=600)
        cls.connection = db.connect(Path(cls.temporary.name) / "results.sqlite")
        cls.binaries = ["build-cov/telemetry_tests"]
        coverage.index_coverage(cls.connection, cls.repo, Path("build-cov"), cls.binaries, LLVM_COV, LLVM_PROFDATA)

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()
        cls.temporary.cleanup()

    def setUp(self):
        common.git(self.repo, "checkout", "--detach", self.base)

    def edit(self, relative, old, new):
        path = self.repo / relative
        path.write_text(path.read_text().replace(old,new,1))
        common.git(self.repo,"add",relative)
        common.git(self.repo,"commit","-m","change integration fixture")
        return common.revision(self.repo,"HEAD")

    def plan(self, base=None):
        return selector.select(self.connection,self.repo,Path("build-cov"),self.binaries,base or self.base,"HEAD")

    def test_baseline_collection(self):
        result=runner.collect(self.connection,self.repo,Path("build-cov"),self.binaries,workers=2)
        self.assertEqual((result["status"],result["suites"],result["tests"]),("PASS",5,18))

    def test_indirect_failure_is_selected_and_executed(self):
        self.edit("src/limits.cpp","std::abs(value) <= limit","value <= limit")
        plan=self.plan()
        self.assertFalse(plan["full"])
        self.assertEqual({item["suite"] for item in plan["selected"]},{"Limits","Replay"})
        result=runner.collect(self.connection,self.repo,Path("build-cov"),self.binaries,selection=plan)
        self.assertEqual(result["status"],"FAIL")

    def test_source_line_shift_does_not_break_file_selection(self):
        path=self.repo/"src/limits.cpp"
        path.write_text("\n"*30+path.read_text())
        common.git(self.repo,"add","src/limits.cpp")
        common.git(self.repo,"commit","-m","shift source lines in integration fixture")
        self.assertEqual({item["suite"] for item in self.plan()["selected"]},{"Limits","Replay"})

    def test_headers_use_full_fallback(self):
        self.edit("include/telemetry.hpp","return value >= 80;","return value > 80;")
        self.assertTrue(self.plan()["full"])

    def test_stale_base_snapshot_cannot_select_subset(self):
        head=self.edit("src/text.cpp","return value;","return value + 1;")
        self.assertTrue(self.plan(base=head)["selected"]==[])
        self.edit("src/statistics.cpp","std::max_element","std::min_element")
        plan=self.plan(base=head)
        self.assertTrue(plan["full"])
        self.assertIn("No complete coverage snapshot",plan["reasons"][0])

    def test_unmapped_file_with_spaces_uses_full_fallback(self):
        path=self.repo/"src/extra source.cpp"
        path.write_text("int unused() { return 1; }\n")
        common.git(self.repo,"add","src/extra source.cpp")
        common.git(self.repo,"commit","-m","add source path with spaces")
        self.assertTrue(self.plan()["full"])
        self.assertEqual(self.plan()["changed_files"][0]["path"],"src/extra source.cpp")

    def test_skipped_test_does_not_create_coverage_snapshot(self):
        self.edit("tests/telemetry_test.cpp", "TEST(Limits, InclusiveBoundary) {",
                  "TEST(Limits, InclusiveBoundary) { GTEST_SKIP() << \"not available\";")
        before = self.connection.execute("SELECT count(*) FROM coverage_snapshots").fetchone()[0]
        with self.assertRaisesRegex(ValueError, "skipped or failing"):
            coverage.index_coverage(self.connection, self.repo, Path("build-cov"), self.binaries,
                                    LLVM_COV, LLVM_PROFDATA)
        after = self.connection.execute("SELECT count(*) FROM coverage_snapshots").fetchone()[0]
        self.assertEqual(before, after)

    def test_dirty_source_is_rejected(self):
        path=self.repo/"src/text.cpp"
        original=path.read_text()
        try:
            path.write_text(original+"\n")
            with self.assertRaisesRegex(ValueError,"uncommitted"):
                self.plan()
        finally:
            path.write_text(original)


if __name__ == "__main__":
    unittest.main()
