"""dod_paths: which tool calls are code edits, for dod-stop-gate.py (imported by it)."""
import dod_cmd

EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
CODE_EXT = (".py", ".sh", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt",
            ".swift", ".rb", ".c", ".cc", ".cpp", ".h", ".cs", ".gd", ".ipynb",
            ".php", ".kts", ".vue", ".svelte", ".dart", ".lua", ".scala", ".ex")
IGNORED_PARTS = ("/.claude/plans/", "/changelog.d/")


def code_path(path):
    """`path` when it is a code file outside the ignored trees (relative paths included)."""
    if not isinstance(path, str) or not path.lower().endswith(CODE_EXT):
        return None
    if any(part in "/" + path for part in IGNORED_PARTS):
        return None
    return path


def edit_path(name, tool_input):
    if name not in EDIT_TOOLS or not isinstance(tool_input, dict):
        return None
    return code_path(tool_input.get("file_path") or tool_input.get("notebook_path"))


def bash_edit_path(name, tool_input):
    """Last code path a Bash command visibly writes (sed -i, redirect, tee, cp...), or None."""
    if name != "Bash" or not isinstance(tool_input, dict):
        return None
    paths = [p for p in dod_cmd.shell_written_paths(tool_input.get("command")) if code_path(p)]
    return paths[-1] if paths else None
