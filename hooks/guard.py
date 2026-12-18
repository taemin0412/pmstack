"""pmstack 지우기 검사 훅(PreToolUse, Bash·PowerShell).

길잡이 규칙 "지우기 전에 쓰는 곳을 찾아 보고, 쓰는 곳이 있거나 되살릴 수 없으면 묻는다"를 강제한다.
- rm·rmdir·git rm·git clean·Remove-Item·del·rd 로 저장소 안 파일을 지우려 하면 검사한다.
- 막는 것: 다른 추적 파일이 그 이름을 단어로 쓰는 추적 파일, 이번 요청 전부터 있던 추적 안 되는 파일(되살릴 수 없음),
  추적 파일이 든 폴더 통째, git clean이 지울 파일. 이번 차례에 막고 쓰는 곳·이유를 돌려준다(사람에게 보여 주며 물으라고).
- 통과: 이번 요청 뒤에 새로 만든 파일, .gitignore에 걸린 산출물, 시험 찌꺼기, 저장소 밖, 쓰는 곳 없는 추적 파일.
- 사람이 그 뒤에 새 요청(답)을 보냈고 그 답이 "지우지 마"류가 아니면 같은 것을 다시 지우려 할 때 허락한다.
- PMSTACK_GUARD_OFF=1 이면 끈다. 무엇이든 실패하면 막지 않는다.
"""
import glob
import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turnstate  # noqa: E402

SPLIT = re.compile(r"&&|\|\||[;|\n]")
PREFIX = re.compile(r"^(?:(?:then|do|else|time|sudo|command|env)\s+|[A-Za-z_]\w*=\S*\s+)+")
DELETE = re.compile(r"^(?:rm|rmdir|git\s+rm|Remove-Item|ri|del|erase|rd)\b", re.I)
CLEAN = re.compile(r"^git\s+(?:-C\s+\S+\s+)?clean\b")
CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".mjs"}
NEG = re.compile(r"지우지\s*마|안\s*돼|하지\s*마|멈춰|취소|그만|놔\s*둬|그대로\s*둬|\bno\b|\bstop\b", re.I)


def norm(raw: str) -> str:
    """Git Bash의 /c/… 경로와 ~를 윈도 경로로."""
    raw = raw.strip("\"'")
    m = re.match(r"^/([a-zA-Z])(/.*)?$", raw)
    if m:
        return f"{m.group(1).upper()}:{m.group(2) or '/'}"
    return os.path.expanduser(raw)


def words_of(part: str) -> list:
    try:
        return shlex.split(part, posix="\\" not in part)  # 윈도 경로(\)는 그대로 둔다
    except ValueError:
        return part.split()


def parse(command: str, cwd: str) -> tuple:
    """(지울 대상 [(경로, 그때의 폴더)], git clean 명령 [(낱말들, 폴더)])."""
    targets, cleans = [], []
    here = cwd
    for part in SPLIT.split(command):
        part = PREFIX.sub("", part.strip())
        if not part:
            continue
        w = words_of(part)
        if w and w[0] in ("cd", "Set-Location", "pushd") and len(w) > 1:
            here = str((Path(here) / norm(w[-1])).resolve())
            continue
        if CLEAN.match(part):
            cleans.append((w, here))
            continue
        if not DELETE.match(part):
            continue
        skip = 2 if w[:2] == ["git", "rm"] else 1
        take_next = False
        for x in w[skip:]:
            if take_next or x == "--" or not x.startswith("-"):
                if x != "--":
                    targets.extend((p, here) for p in x.split(",") if p)
                take_next = False
            elif x.lower() in ("-path", "-literalpath"):
                take_next = True
    return targets, cleans


def users_of(top: str, rel: str) -> list:
    """다른 추적 파일 중 이 파일 이름(코드면 확장자 뺀 이름도)을 단어로 쓰는 것."""
    name = Path(rel).name
    pats = ["-e", name]
    stem, ext = os.path.splitext(name)
    if ext in CODE_EXT and len(stem) >= 3:
        pats += ["-e", stem]
    out = turnstate.git(top, "grep", "-l", "-z", "-w", "-F", *pats)
    return [u for u in (out or "").split("\0") if u and u != rel]


