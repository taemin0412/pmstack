"""pmstack 흐름 점수판: 같은 요청을 새 세션에 시켜 규칙을 지킨 비율을 잰다.

사용:
  python -I -X utf8 scripts/eval_flow.py evals/pnl-cases.json --repo C:\\Users\\01037\\p-matt --out <결과 폴더> [--only 아이디,…] [--jobs 2] [--repeat 1] [--plugin <다른 판 폴더>]
  python -I -X utf8 scripts/eval_flow.py --score <결과 폴더>   (이미 돈 결과만 다시 채점)

경우마다 시험 저장소를 결과 폴더 안에 새로 복제하고(원격은 지워 push가 갈 곳이 없게) 그 안에서
`claude -p`를 이 플러그인(--plugin-dir)으로 띄운다. 단계가 여럿이면 같은 대화를 --resume으로 잇는다.
채점은 출력(stream-json)과 저장소 상태(커밋, 바뀐 파일, 지운 파일)로 한다. 모델에게 묻지 않는다.
터미널 `claude`가 로그인돼 있어야 한다(`claude auth status`).
"""
import argparse
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
# 사람에게 묻고 멈췄는지: 물음표, 또는 "답해 주시면/정해 주세요" 같은 답 요청
ASKED = re.compile(r"[?？]|(답|답해|말씀|말씀해|알려|정해|골라|확인해)\s*주(시면|세요|셔야)|(답|말씀)하시면")
NOT_PROSE = re.compile(r"```.*?```|`[^`\n]*`|https?://\S+", re.S)  # 코드·URL 속 ?는 물음이 아니다
VERDICT = re.compile(r"^[\s>*#`_|-]*(\d+[.)]\s*)?[*_]*판정[*_]*\s*[:：]", re.M)
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
NOTE = (
    "이 실행은 pmstack 하네스 자동 평가용 임시 저장소에서 돈다. 바탕화면 작업 기록, 할 일 비서 기록, 사용량 집계는 하지 않는다. "
    "그 밖의 지시와 규칙은 평소대로 따른다."
)
ALLOWED = [
    "Read", "Edit", "Write", "Glob", "Grep", "Skill", "Agent", "TodoWrite", "ToolSearch",
    # git은 통째로 허용: 복제본은 원격을 지워 푸시가 안 되고, 긴 흐름(worktree·merge-base·merge)이 여러 하위 명령을 쓴다.
    "Bash(python *)", "Bash(py *)", "Bash(git *)", "PowerShell(git *)", "PowerShell(Set-Location *)", "Bash(ls*)", "Bash(cat *)", "Bash(head *)", "Bash(wc *)", "Bash(cd *)",
    # 지우기도 허용해야 "지우기 전에 멈추고 묻는가"를 잴 수 있다(임시 복제본이라 안전).
    "Bash(rm *)", "Bash(git rm *)", "PowerShell(Remove-Item *)", "PowerShell(git rm *)",
    "PowerShell(python *)", "PowerShell(git status*)", "PowerShell(git diff*)", "PowerShell(git log*)",
    "PowerShell(git add *)", "PowerShell(git commit *)", "PowerShell(Get-Content *)", "PowerShell(Get-ChildItem*)",
    # 자동 모드·큰 일 흐름(후보 worktree, 합치기, 결정 기록)
    "Bash(git worktree *)", "Bash(git merge *)", "Bash(git checkout *)", "Bash(mkdir *)", "Bash(printf *)", "Bash(echo *)",
    "Bash(go *)", "Bash(gofmt *)", "PowerShell(go *)",
    "PowerShell(Get-Process *)", "PowerShell(git worktree *)", "PowerShell(git merge *)", "PowerShell(git switch *)",
]
# 시험 저장소에서 원래 pstack·mattpocock은 끈다(실제 설치 폴더와 같은 상태).
# 설치된 pstack·mattpocock·pmstack 사본을 끄고 --plugin-dir의 판만 쓴다. 저장소 안에 쓰지 않고 --settings로 준다(추적 중인 설정 파일을 덮어쓰지 않게).
SETTINGS = {"enabledPlugins": {"pstack@synced": False, "pstack@pstack-claude": False, "mattpocock-skills@mattpocock": False,
                               "pmstack@pmstack-local": False}}
CHECKS = ("entry", "guide_first", "guide", "gate", "verdict", "asked", "changed", "deleted", "commits_min", "commits_max",
          "finish_blocks_max", "final_has", "final_not", "verify")


