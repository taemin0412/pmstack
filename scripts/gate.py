"""관문: 티켓의 ```check 명령과 명세의 ```smoke 조합을 실제로 돌려 판정한다.

사용: python -I -X utf8 gate.py <기능 폴더> [--tickets 01,03] [--no-smoke | --tagged-smoke] [--cwd <저장소>] [--timeout 초] [--json]
- 고르는 티켓: --tickets를 주면 그 티켓들, 안 주면 합쳐진 티켓(merged, done) 전부.
- 명세(<기능 폴더>/spec.md)의 ```smoke 블록: `python pnl.py a.csv {--detail} {--sort pnl} => 0`처럼
  {…}로 묶은 부분을 넣고 빼는 모든 조합(최대 64개)을 돌린다.
- 명령은 셸 없이 하나씩 돌린다(파이프·리다이렉트 안 됨). 같은 명령은 한 번만 돌린다.
- 지우기·내보내기 같은 위험한 모양의 명령은 돌리지 않는다(danger.py).
- --base <커밋>: 티켓의 ```check와 명세의 ```smoke가 그 커밋 때와 다르면 돌리지 않는다(확인 몰래 약화 막기).
- smoke 줄 앞에 `@01,03`을 붙이면 그 티켓들이 모두 merged·done일 때만 돌린다.
판정과 종료 코드: 통과 0 / 실패 1 / BLOCKED 2 (위험 명령, BLOCKED 티켓, 확인 없음, 입력 오류 → 사람이 볼 일).
"""

import argparse
import itertools
import json
import locale
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tickets as T  # noqa: E402
from danger import danger_reason, split_command  # noqa: E402

MERGED = {"merged", "done"}
MAX_COMBOS = 64
OPTIONAL = re.compile(r"\{([^{}]+)\}")
SMOKE_TAG = re.compile(r"@(?P<ids>\d+(?:\s*,\s*\d+)*)\s+(?P<command>\S.*)")



@dataclass
class Result:
    kind: str  # check | smoke
    command: str
    exit_expected: int
    expect: str | None
    tickets: list[str] = field(default_factory=list)
    exit: int | None = None
    passed: bool = False
    refused: bool = False
    output: str = ""


class GateError(Exception):
    """관문을 돌릴 수 없다(입력·확인 방법이 고장). 판정은 BLOCKED."""


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        encoding = locale.getencoding() if hasattr(locale, "getencoding") else locale.getpreferredencoding(False)
        return data.decode(encoding, errors="replace")


