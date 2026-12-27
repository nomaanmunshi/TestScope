PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    branch TEXT NOT NULL,
    environment TEXT NOT NULL,
    env_key TEXT NOT NULL,
    build_key TEXT NOT NULL,
    workers INTEGER NOT NULL CHECK(workers > 0),
    started_at TEXT NOT NULL,
    wall_ms REAL NOT NULL CHECK(wall_ms >= 0),
    status TEXT NOT NULL,
    selection TEXT
);

CREATE TABLE IF NOT EXISTS processes (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    binary TEXT NOT NULL,
    binary_sha TEXT NOT NULL,
    suite TEXT NOT NULL,
    status TEXT NOT NULL,
    exit_code INTEGER,
    wall_ms REAL NOT NULL,
    stdout TEXT NOT NULL,
    stderr TEXT NOT NULL,
    raw_report TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS test_executions (
    id INTEGER PRIMARY KEY,
    process_id INTEGER NOT NULL REFERENCES processes(id) ON DELETE CASCADE,
    suite TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('PASS', 'FAIL', 'SKIPPED')),
    duration_ms REAL NOT NULL CHECK(duration_ms >= 0)
);

CREATE TABLE IF NOT EXISTS coverage_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    build_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    binaries TEXT NOT NULL,
    complete INTEGER NOT NULL CHECK(complete IN (0, 1))
);

CREATE TABLE IF NOT EXISTS coverage_index (
    snapshot_id TEXT NOT NULL REFERENCES coverage_snapshots(snapshot_id) ON DELETE CASCADE,
    source_file TEXT NOT NULL,
    line_num INTEGER NOT NULL CHECK(line_num > 0),
    binary TEXT NOT NULL,
    suite TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, source_file, line_num, binary, suite)
);

CREATE INDEX IF NOT EXISTS execution_test ON test_executions(suite, name, process_id);
CREATE INDEX IF NOT EXISTS process_run ON processes(run_id);
CREATE INDEX IF NOT EXISTS coverage_file ON coverage_index(snapshot_id, source_file);
CREATE INDEX IF NOT EXISTS runs_history ON runs(repo_id, env_key, build_key, started_at);

CREATE TABLE IF NOT EXISTS ci_imports (
    artifact_key TEXT PRIMARY KEY,
    repository TEXT NOT NULL,
    workflow_run INTEGER NOT NULL CHECK(workflow_run > 0),
    attempt INTEGER NOT NULL CHECK(attempt > 0),
    commit_sha TEXT NOT NULL,
    content_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ci_run_sources (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id) ON DELETE CASCADE,
    artifact_key TEXT NOT NULL REFERENCES ci_imports(artifact_key),
    original_run_id TEXT NOT NULL,
    UNIQUE(artifact_key, original_run_id)
);
