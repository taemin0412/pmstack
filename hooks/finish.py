"""pmstack 끝 보고 검사 훅(Stop).

글로만 적혀 있던 "완료 관문" 규칙을 끝나는 순간 한 번 확인한다.
- 사람이 요청을 보낸 뒤 저장소 내용이 바뀌었고(입구 훅이 남긴 지문과 비교), 이번 차례에 내가 파일을 고치거나 셸을 썼는데
  `pmstack:done-gate`를 부르지 않았으면 되돌려 보낸다. 커밋만 한 것은 바뀐 것이 아니다.
- done-gate를 불렀는데 마지막 답에 `판정:` 줄이 없으면 되돌려 보낸다.
- 사람 요청 하나에 한 번만 막는다(그 뒤 알림 차례에도 다시 막지 않는다). stop_hook_active면 통과.
- 자동 모드(/pmstack:auto)는 끝 보고(단계 확인표)를 쓸 때 메인이 관문을 불렀는지와 `판정:` 줄만 본다.
- 건너뛰는 때: 사람이 자기 절차가 있는 다른 명령(/pmstack:to-spec·to-tickets·implement-spec 등)으로 시작한 흐름,
  입구 기록이 없을 때, 환경변수 PMSTACK_FINISH_OFF=1, 무엇이든 읽지 못할 때(항상 종료 코드 0).
- 알려진 한계: 다른 브랜치에 커밋하고 원래 브랜치로 돌아오면 작업 트리 내용이 처음과 같아 못 잡는다(pmstack 흐름은 작업 브랜치에 머문다).
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turnstate  # noqa: E402

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
VERDICT = re.compile(r"^[\s>*#`_|-]*(\d+[.)]\s*)?[*_]*판정[*_]*\s*[:：]", re.M)  # "2. 판정:", "**판정**:"도
TAIL_BYTES = 16 * 1024 * 1024

NO_GATE = (
    "[pmstack 끝 검사] 이번 요청 뒤로 저장소 내용이 바뀌었는데 `pmstack:done-gate`를 부르지 않았다. "
    "지금 Skill 도구로 `pmstack:done-gate`를 불러 확인 방법을 실제로 돌리고, 사람에게 보내는 보고를 `판정:` 줄로 시작해 다시 써라. "
    "아직 끝난 일이 아니면(질문하고 멈추는 중, 리뷰를 기다리는 중) 또는 내가 바꾼 것이 아니면(다른 세션, 사람이 시킨 git 작업) 그 사실을 한 줄로 쓰고 끝내도 된다."
)
AUTO_NO_GATE = (
    "[pmstack 끝 검사] 자동 모드 끝 보고인데 이번 차례에 메인이 `pmstack:done-gate`를 부르지 않았다(후보·서브에이전트가 부른 관문, 손으로 돌린 확인은 합친 결과의 관문이 아니다). "
    "지금 Skill 도구로 `pmstack:done-gate`를 불러 합친 결과에서 계약서 확인을 돌리고, `판정:` 줄로 시작해 7절 끝 보고 전체를 다시 써라(단계 확인표를 빼지 말고, done-gate 칸은 이번 결과대로). 합친 결과가 없어 관문을 돌릴 수 없으면 done-gate 칸을 \"건너뜀(이유)\"로 고치고 끝내도 된다."
)
AUTO_REPORT = re.compile(r"단계 확인표|done-gate\W{0,6}(함|건너)")
AUTO_GATE_DONE = re.compile(r"done-gate\W{0,6}함")  # 표·목록 어느 모양이든 "done-gate … 함"
NO_VERDICT = (
    "[pmstack 끝 검사] `pmstack:done-gate`를 불렀는데 마지막 보고에 `판정:` 줄이 없다. "
    "보고를 `판정: 통과` / `판정: 통과(커밋 전 확인)` / `판정: 멈췄어요(<이유>)` 줄로 시작해 다시 써라. 다른 지시가 요구하는 줄(점검 등)은 그 아래에 붙인다."
)


def when(entry: dict) -> datetime | None:
    ts = entry.get("timestamp")
    if not isinstance(ts, str):
        return None
    try:
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)  # 시간대 없는 줄은 UTC로 본다
    except ValueError:
        return None


def read_tail(path: str) -> list:
    """기록 파일 끝 쪽만 읽는다(큰 기록에서도 시간 제한 안에)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - TAIL_BYTES))
        data = f.read()
    lines = data.split(b"\n")
    if size > TAIL_BYTES:
        lines = lines[1:]  # 잘린 첫 줄
    out = []
    for line in lines:
        try:
            d = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def inside(path: str, cwd: str, top: str | None) -> bool:
    if not top or not path:
        return False
    try:
        (Path(cwd) / path).resolve().relative_to(Path(top).resolve())
        return True
    except (ValueError, OSError):
        return False


