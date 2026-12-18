"""입구 훅(entry.py)·끝 검사 훅(finish.py)·지우기 검사 훅(guard.py)이 함께 쓰는 "이번 차례" 기록.

사람이 요청을 보낼 때 그때의 HEAD와 "내용 지문"(그 HEAD 대비 작업 트리 diff + 새 파일)을 남겨 두고,
끝날 때 같은 HEAD 기준으로 다시 재서 비교한다. 커밋만 해서는 지문이 바뀌지 않고(내용이 같으니),
Edit·셸·파이썬 어느 방법으로 고쳐도 바뀐다. 계획 파일(.scratch/), .claude/, 시험 찌꺼기(__pycache__ 등)는 뺀다.
"""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

STATE_DIR = Path(tempfile.gettempdir()) / "pmstack-turns"
PATHSPEC = ["--", ".", ":(exclude).scratch", ":(exclude).claude"]
JUNK = re.compile(r"(^|/)(__pycache__|\.pytest_cache|node_modules|\.mypy_cache)/|\.(pyc|pyo|log)$|(^|/)\.DS_Store$")
# 사람만 치는 명령 중 자기 절차가 따로 있는 흐름(implement는 스스로 done-gate를 부르니 검사한다).
OWN_FLOWS = {
    "auto", "automate-me", "grill-me", "grill-with-docs", "handoff", "implement-spec", "improve-codebase-architecture",
    "retro", "setup-matt-pocock-skills", "teach", "to-questionnaire", "to-spec", "to-tickets", "triage", "wait-what", "wayfinder",
}
SLASH = re.compile(r"/(pmstack:)?([a-z][\w-]*)")
KEEP_DAYS = 7


def git(top: str, *args: str) -> str | None:
    """실패·시간 초과면 None. 한글 경로를 그대로 받고, 다른 세션과 잠금으로 부딪치지 않게 한다."""
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-c", "core.quotePath=false", "-C", top, *args],
                           capture_output=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def toplevel(cwd: str) -> str | None:
    out = git(cwd, "rev-parse", "--show-toplevel")
    return out.strip() if out and out.strip() else None


def untracked(top: str) -> list | None:
    out = git(top, "ls-files", "--others", "--exclude-standard", "-z", *PATHSPEC)
    if out is None:
        return None
    return sorted(p for p in out.split("\0") if p and not JUNK.search(p))


def content(top: str, base: str) -> str | None:
    """base 커밋 대비 작업 트리 내용의 지문. 하나라도 못 읽으면 None(바뀌었다고 오판하지 않게)."""
    diff = git(top, "diff", base, "--binary", "--no-ext-diff", "--no-renames", *PATHSPEC)
    new = untracked(top)
    if diff is None or new is None:
        return None
    h = hashlib.sha256(diff.encode("utf-8", "replace"))
    for rel in new:
        try:
            st = (Path(top) / rel).stat()
        except OSError:
            continue
        h.update(f"\0{rel}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8", "replace"))
    return h.hexdigest()


def path_for(session_id: str, kind: str = "turn") -> Path:
    safe = re.sub(r"[^\w-]", "_", session_id)[:80] or "none"
    return STATE_DIR / f"{safe}.{kind}.json"


def load(session_id: str, kind: str = "turn") -> dict | None:
    try:
        d = json.loads(path_for(session_id, kind).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def save(session_id: str, data: dict, kind: str = "turn") -> None:
    """반쯤 쓴 파일을 다른 훅이 읽지 않게 임시 파일에 쓰고 바꿔 끼운다."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    target = path_for(session_id, kind)
    tmp = target.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for i in range(5):  # Windows: 다른 훅이 같은 파일을 여는 중이면 잠깐 거부될 수 있다
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if i == 4:
                raise
            time.sleep(0.05)


def flow_of(prompt: str, previous: str | None) -> str | None:
    """사람이 친 명령으로 흐름을 정한다. 자기 절차가 있는 흐름을 시작하면 그 이름,
    다른 pmstack 명령이나 /clear면 끝, 그 밖의 말·명령(/model 등)이면 앞의 흐름을 잇는다."""
    if not prompt.startswith("/"):
        return previous
    m = SLASH.match(prompt)
    if not m:
        return previous
    name = m.group(2)
    if name in OWN_FLOWS:
        return name
    if m.group(1) or name == "clear":
        return None
    return previous


def cleanup() -> None:
    cutoff = time.time() - KEEP_DAYS * 86400
    try:
        for f in STATE_DIR.glob("*.json"):
            if f.stat().st_mtime < cutoff:
                f.unlink()
    except OSError:
        pass


def record(session_id: str, cwd: str, prompt: str) -> None:
    """사람 요청이 들어올 때 부른다. 시각·흐름을 먼저 쓰고(시간이 모자라도 차례는 바뀌게) 지문은 나중에 채운다."""
    if not session_id or not cwd:
        return
    prev = load(session_id) or {}
    state = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "flow": flow_of(prompt.lstrip(), prev.get("flow")),
        "prompt": prompt[:300],
        "top": None, "head": None, "fp": None, "untracked": [],
    }
    save(session_id, state)
    top = toplevel(cwd)
    if top:
        head = git(top, "rev-parse", "HEAD")
        state.update(top=top, head=head.strip() if head else None)
        if state["head"]:
            state["fp"] = content(top, state["head"])
        state["untracked"] = untracked(top) or []
        save(session_id, state)
    cleanup()