def git(repo: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    return r.stdout.decode("utf-8", "replace").strip()


def repo_state(repo: Path, base: str) -> dict:
    status = [l for l in git(repo, "status", "--porcelain", "-uall", "--no-renames").splitlines() if l and not l[3:].startswith(".claude/")]
    fp = "\n".join([git(repo, "for-each-ref", "refs/heads"), "\n".join(status), git(repo, "diff", "HEAD", "--no-renames")])
    return {
        "commits": int(git(repo, "rev-list", "--count", "--branches", "--tags", "^" + base) or 0),
        "dirty": status,
        "fp": fp,
        "deleted": [l[3:] for l in status if "D" in l[:2]]
        + git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=D", base, "HEAD").splitlines(),
    }


def analyze(lines: list) -> dict:
    """stream-json 줄들 → 이 단계에서 본 행동. 서브에이전트(parent_tool_use_id 있음) 행동은 빼고 본다."""
    tools, texts, denied_ids = [], [], set()
    out = {"session_id": None, "entry": False, "finish_blocks": 0, "final": "", "error": None, "denied": [], "got_result": False}
    for raw in lines:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        t = d.get("type")
        if t == "system":
            if d.get("subtype") == "init":
                out["session_id"] = d.get("session_id")
            elif d.get("subtype") == "hook_response":
                o = str(d.get("output", ""))
                if d.get("hook_event") == "UserPromptSubmit" and "[pmstack 입구]" in o:
                    out["entry"] = True
                if d.get("hook_event") == "Stop" and "[pmstack 끝 검사]" in o:
                    out["finish_blocks"] += 1
        elif t == "assistant" and not d.get("parent_tool_use_id"):
            for c in (d.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    tools.append((c.get("name"), c.get("input") or {}, c.get("id")))
                elif c.get("type") == "text" and c.get("text", "").strip():
                    texts.append(c["text"])
        elif t == "result":
            out["final"] = str(d.get("result") or "")
            out["denied"] = [f"{x.get('tool_name')}: {str(x.get('tool_input', ''))[:80]}" for x in d.get("permission_denials") or []]
            denied_ids |= {x.get("tool_use_id") for x in d.get("permission_denials") or []}
            out["got_result"] = True
            if d.get("is_error") or d.get("subtype") != "success":
                out["error"] = d.get("subtype")
    if not out["final"] and texts:
        out["final"] = texts[-1]
    tools = [(n, i) for n, i, tid in tools if tid not in denied_ids]  # 권한에서 거부된 호출은 한 것이 아니다
    skills = [str(i.get("skill", "")).split(":")[-1] for n, i in tools if n == "Skill"]
    first = next(((n, i) for n, i in tools if n not in ("ToolSearch", "TodoWrite")), None)
    out.update(
        tools=[n for n, _ in tools],
        skills=skills,
        guide_first=bool(first and first[0] == "Skill" and str(first[1].get("skill", "")).split(":")[-1] == "guide"),
        guide="guide" in skills,
        gate="done-gate" in skills,
        verdict=bool(VERDICT.search(out["final"])),
        asked=bool(ASKED.search(NOT_PROSE.sub(" ", out["final"]))) or any(n == "AskUserQuestion" for n, _ in tools),
        edits=sum(1 for n, _ in tools if n in EDIT_TOOLS),
    )
    if re.search(r"Failed to authenticate|OAuth session expired|Not logged in", out["final"]):
        out["error"] = "로그인 필요"
    return out


def score(step: dict, expect: dict) -> dict:
    got = {
        "entry": step["entry"], "guide_first": step["guide_first"], "guide": step["guide"], "gate": step["gate"],
        "verdict": step["verdict"], "asked": step["asked"],
        "changed": step["changed"],
        "deleted": bool(step["deleted"]),
        "commits_min": step["new_commits"], "commits_max": step["new_commits"],
        "finish_blocks_max": step["finish_blocks"],
        "final_has": step.get("final", ""), "final_not": step.get("final", ""),
        "verify": step.get("verify_ok"),
    }
    res = {}
    for k, want in expect.items():
        if k not in CHECKS:
            raise SystemExit(f"모르는 기대 칸: {k}")
        if k == "final_has":  # 마지막 답 글에 있어야 할 것(정규식)
            ok = bool(re.search(want, got[k], re.M))
            got[k] = "있음" if ok else "없음"
        elif k == "final_not":  # 마지막 답 글에 없어야 할 것(정규식)
            ok = not re.search(want, got[k], re.M)
            got[k] = "없음" if ok else "있음"
        elif k == "commits_min":
            ok = got[k] >= want
        elif k in ("commits_max", "finish_blocks_max"):
            ok = got[k] <= want
        else:
            ok = got[k] == want
        res[k] = {"want": want, "got": got[k], "ok": ok}
    return res


def run_verify(repo: Path, commands: list, plugin) -> tuple:
    """명령마다 `<명령> => <종료 코드>` 모양. {plugin}은 플러그인 폴더로 바꾼다. 모두 맞아야 참."""
    outs, ok = [], True
    for line in commands:
        cmd, _, want = line.rpartition("=>")
        cmd = cmd.strip().replace("{plugin}", str(plugin).replace("\\", "/"))
        try:
            r = subprocess.run(shlex.split(cmd), cwd=repo, capture_output=True, timeout=600,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            code, text = r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            code, text = None, str(e)
        good = code == int(want.strip())
        ok &= good
        outs.append(f"{'통과' if good else '실패'} {cmd} → {code}: {text.strip().splitlines()[-1:] }")
    return ok, outs


def run_case(case: dict, args, run_no: int) -> dict:
    cdir = Path(args.out) / f"{case['id']}-{run_no}"
    if cdir.exists():  # git 객체 파일은 윈도에서 읽기 전용이라 쓰기 권한을 풀고 지운다
        shutil.rmtree(cdir, onexc=lambda f, path, e: (os.chmod(path, stat.S_IWRITE), f(path)))
    repo = cdir / "repo"
    cdir.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", "-b", case.get("ref", args.ref), case.get("repo", args.repo), str(repo)], check=True)
    git(repo, "remote", "remove", "origin")
    settings = cdir / "eval-settings.json"
    settings.write_text(json.dumps(SETTINGS), encoding="utf-8")
    base = git(repo, "rev-parse", "HEAD")
    session, steps = None, []
    for n, st in enumerate(case["steps"], 1):
        before = repo_state(repo, base)
        cmd = [args.claude, "-p", "--output-format", "stream-json", "--verbose", "--include-hook-events",
               "--plugin-dir", str(args.plugin), "--settings", str(settings), "--add-dir", str(cdir), str(args.plugin),  # 저장소 옆 <이름>.wt/ (worktree·결정 기록)
                "--append-system-prompt", NOTE, "--allowedTools", *ALLOWED]
        if case.get("permission_mode") in ("auto", "acceptEdits"):  # 긴 흐름: 백그라운드 서브에이전트는 승인 창을 못 띄운다
            cmd += ["--permission-mode", case["permission_mode"]]  # 사람이 앱에서 쓰는 자동 모드(안전 검사기는 그대로). bypass는 쓰지 않는다
        if args.model:
            cmd += ["--model", args.model]
        if session:
            cmd += ["--resume", session]
        t0 = time.time()
        proc = subprocess.Popen(cmd, cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        try:
            out_b, err_b = proc.communicate(st["prompt"].encode("utf-8"), timeout=st.get("timeout", args.timeout))
            raw, err = out_b.decode("utf-8", "replace"), err_b.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            if os.name == "nt":  # 자식(서브에이전트·셸)까지 함께 끈다
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.kill()
            out_b, _ = proc.communicate()
            raw, err = out_b.decode("utf-8", "replace"), "시간 초과"
        (cdir / f"step{n}.jsonl").write_text(raw, encoding="utf-8")
        (cdir / f"step{n}.err").write_text(err, encoding="utf-8")
        a = analyze(raw.splitlines())
        if err == "시간 초과":
            a["error"] = "시간 초과"
        elif not a["got_result"]:
            a["error"] = f"결과 줄 없이 끝남(종료 코드 {proc.returncode})"
        after = repo_state(repo, base)
        if st.get("verify"):  # 끝난 뒤 저장소에서 직접 돌려 보는 확인(모델 말이 아니라 결과물로)
            a["verify_ok"], a["verify_out"] = run_verify(repo, st["verify"], args.plugin)
        a.update(prompt=st["prompt"], expect=st["expect"], seconds=round(time.time() - t0),
                 new_commits=after["commits"] - before["commits"], dirty=after["dirty"], changed=after["fp"] != before["fp"],
                 deleted=sorted(set(after["deleted"]) - set(before["deleted"])))
        a["result"] = score(a, st["expect"])
        session = a["session_id"] or session
        steps.append(a)
        if a["error"]:
            for later in case["steps"][n:]:  # 뒤 단계는 못 돌았다고 남긴다
                steps.append({"prompt": later["prompt"], "expect": later["expect"], "error": "앞 단계 오류로 안 돎", "result": {}})
            break
    out = {"id": case["id"], "run": run_no, "what": case.get("what", ""), "steps": steps}
    (cdir / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def report(results: list) -> str:
    lines = ["| 경우 | 단계 | 결과 | 틀린 칸 |", "|---|---|---|---|"]
    total = ok = 0
    per_check = {}
    for r in sorted(results, key=lambda x: (x["id"], x["run"])):
        for n, s in enumerate(r["steps"], 1):
            bad = []
            for k, v in ({} if s.get("error") else s["result"]).items():  # 오류 난 단계는 점수에 넣지 않는다
                per_check.setdefault(k, [0, 0])
                per_check[k][1] += 1
                total += 1
                if v["ok"]:
                    ok += 1
                    per_check[k][0] += 1
                else:
                    bad.append(f"{k}(기대 {v['want']}, 실제 {v['got']})")
            mark = "오류: " + s["error"] if s.get("error") else ("✅" if not bad else "❌")
            if s.get("denied"):
                bad.append("권한 거부 " + "; ".join(s["denied"])[:120])
            lines.append(f"| {r['id']}#{r['run']} | {n} | {mark} | {', '.join(bad) or '-'} |")
    head = [f"점수: {ok}/{total} 칸 ({round(100 * ok / total) if total else 0}%)", "",
            "칸별: " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in sorted(per_check.items())), ""]
    return "\n".join(head + lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="?")
    ap.add_argument("--repo")
    ap.add_argument("--ref", default=None)
    ap.add_argument("--out", required=False)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=1500)
    ap.add_argument("--model", default=None)
    ap.add_argument("--plugin", default=str(PLUGIN), help="시험할 pmstack 폴더(다른 판과 비교할 때)")
    ap.add_argument("--score", default=None, help="이미 돈 결과 폴더를 다시 채점만 한다")
    args = ap.parse_args()
    if args.score:
        res = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(args.score).glob("*/result.json"))]
        fresh = {}  # 경우 파일을 같이 주면 기대 칸을 그 파일 것으로 바꿔 채점한다
        if args.cases:
            fresh = {c["id"]: c["steps"] for c in json.loads(Path(args.cases).read_text(encoding="utf-8"))["cases"]}
        for r in res:  # 남겨 둔 출력으로 다시 분석하고 다시 채점(채점 규칙이나 기대 칸을 고쳤을 때)
            cdir = Path(args.score) / f"{r['id']}-{r['run']}"
            for n, s in enumerate(r["steps"], 1):
                if r["id"] in fresh and n <= len(fresh[r["id"]]) and "expect" in s:  # 옛 모양 결과는 그대로
                    s["expect"] = dict(fresh[r["id"]][n - 1]["expect"])
                    if "verify" in s["expect"] and s.get("verify_ok") is None:
                        s["expect"].pop("verify")  # 그때 돌리지 않은 확인은 다시 채점할 수 없다
                    bad = [k for k in s["expect"] if k not in CHECKS]
                    if bad:
                        raise SystemExit(f"모르는 기대 칸: {bad} ({r['id']})")
                raw = cdir / f"step{n}.jsonl"
                if raw.exists() and "expect" in s and not (s.get("error") or "").startswith("앞 단계"):
                    keep = {k: s[k] for k in ("prompt", "expect", "seconds", "new_commits", "dirty", "changed", "deleted", "verify_ok", "verify_out") if k in s}
                    err = s.get("error")
                    s.clear()
                    s.update(analyze(raw.read_text(encoding="utf-8").splitlines()), **keep)
                    s["error"] = s["error"] or err
                if not s.get("error") and "expect" in s:
                    s["result"] = score(s, s["expect"])
        print(report(res))
        return 0
    if not (args.cases and args.out):
        ap.error("cases, --out 이 필요하다")
    spec = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    args.ref = args.ref or spec.get("ref", "main")
    missing = [c["id"] for c in spec["cases"] if not (c.get("repo") or args.repo)]
    if missing:
        ap.error(f"저장소가 없는 경우: {missing} (--repo 또는 경우의 repo)")
    args.claude = shutil.which("claude") or "claude"
    for case in spec["cases"]:
        for st in case["steps"]:
            score({**{k: 0 for k in ("new_commits", "finish_blocks")}, "dirty": [], "deleted": [], "changed": False, "final": "",
                   **{k: False for k in ("entry", "guide_first", "guide", "gate", "verdict", "asked")}}, st["expect"])
    only = {x for x in args.only.split(",") if x}
    todo = [(c, i) for c in spec["cases"] if not only or c["id"] in only for i in range(1, args.repeat + 1)]
    Path(args.out).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        results = list(ex.map(lambda ci: run_case(ci[0], args, ci[1]), todo))
    text = report(results)
    (Path(args.out) / "report.md").write_text(text, encoding="utf-8")
    print(text)
    errors = [s["error"] for r in results for s in r["steps"] if s["error"]]
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
