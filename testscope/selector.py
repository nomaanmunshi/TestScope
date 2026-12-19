import json

from . import common, db, runner, static_deps


def changed_files(repo, base, head):
    output = common.command(["git", "diff", "--name-status", "-z", "--no-renames", base, head], repo)
    fields = output.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    if len(fields) % 2:
        raise ValueError("Unexpected git name-status output.")
    return list(zip(fields[::2], fields[1::2]))


def select(connection, repo, build_dir, binaries, base, head, *, rebuild=True):
    repo = common.root_path(repo)
    common.require_clean(repo)
    base = common.revision(repo, base)
    checkout = common.revision(repo, "HEAD")
    head = checkout if head == "HEAD" else common.revision(repo, head)
    if checkout != head:
        raise ValueError("Check out the requested head revision before selection.")
    if rebuild:
        common.command(["cmake", "--build", (repo / build_dir).resolve()], repo, timeout=600)
    _, build_key = common.build_identity((repo / build_dir).resolve())
    paths = common.executable_paths(repo, binaries)
    inventory = {binary.relative_to(repo).as_posix(): runner.discover(binary, repo) for binary in paths}
    all_suites = [{"binary": binary, "suite": suite, "reasons": []}
                  for binary, suites in inventory.items() for suite in suites]
    plan = {"base": base, "head": head, "repo_id": common.repo_id(repo), "full": False,
            "reasons": [], "changed_files": [], "selected": [], "total_suites": len(all_suites),
            "granularity": "file", "build_key": build_key, "inventory_key": common.digest(inventory)}

    def full(reason):
        plan.update(full=True, reasons=[reason], selected=all_suites)
        return add_filters(plan)

    changes = changed_files(repo, base, head)
    plan["changed_files"] = [{"status": status, "path": path} for status, path in changes]
    if not changes:
        plan["reasons"] = ["No changes between the supplied revisions."]
        return add_filters(plan)
    for status, filename in changes:
        reason = static_deps.safety_reason(status, filename)
        if reason:
            return full(reason)
    sources = [path for _, path in changes if not static_deps.documentation(path)]
    if not sources:
        plan["reasons"] = ["Only documentation changed; no test execution requested."]
        return add_filters(plan)
    snapshots = connection.execute("""
        SELECT * FROM coverage_snapshots WHERE repo_id=? AND commit_sha=? AND build_key=?
        AND complete=1 ORDER BY created_at DESC
    """, (plan["repo_id"], base, build_key))
    snapshot = next((item for item in snapshots if {
        binary: data["suites"] for binary, data in json.loads(item["binaries"]).items()
    } == inventory), None)
    if not snapshot:
        return full("No complete coverage snapshot for the exact base, build, and suite inventory.")
    plan["snapshot_id"] = snapshot["snapshot_id"]
    selected = {}
    for filename in sources:
        matches = db.rows(connection, """
            SELECT DISTINCT binary, suite FROM coverage_index WHERE snapshot_id=? AND source_file=?
        """, (snapshot["snapshot_id"], filename))
        if not matches:
            return full(f"Changed file has no base coverage: {filename}")
        for match in matches:
            key = (match["binary"], match["suite"])
            if key[1] not in inventory.get(key[0], {}):
                return full("Coverage row references an unknown binary or suite.")
            item = selected.setdefault(key, {**match, "reasons": []})
            item["reasons"].append(f"Executed {filename} at the base revision")
    plan["selected"] = [selected[key] for key in sorted(selected)]
    plan["reasons"] = ["Selected suites that executed the changed source files at the base revision."]
    return add_filters(plan)


def add_filters(plan):
    filters = {}
    for item in plan["selected"]:
        filters.setdefault(item["binary"], []).append(item["suite"] + ".*")
    plan["filters"] = {binary: ":".join(suites) for binary, suites in filters.items()}
    return plan
