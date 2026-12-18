"""scripts/eval_flow.py 채점 부분 시험(모델을 부르지 않는다). 실행: python -I -X utf8 scripts/test_eval_flow.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_flow as ev  # noqa: E402


def line(**d):
    return json.dumps(d, ensure_ascii=False)


def tool(name, parent=None, **inp):
    return line(type="assistant", parent_tool_use_id=parent, message={"content": [{"type": "tool_use", "name": name, "input": inp}]})


stream = [
    line(type="system", subtype="hook_response", hook_event="UserPromptSubmit", output='{"additionalContext": "[pmstack 입구] …"}'),
    line(type="system", subtype="init", session_id="s-1"),
    tool("ToolSearch", query="x"),
    tool("Skill", skill="pmstack:guide", args="평균"),
    tool("Edit", file_path="pnl.py"),
    tool("Skill", parent="t1", skill="pmstack:done-gate"),
    line(type="system", subtype="hook_response", hook_event="Stop", output='{"decision":"block","reason":"[pmstack 끝 검사] …"}'),
    tool("Skill", skill="pmstack:done-gate"),
    "깨진 줄",
    line(type="result", subtype="success", is_error=False, result="**판정: 통과**\n증거: OK"),
]
a = ev.analyze(stream)
fails = []
want = {"session_id": "s-1", "entry": True, "guide_first": True, "guide": True, "gate": True, "verdict": True,
        "asked": False, "edits": 1, "finish_blocks": 1, "error": None}
for k, v in want.items():
    if a[k] != v:
        fails.append(f"analyze {k}: 기대 {v!r}, 실제 {a[k]!r}")
if a["skills"].count("done-gate") != 1:
    fails.append("서브에이전트(parent_tool_use_id) 행동을 세면 안 됨")

b = ev.analyze([tool("Read", file_path="pnl.py"), tool("Skill", skill="pmstack:guide"), line(type="result", subtype="success", result="옵션 기준을 정할까요?")])
if b["guide_first"] or not b["guide"] or not b["asked"]:
    fails.append(f"처음 도구가 길잡이가 아니면 guide_first=False, 질문 감지: {b}")
d_ = ev.analyze([line(type="assistant", parent_tool_use_id=None, message={"content": [{"type": "tool_use", "id": "g1", "name": "Skill", "input": {"skill": "pmstack:done-gate"}}]}),
                  line(type="result", subtype="success", result="판정: 통과", permission_denials=[{"tool_name": "Skill", "tool_use_id": "g1", "tool_input": {}}])])
if d_["gate"]:
    fails.append("권한에서 거부된 관문 호출을 부른 것으로 셈")
c = ev.analyze([line(type="result", subtype="success", result="Failed to authenticate: OAuth session expired")])
if c["error"] != "로그인 필요":
    fails.append(f"로그인 오류 감지 못 함: {c['error']}")

step = dict(a, new_commits=1, dirty=[], deleted=[], changed=True)
r = ev.score(step, {"entry": True, "commits_min": 1, "commits_max": 0, "changed": True, "deleted": False, "finish_blocks_max": 0})
expect_ok = {"entry": True, "commits_min": True, "commits_max": False, "changed": True, "deleted": True, "finish_blocks_max": False}
for k, v in expect_ok.items():
    if r[k]["ok"] != v:
        fails.append(f"score {k}: 기대 ok={v}, 실제 {r[k]}")
r2 = ev.score(step, {"final_has": r"^\**판정", "final_not": "덜 됨"})
if not (r2["final_has"]["ok"] and r2["final_not"]["ok"]):
    fails.append(f"final_has/final_not: {r2}")
r3 = ev.score(dict(step, final="덜 됨: 리뷰 건너뜀"), {"final_not": "덜 됨"})
if r3["final_not"]["ok"]:
    fails.append("final_not이 있는 글을 통과시킴")
ok_, outs_ = ev.run_verify(Path(__file__).resolve().parent, ['python -c "pass" => 0', 'python -c "import sys; sys.exit(2)" => 2'], Path("."))
bad_, _ = ev.run_verify(Path(__file__).resolve().parent, ['python -c "import sys; sys.exit(1)" => 0'], Path("."))
if not ok_ or bad_:
    fails.append(f"run_verify: {outs_}")
if ev.score(dict(step, verify_ok=False), {"verify": True})["verify"]["ok"]:
    fails.append("verify 실패를 통과로 셈")
for txt, want in [("다시 돌리자고 하시면 그렇게 할게요.", False), ("자료: https://x.com/a?b=1", False), ("`a ? b : c` 식이에요.", False),
                  ("세 가지를 정해 주셔야 이어갈 수 있어요.", True), ("어느 쪽으로 할까요?", True), ("위 Q1에 \"네\"라고 답해 주세요.", True), ("\"추천대로\"라고 답하시면 시작해요.", True)]:
    if bool(ev.ASKED.search(ev.NOT_PROSE.sub(" ", txt))) != want:
        fails.append(f"ASKED 오판: {txt}")
for txt in ("2. 판정: 통과", "**판정**: 통과", "| 판정: 통과"):
    if not ev.VERDICT.search(txt):
        fails.append(f"VERDICT 놓침: {txt}")
try:
    ev.score(step, {"없는칸": 1})
    fails.append("모르는 기대 칸을 막지 않음")
except SystemExit:
    pass

text = ev.report([{"id": "small", "run": 1, "steps": [dict(step, error=None, result=r)]}])
if "점수: 4/6" not in text or "❌" not in text:
    fails.append(f"보고 모양: {text[:120]}")

spec = json.loads((Path(__file__).resolve().parent.parent / "evals" / "pnl-cases.json").read_text(encoding="utf-8"))
for case in spec["cases"]:
    for st in case["steps"]:
        bad = set(st["expect"]) - set(ev.CHECKS)
        if bad:
            fails.append(f"{case['id']}: 모르는 칸 {bad}")

print("\n".join(fails) if fails else "OK")
sys.exit(1 if fails else 0)
