"""pmstack 알림 검사 훅(PreToolUse, Edit·Write·MultiEdit·NotebookEdit).

길잡이 규칙 "이어서 진행할 때는 만들기 전에 크기와 순서를 한 줄로 알린다"를 강제한다.
이번 요청에서 `pmstack:guide`를 불렀는데 아직 일의 크기(작은 일·중간 일·큰 일·조사·문서·단계 밖)를 말하지 않은 채
저장소 파일을 고치려 하면 두 번까지 막고 먼저 알리게 한다. 크기를 말하면 중간 일의 질문(grilling) 흐름에 들어간다.
- 사람이 `/pmstack:guide …`로 직접 부른 것도 길잡이를 부른 것으로 본다. 셸로 고치는 것은 못 본다(끝 검사가 관문으로 잡는다).
- 길잡이를 이 세션에서 한 번도 안 부르고 고치려 해도 막는다(같은 두 번 한도)(NO_GUIDE). 앞 차례에서 불렀으면(사람이 친 `/pmstack:guide` 포함) 후속 요청으로 보고,
  이번 요청이 다른 pmstack 스킬(`/pmstack:implement`, Skill `pmstack:tdd` 등)로 진행 중이면 그 흐름으로 보고 통과.
- 막지 않는 때: 서브에이전트(agent_id)의 편집, 계획 파일(.scratch/·.claude/)·저장소 밖 파일, 자기 절차가 있는 흐름,
  이 요청에서 이미 두 번 막았을 때, 환경변수 PMSTACK_ANNOUNCE_OFF=1, 무엇이든 읽지 못할 때.
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turnstate  # noqa: E402
from finish import read_tail, text_of, when  # noqa: E402

SIZE = re.compile(r"(작은|중간)\s*일|큰\s*일(?!\s*(났|이\s*났|나))|조사\s*[·ㆍ.]?\s*문서|단계\s*밖")  # "큰일 났어요"는 빼고
GUIDE_CMD = re.compile(r"^\s*/(pmstack:)?guide\b")
MAX_BLOCKS = 2  # 한 번 막힌 뒤 알리지 않고 다른 파일을 고치려 한 적이 있다. 두 번까지 막고 그 뒤는 통과(끝없이 막지 않게)
PM_CMD = re.compile(r"/pmstack:([\w-]+)")
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
NO_GUIDE = (
    "[pmstack 알림 검사] 이 세션에서 아직 길잡이(pmstack:guide)를 부르지 않고 저장소 파일을 고치려 한다. "
    "이 폴더는 파일을 바꾸는 일이면 먼저 Skill 도구로 `pmstack:guide`를 부른다(args에 사용자 요청 그대로). "
    "길잡이가 정한 크기와 순서를 사람에게 한 줄로 알린 뒤 이어서 고친다. 이 검사는 요청마다 몇 번만 막는다(한꺼번에 낸 편집은 한 번으로 센다)."
)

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
        if data.get("tool_name") not in EDITS or data.get("agent_id"):
            return 0  # 서브에이전트의 편집은 사람에게 알릴 수 없으니 보지 않는다
        sid = str(data.get("session_id") or "")
        state = turnstate.load(sid)
        if not state or not state.get("ts") or not state.get("top") or state.get("flow") in turnstate.OWN_FLOWS:
            return 0
        blocks = int(state.get("announce_n") or 0) if state.get("announce_blocked") == state["ts"] else 0
        if blocks >= MAX_BLOCKS or state.get("announced") == state["ts"]:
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
        prompt = state.get("prompt") or ""
        guided, said, other = seen(data["transcript_path"], datetime.fromisoformat(state["ts"]))
        guided = guided or bool(GUIDE_CMD.match(prompt))  # 사람이 /pmstack:guide로 직접 부름
        other = other or (bool(re.match(r"\s*/pmstack:", prompt)) and not GUIDE_CMD.match(prompt))
        if guided and not said:
            time.sleep(0.3)  # 같은 답의 알림 글이 아직 기록 파일에 안 써졌을 수 있다
            said = seen(data["transcript_path"], datetime.fromisoformat(state["ts"]))[1]
        if not guided and (other or seen(data["transcript_path"], datetime.min.replace(tzinfo=timezone.utc))[0]):
            return 0  # 다른 pmstack 흐름이 돌고 있거나, 앞 차례에서 길잡이를 불렀다(후속 요청)
        fresh = turnstate.load(sid) or {}
        if fresh.get("ts") != state["ts"]:
            return 0  # 그사이 새 요청이 들어왔다
        if fresh.get("announce_blocked") == state["ts"]:
            blocks = int(fresh.get("announce_n") or 0)
        fresh["announced" if said else "announce_blocked"] = state["ts"]
        if not said:
            now = time.time()
            last = float(fresh.get("announce_at") or 0)
            if now < last or now - last >= float(os.environ.get("PMSTACK_ANNOUNCE_BATCH", "4")):  # 시계가 뒤로 가도 센다
                fresh["announce_n"], fresh["announce_at"] = blocks + 1, now  # 한꺼번에 낸 편집(몇 초 안)은 한 번으로 센다
        turnstate.save(sid, fresh)
        if said:
            return 0
    except Exception:  # 검사 도구가 고장 나도 사람의 일을 막지 않는다.
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                  "permissionDecisionReason": REASON if guided else NO_GUIDE}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return 0


def seen(transcript: str, since: datetime) -> tuple:
    """since 뒤로 (길잡이를 불렀나, 크기를 말했나, 다른 pmstack 스킬이 돌았나)"""
    guided = said = other = False
    for e in read_tail(transcript):
        t = when(e)
        if t is None or t < since or e.get("isSidechain"):
            continue
        content = (e.get("message") or {}).get("content")
        if e.get("type") == "user":  # 사람이 친 /pmstack:… 명령(도구 결과는 보지 않는다)
            txt = content if isinstance(content, str) else " ".join(
                str(c.get("text", "")) for c in content or [] if isinstance(c, dict) and c.get("type") == "text")
            for m in PM_CMD.finditer(txt[:2000]):
                guided, other = (True, other) if m.group(1) == "guide" else (guided, True)
            continue
        if e.get("type") != "assistant" or not isinstance(content, list):
            continue
        if SIZE.search(text_of(content)):
            said = True
        for c in content:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill" \
                    and str((c.get("input") or {}).get("skill", "")).startswith("pmstack:"):
                if str(c["input"]["skill"]) == "pmstack:guide":
                    guided = True
                else:
                    other = True
    return guided, said, other


if __name__ == "__main__":
    sys.exit(main())
