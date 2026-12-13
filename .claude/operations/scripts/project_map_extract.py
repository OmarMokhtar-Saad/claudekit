"""Purpose extraction and sanitizing for project-map.py (no ast, no execution)."""
import re
from typing import List, Optional

PURPOSE_LIMIT = 80
PATH_LIMIT = 200
HEAD_BYTES = 4096

_BAD_CHARS = re.compile(
    "[\x00-\x1f\x7f-\x9f`\N{ZERO WIDTH SPACE}-\N{RIGHT-TO-LEFT MARK}"
    "\N{LEFT-TO-RIGHT EMBEDDING}-\N{RIGHT-TO-LEFT OVERRIDE}"
    "\N{LEFT-TO-RIGHT ISOLATE}-\N{POP DIRECTIONAL ISOLATE}]"
)
_WS = re.compile(r"\s+")

PY_EXT = {".py"}
HASH_EXT = {".sh", ".bash", ".zsh", ".rb", ".pl", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".mk"}
HASH_NAMES = {"Makefile", "Dockerfile"}
MD_EXT = {".md", ".mdx"}
C_EXT = {
    ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go", ".rs", ".c", ".h",
    ".cpp", ".cs", ".swift", ".php", ".scala",
}
_PRAGMA = ("shellcheck", "noqa", "-*-", "!", "type:", "pylint", "ruff", "mypy", "coding")
_BANNER = ("copyright", "licensed under", "spdx")
_DOC_START = re.compile(r"""^[rRuUbB]{0,2}(\"\"\"|''')""")


def sanitize(text: str, limit: int) -> str:
    """Strip control/bidi/zero-width chars and backticks, collapse space, cap length."""
    cleaned = _WS.sub(" ", _BAD_CHARS.sub(" ", text)).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[: max(limit - 3, 0)].rstrip() + "..."
    return cleaned


def _is_banner(line: str) -> bool:
    low = line.lower()
    return any(low.startswith(b) or b in low[:40] for b in _BANNER)


def _first_good(lines: list) -> Optional[str]:
    for line in lines:
        text = line.strip()
        if text and not _is_banner(text):
            return text
    return None


def _hash_comments(head: str) -> list:
    out: List[str] = []
    for raw in head.splitlines():
        line = raw.strip()
        if not line:
            if out:
                break
            continue
        if not line.startswith("#"):
            break
        body = line.lstrip("#").strip()
        if any(body.lower().startswith(p) for p in _PRAGMA) or line.startswith("#!"):
            continue
        out.append(body)
    return out


def _python(head: str) -> Optional[str]:
    lines = head.splitlines()
    idx = 0
    while idx < len(lines) and (not lines[idx].strip() or lines[idx].lstrip().startswith("#")):
        idx += 1
    if idx < len(lines):
        match = _DOC_START.match(lines[idx].strip())
        if match:
            quote = match.group(1)
            rest = lines[idx].strip()[match.end():]
            body = [rest] + lines[idx + 1:]
            collected = []
            for line in body:
                if quote in line:
                    collected.append(line.split(quote)[0])
                    break
                collected.append(line)
            found = _first_good(collected)
            if found:
                return found
    return _first_good(_hash_comments(head))


def _block_comment(head: str) -> Optional[str]:
    text = head.lstrip()
    if text.startswith("/*"):
        end = text.find("*/")
        inner = text[2:end if end != -1 else len(text)]
        lines = [ln.strip().lstrip("*").strip() for ln in inner.splitlines()]
        return _first_good(lines)
    return None


def _slash_comment(head: str) -> Optional[str]:
    out: List[str] = []
    for raw in head.splitlines():
        line = raw.strip()
        if not line and not out:
            continue
        if not line.startswith("//"):
            break
        out.append(line.lstrip("/").strip())
    return _first_good(out)


def _c_like(head: str) -> Optional[str]:
    return _block_comment(head) or _slash_comment(head)


def _markdown(head: str) -> Optional[str]:
    lines = head.splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if line.startswith("description:"):
                value = line.split(":", 1)[1].strip().strip("\"'")
                if value and value not in (">", "|", ">-", "|-"):
                    return value
    for line in lines:
        if line.startswith("# "):
            return line[2:].strip()
    return None


def _suffix(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


def extract_purpose(head_text: str, name: str) -> str:
    """First meaningful header line of a file, sanitized and capped at 80 chars."""
    ext = _suffix(name)
    base = name.rsplit("/", 1)[-1]
    found = None
    if ext in PY_EXT:
        found = _python(head_text)
    elif ext in HASH_EXT or base in HASH_NAMES:
        found = _first_good(_hash_comments(head_text))
    elif ext in MD_EXT:
        found = _markdown(head_text)
    elif ext in C_EXT:
        found = _c_like(head_text)
    return sanitize(found, PURPOSE_LIMIT) if found else ""
