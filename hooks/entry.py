"""pmstack 입구 훅(UserPromptSubmit).

슬래시 명령 없이 말로 시켜도 길잡이(pmstack:guide)가 켜지게, 요청마다 한 줄 알림을 붙인다.
- 슬래시 명령(/...)으로 시작하는 메시지에는 붙이지 않는다(이미 스킬이 정해짐).
- 환경변수 PMSTACK_ENTRY_OFF=1 이면 끈다.
- 입력을 읽지 못해도 사용자의 요청을 막지 않는다(항상 종료 코드 0).
"""
import json
import os
import sys

NOTE = (
    "[pmstack 입구] 이 폴더는 pmstack을 쓴다. 이 메시지가 무언가를 만들거나 고치거나 문서를 쓰라는 요청이고, "
    "이 대화에서 아직 `pmstack:guide`를 부르지 않았으면 다른 일보다 먼저 Skill 도구로 `pmstack:guide`를 "
    "부르고(args에 사용자 요청 그대로) 그 흐름을 따른다. 부르지 않는 때: 질문·설명·조회만일 때, "
    "이미 다른 pmstack 스킬(auto, grilling, implement-spec 등)이 돌고 있거나 내가 방금 한 질문에 답하는 메시지일 때. "
    "이미 길잡이 흐름 안이면 그 규칙(\"안 돼\"를 들으면, \"잠깐\")을 이어서 따른다."
)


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
    if not prompt or prompt.startswith("/"):
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": NOTE}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
