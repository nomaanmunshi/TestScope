"""Compare paired full/selected GoogleTest runs on a disposable checkout."""
import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import median

from testscope import common, coverage, db, runner, selector


def timed(function, *args, **kwargs):
    start = time.perf_counter_ns()
    result = function(*args, **kwargs)
    return result, (time.perf_counter_ns() - start) / 1e6


def write(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


def evaluate(args, repo, output):
    repo = repo.resolve()
    original = common.root_path(args.repo)
    common.require_clean(original)
    base = common.revision(original, args.base)
    mutations = json.loads(args.mutations.read_text())
    common.command(['git', 'clone', '--no-hardlinks', '--no-checkout', original, repo], output, timeout=600)
    common.git(repo, 'checkout', '--detach', base)
    common.git(repo, 'config', 'user.name', 'Local mutation experiment')
    common.git(repo, 'config', 'user.email', 'benchmark@example.invalid')
    try:
        origin = common.git(original, 'remote', 'get-url', 'origin')
        common.git(repo, 'remote', 'set-url', 'origin', origin)
    except subprocess.CalledProcessError:
        pass
    with (repo / '.git/info/exclude').open('a') as handle:
        handle.write('\n/build/\n')
    compiler = shutil.which(args.compiler)
    if not compiler:
        raise ValueError('Clang compiler not found.')
    flags = '-fprofile-instr-generate -fcoverage-mapping -O0 -g'
    configure = ['cmake', '-S', repo, '-B', repo / 'build', '-G', 'Ninja',
                 f'-DCMAKE_CXX_COMPILER={compiler}', '-DCMAKE_BUILD_TYPE=Debug',
                 f'-DCMAKE_CXX_FLAGS={flags}', '-DBUILD_TESTING=ON']
    if args.gtest_source:
        configure.append(f'-DFETCHCONTENT_SOURCE_DIR_GOOGLETEST={args.gtest_source.resolve()}')
    common.command(configure, repo, timeout=600)
    build = ['cmake', '--build', repo / 'build', '--parallel', str(args.workers)]
    common.command(build, repo, timeout=600)
    connection = db.connect(output / 'external.sqlite')
    info, _ = common.build_identity(repo / 'build')
    result = {'schema_version': 1, 'kind': 'external-controlled-mutations', 'source_revision': base,
              'source_repository': common.repo_id(original), 'environment': common.environment(args.runner_id),
              'build': info, 'workers': args.workers, 'repeats': args.repeats,
              'scope': 'GoogleTest executables only; excludes CLI, viewer and walkthrough CTest tests',
              'setup': 'Debug coverage instrumentation; shared incremental build; filesystem caches uncontrolled',
              'measurements': [], 'completed': False}
    target = output / 'external-results.json'
    write(target, result)
    try:
        indexed, index_ms = timed(coverage.index_coverage, connection, repo, Path('build'), args.binary,
                                  args.llvm_cov, args.llvm_profdata)
        result.update(coverage=indexed, index_ms=index_ms)
        baseline = runner.collect(connection, repo, Path('build'), args.binary, args.workers,
                                  runner_id=args.runner_id, rebuild=False)
        result['baseline'] = baseline
        if baseline['status'] != 'PASS':
            raise ValueError('Baseline did not pass; no comparative claims are valid.')
        for index, mutation in enumerate(mutations):
            common.git(repo, 'checkout', '--detach', base)
            # Restore and compile the base before each edit (no mutation-to-mutation build timings).
            common.command(build, repo, timeout=600)
            file = (repo / mutation['file']).resolve()
            if not file.is_relative_to(repo) or not file.is_file():
                raise ValueError('Mutation file is outside the checkout or missing.')
            old = file.read_text()
            if old.count(mutation['old']) != 1:
                raise ValueError(f"Mutation does not match exactly once: {mutation['name']}")
            file.write_text(old.replace(mutation['old'], mutation['new'], 1))
            common.git(repo, 'add', '--', mutation['file'])
            common.git(repo, 'commit', '-m', 'Controlled mutation: ' + mutation['name'])
            head = common.revision(repo, 'HEAD')
            row = {'mutation': mutation, 'head': head, 'pairs': []}
            result['measurements'].append(row)
            try:
                _, row['build_ms'] = timed(common.command, build, repo, timeout=600)
            except subprocess.CalledProcessError as error:
                row.update(build_status='ERROR', build_log=error.stdout + error.stderr)
                write(target, result)
                continue
            row['build_status'] = 'PASS'
            for repeat in range(args.repeats):
                pair = {'repeat': repeat + 1}
                order = ['full', 'selected'] if (index + repeat) % 2 == 0 else ['selected', 'full']
                for strategy in order:
                    start = time.perf_counter_ns()
                    plan = None
                    if strategy == 'selected':
                        plan = selector.select(connection, repo, Path('build'), args.binary, base, head,
                                               rebuild=False, workers=args.workers)
                        if not plan['selected']:
                            raise ValueError('Source mutation unexpectedly selected no tests.')
                    run = runner.collect(connection, repo, Path('build'), args.binary, args.workers,
                                         runner_id=args.runner_id, selection=plan, rebuild=False)
                    pipeline_ms = (time.perf_counter_ns() - start) / 1e6
                    failed = db.rows(connection, '''SELECT p.binary,e.suite,e.name FROM test_executions e
                        JOIN processes p ON e.process_id=p.id WHERE p.run_id=? AND e.status='FAIL'
                        ORDER BY p.binary,e.suite,e.name''', (run['run_id'],))
                    pair[strategy] = {'run': run, 'plan': plan, 'pipeline_ms': pipeline_ms,
                                      'feedback_ms_shared_build': row['build_ms'] + pipeline_ms,
                                      'failed_tests': failed}
                row['pairs'].append(pair)
                write(target, result)
            print(f"{mutation['name']}: {len(row['pairs'])} paired observations", flush=True)
        pairs = [p for row in result['measurements'] for p in row['pairs']]
        valid = [p for p in pairs if all(p[s]['run']['status'] in ('PASS', 'FAIL') for s in ('full', 'selected'))]
        regressions = [p for p in valid if p['full']['run']['status'] == 'FAIL']
        result['summary'] = {'paired_observations': len(pairs), 'valid_pairs': len(valid),
                             'full_detected_pairs': len(regressions),
                             'selected_detected_pairs': sum(p['selected']['run']['status'] == 'FAIL' for p in regressions),
                             'all_full_failed_tests_retained_pairs': sum(all(f in p['selected']['failed_tests'] for f in p['full']['failed_tests']) for p in regressions),
                             'median_full_pipeline_ms': median(p['full']['pipeline_ms'] for p in valid) if valid else None,
                             'median_selected_pipeline_ms': median(p['selected']['pipeline_ms'] for p in valid) if valid else None,
                             'median_paired_savings_ms': median(p['full']['pipeline_ms'] - p['selected']['pipeline_ms'] for p in valid) if valid else None}
        result['completed'] = True
        write(target, result)
        return 0 if (len(valid) == len(pairs) and pairs and all(r['build_status'] == 'PASS' for r in result['measurements']) and
                     all(p['selected']['run']['status'] == 'FAIL' for p in regressions)) else 1
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--base', default='HEAD')
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--mutations', type=Path, default=Path(__file__).with_name('axialtrace_mutations.json'))
    parser.add_argument('--binary', action='append', default=None)
    parser.add_argument('--compiler', default='clang++')
    parser.add_argument('--llvm-cov', default='llvm-cov')
    parser.add_argument('--llvm-profdata', default='llvm-profdata')
    parser.add_argument('--gtest-source', type=Path)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--runner-id', default='external-evaluation')
    args = parser.parse_args()
    if min(args.workers, args.repeats) < 1:
        parser.error('Workers and repeats must be positive.')
    args.binary = args.binary or ['build/axis_tests']
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='testscope-external-') as tmp:
        return evaluate(args, Path(tmp) / 'checkout', output)


if __name__ == '__main__':
    raise SystemExit(main())
