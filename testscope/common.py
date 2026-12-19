import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def command(args, cwd, timeout=60, env=None):
    return subprocess.run(
        [str(arg) for arg in args], cwd=cwd, env=env, timeout=timeout,
        capture_output=True, text=True, errors="replace", check=True,
    ).stdout.strip()


def git(repo, *args):
    return command(["git", *args], repo)


def root_path(repo):
    return Path(git(Path(repo).resolve(), "rev-parse", "--show-toplevel")).resolve()


def revision(repo, ref):
    return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")


def require_clean(repo):
    if git(repo, "status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Repository has uncommitted changes; commit or stash them first.")


def repo_id(repo):
    try:
        return git(repo, "remote", "get-url", "origin").removesuffix(".git")
    except subprocess.CalledProcessError:
        return repo.as_uri()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    result = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def environment(runner_id=None):
    cpu = platform.processor() or platform.machine()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        cpu = next((line.split(":", 1)[1].strip() for line in cpuinfo.read_text().splitlines()
                    if line.startswith("model name")), cpu)
    quota = Path("/sys/fs/cgroup/cpu.max")
    return {
        "runner": runner_id or platform.node(), "os": platform.platform(),
        "architecture": platform.machine(), "cpu": cpu, "logical_cpus": os.cpu_count(),
        "cpu_quota": quota.read_text().strip() if quota.exists() else None,
        "python": platform.python_version(),
    }


def build_identity(build_dir):
    cache = Path(build_dir) / "CMakeCache.txt"
    if not cache.is_file():
        raise ValueError(f"Missing CMake cache: {cache}")
    values = {}
    options = {}
    for line in cache.read_text().splitlines():
        if not line or line.startswith(("//", "#")) or "=" not in line or ":" not in line:
            continue
        key, value = line.split("=", 1)
        key, kind = key.split(":", 1)
        if kind in {"BOOL", "STRING", "UNINITIALIZED"} and not key.startswith("CMAKE_"):
            options[key] = value
        if key.startswith(("CMAKE_CXX_", "CMAKE_BUILD_TYPE", "CMAKE_GENERATOR")):
            values[key] = value
    compiler = values.get("CMAKE_CXX_COMPILER")
    if not compiler:
        raise ValueError("CMake cache does not identify a C++ compiler.")
    values["compiler_version"] = command([compiler, "--version"], build_dir).splitlines()[0]
    # Retain only a digest of project-specific options. Never export their raw values.
    values["project_options_hash"] = digest(options)
    return values, digest(values)


def executable_paths(repo, binaries):
    paths = sorted({(repo / path).resolve() for path in binaries})
    if not paths:
        raise ValueError("At least one --binary is required.")
    for path in paths:
        if not path.is_relative_to(repo) or not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"Expected an executable inside the repository: {path}")
    return paths
