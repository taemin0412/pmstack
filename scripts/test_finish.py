"""hooks/finish.py(끝 보고 검사 훅) + entry.py의 상태 기록 시험. 실행: python -I -X utf8 scripts/test_finish.py

진짜 임시 git 저장소를 만들어, 입구 훅으로 "이번 차례" 시작 상태를 남기고 여러 방법으로 파일을 바꾼 뒤
끝 검사 훅이 막는지 본다.
"""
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
fails = []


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


def case(name, want, steps):
    """steps(repo, sid) -> 끝 검사 결과. want: None(통과) 또는 이유에 들어 있어야 할 글자."""
    repo, sid = new_repo(), "s-" + uuid.uuid4().hex[:8]
    got = steps(repo, sid)
    if want is None and got:
        fails.append(f"{name}: 막지 말아야 하는데 막음: {got[:50]}")
    elif want is not None and (not got or want not in got):
        fails.append(f"{name}: '{want}'로 막아야 하는데 {got!r}")


def py_write(path, text="print(2)\n"):
    subprocess.run([sys.executable, "-c", f"open(r'{path}','w',encoding='utf-8').write({text!r})"], check=True)


def c1(repo, sid):
    prompt(sid, repo, "평균 줄 넣어 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [tool("Bash", command="python - <<EOF ... EOF"), say("다 했어요")])


def c2(repo, sid):
    prompt(sid, repo, "수수료는 어떻게 계산돼?")
    return finish(sid, repo, [tool("Read", file_path="pnl.py"), say("이렇게 돼요")])


def c3(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [tool("Edit", file_path="pnl.py"), tool("Skill", **GATE), say("**판정: 통과**\n증거: OK")])


def c4(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [tool("Skill", **GATE), say("점검: 다 확인했어요")])


def c5(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [tool("Edit", 1, file_path="pnl.py"), tool("Skill", 2, **GATE),
                              tool("Write", 3, file_path=str(TMP / "desktop-log.md")), say("판정: 통과", 4)])


def c6(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    commit(repo)
    return finish(sid, repo, [tool("Edit", 1, file_path="pnl.py"), tool("Skill", 2, **GATE),
                              tool("Bash", 3, command="python check_sample.py 2>&1 | tail -3"),
                              tool("Bash", 4, command='git add pnl.py && git commit -m "x"'), say("판정: 통과", 5)])


def c7(repo, sid):
    prompt(sid, repo, "/pmstack:to-tickets .scratch/a")
    py_write(repo / "pnl.py")
    first = finish(sid, repo, [say("승인해 주세요")])
    prompt(sid, repo, "응 그렇게 바꿔")
    py_write(repo / "sub" / "a.txt", "b\n")
    second = finish(sid, repo, [say("고쳤어요")])
    prompt(sid, repo, "/model opus")
    keep = load_flow(sid)
    prompt(sid, repo, "/pmstack:guide 다음 일")
    py_write(repo / "pnl.py", "print(3)\n")
    third = finish(sid, repo, [tool("Bash", command="python x.py"), say("했어요")])
    if keep != "to-tickets":
        return f"/model 뒤에 흐름이 끊김: {keep}"
    if first or second:
        return "긴 흐름 안에서 막음"
    return third


def c8(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    prompt(sid, repo, "<task-notification>끝남</task-notification>")
    return finish(sid, repo, [tool("Bash", command="python x.py"), say("끝")])


def c9(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [say("끝")], {"stop_hook_active": True})


def c10(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [say("끝")], env_extra={"PMSTACK_FINISH_OFF": "1"})


def c11(repo, sid):
    py_write(repo / "pnl.py")
    return finish(sid, repo, [say("끝")])


def c12(repo, sid):
    prompt(sid, repo, "티켓 써 줘")
    (repo / ".scratch" / "a").mkdir(parents=True)
    (repo / ".scratch" / "a" / "01.md").write_text("x", encoding="utf-8")
    return finish(sid, repo, [say("썼어요")])


def c13(repo, sid):
    prompt(sid, repo, "README 만들어 줘")
    (repo / "README.md").write_text("# x\n", encoding="utf-8")
    return finish(sid, repo, [tool("Write", file_path="README.md"), say("만들었어요")])


def c14(repo, sid):
    prompt(sid, repo / "sub", "고쳐 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo / "sub", [tool("Edit", file_path="../pnl.py"), say("끝")])


def c15(repo, sid):
    prompt(sid, repo, "커밋하고 돌아와")
    sh(repo, "switch", "-qc", "work")
    py_write(repo / "pnl.py")
    commit(repo)
    sh(repo, "switch", "-q", "main")
    return finish(sid, repo, [tool("Bash", command="git switch -c work"), say("끝")])


def c16(repo, sid):
    prompt(sid, repo, "README 다시 손봐 줘")
    py_write(repo / "pnl.py")
    prompt(sid, repo, "고마워 그건 됐고 이제 질문 하나")
    return finish(sid, repo, [say("네")])


def c17(repo, sid):
    prompt(sid, repo, "/implement-spec .scratch/a/spec.md")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [say("합쳤어요")])


def load_flow(sid):
    sys.path.insert(0, str(HOOKS))
    import turnstate
    return (turnstate.load(sid) or {}).get("flow")


def c18(repo, sid):
    prompt(sid, repo, "수수료 설명해 줘")
    py_write(repo / "pnl.py")
    return finish(sid, repo, [tool("Read", file_path="pnl.py"), say("이렇게 돼요")])


def c19(repo, sid):
    prompt(sid, repo, "고쳐 줘")
    py_write(repo / "pnl.py")
    first = finish(sid, repo, [tool("Bash", command="python x.py"), say("끝")])
    second = finish(sid, repo, [tool("Bash", command="python x.py"), say("알림 받고 다시 끝")])
    return second if first else "첫 번째를 막지 않음"


def c20(repo, sid):
    (repo / "메모.txt").write_text("a\n", encoding="utf-8")
    prompt(sid, repo, "메모 고쳐 줘")
    py_write(repo / "메모.txt", "b\n")
    return finish(sid, repo, [tool("Bash", command="python x.py"), say("끝")])


def c21(repo, sid):
    prompt(sid, repo, "시험 돌려서 결과만 알려 줘")
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "pnl.cpython-312.pyc").write_bytes(b"x")
    return finish(sid, repo, [tool("Bash", command="python pnl.py"), say("통과해요")])


def c22(repo, sid):
    py_write(repo / "pnl.py")
    prompt(sid, repo, "커밋해 줘")
    commit(repo)
    return finish(sid, repo, [tool("Bash", command='git commit -am "x"'), say("커밋했어요")])


case("파이썬으로 고치고 관문 안 부름 → 막음", "done-gate", c1)
case("질문만 → 통과", None, c2)
case("고치고 관문·판정 줄 → 통과", None, c3)
case("관문 부르고 판정 줄 없음 → 막음", "판정", c4)
case("관문 뒤 작업 폴더 밖 기록 쓰기 → 통과", None, c5)
case("관문 뒤 시험 실행·커밋은 고친 것이 아님 → 통과", None, c6)
case("사람이 친 to-tickets 흐름과 그 안의 답은 통과, /commit 뒤 변경은 막음", "done-gate", c7)
case("앱 알림은 이번 차례를 새로 시작하지 않음 → 막음", "done-gate", c8)
case("다시 멈출 때(stop_hook_active) → 통과", None, c9)
case("PMSTACK_FINISH_OFF=1 → 통과", None, c10)
case("입구 기록 없음 → 통과", None, c11)
case("계획 파일(.scratch)만 → 통과", None, c12)
case("새 파일(추적 안 됨) → 막음", "done-gate", c13)
case("하위 폴더에서 시작해도 저장소 전체를 봄 → 막음", "done-gate", c14)
case("알려진 한계: 다른 브랜치에 커밋하고 돌아오면 내용이 같아 못 잡음 → 통과", None, c15)
case("내가 도구를 안 썼는데 바뀜(다른 세션) → 통과", None, c18)
case("한 요청에 한 번만 막음(알림 차례엔 다시 안 막음) → 통과", None, c19)
case("한글 이름 새 파일을 고쳐도 잡음 → 막음", "done-gate", c20)
case("시험 찌꺼기(__pycache__)만 생김 → 통과", None, c21)
case("커밋만 함(내용 같음) → 통과", None, c22)
case("새 요청이 오면 앞 차례 변경은 따지지 않음 → 통과", None, c16)
case("접두어 없는 /implement-spec 흐름 → 통과", None, c17)

for bad in (b"", b"not json", json.dumps({"session_id": "없음", "transcript_path": str(TMP / "none.jsonl"), "cwd": str(TMP)}).encode()):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HOOKS / "finish.py")], input=bad, capture_output=True)
    if r.returncode != 0 or r.stdout.strip():
        fails.append(f"고장 입력 {bad[:20]!r}에서 조용히 통과하지 않음: {r.returncode} {r.stdout!r}")

