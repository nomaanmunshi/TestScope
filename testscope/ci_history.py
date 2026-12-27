"""Transfer measured runs between CI artifacts and a local history database."""
import hashlib
import json
import math
import re
from pathlib import Path

from . import db, runner

RUN = ('run_id', 'repo_id', 'commit_sha', 'branch', 'environment', 'env_key',
       'build_key', 'workers', 'started_at', 'wall_ms', 'status', 'selection')
PROCESS = ('id', 'run_id', 'binary', 'binary_sha', 'suite', 'status', 'exit_code',
           'wall_ms', 'stdout', 'stderr', 'raw_report', 'error')
TEST = ('id', 'process_id', 'suite', 'name', 'status', 'duration_ms')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def metadata(repository, workflow_run, attempt, commit):
    if not isinstance(repository, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('Expected GitHub repository owner/name.')
    if any(type(n) is not int or n < 1 for n in (workflow_run, attempt)):
        raise ValueError('Workflow run and attempt must be positive integers.')
    if not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Expected a full lowercase Git commit SHA.')
    return {'repository': repository, 'workflow_run': workflow_run,
            'attempt': attempt, 'commit': commit}


def export_artifact(connection, output, repository, workflow_run, attempt, commit):
    source = metadata(repository, workflow_run, attempt, commit)
    # Read a consistent snapshot. Never overwrite another artifact.
    connection.execute('BEGIN')
    try:
        payload = {'schema_version': 1, 'source': source,
                   'runs': db.rows(connection, 'SELECT * FROM runs ORDER BY run_id'),
                   'processes': db.rows(connection, 'SELECT * FROM processes ORDER BY id'),
                   'tests': db.rows(connection, 'SELECT * FROM test_executions ORDER BY id')}
    finally:
        connection.rollback()
    validate(payload)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as handle:
        handle.write(canonical(payload) + b'\n')
    return {'artifact': str(output), 'runs': len(payload['runs']), 'tests': len(payload['tests'])}


def row_fields(row, fields):
    if not isinstance(row, dict) or set(row) != set(fields):
        raise ValueError('Invalid artifact record fields.')


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError('Invalid duration in CI artifact.')


def string(value):
    if not isinstance(value, str) or not value:
        raise ValueError('Missing record identity.')


def validate(payload):
    if not isinstance(payload, dict) or set(payload) != {'schema_version', 'source', 'runs', 'processes', 'tests'} or payload['schema_version'] != 1:
        raise ValueError('Expected a v1 CI artifact.')
    source = payload['source']
    if not isinstance(source, dict) or set(source) != {'repository', 'workflow_run', 'attempt', 'commit'}:
        raise ValueError('Invalid CI source metadata.')
    metadata(**source)
    if not all(isinstance(payload[key], list) for key in ('runs', 'processes', 'tests')) or not payload['runs']:
        raise ValueError('Artifact contains no measured runs.')
    runs, processes, tests = {}, {}, {}
    for row in payload['runs']:
        row_fields(row, RUN)
        for field in ('run_id', 'repo_id', 'commit_sha', 'branch', 'env_key', 'build_key', 'started_at'):
            string(row[field])
        if row['run_id'] in runs or row['status'] not in ('PASS', 'FAIL', 'ERROR') or type(row['workers']) is not int or row['workers'] < 1:
            raise ValueError('Invalid or duplicate run.')
        if not isinstance(json.loads(row['environment']), dict) or (row['selection'] is not None and not isinstance(json.loads(row['selection']), dict)):
            raise ValueError('Invalid environment or selection metadata.')
        number(row['wall_ms'])
        runs[row['run_id']] = []
    for row in payload['processes']:
        row_fields(row, PROCESS)
        if type(row['id']) is not int or row['id'] < 1 or row['id'] in processes or row['run_id'] not in runs:
            raise ValueError('Invalid, duplicate or orphaned process.')
        for field in ('binary', 'binary_sha', 'suite'):
            string(row[field])
        if row['status'] not in ('PASS', 'FAIL', 'ERROR', 'TIMEOUT'):
            raise ValueError('Invalid process status.')
        if not all(isinstance(row[k], str) for k in ('stdout', 'stderr')) or any(row[k] is not None and not isinstance(row[k], str) for k in ('raw_report', 'error')):
            raise ValueError('Invalid process logs.')
        if row['exit_code'] is not None and type(row['exit_code']) is not int:
            raise ValueError('Invalid process exit code.')
        number(row['wall_ms'])
        runs[row['run_id']].append(row['status'])
        processes[row['id']] = (row, [])
    for row in payload['tests']:
        row_fields(row, TEST)
        if type(row['id']) is not int or row['id'] < 1 or row['id'] in tests or row['process_id'] not in processes:
            raise ValueError('Invalid, duplicate or orphaned test.')
        for field in ('suite', 'name'):
            string(row[field])
        if row['status'] not in ('PASS', 'FAIL', 'SKIPPED'):
            raise ValueError('Invalid test status.')
        number(row['duration_ms'])
        tests[row['id']] = row
        processes[row['process_id']][1].append({k: row[k] for k in TEST[2:]})
    for row, observed in processes.values():
        identities = {(t['suite'], t['name']) for t in observed}
        if len(identities) != len(observed):
            raise ValueError('Duplicate test identity in process.')
        if row['status'] in ('PASS', 'FAIL'):
            if not row['raw_report']:
                raise ValueError('Completed process has no raw test report.')
            expected = runner.parse_report(row['raw_report'])
            sort = lambda items: sorted(items, key=lambda x: (x['suite'], x['name']))
            if sort(expected) != sort(observed) or any(t['suite'] != row['suite'] for t in observed):
                raise ValueError('Normalized tests disagree with raw process report.')
            failed = any(t['status'] == 'FAIL' for t in observed)
            if (row['status'], row['exit_code']) != (('FAIL', 1) if failed else ('PASS', 0)):
                raise ValueError('Process status disagrees with report or exit code.')
    for row in payload['runs']:
        statuses = runs[row['run_id']]
        expected = 'ERROR' if any(s in ('ERROR', 'TIMEOUT') for s in statuses) else 'FAIL' if 'FAIL' in statuses else 'PASS'
        if not statuses or row['status'] != expected:
            raise ValueError('Run status disagrees with process outcomes.')


def import_artifact(connection, input_path):
    payload = json.loads(Path(input_path).read_text())
    validate(payload)
    raw_hash = hashlib.sha256(canonical(payload)).hexdigest()
    source = payload['source']
    key = f"{source['repository']}:{source['workflow_run']}:{source['attempt']}"
    with connection:
        # Acquire a write lock before checking the idempotency key.
        connection.execute('BEGIN IMMEDIATE')
        existing = connection.execute('SELECT content_hash FROM ci_imports WHERE artifact_key=?', (key,)).fetchone()
        if existing:
            if existing['content_hash'] != raw_hash:
                raise ValueError('Conflicting artifact for an already imported CI attempt.')
            return {'artifact': key, 'imported': False, 'runs': 0, 'tests': 0}
        connection.execute('INSERT INTO ci_imports VALUES (?,?,?,?,?,?)',
                           (key, source['repository'], source['workflow_run'], source['attempt'], source['commit'], raw_hash))
        run_ids, process_ids = {}, {}
        for row in payload['runs']:
            new_id = hashlib.sha256(canonical([key, row['run_id']])).hexdigest()
            run_ids[row['run_id']] = new_id
            connection.execute('INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', (new_id, *(row[f] for f in RUN[1:])))
            connection.execute('INSERT INTO ci_run_sources VALUES (?,?,?)', (new_id, key, row['run_id']))
        for row in payload['processes']:
            cursor = connection.execute('''INSERT INTO processes(run_id,binary,binary_sha,suite,status,exit_code,wall_ms,
                stdout,stderr,raw_report,error) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                (run_ids[row['run_id']], *(row[f] for f in PROCESS[2:])))
            process_ids[row['id']] = cursor.lastrowid
        for row in payload['tests']:
            connection.execute('INSERT INTO test_executions(process_id,suite,name,status,duration_ms) VALUES (?,?,?,?,?)',
                               (process_ids[row['process_id']], *(row[f] for f in TEST[2:])))
    return {'artifact': key, 'imported': True, 'runs': len(payload['runs']), 'tests': len(payload['tests'])}


def history(connection):
    return db.rows(connection, '''SELECT i.*, COUNT(DISTINCT r.run_id) AS measured_runs,
        COUNT(e.id) AS test_executions FROM ci_imports i JOIN ci_run_sources s USING(artifact_key)
        JOIN runs r USING(run_id) JOIN processes p USING(run_id)
        LEFT JOIN test_executions e ON e.process_id=p.id GROUP BY i.artifact_key
        ORDER BY i.repository,i.workflow_run,i.attempt''')