def last_text(entries: list, since: datetime) -> str:
    out = ""
    for e in entries:
        t = when(e)
        if t is not None and t >= since and e.get("type") == "assistant" and not e.get("isSidechain"):
            txt = text_of((e.get("message") or {}).get("content"))
            out = txt if txt.strip() else out
    return out


def judge(entries: list, since: datetime, changed: bool, cwd: str, top: str | None, last_message: str | None = None,
          flow: str | None = None) -> str | None:
    """이번 차례(since 뒤) 기록과 저장소 변화로 막을 이유를 고른다."""
    gate = acted = False
    last_text = ""
    for e in entries:
        t = when(e)
        if t is None or t < since or e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        content = (e.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        if text_of(content).strip():
            last_text = text_of(content)
        for c in content:
            if not isinstance(c, dict) or c.get("type") != "tool_use":
                continue
            name, inp = c.get("name"), c.get("input") or {}
            if name == "Skill" and str(inp.get("skill", "")).split(":")[-1] == "done-gate":
                gate = True
            elif name in SHELL_TOOLS or (name in EDIT_TOOLS and inside(str(inp.get("file_path") or inp.get("notebook_path") or ""), cwd, top)):
                acted = True
    if last_message is not None and last_message.strip():
        last_text = last_message
    if flow == "auto":  # 자동 모드: 작업은 다른 worktree에 있으니 끝 보고를 쓸 때만 본다(질문·중간 알림은 통과)
        if not AUTO_REPORT.search(last_text):
            return None
        if AUTO_GATE_DONE.search(last_text) and not gate:
            return AUTO_NO_GATE
    elif changed and acted and not gate:
        return NO_GATE
    if gate and not VERDICT.search(last_text):
        return NO_VERDICT
    return None


def main() -> int:
    if os.environ.get("PMSTACK_FINISH_OFF") == "1":
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if not isinstance(data, dict) or data.get("stop_hook_active"):
            return 0
        sid = str(data.get("session_id") or "")
        state = turnstate.load(sid)
        if not state or not state.get("ts") or (state.get("flow") in turnstate.OWN_FLOWS and state.get("flow") != "auto"):
            return 0
        if state.get("finish_blocked") == state["ts"]:
            return 0  # 이 요청에서는 이미 한 번 막았다
        changed = False
        if state.get("top") and state.get("head") and state.get("fp"):
            now = turnstate.content(state["top"], state["head"])
            changed = now is not None and now != state["fp"]
        cwd = str(data.get("cwd") or os.getcwd())
        entries, since = read_tail(data["transcript_path"]), datetime.fromisoformat(state["ts"])
        reason = judge(entries, since, changed, cwd, state.get("top"), data.get("last_assistant_message"), state.get("flow"))
        if reason:
            state["finish_blocked"] = state["ts"]
            turnstate.save(sid, state)
        elif state.get("flow") == "auto" and AUTO_REPORT.search(str(data.get("last_assistant_message") or last_text(entries, since))):
            state["flow"] = None  # 자동 모드 끝 보고가 나갔다: 뒤의 후속 질문·수정은 보통 차례로 검사한다
            turnstate.save(sid, state)
    except Exception:  # 검사 도구가 고장 나도 사람의 일을 막지 않는다.
        return 0
    if reason:
        sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
