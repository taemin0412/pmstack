"""hooks/announce.py(알림 검사 훅) 시험. 실행: python -I -X utf8 scripts/test_announce.py"""
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooktest as tf  # noqa: E402

fails = []
GUIDE = {"skill": "pmstack:guide", "args": "x"}


def edit(sid, repo, entries, path="pnl.py", tool="Edit", env_extra=None, agent_id=None):
    t = tf.TMP / f"{sid}-a.jsonl"
    t.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
    data = {"session_id": sid, "transcript_path": str(t), "cwd": str(repo), "hook_event_name": "PreToolUse",
            "tool_name": tool, "tool_input": {"file_path": path}}
    if agent_id:
        data["agent_id"] = agent_id
    code, out = tf.hook("announce.py", data, env_extra)
    if code != 0:
        return f"종료 코드 {code}"
    d = json.loads(out) if out.strip() else {}
    return (d.get("hookSpecificOutput") or {}).get("permissionDecisionReason")


def case(name, want, steps):
    repo, sid = tf.new_repo(), "a-" + uuid.uuid4().hex[:8]
    got = steps(repo, sid)
    if want is None and got:
        fails.append(f"{name}: 막지 말아야 하는데 막음: {got[:40]}")
    elif want is not None and (not got or want not in got):
        fails.append(f"{name}: '{want}'로 막아야 하는데 {got!r}")


def start(repo, sid, text="연속 손해 횟수 보여 줘"):
    tf.prompt(sid, repo, text)


case("길잡이 부르고 크기 안 말하고 고침 → 막음", "크기", lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE), tf.say("코드 찾아볼게요", 2)]))[1])
case("중간 일이라고 알린 뒤 고침 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE), tf.say("중간 일이에요: 질문 → 만들기", 2)]))[1])
case("작은 일 알림 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE), tf.say("작은 일이에요. 확인: python x.py → OK", 2)]))[1])
case("조사·문서 알림 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE), tf.say("조사·문서 일이에요", 2)]))[1])
case("이 세션에서 길잡이를 한 번도 안 부름 → 막음(길잡이 부르라고)", "길잡이(pmstack:guide)를 부르지", lambda r, s: (start(r, s), edit(s, r, [tf.say("고칠게요", 1)]))[1])
case("앞 차례에서 사람이 /pmstack:guide를 직접 침(후속 요청) → 통과", None, lambda r, s: (start(r, s), edit(s, r, [
    {"type": "user", "timestamp": tf.ts(-3600), "message": {"content": "<command-name>/pmstack:guide</command-name> 연속 손해"}}, tf.say("고칠게요", 1)]))[1])
case("사람이 /pmstack:implement로 시작 → 통과", None, lambda r, s: (start(r, s, "/pmstack:implement 01"), edit(s, r, [tf.say("고칠게요", 1)]))[1])
case("이번 차례에 Skill pmstack:diagnosing-bugs를 부름 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, skill="pmstack:diagnosing-bugs"), tf.say("고칠게요", 2)]))[1])
case("시간대 없는 기록 줄이 섞여도 검사함 → 막음", "길잡이(pmstack:guide)를 부르지", lambda r, s: (start(r, s), edit(s, r, [
    {"type": "assistant", "timestamp": "2026-01-01T00:00:00", "message": {"content": [{"type": "text", "text": "옛 글"}]}}, tf.say("고칠게요", 1)]))[1])
case("앞 차례에서 길잡이를 부름(후속 요청) → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", -3600, **GUIDE), tf.say("고칠게요", 1)]))[1])
case("계획 파일(.scratch) → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], path=".scratch/x/spec.md"))[1])
case("저장소 밖 파일 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], path=str(tf.TMP / "out.md")))[1])
case("Bash 같은 다른 도구 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], tool="Bash"))[1])


def once(repo, sid):
    start(repo, sid)
    nobatch = {"PMSTACK_ANNOUNCE_BATCH": "0"}
    first = edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)], env_extra=nobatch)
    second = edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)], path="b.txt", env_extra=nobatch)
    third = edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)], env_extra=nobatch)
    if not first or not second:
        return "첫 번째나 두 번째(다른 파일)를 막지 않음"
    return third


def said_after(repo, sid):
    start(repo, sid)
    edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)])
    return edit(sid, repo, [tf.tool("Skill", 1, **GUIDE), tf.say("작은 일이에요. 확인: 시험 3개 통과", 2)])


case("한 요청에 두 번까지 막음(다른 파일도) → 세 번째는 통과", None, once)
case("한 번 막힌 뒤 크기를 알리면 → 통과", None, said_after)


def batch(repo, sid):
    start(repo, sid)
    got = [edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)], path=f"f{i}.txt", env_extra={"PMSTACK_ANNOUNCE_BATCH": "60"}) for i in range(4)]
    return None if all(got) else f"한꺼번에 낸 편집 중 통과한 것이 있음: {got}"


case("한꺼번에(몇 초 안) 낸 편집 4개는 한 번으로 세어 모두 막음", None, batch)


def new_request(repo, sid):
    start(repo, sid)
    edit(sid, repo, [tf.tool("Skill", 1, **GUIDE)])
    start(repo, sid, "다른 일 해 줘")
    return edit(sid, repo, [tf.tool("Skill", 3, **GUIDE), tf.say("코드 볼게요", 4)])


case("새 요청에서는 다시 막음", "크기", new_request)
case("앞 요청의 알림은 세지 않음 → 막음", "크기", lambda r, s: (start(r, s), edit(s, r, [tf.say("작은 일이에요", -60), tf.tool("Skill", 1, **GUIDE)]))[1])
case("자기 절차 흐름(/pmstack:to-tickets) → 통과", None, lambda r, s: (start(r, s, "/pmstack:to-tickets x"), edit(s, r, [tf.tool("Skill", 1, **GUIDE)]))[1])
case("PMSTACK_ANNOUNCE_OFF=1 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], env_extra={"PMSTACK_ANNOUNCE_OFF": "1"}))[1])
case("사람이 /pmstack:guide로 직접 부르고 크기 안 말함 → 막음", "크기", lambda r, s: (start(r, s, "/pmstack:guide 연속 손해 보여 줘"), edit(s, r, [tf.say("코드 볼게요", 1)]))[1])
case("서브에이전트(agent_id)의 편집 → 통과", None, lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], agent_id="a1"))[1])
case("MultiEdit도 봄 → 막음", "크기", lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE)], tool="MultiEdit"))[1])
case("'큰일 났어요'는 크기 알림이 아님 → 막음", "크기", lambda r, s: (start(r, s), edit(s, r, [tf.tool("Skill", 1, **GUIDE), tf.say("큰일 났어요, 버그가 있어요", 2)]))[1])
case("하위 폴더 cwd에서 저장소 파일 → 막음", "크기", lambda r, s: (start(r, s), edit(s, r / "sub", [tf.tool("Skill", 1, **GUIDE)], path="a.txt"))[1])
case("고장 난 입력 → 통과", None, lambda r, s: tf.hook("announce.py", {"tool_name": "Edit", "session_id": s})[1] or None)

print("\n".join(fails) if fails else "OK")
sys.exit(1 if fails else 0)
