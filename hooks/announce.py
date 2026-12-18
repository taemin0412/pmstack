"""pmstack 알림 검사 훅(PreToolUse, Edit·Write·MultiEdit·NotebookEdit).

길잡이 규칙 "이어서 진행할 때는 만들기 전에 크기와 순서를 한 줄로 알린다"를 강제한다.
이번 요청에서 `pmstack:guide`를 불렀는데 아직 일의 크기(작은 일·중간 일·큰 일·조사·문서·단계 밖)를 말하지 않은 채
저장소 파일을 고치려 하면 한 번 막고 먼저 알리게 한다. 크기를 말하면 중간 일의 질문(grilling) 흐름에 들어간다.
- 막지 않는 때: 길잡이를 안 불렀을 때, 계획 파일(.scratch/·.claude/)·저장소 밖 파일, 자기 절차가 있는 흐름,
  이 요청에서 이미 한 번 막았을 때, 환경변수 PMSTACK_ANNOUNCE_OFF=1, 무엇이든 읽지 못할 때.
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turnstate  # noqa: E402
from finish import read_tail, text_of, when  # noqa: E402

SIZE = re.compile(r"(작은|중간|큰)\s*일|조사\s*[·ㆍ.]?\s*문서|단계\s*밖")
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
REASON = (
    "[pmstack 알림 검사] `pmstack:guide`를 불렀는데 아직 일의 크기와 순서를 알리지 않고 파일을 고치려 한다. "
    "먼저 한 줄로 알려라: 작은 일이면 확인 내용(명령과 기대 값)까지, 중간 일이면 만들기 전에 `pmstack:grilling`으로 "
    "무엇을 만들지와 확인 방법을 묻고 멈춘다(계산 규칙이 갈리는 곳이 있으면 그것도). 알린 뒤 다시 고친다."
)


def main() -> int:
    if os.environ.get("PMSTACK_ANNOUNCE_OFF") == "1":
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if data.get("tool_name") not in EDITS:
            return 0
        sid = str(data.get("session_id") or "")
        state = turnstate.load(sid)
        if not state or not state.get("ts") or not state.get("top") or state.get("flow") in turnstate.OWN_FLOWS:
            return 0
        if state.get("announce_blocked") == state["ts"]:
            return 0
        inp = data.get("tool_input") or {}
        target = str(inp.get("file_path") or inp.get("notebook_path") or "")
        cwd = str(data.get("cwd") or os.getcwd())
        try:
            rel = (Path(cwd) / target).resolve().relative_to(Path(state["top"]).resolve()).as_posix()
        except (ValueError, OSError):
            return 0  # 저장소 밖
        if rel.split("/")[0] in (".scratch", ".claude"):
            return 0
        since = datetime.fromisoformat(state["ts"])
        guided = said = False
        for e in read_tail(data["transcript_path"]):
            t = when(e)
            if t is None or t < since or e.get("type") != "assistant" or e.get("isSidechain"):
                continue
            content = (e.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            if SIZE.search(text_of(content)):
                said = True
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill" \
                        and str((c.get("input") or {}).get("skill", "")).split(":")[-1] == "guide":
                    guided = True
        if not guided or said:
            return 0
        state["announce_blocked"] = state["ts"]
        turnstate.save(sid, state)
    except Exception:  # 검사 도구가 고장 나도 사람의 일을 막지 않는다.
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REASON}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
