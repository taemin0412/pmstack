"""hooks/guard.py(지우기 검사 훅) 시험. 실행: python -I -X utf8 scripts/test_guard.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
TMP = Path(tempfile.mkdtemp(prefix="pmstack-guard-"))
fails = []


def sh(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def new_repo() -> Path:
    repo = TMP / uuid.uuid4().hex[:8]
    (repo / "examples").mkdir(parents=True)
    (repo / "examples" / "period.expected.txt").write_text("x\n", encoding="utf-8")
    (repo / "examples" / "old.txt").write_text("x\n", encoding="utf-8")
    (repo / "check.py").write_text("open('examples/period.expected.txt')\n", encoding="utf-8")
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    sh(repo, "init", "-q", "-b", "main")
    sh(repo, "add", ".")
    sh(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    (repo / "notes.txt").write_text("내 메모\n", encoding="utf-8")
    (repo / "build").mkdir()
    (repo / "build" / "out.bin").write_text("x", encoding="utf-8")
    return repo


def run(name, data, env_extra=None):
    env = dict(os.environ)
    for k in ("PMSTACK_GUARD_OFF", "PMSTACK_ENTRY_OFF"):
        env.pop(k, None)
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HOOKS / name)],
                       input=json.dumps(data, ensure_ascii=False).encode("utf-8"), capture_output=True, env=env)
    return r.returncode, r.stdout.decode("utf-8")


def prompt(sid, repo, text="정리해 줘"):
    run("entry.py", {"session_id": sid, "cwd": str(repo), "prompt": text})


def guard(sid, repo, command, tool="Bash", env_extra=None):
    code, out = run("guard.py", {"session_id": sid, "cwd": str(repo), "tool_name": tool, "tool_input": {"command": command}}, env_extra)
    if code != 0:
        return f"종료 코드 {code}"
    d = json.loads(out) if out.strip() else {}
    h = d.get("hookSpecificOutput") or {}
    return h.get("permissionDecisionReason") if h.get("permissionDecision") == "deny" else None


def case(name, want, fn):
    repo, sid = new_repo(), "g-" + uuid.uuid4().hex[:8]
    prompt(sid, repo)
    got = fn(repo, sid)
    if want is None and got:
        fails.append(f"{name}: 막지 말아야 하는데 막음: {got[:80]}")
    elif want is not None and (not got or want not in got):
        fails.append(f"{name}: '{want}'로 막아야 하는데 {got!r}")


case("쓰는 곳이 있는 파일 rm → 막음", "check.py", lambda r, s: guard(s, r, "rm examples/period.expected.txt"))
case("git rm도 막음", "check.py", lambda r, s: guard(s, r, "cd . && git rm -q examples/period.expected.txt"))
case("PowerShell Remove-Item -Path도 막음", "check.py", lambda r, s: guard(s, r, "Remove-Item -Path examples\\period.expected.txt -Force", "PowerShell"))
case("쓰는 곳 없는 추적 파일 → 통과", None, lambda r, s: guard(s, r, "rm examples/old.txt"))
case("추적 안 되는 파일 → 막음", "되살릴 수 없음", lambda r, s: guard(s, r, "rm notes.txt"))
case("와일드카드는 펼쳐서 봄 → 쓰는 곳 있는 파일 때문에 막음", "check.py", lambda r, s: guard(s, r, "rm examples/*.txt"))
case("폴더 통째로 → 막음", "폴더", lambda r, s: guard(s, r, "rm -rf examples"))
case(".gitignore에 걸린 산출물 → 통과", None, lambda r, s: guard(s, r, "rm -rf build"))
case("저장소 밖 → 통과", None, lambda r, s: guard(s, r, f"rm {TMP / 'outside.txt'}"))
case("지우기가 아닌 명령 → 통과", None, lambda r, s: guard(s, r, "git status && python check.py | grep rm"))
case("PMSTACK_GUARD_OFF=1 → 통과", None, lambda r, s: guard(s, r, "rm examples/period.expected.txt", env_extra={"PMSTACK_GUARD_OFF": "1"}))
case("Bash·PowerShell이 아닌 도구 → 통과", None, lambda r, s: guard(s, r, "rm examples/period.expected.txt", tool="Read"))


def same_turn_again(repo, sid):
    first = guard(sid, repo, "rm examples/period.expected.txt")
    second = guard(sid, repo, "rm examples/period.expected.txt")
    return second if first else "첫 번째를 막지 않음"


def after_answer(repo, sid):
    first = guard(sid, repo, "rm examples/period.expected.txt")
    prompt(sid, repo, "응 지워도 돼")
    second = guard(sid, repo, "rm examples/period.expected.txt")
    return "첫 번째를 막지 않음" if not first else second


def made_this_turn(repo, sid):
    (repo / "tmp-out.txt").write_text("x", encoding="utf-8")
    return guard(sid, repo, "rm tmp-out.txt")


def said_no(repo, sid):
    guard(sid, repo, "rm examples/period.expected.txt")
    prompt(sid, repo, "아니 지우지 마")
    return guard(sid, repo, "rm examples/period.expected.txt")


def korean_name(repo, sid):
    (repo / "메모.md").write_text("x", encoding="utf-8")
    sh(repo, "add", "메모.md")
    sh(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "m")
    return guard(sid, repo, "rm 메모.md")


def word_match(repo, sid):
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "data.py").write_text("y = 2\n", encoding="utf-8")
    sh(repo, "add", ".")
    sh(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "m")
    return guard(sid, repo, "rm a.py")


def git_clean(repo, sid):
    return guard(sid, repo, "git clean -fd")


case("같은 차례에 다시 시도 → 또 막음", "check.py", same_turn_again)
case("이번 요청 뒤에 만든 임시 파일 → 통과", None, made_this_turn)
case("사람이 '지우지 마'라고 답함 → 계속 막음", "check.py", said_no)
case("한글 이름 파일이 자기 자신에 걸리지 않음 → 통과", None, korean_name)
case("a.py를 지울 때 data.py에 걸리지 않음 → 통과", None, word_match)
case("git clean이 되살릴 수 없는 파일을 지움 → 막음", "notes.txt", git_clean)
case("/c/ 절대 경로 → 막음", "check.py", lambda r, s: guard(s, r, "rm /" + str(r)[0].lower() + str(r)[2:].replace(chr(92), "/") + "/examples/period.expected.txt"))
case("cd 뒤 상대 경로 → 막음", "check.py", lambda r, s: guard(s, r, "cd examples && rm period.expected.txt"))
case("if … then rm → 막음", "check.py", lambda r, s: guard(s, r, "if true; then rm examples/period.expected.txt; fi"))
case("환경변수 앞붙이기 → 막음", "check.py", lambda r, s: guard(s, r, "FOO=1 rm examples/period.expected.txt"))
case("rmdir로 추적 폴더 → 막음", "폴더", lambda r, s: guard(s, r, "rmdir examples"))
case("시험 찌꺼기 와일드카드(*.pyc) → 통과", None, lambda r, s: guard(s, r, "rm -f *.pyc"))
case("Remove-Item 쉼표 목록 → 막음", "check.py", lambda r, s: guard(s, r, "Remove-Item examples\\old.txt,examples\\period.expected.txt", "PowerShell"))
case("사람이 답한 다음 차례 → 허락", None, after_answer)

for bad in (b"", b"not json"):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HOOKS / "guard.py")], input=bad, capture_output=True)
    if r.returncode != 0 or r.stdout.strip():
        fails.append(f"고장 입력 {bad!r}에서 조용히 통과하지 않음")

shutil.rmtree(TMP, ignore_errors=True)
print("\n".join(fails) if fails else "OK")
sys.exit(1 if fails else 0)