shutil.rmtree(TMP, ignore_errors=True)


GATE_AUTO = {"skill": "pmstack:done-gate"}
REPORT = "결과: auto/x 브랜치\n단계 확인표\n- done-gate: 함\n- 리뷰: 함"


def c23(repo, sid):
    prompt(sid, repo, "/pmstack:auto 승률 옵션")
    first = finish(sid, repo, [say("질문 3개예요. 답해 주세요")])
    if first:
        return f"자동 모드 질문 차례를 막음: {first}"
    prompt(sid, repo, "추천대로 진행해 줘")
    return finish(sid, repo, [tool("Agent", 1, description="후보 1"), tool("Bash", 2, command="python check.py"), say(REPORT, 3)])


def c24(repo, sid):
    prompt(sid, repo, "/pmstack:auto 승률 옵션")
    prompt(sid, repo, "추천대로 진행해 줘")
    return finish(sid, repo, [tool("Agent", 1, description="후보 1"), tool("Skill", 2, **GATE_AUTO), say("판정: 통과\n" + REPORT, 3)])


def c25(repo, sid):
    prompt(sid, repo, "/pmstack:auto 승률 옵션")
    prompt(sid, repo, "추천대로 진행해 줘")
    return finish(sid, repo, [tool("Skill", 1, **GATE_AUTO), say(REPORT, 2)])


case("자동 모드 끝 보고인데 메인이 관문을 안 부름 → 막음", "자동 모드", c23)
case("자동 모드 끝 보고, 관문·판정 줄 있음 → 통과", None, c24)
case("자동 모드 관문 불렀는데 판정 줄 없음 → 막음", "판정", c25)

print("\n".join(fails) if fails else "OK")
sys.exit(1 if fails else 0)