def problems(top: str, targets: list, cleans: list, start_untracked: set) -> list:
    found = []
    root = Path(top).resolve()
    paths = []
    for raw, here in targets:
        p = norm(raw)
        if any(ch in p for ch in "*?["):
            paths += glob.glob(str(Path(here) / p), recursive=True)  # 펼쳐서 하나씩 본다(없으면 건너뜀)
        else:
            paths.append(str(Path(here) / p))
    for raw in paths:
        p = Path(raw).resolve()
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            continue  # 저장소 밖
        if not rel or rel == "." or rel.split("/")[0] in (".git", ".scratch", ".claude") or turnstate.JUNK.search(rel + ("/" if p.is_dir() else "")):
            continue
        if turnstate.git(top, "check-ignore", "-q", rel) is not None:
            continue  # .gitignore에 걸린 산출물(check-ignore는 걸리면 종료 0)
        if p.is_dir():
            inside = turnstate.git(top, "ls-files", "-z", rel) or ""
            n = len([x for x in inside.split("\0") if x])
            olds = [u for u in start_untracked if u.startswith(rel + "/")]
            if n or olds:
                found.append(f"`{rel}/`: 폴더를 통째로 지움(추적 파일 {n}개, 되살릴 수 없는 파일 {len(olds)}개)")
            continue
        if turnstate.git(top, "ls-files", "--error-unmatch", rel) is None:
            if rel in start_untracked:
                found.append(f"`{rel}`: git이 추적하지 않아 지우면 되살릴 수 없음")
            continue  # 이번 요청 뒤에 새로 만든 파일
        refs = users_of(top, rel)
        if refs:
            found.append(f"`{rel}`: 다른 파일이 이 이름을 씀 → {', '.join(refs[:5])}")
    for w, here in cleans:
        flags = "".join(x[1:] for x in w[2:] if re.fullmatch(r"-[a-zA-Z]+", x)).replace("f", "")
        rest = [x for x in w[2:] if not x.startswith("-")]
        dry = turnstate.git(here, "clean", "-n", *(["-" + flags] if flags else []), *rest)
        gone = [ln[len("Would remove "):] for ln in (dry or "").splitlines() if ln.startswith("Would remove ")]
        gone = [g for g in gone if not turnstate.JUNK.search(g)]
        if gone:
            found.append(f"`git clean`이 추적 안 되는 파일 {len(gone)}개를 영구히 지움 → {', '.join(gone[:5])}")
    return found


def main() -> int:
    if os.environ.get("PMSTACK_GUARD_OFF") == "1":
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if data.get("tool_name") not in ("Bash", "PowerShell"):
            return 0
        command = str((data.get("tool_input") or {}).get("command", ""))
        cwd = str(data.get("cwd") or os.getcwd())
        targets, cleans = parse(command, cwd)
        if not targets and not cleans:
            return 0
        top = turnstate.toplevel(cwd)
        if not top:
            return 0
        sid = str(data.get("session_id") or "")
        state = turnstate.load(sid) or {}
        found = problems(top, targets, cleans, set(state.get("untracked") or []))
        if not found:
            return 0
        warned = turnstate.load(sid, "warned") or {}
        key = "|".join(sorted(found))
        ts, answer = state.get("ts"), state.get("prompt") or ""
        if key in warned and warned[key] != ts and not NEG.search(answer):
            return 0  # 앞 요청에서 이미 막고 물었고, 사람이 그 뒤에 지워도 된다는 쪽으로 답했다
        warned[key] = ts
        if sid:
            turnstate.save(sid, warned, "warned")
    except Exception:  # 검사 도구가 고장 나도 사람의 일을 막지 않는다.
        return 0
    reason = (
        "[pmstack 지우기 검사] 지우기 전에 사람에게 물어야 한다(길잡이 \"크기보다 먼저 본다\"). 지우지 말고 아래를 사람에게 보여 주며 "
        "지워도 되는지 묻고 이번 차례를 끝내라. 사람이 지우라고 답하면 다음 차례에 같은 명령이 허락된다.\n- " + "\n- ".join(found)
    )
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
