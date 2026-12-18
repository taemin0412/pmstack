"""훅 시험 도우미(임시 git 저장소, 훅 실행, 가짜 기록 줄). test_finish·test_announce가 같이 쓴다."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
TMP = Path(tempfile.mkdtemp(prefix="pmstack-finish-"))


def sh(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def commit(repo, msg="x"):
    sh(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", msg)


def new_repo() -> Path:
    repo = TMP / uuid.uuid4().hex[:8]
    (repo / "sub").mkdir(parents=True)
    (repo / "pnl.py").write_text("print(1)\n", encoding="utf-8")
    (repo / "sub" / "a.txt").write_text("a\n", encoding="utf-8")
    sh(repo, "init", "-q", "-b", "main")
    sh(repo, "add", ".")
    commit(repo, "init")
    return repo


def hook(name, data, env_extra=None):
    env = dict(os.environ)
    for k in ("PMSTACK_FINISH_OFF", "PMSTACK_ENTRY_OFF"):
        env.pop(k, None)
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HOOKS / name)],
                       input=json.dumps(data, ensure_ascii=False).encode("utf-8"), capture_output=True, env=env)
    return r.returncode, r.stdout.decode("utf-8")


def prompt(sid, cwd, text):
    hook("entry.py", {"session_id": sid, "cwd": str(cwd), "prompt": text, "hook_event_name": "UserPromptSubmit"})


def ts(offset=1):
    return (datetime.now(timezone.utc) + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")


def say(text, off=1):
    return {"type": "assistant", "timestamp": ts(off), "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, off=1, **inp):
    return {"type": "assistant", "timestamp": ts(off), "message": {"content": [{"type": "tool_use", "id": "x", "name": name, "input": inp}]}}


GATE = dict(skill="pmstack:done-gate", args="x")


def finish(sid, cwd, entries, extra=None, env_extra=None):
    t = TMP / f"{sid}.jsonl"
    t.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
    data = {"session_id": sid, "transcript_path": str(t), "cwd": str(cwd), "hook_event_name": "Stop", "stop_hook_active": False}
    data.update(extra or {})
    code, out = hook("finish.py", data, env_extra)
    if code != 0:
        return f"종료 코드 {code}"
    d = json.loads(out) if out.strip() else {}
    return d.get("reason") if d.get("decision") == "block" else None


