"""hooks/entry.py(입구 훅) 시험. 실행: python -I -X utf8 scripts/test_entry.py"""
import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "entry.py"


def run(stdin: bytes, env_extra=None):
    env = dict(os.environ)
    env.pop("PMSTACK_ENTRY_OFF", None)
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HOOK)], input=stdin, capture_output=True, env=env)
    return r.returncode, r.stdout.decode("utf-8")


def payload(prompt: str) -> bytes:
    return json.dumps({"prompt": prompt, "hook_event_name": "UserPromptSubmit"}, ensure_ascii=False).encode("utf-8")


fails = []

code, out = run(payload("전체 손익 줄 아래에 평균 손익 줄을 추가해줘"))
d = json.loads(out)
if code != 0 or d["hookSpecificOutput"]["hookEventName"] != "UserPromptSubmit" or "pmstack:guide" not in d["hookSpecificOutput"]["additionalContext"]:
    fails.append(f"말로 한 요청에 알림이 붙지 않음: {code} {out!r}")

for p in ("<div> 태그 가운데 정렬해 줘", "<2024 보고서> 표 고쳐줘", "<b>굵게</b> 만든 제목을 키워 줘"):
    code, out = run(payload(p))
    if code != 0 or not out or "pmstack:guide" not in json.loads(out)["hookSpecificOutput"]["additionalContext"]:
        fails.append(f"<로 시작하는 사람 요청에 알림이 안 붙음: {p!r} {code} {out!r}")

for p in ("/pmstack:guide 평균 줄 추가", "   /commit", "", "<task-notification>끝남</task-notification>", "<task-notification id=\"x\">\n끝남\n</task-notification>\n"):
    code, out = run(payload(p))
    if code != 0 or out:
        fails.append(f"붙지 않아야 할 메시지에 붙음({p!r}): {code} {out!r}")

code, out = run(payload("평균 줄 추가해줘"), {"PMSTACK_ENTRY_OFF": "1"})
if code != 0 or out:
    fails.append(f"끄기 환경변수가 안 먹음: {code} {out!r}")

for bad in (b"not json", b"\xff\xfe", b"", b"[]", b"null", b'{"prompt": null}', b'{"prompt": 3}'):
    code, out = run(bad)
    if code != 0 or out:
        fails.append(f"깨진 입력에 종료 코드 0·빈 출력이 아님({bad!r}): {code} {out!r}")

for val, want, bad in (("1", "자동 커밋: 켜짐", "꺼짐"), ("", "자동 커밋: 꺼짐", "켜짐")):
    code, out = run(payload("버튼 색 바꿔 줘"), {"PMSTACK_AUTO_COMMIT": val})
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""
    if want not in ctx or bad in ctx:
        fails.append(f"PMSTACK_AUTO_COMMIT={val!r}인데 '{want}'가 아님: {ctx[-120:]!r}")

if fails:
    print("\n".join(fails))
    print("FAIL")
    sys.exit(1)
print("OK")
