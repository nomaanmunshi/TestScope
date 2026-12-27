import json
import tempfile
import unittest
from pathlib import Path

from testscope import ci_history, db, runner


class CIHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = db.connect(self.root / 'source.sqlite')
        self.dest = db.connect(self.root / 'history.sqlite')
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.source.close)
        self.addCleanup(self.dest.close)
        for name, run_status in [('one', 'PASS'), ('two', 'FAIL'), ('three', 'ERROR')]:
            with self.source:
                self.source.execute('INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                                    (name, 'fixture', 'a'*40, 'main', '{}', 'env', 'build', 1,
                                     '2027-01-01T00:00:00Z', 2, run_status, None))
                raw = None if run_status == 'ERROR' else json.dumps({'testsuites': [{'name': 'S', 'testsuite': [
                    {'name': 'T', 'time': '0.001s', 'status': 'RUN', 'result': 'COMPLETED',
                     **({'failures': [{'failure': 'synthetic assertion'}]} if run_status == 'FAIL' else {})}]}]})
                cursor = self.source.execute('''INSERT INTO processes(run_id,binary,binary_sha,suite,status,exit_code,wall_ms,
                    stdout,stderr,raw_report,error) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                    (name, 'tests', 'hash', 'S', run_status, {'PASS': 0, 'FAIL': 1, 'ERROR': 2}[run_status], 2,
                     '', '', raw, 'missing output' if raw is None else None))
                for test in runner.parse_report(raw) if raw else []:
                    self.source.execute('INSERT INTO test_executions(process_id,suite,name,status,duration_ms) VALUES (?,?,?,?,?)',
                                        (cursor.lastrowid, test['suite'], test['name'], test['status'], test['duration_ms']))

    def artifact(self, run=1, attempt=1):
        path = self.root / f'{run}-{attempt}.json'
        ci_history.export_artifact(self.source, path, 'example/project', run, attempt, 'a'*40)
        return path

    def test_multiple_runs_and_attempts_and_duplicate(self):
        a, b, retry = self.artifact(), self.artifact(2), self.artifact(1, 2)
        for path in (a, b, retry):
            self.assertTrue(ci_history.import_artifact(self.dest, path)['imported'])
        self.assertFalse(ci_history.import_artifact(self.dest, a)['imported'])
        self.assertEqual(self.dest.execute('SELECT COUNT(*) FROM runs').fetchone()[0], 9)
        self.assertEqual(self.dest.execute('SELECT COUNT(*) FROM test_executions').fetchone()[0], 6)
        self.assertEqual(len(ci_history.history(self.dest)), 3)
        self.assertEqual(self.dest.execute("SELECT COUNT(*) FROM runs WHERE status='ERROR'").fetchone()[0], 3)

    def test_conflicting_attempt_is_rejected(self):
        path = self.artifact()
        ci_history.import_artifact(self.dest, path)
        payload = json.loads(path.read_text())
        payload['runs'][0]['wall_ms'] += 1
        path.write_text(json.dumps(payload))
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            ci_history.import_artifact(self.dest, path)
        self.assertEqual(self.dest.execute('SELECT COUNT(*) FROM runs').fetchone()[0], 3)

    def test_bad_report_rolls_back(self):
        path = self.artifact()
        payload = json.loads(path.read_text())
        next(p for p in payload['processes'] if p['status'] == 'PASS')['raw_report'] = '{bad'
        path.write_text(json.dumps(payload))
        with self.assertRaises(ValueError):
            ci_history.import_artifact(self.dest, path)
        self.assertEqual(self.dest.execute('SELECT COUNT(*) FROM ci_imports').fetchone()[0], 0)

    def test_missing_process_is_not_a_pass(self):
        path = self.artifact()
        payload = json.loads(path.read_text())
        payload['processes'] = []
        payload['tests'] = []
        path.write_text(json.dumps(payload))
        with self.assertRaises(ValueError):
            ci_history.import_artifact(self.dest, path)

    def test_invalid_duration_and_unknown_record_rejected(self):
        path = self.artifact()
        payload = json.loads(path.read_text())
        payload['tests'][0]['duration_ms'] = float('nan')
        path.write_text(json.dumps(payload))
        with self.assertRaises(ValueError):
            ci_history.import_artifact(self.dest, path)

    def test_no_overwriting_export(self):
        self.artifact()
        with self.assertRaises(FileExistsError):
            self.artifact()