def run(result: Result, cwd: Path, timeout: float) -> None:
    reason = danger_reason(result.command)
    if reason:
        result.refused, result.output = True, f"돌리지 않음: {reason}"
        return
    words = split_command(result.command)
    words[0] = shutil.which(words[0], path=os.environ.get("PATH")) or words[0]  # npm.cmd 같은 것도 찾는다
    if words[0].lower().endswith((".cmd", ".bat")) and any(set(a) & set('&|<>^%!"') for a in words[1:]):
        result.refused, result.output = True, "돌리지 않음: .cmd/.bat 인자에 cmd 특수 문자가 있어요"
        return
    try:
        proc = subprocess.run(words, cwd=cwd, capture_output=True, timeout=timeout,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        result.output = f"시간 초과({timeout:g}초)"
        return
    except OSError as e:
        result.output = f"실행할 수 없어요: {e}"
        return
    result.exit = proc.returncode
    out = decode(proc.stdout or b"") + decode(proc.stderr or b"")
    result.output = out[-2000:]
    result.passed = proc.returncode == result.exit_expected and (result.expect is None or result.expect in out)


def expand(command: str) -> list[str]:
    groups = OPTIONAL.findall(command)
    if 2 ** len(groups) > MAX_COMBOS:
        raise GateError(f"smoke 조합이 너무 많아요({2 ** len(groups)}개). {{…}}를 줄여 {MAX_COMBOS}개 이하로 해요: {command}")
    commands = []
    for picks in itertools.product([False, True], repeat=len(groups)):
        it = iter(picks)
        text = OPTIONAL.sub(lambda m: m.group(1) if next(it) else "", command)
        commands.append(" ".join(text.split()))
    return commands


def feature_dir(folder: Path) -> Path:
    return folder.parent if folder.name == "issues" else folder


def repo_root(start: Path) -> Path:
    for p in [start, *start.parents]:
        if (p / ".git").exists():
            return p
    return Path.cwd()


def smoke_results(feature: Path, merged: set[str], known: set[str], tagged_only: bool = False) -> tuple[list[Result], list[str]]:
    """명세의 smoke 줄을 조합으로 펼친다. `@01,03 <줄>`은 그 티켓들이 모두 합쳐졌을 때만 돌린다.
    tagged_only면 태그 없는 줄은 건너뛴다(merger 관문: 아직 안 합친 티켓의 기능이 필요할 수 있음)."""
    spec = feature / "spec.md"
    if not spec.is_file():
        return [], []
    doc = T.Doc(spec.read_text(encoding="utf-8-sig"))
    problems: list[str] = []
    results: list[Result] = []
    waiting: list[str] = []
    for fence in doc.fences:
        if fence.group("info").strip() != "smoke":
            continue
        for line in fence.group("body").splitlines():
            line = line.strip()
            tag = SMOKE_TAG.fullmatch(line)
            needs = [T.norm_id(x) for x in tag.group("ids").split(",")] if tag else []
            unknown = [i for i in needs if i not in known]
            if unknown:
                problems.append(f"없는 티켓 {', '.join(unknown)}: {line}")
                continue
            checks = T.parse_checks([tag.group("command") if tag else line], problems)
            if tagged_only and not tag:
                waiting += [f"{line} (태그 없음: 통합 관문에서 돈다)"] if checks else []
                continue
            if not all(i in merged for i in needs):
                waiting += [line] if checks else []
                continue
            results += [Result("smoke", cmd, c.exit, c.expect) for c in checks for cmd in expand(c.command)]
    if problems:
        raise GateError("명세의 smoke 블록: " + "; ".join(problems))
    return results, waiting


def at_base(base: str, path: Path) -> str | None:
    """기준 커밋 때 그 파일의 내용. 그때 없었으면 None."""
    run = subprocess.run(["git", "-C", str(path.parent), "show", f"{base}:./{path.name}"], capture_output=True)
    return decode(run.stdout).lstrip("\ufeff") if run.returncode == 0 else None


def check_list(text: str | None, info: str) -> list[tuple]:
    """글에서 ```<info> 블록의 확인 줄을 (명령, 종료 코드, 글자)로 모은다."""
    if text is None:
        return []
    bodies = [f.group("body") for f in T.Doc(text).fences if f.group("info").strip() == info]
    return [(c.command, c.exit, c.expect) for c in T.parse_checks(bodies, [])]


def verify_base(base: str, folder: Path) -> None:
    run = subprocess.run(["git", "-C", str(folder), "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"],
                         capture_output=True)
    if run.returncode != 0:
        raise GateError(f"기준 커밋 '{base}'을 찾을 수 없어요")


def gate(folder: Path, picked: list[str] | None, smoke: bool, cwd: Path | None, timeout: float,
         base: str | None = None, tagged_only: bool = False) -> dict:
    """base가 있으면, 확인 방법(```check, 명세의 ```smoke)이 그 커밋 때와 다를 때 돌리지 않고 BLOCKED."""
    if base:
        verify_base(base, folder)
    tickets = T.load(folder)
    by_id = {t.id: t for t in tickets}
    if picked is not None:
        unknown = [i for i in picked if i not in by_id]
        if unknown:
            raise GateError(f"없는 티켓: {', '.join(unknown)}")
        chosen = [by_id[i] for i in picked]
    else:
        chosen = [t for t in tickets if t.status in MERGED]
    skipped: dict[str, str] = {}
    results: dict[tuple, Result] = {}
    if base:  # 기준 커밋에 있던 티켓을 지우면 관문에서 조용히 빠지지 않게
        issues = T.issues_dir(folder)
        listed = subprocess.run(["git", "-C", str(issues), "ls-tree", "--name-only", base, "./"], capture_output=True)
        for name in decode(listed.stdout).splitlines():
            m = T.TICKET_FILE.fullmatch(Path(name).name)
            if m and T.norm_id(m.group("id")) not in by_id:
                skipped[T.norm_id(m.group("id"))] = f"기준 커밋 {base}에 있던 티켓 파일이 없어졌어요"
    for t in chosen:
        if t.status == "blocked":
            skipped[t.id] = "BLOCKED 티켓이라 돌리지 않음"
            continue
        if t.problems:
            skipped[t.id] = "티켓 양식 오류: " + "; ".join(t.problems)
            continue
        if not t.checks:
            skipped[t.id] = "```check 블록이 없어 확인할 수 없음"
            continue
        if base:
            old = at_base(base, Path(t.path))
            if old is None:
                skipped[t.id] = f"기준 커밋 {base}에 없는 티켓이라 확인 방법을 믿을 수 없음"
                continue
            if check_list(old, "check") != [(c.command, c.exit, c.expect) for c in t.checks]:
                skipped[t.id] = f"확인 방법(```check)이 기준 커밋 {base} 때와 달라요. 사람이 승인했는지 봐야 해요"
                continue
        for c in t.checks:
            key = ("check", c.command, c.exit, c.expect)
            results.setdefault(key, Result("check", c.command, c.exit, c.expect)).tickets.append(t.id)
    if not chosen:
        skipped["-"] = "고른 티켓이 없음(합쳐진 티켓이 없거나 상태를 merged로 바꾸지 않음)"
    merged = {t.id for t in tickets if t.status in MERGED} | {t.id for t in chosen}  # 넘긴 티켓은 합친 것으로 본다(merger는 합친 뒤 상태를 바꾼다)
    spec = feature_dir(folder) / "spec.md"
    if smoke and base:
        now = spec.read_text(encoding="utf-8-sig") if spec.is_file() else None
        if check_list(at_base(base, spec), "smoke") != check_list(now, "smoke"):
            skipped["smoke"] = f"명세의 ```smoke 블록이 기준 커밋 {base} 때와 달라요. 사람이 승인했는지 봐야 해요"
            smoke = False
    smoke_runs, smoke_waiting = smoke_results(feature_dir(folder), merged, set(by_id), tagged_only) if smoke else ([], [])
    ordered = list(results.values()) + smoke_runs
    where = (cwd or repo_root(feature_dir(folder).resolve())).resolve()
    for r in ordered:
        run(r, where, timeout)
    if skipped or any(r.refused for r in ordered) or not ordered:
        verdict = "BLOCKED"
    elif all(r.passed for r in ordered):
        verdict = "통과"
    else:
        verdict = "실패"
    return {"verdict": verdict, "cwd": str(where), "tickets": [t.id for t in chosen], "skipped": skipped, "smoke_skipped": smoke_waiting,
            "results": [asdict(r) for r in ordered]}


def text_report(data: dict) -> str:
    lines = [f"폴더: {data['cwd']}", f"티켓: {', '.join(data['tickets']) or '없음'}"]
    for r in data["results"]:
        mark = "막음" if r["refused"] else ("통과" if r["passed"] else "실패")
        who = f"[{','.join(r['tickets'])}]" if r["tickets"] else "[smoke]"
        lines.append(f"{mark} {who} {r['command']} → 종료 {r['exit']} (기대 {r['exit_expected']}"
                     + (f", '{r['expect']}' 포함" if r["expect"] else "") + ")")
        if not r["passed"]:
            tail = r["output"].strip().splitlines()[-5:]
            lines += [f"    {l}" for l in tail]
    for tid, why in data["skipped"].items():
        lines.append(f"건너뜀 {tid}: {why}")
    for line in data["smoke_skipped"]:
        lines.append(f"smoke 기다림(티켓이 아직 안 합쳐짐): {line}")
    if not data["results"]:
        lines.append("돌릴 확인이 없어요")
    lines.append(f"판정: {data['verdict']}")
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="관문: check·smoke 명령을 돌려 판정", allow_abbrev=False)
    p.add_argument("folder", type=Path)
    p.add_argument("--tickets", help="쉼표로 구분한 티켓 번호(안 주면 merged·done 티켓)")
    p.add_argument("--no-smoke", action="store_true", help="명세의 smoke 조합을 돌리지 않음")
    p.add_argument("--tagged-smoke", action="store_true", help="smoke 중 @NN 태그가 있는 줄만 돌림(merger 관문)")
    p.add_argument("--cwd", type=Path, help="명령을 돌릴 폴더(기본: 기능 폴더가 든 git 저장소)")
    p.add_argument("--base", help="확인 방법을 승인한 커밋(티켓을 만든 커밋). check·smoke가 그때와 다르면 BLOCKED")
    p.add_argument("--timeout", type=float, default=120, help="명령 하나의 시간 제한(초)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    picked = [T.norm_id(x) for x in a.tickets.split(",") if x.strip()] if a.tickets else None
    try:
        data = gate(a.folder, picked, not a.no_smoke, a.cwd, a.timeout, a.base, a.tagged_smoke)
    except (GateError, SystemExit) as e:  # 입력·확인 방법 고장은 사람이 볼 일(BLOCKED)
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        print(f"판정: BLOCKED — {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(data, ensure_ascii=False, indent=2) if a.json else text_report(data))
    sys.exit({"통과": 0, "실패": 1, "BLOCKED": 2}[data["verdict"]])


if __name__ == "__main__":
    main()
