import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from testscope import common, db, runner, selector


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.connection = db.connect(self.root / "selection.sqlite")
        self.addCleanup(self.connection.close)
        self.suites = {"First": ["one"], "Second": ["two"]}
        inventory = {"tests": {"suites": self.suites}}
        self.connection.execute("INSERT INTO coverage_snapshots VALUES (?,?,?,?,?,?,?)",
                                ("index", "repo", "base", "debug", "now", json.dumps(inventory), 1))
        self.connection.executemany("INSERT INTO coverage_index VALUES ('index',?,1,'tests',?)",
                                    [("a.cpp", "First"), ("b.cpp", "Second")])

    def plan(self, changes):
        with patch.multiple(common, root_path=lambda path: path, require_clean=lambda repo: None,
                            revision=lambda repo, ref: "head" if ref == "HEAD" else ref,
                            command=lambda *a, **k: "", build_identity=lambda path: ({}, "debug"),
                            executable_paths=lambda *args: [self.root / "tests"], repo_id=lambda repo: "repo"), \
                patch.object(runner, "discover", return_value=self.suites), \
                patch.object(selector, "changed_files", return_value=changes):
            return selector.select(self.connection, self.root, "build", ["tests"], "base", "head")

    def test_multi_source_union_and_unmapped_fallback(self):
        changes = [("M", "a.cpp"), ("M", "b.cpp")]
        plan = self.plan(changes)
        self.assertFalse(plan["full"])
        self.assertEqual(plan["filters"], {"tests": "First.*:Second.*"})
        self.assertTrue(self.plan(changes + [("M", "unmapped.c")])["full"])

    def test_new_case_in_existing_suite_invalidates_snapshot(self):
        self.suites["First"].append("different")
        self.assertTrue(self.plan([("M", "a.cpp")])["full"])

    def test_incomplete_or_missing_coverage(self):
        for query in ("UPDATE coverage_snapshots SET complete=0", "DELETE FROM coverage_snapshots"):
            self.connection.execute(query)
            self.assertTrue(self.plan([("M", "a.cpp")])["full"])

    def test_rename_delete_add_or_configuration_overrides_mapped_change(self):
        for changes in [[("D", "a.cpp"), ("A", "renamed.cpp")], [("D", "a.cpp")],
                        [("A", "a.cpp")], [("M", "foo.hpp")], [("M", "CMakeLists.txt")],
                        [("M", "generated/thing.cpp")], [("M", "api.pb.cc")], [("M", "inputs.txt")]]:
            with self.subTest(changes=changes):
                self.assertTrue(self.plan([("M", "b.cpp")] + changes)["full"])

    def test_invalid_coverage_binary(self):
        self.connection.execute("UPDATE coverage_index SET binary='gone'")
        self.assertTrue(self.plan([("M", "b.cpp")])["full"])

    def test_cmake_flag_changes_invalidate_key(self):
        cache = self.root / "CMakeCache.txt"
        cache.write_text("CMAKE_CXX_COMPILER:FILEPATH=c++\nFEATURE:BOOL=OFF\n")
        with patch.object(common, "command", return_value="compiler version"):
            before = common.build_identity(self.root)[1]
            cache.write_text(cache.read_text().replace("OFF", "ON"))
            self.assertNotEqual(before, common.build_identity(self.root)[1])

    def test_discovery_rejects_filtered_inventory(self):
        with patch.dict(os.environ, GTEST_FILTER="First.*"):
            with self.assertRaisesRegex(ValueError, "filters"):
                runner.discover(self.root / "tests", self.root)

    def test_execution_rejects_inventory_drift_even_with_same_suite_names(self):
        plan = self.plan([("M", "a.cpp")])
        self.suites["First"].append("new_case")
        with patch.multiple(common, root_path=lambda path: path, require_clean=lambda repo: None,
                            revision=lambda repo, ref: "head", build_identity=lambda path: ({}, "debug"),
                            executable_paths=lambda *args: [self.root / "tests"], repo_id=lambda repo: "repo"), \
                patch.object(runner, "discover", return_value=self.suites):
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                runner.collect(self.connection, self.root, "build", ["tests"],
                               selection=plan, rebuild=False)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)
