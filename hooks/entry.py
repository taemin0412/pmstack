"""pmstack 입구 훅(UserPromptSubmit).

슬래시 명령 없이 말로 시켜도 길잡이(pmstack:guide)가 켜지게, 요청마다 한 줄 알림을 붙인다.
- 슬래시 명령(/...)으로 시작하는 메시지에는 붙이지 않는다(이미 스킬이 정해짐).
- 통째로 <태그>…</태그> 모양인 메시지(앱이 붙인 작업 완료 알림 등)에도 붙이지 않는다.
- 사람 요청마다 저장소 상태 지문을 남긴다(끝 검사 훅 finish.py가 비교한다, turnstate.py).
- 환경변수 PMSTACK_ENTRY_OFF=1 이면 끈다.
- 입력을 읽지 못해도 사용자의 요청을 막지 않는다(항상 종료 코드 0).
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turnstate  # noqa: E402

NOTE = (
    "[pmstack 입구] 이 폴더는 pmstack을 쓴다. 이 메시지가 무언가를 만들거나 고치거나 문서를 쓰라는 요청(주석 한 줄처럼 아주 작아도 파일을 바꾸면 해당)이고, "
    "새 일이면(이 대화에서 아직 `pmstack:guide`를 부르지 않았거나, 앞 일을 보고로 끝낸 뒤 온 다른 일이면) 다른 일보다 먼저 Skill 도구로 `pmstack:guide`를 "
    "부르고(args에 사용자 요청 그대로) 그 흐름을 따른다. 부르지 않는 때: 질문·설명·조회만일 때, "
    "이미 다른 pmstack 스킬(auto, grilling, implement-spec 등)이 돌고 있을 때, 내가 방금 한 질문·선택지에 답하거나 방금 보고한 일에 대한 말(\"했어\", \"되돌려 줘\", \"값이 달라요\", \"안 돼\"·\"안 보여\" 신고)일 때. "
    "이미 길잡이 흐름 안이면 그 규칙(\"안 돼\"를 들으면, \"잠깐\")을 이어서 따른다. "
)
# 자동 커밋은 사람이 환경변수로 켤 때만(그 사람이 미리 허락한 것). 끄면 관문 통과 뒤 커밋할지 한 번 묻는다.
COMMIT_AUTO = (
    "커밋(자동 커밋: 켜짐): 이 PC의 사용자가 PMSTACK_AUTO_COMMIT=1로 \"완료 관문을 통과한 일은 작업 브랜치에 자동 커밋\"을 미리 허락했다. "
    "길잡이의 작은·중간·조사·문서 일은 이번 요청에 '커밋'이라는 말이 없어도 관문을 통과하면 커밋한다. 어디에 어떻게 커밋할지는 done-gate의 커밋 규칙을 따른다"
    "(main·master면 작업 브랜치, implement-spec 통합 폴더는 그 절차대로, 푸시는 안 함, 사람이 '커밋하지 마'·'그대로 둬'라고 하면 안 함)."
)
COMMIT_ASK = (
    "커밋(자동 커밋: 꺼짐): 길잡이의 작은·중간·조사·문서 일은 관문을 통과하면 바뀐 파일과 확인 결과를 보여 주고 커밋할지 한 번 묻는다. "
    "사람이 이번 요청에서 커밋하라고 했으면 묻지 않고 done-gate의 커밋 규칙대로 커밋한다(푸시는 안 함)."
)


def note() -> str:
    return NOTE + (COMMIT_AUTO if os.environ.get("PMSTACK_AUTO_COMMIT") == "1" else COMMIT_ASK)

# 통째로 <태그 ...>…</태그> 모양: 사람이 쓴 요청이 아니라 앱·도구가 붙인 알림(작업 완료 알림, 예약 점검문 등).
APP_NOTICE = re.compile(r"<([A-Za-z][\w-]*)\b[^>]*>.*</\1>\s*\Z", re.S)


def main() -> int:
    if os.environ.get("PMSTACK_ENTRY_OFF") == "1":
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return 0
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str):
        return 0
    prompt = data["prompt"].lstrip()
    if APP_NOTICE.match(prompt):
        return 0
    try:  # 끝 검사 훅(finish.py)이 비교할 "이번 차례" 시작 상태
        turnstate.record(str(data.get("session_id") or ""), str(data.get("cwd") or os.getcwd()), prompt)
    except Exception:
        pass
    if not prompt or prompt.startswith("/"):
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note()}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
