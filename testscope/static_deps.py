from pathlib import PurePosixPath


def safety_reason(status, filename):
    path = PurePosixPath(filename)
    if status != "M":
        return f"File added, removed, or replaced: {filename}"
    if (any(part.lower() in {"generated", "autogen", "gen"} for part in path.parts)
            or path.stem.lower().endswith((".generated", ".gen", ".pb"))):
        return f"Generated file changed: {filename}"
    if path.name == "CMakeLists.txt" or path.suffix.lower() in {
        ".cmake", ".json", ".yaml", ".yml", ".toml", ".sh", ".bat", ".ps1",
    }:
        return f"Build or configuration change: {filename}"
    if path.suffix.lower() in {".h", ".hh", ".hpp", ".hxx", ".ipp", ".tpp"}:
        return f"Header change; version 0.1 uses full-suite fallback: {filename}"
    if any(part.lower() in {"test", "tests", "testing"} for part in path.parts):
        return f"Test code changed: {filename}"
    if path.suffix.lower() not in {".c", ".cc", ".cpp", ".cxx", ".md", ".rst"}:
        return f"Unclassified change: {filename}"
    return None


def documentation(filename):
    return PurePosixPath(filename).suffix.lower() in {".md", ".rst"}
