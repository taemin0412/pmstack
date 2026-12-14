"""관문: 티켓의 ```check 명령과 명세의 ```smoke 조합을 실제로 돌려 판정한다.

사용: python -I -X utf8 gate.py <기능 폴더> [--tickets 01,03] [--no-smoke | --tagged-smoke | --red | --witness <폴더> [--preview <명령>]...] [--reapprove 02] [--cwd <저장소>] [--timeout 초] [--json]
- 고르는 티켓: --tickets를 주면 그 티켓들, 안 주면 합쳐진 티켓(merged, done) 전부.
- 명세(<기능 폴더>/spec.md)의 ```smoke 블록: `python pnl.py a.csv {--detail} {--sort pnl} => 0`처럼
  {…}로 묶은 부분을 넣고 빼는 모든 조합(최대 64개)을 돌린다.
- 명령은 셸 없이 하나씩 돌린다(파이프·리다이렉트 안 됨). 같은 명령은 한 번만 돌린다.
- 지우기·내보내기 같은 위험한 모양의 명령은 돌리지 않는다(danger.py).
- --base <커밋>: 티켓의 ```check와 명세의 ```smoke가 그 커밋 때와 다르면 돌리지 않는다(확인 몰래 약화 막기).
- smoke 줄 앞에 `@01,03`을 붙이면 그 티켓들이 모두 merged·done일 때만 돌린다.
- --red: 구현 전 빨간 확인(안 끝난 티켓의 check가 이미 다 통과하면 사람이 볼 일).
- --witness <폴더>: 증인 검사. 작업 트리 복사본(.git·무시 파일 포함 통째로)에 <폴더>의 시험 구현 파일을 같은 경로로 덮어쓰고, 고른 티켓
  (기본: BLOCKED 아닌 전부)의 check·smoke를 함께 돌린다. 통과하면 그 확인들은 함께 될 수 있다. 작업 트리는 그대로다.
  티켓·명세와 (git이면) 커밋 안 된 파일은 덮어쓰지 않는다. --preview "<명령>"(여러 번)은 그 복사본에서 돌린 출력을
  판정과 무관하게 보여 준다(티켓 승인 때 "이렇게 나올 거예요" 미리보기).
--red의 종료 코드: 모든 티켓이 빨강·면제면 0, 아니면 1, 입력 오류 2.
--reapprove <번호>(--red·--witness와 함께): 사람이 다시 승인하려고 고치는 BLOCKED 티켓을 BLOCKED가 아닌 것처럼 본다
  (그 티켓의 BLOCKED 절은 사람이 승인한 뒤 지운다). 이름을 준 티켓만이고, BLOCKED가 아닌 티켓을 주면 입력 오류다.
티켓의 ```review 항목(명령으로 볼 수 없는 검수)은 돌리지 않고, 검수자 서브에이전트가 쓴 판정 파일
  <판정 폴더>/<기능>-<NN>.verdict.tsv를 읽는다(판정 폴더 기본: 저장소 옆 <저장소 이름>.wt, --verdicts로 바꿈).
  첫 줄 `commit<탭><해시>`, 그다음 항목마다 `<번호><탭><항목><탭><통과|실패><탭><증거>`. 항목이 지금 티켓과 같고,
  둘째 줄 `seal<탭><값>`이 판정 파일 옆 .seal(검수자 지시문을 만들 때 쓴 해시)과 맞고,
  그 커밋이 지금 HEAD(merge --no-commit 중이면 MERGE_HEAD)에 들어 있고, 그 뒤 그 티켓의 고칠 파일을 바꾼 커밋(합치기 커밋 제외)이
  없고, 모두 통과여야 통과다. 파일이 없거나 낡았으면 BLOCKED(검수자를 띄울 일).
  --no-human: ```human(사람이 할 되돌릴 수 없는 단계)이 남아도 막지 않고 "사람 차례"로만 보인다(닫기 관문만 이것 없이 돈다).
  --no-review: review 항목을 판정에 넣지 않고 "검수 대기"로만 보인다(implementer가 자기 worktree에서 쓴다).
판정과 종료 코드: 통과 0 / 실패 1 / BLOCKED 2 (위험 명령, BLOCKED 티켓, 확인 없음, 입력 오류 → 사람이 볼 일).
"""

import argparse
import hashlib
import hmac
import itertools
import secrets
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
    kind: str  # check | smoke | review(command=검수 항목, expect=증거 모양, output=검수자의 증거)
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


def run(result: Result, cwd: Path, timeout: float, head: int = 0) -> None:
    """head가 있으면 출력의 앞 head자를 남기고 잘렸다고 적는다(미리보기). 없으면 판정용으로 끝 2000자."""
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
    result.output = (out[:head] + (f"\n…(잘림: 전체 {len(out)}자 중 앞 {head}자)" if len(out) > head else "")) if head else out[-2000:]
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


def review_list(text: str | None, kind: str = "review") -> list[tuple]:
    if text is None:
        return []
    return [(r.item, r.evidence) for r in T.parse_reviews(T.Doc(text).bodies(kind), [], kind)]


def verdict_root(where: Path) -> Path:
    """검수 판정 파일을 두는 곳: 본 저장소(worktree면 그 원본) 옆 <이름>.wt."""
    run = subprocess.run(["git", "-C", str(where), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True)
    common = Path(decode(run.stdout).strip()) if run.returncode == 0 else where / ".git"
    main = common.parent if common.name == ".git" else where
    return main.parent / f"{main.name}.wt"


def verdict_path(root: Path, folder: Path, tid: str) -> Path:
    return root / f"{feature_dir(folder).resolve().name}-{tid}.verdict.tsv"


def git_tips(where: Path) -> list[str]:
    """지금 판정할 내용의 끝: HEAD, 그리고 merger가 `git merge --no-commit` 뒤(커밋 전)라면 합치는 중인 MERGE_HEAD."""
    merging = subprocess.run(["git", "-C", str(where), "rev-parse", "-q", "--verify", "MERGE_HEAD"], capture_output=True)
    return ["HEAD"] + (["MERGE_HEAD"] if merging.returncode == 0 else [])


def unreviewed_changes(where: Path, files: list[str], verified: str) -> list[str]:
    """검수한 커밋 뒤에 이 파일들을 바꾼 커밋(합치기 커밋 제외). 비어 있어야 판정이 지금 내용을 덮는다.
    판정은 자기 커밋까지만 덮는다: 다른 티켓·리뷰 수정이 이 파일을 고치면 next.py가 합치기 전에 다시 검수한다.
    합치기 커밋(충돌 해결)은 리뷰 단계가 본다."""
    run = subprocess.run(["git", "-C", str(where), "rev-list", "--no-merges", "--abbrev-commit", *git_tips(where),
                          f"^{verified}", "--", *files], capture_output=True)
    return decode(run.stdout).split() if run.returncode == 0 else ["(git rev-list 실패)"]


def seal_path(verdict: Path) -> Path:
    """판정 파일 옆의 봉인 파일: 검수자 지시문을 만들 때 남긴 (비밀값, 커밋)의 해시."""
    return verdict.with_name(verdict.name + ".seal")


def seal_key() -> bytes:
    """봉인 열쇠: 작업 폴더 밖(기본 ~/.pmstack/verdict.key, 환경변수 PMSTACK_VERDICT_KEY로 바꿈). 처음 쓸 때 무작위로 만든다.
    어떤 지시문에도 이 경로를 넣지 않는다. 같은 PC에서 일부러 찾아 읽는 에이전트까지 막지는 못한다(지시를 따르다 스스로
    통과를 적는 일, 옛 값을 다시 쓰는 일을 막는다)."""
    path = Path(os.environ.get("PMSTACK_VERDICT_KEY") or Path.home() / ".pmstack" / "verdict.key")
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip().encode("utf-8")


def seal_digest(nonce: str, full_commit: str) -> str:
    return hmac.new(seal_key(), f"{nonce}\t{full_commit}".encode("utf-8"), hashlib.sha256).hexdigest()


def make_seal(verdict: Path, full_commit: str) -> str:
    """새 비밀값을 만들어 (비밀값, 커밋)의 열쇠 서명을 봉인 파일에 쓰고 비밀값을 돌려준다(검수자 지시문에만 넣는다).
    implementer·fixer는 검수 전에 끝나 이 값을 볼 수 없고, 열쇠가 없으면 맞는 봉인을 만들 수 없고, 서명이 커밋에 묶여
    옛 값으로 새 커밋의 판정을 쓸 수 없다."""
    nonce = secrets.token_hex(16)
    seal_path(verdict).write_text(seal_digest(nonce, full_commit) + "\n", encoding="utf-8")
    return nonce


def seal_ok(verdict: Path, line: str, full_commit: str) -> bool:
    """판정 파일 둘째 줄 `seal<탭><비밀값>`이 봉인 파일과 맞는지."""
    head = line.split("\t")
    seal = seal_path(verdict)
    return (len(head) == 2 and head[0] == "seal" and seal.is_file()
            and hmac.compare_digest(seal.read_text(encoding="utf-8").strip(), seal_digest(head[1].strip(), full_commit)))


def read_verdict(path: Path, t: T.Ticket, where: Path) -> tuple[list[Result], str | None, str | None]:
    """검수 판정 파일을 읽어 (항목별 결과, 쓸 수 없는 이유, 검수한 커밋)."""
    if not path.is_file():
        return [], f"검수 결과가 없어요({path}). 검수자 서브에이전트를 띄워 판정을 받아요", None
    lines = [l for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    head = lines[0].split("\t") if lines else []
    if len(head) != 2 or head[0] != "commit" or not head[1].strip():
        return [], f"검수 결과 파일 첫 줄이 `commit<탭><해시>`가 아니에요({path})", None
    commit = head[1].strip()
    if not any(subprocess.run(["git", "-C", str(where), "merge-base", "--is-ancestor", commit, tip], capture_output=True).returncode == 0
               for tip in git_tips(where)):
        return [], f"검수한 커밋 {commit}이 지금 HEAD(합치는 중이면 MERGE_HEAD 포함)에 없어요(검수 뒤 브랜치가 바뀜). 다시 검수해요", None
    full = decode(subprocess.run(["git", "-C", str(where), "rev-parse", "--verify", "-q", f"{commit}^{{commit}}"],
                                 capture_output=True).stdout).strip()
    if len(lines) < 2 or not seal_ok(path, lines[1], full):
        return [], (f"검수 결과 파일의 봉인(둘째 줄 `seal<탭><값>`)이 없거나 {seal_path(path).name}와 맞지 않아요: 이 커밋에 대해 "
                    "prompt.py verifier 지시문으로 띄운 검수자가 쓴 판정이 아니에요. 검수자를 다시 띄워요"), None
    rows = [l.split("\t", 3) for l in lines[2:]]
    if any(len(r) != 4 for r in rows):
        return [], f"검수 결과 줄 모양이 `<번호><탭><항목><탭><통과|실패><탭><증거>`가 아니에요({path})", None
    items = [" ".join(r[1].split()) for r in rows]
    if items != [r.item for r in t.reviews or []]:
        return [], f"검수 결과의 항목이 지금 티켓의 review 항목과 달라요({path}). 다시 검수해요", None
    bad = [r[2].strip() for r in rows if r[2].strip() not in ("통과", "실패")]
    if bad:
        return [], f"검수 판정은 `통과`나 `실패`만 써요: {', '.join(bad)}", None
    return [Result("review", rv.item, 0, rv.evidence, [t.id], exit=0, passed=r[2].strip() == "통과", output=r[3].strip())
            for rv, r in zip(t.reviews, rows)], None, commit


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


def reapproved(tickets: list[T.Ticket], ids: set[str], picked: list[str] | None = None) -> set[str]:
    by_id = {t.id: t for t in tickets}
    if picked is not None and ids - set(picked):
        raise GateError(f"--reapprove 티켓이 --tickets에 없어요: {', '.join(sorted(ids - set(picked)))}")
    wrong = sorted(i for i in ids if i not in by_id or by_id[i].status != "blocked")
    if wrong:
        raise GateError(f"--reapprove는 BLOCKED 티켓만 받아요: {', '.join(wrong)}")
    return ids


def gate(folder: Path, picked: list[str] | None, smoke: bool, cwd: Path | None, timeout: float,
         base: str | None = None, tagged_only: bool = False, reapprove: set[str] = frozenset(),
         review: bool = True, verdicts: Path | None = None, human: bool = True) -> dict:
    """base가 있으면, 확인 방법(```check·```review, 명세의 ```smoke)이 그 커밋 때와 다를 때 돌리지 않고 BLOCKED.
    review가 거짓이면 review 항목은 판정에 넣지 않고 검수 대기로만 보인다.
    ```human(사람이 할 되돌릴 수 없는 단계)은 티켓에 기록된 것만 통과다. human이 참이면 남은 단계가 있을 때 BLOCKED(닫기 전),
    거짓이면 "사람 차례"로만 보인다(implementer·merger·리뷰 관문)."""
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
    reviewed: list[Result] = []
    verified: dict[str, str] = {}  # 검수 티켓 → 검수한 커밋
    pending: list[dict] = []
    human_pending: list[dict] = []
    humans_done: list[Result] = []
    where = (cwd or repo_root(feature_dir(folder).resolve())).resolve()
    root = verdicts or verdict_root(where)
    if base:  # 기준 커밋에 있던 티켓을 지우면 관문에서 조용히 빠지지 않게
        issues = T.issues_dir(folder)
        listed = subprocess.run(["git", "-C", str(issues), "ls-tree", "--name-only", base, "./"], capture_output=True)
        for name in decode(listed.stdout).splitlines():
            m = T.TICKET_FILE.fullmatch(Path(name).name)
            if m and T.norm_id(m.group("id")) not in by_id:
                skipped[T.norm_id(m.group("id"))] = f"기준 커밋 {base}에 있던 티켓 파일이 없어졌어요"
    for t in chosen:
        if t.status == "blocked" and t.id not in reapprove:
            skipped[t.id] = "BLOCKED 티켓이라 돌리지 않음"
            continue
        if t.problems:
            skipped[t.id] = "티켓 양식 오류: " + "; ".join(t.problems)
            continue
        if not t.checks and not t.reviews:
            skipped[t.id] = "```check·```review 블록이 없어 확인할 수 없음"
            continue
        if base:
            old = at_base(base, Path(t.path))
            if old is None:
                skipped[t.id] = f"기준 커밋 {base}에 없는 티켓이라 확인 방법을 믿을 수 없음"
                continue
            if check_list(old, "check") != [(c.command, c.exit, c.expect) for c in t.checks or []]:
                skipped[t.id] = f"확인 방법(```check)이 기준 커밋 {base} 때와 달라요. 사람이 승인했는지 봐야 해요"
                continue
            if review_list(old) != [(r.item, r.evidence) for r in t.reviews or []]:
                skipped[t.id] = f"검수 항목(```review)이 기준 커밋 {base} 때와 달라요. 사람이 승인했는지 봐야 해요"
                continue
            if review_list(old, "human") != [(h.item, h.evidence) for h in t.humans or []]:
                skipped[t.id] = f"사람 단계(```human)가 기준 커밋 {base} 때와 달라요. 사람이 승인했는지 봐야 해요"
                continue
        humans_done += [Result("human", h.item, 0, h.evidence, [t.id], exit=0, passed=True, output=t.humans_done[n])
                        for n, h in enumerate(t.humans or [], 1) if n in t.humans_done]
        human_pending += [{"ticket": t.id, "n": n, "item": h.item, "evidence": h.evidence} for n, h in t.humans_pending()]
        if t.reviews and not review:
            pending += [{"ticket": t.id, "item": r.item, "evidence": r.evidence} for r in t.reviews]
        elif t.reviews:
            got, why, commit = read_verdict(verdict_path(root, folder, t.id), t, where)
            if why:
                skipped[t.id] = why
                continue
            reviewed += got
            verified[t.id] = commit
        for c in t.checks or []:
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
    for tid in list(verified):  # 검수 뒤 그 티켓의 파일을 바꾼 커밋(리뷰 수정 등)이 있으면 판정이 지금 내용을 덮지 않는다
        files = by_id[tid].files or []
        if not files:
            skipped[tid] = "고칠 파일이 `모름`이라 검수 뒤 내용이 바뀌었는지 볼 수 없어요. 티켓에 고칠 파일을 적어 다시 승인받아요"
            reviewed = [r for r in reviewed if tid not in r.tickets]
            continue
        later = unreviewed_changes(where, files, verified[tid])
        if later:
            skipped[tid] = (f"검수한 커밋 {verified[tid]} 뒤에 {', '.join(files)}를 바꾼 커밋이 있어요({', '.join(later[:5])}). "
                            "그 내용을 다시 검수해요")
            reviewed = [r for r in reviewed if tid not in r.tickets]
    ordered = list(results.values()) + smoke_runs
    for r in ordered:
        run(r, where, timeout)
    ordered += reviewed + humans_done
    if human and human_pending:
        skipped["사람"] = "사람 단계가 남았어요: " + ", ".join(f"[{h['ticket']}] {h['n']}. {h['item']}" for h in human_pending)
    if skipped or any(r.refused for r in ordered) or not (ordered or pending or human_pending):
        verdict = "BLOCKED"
    elif all(r.passed for r in ordered):
        verdict = "통과"
    else:
        verdict = "실패"
    return {"verdict": verdict, "cwd": str(where), "tickets": [t.id for t in chosen], "skipped": skipped, "smoke_skipped": smoke_waiting,
            "results": [asdict(r) for r in ordered], "review_pending": pending, "human_pending": human_pending}


RED_WAIVER = re.compile(r"^(?:\*\*)?빨간 확인:(?:\*\*)?[ \t]*필요 없음[^\r\n]*\r?$", re.M)


def red(folder: Path, picked: list[str] | None, cwd: Path | None, timeout: float, reapprove: set[str] = frozenset()) -> dict:
    """구현 전 빨간 확인: 아직 안 끝난 티켓의 check가 이미 모두 통과(초록)하면 그 티켓은 바뀔 동작을 못 잡거나,
    옛 동작을 고정해 요구와 부딪히거나, 다른 티켓이 이미 그 일을 했다. `**빨간 확인:** 필요 없음 — 이유` 줄로 면제한다."""
    tickets = T.load(folder)
    by_id = {t.id: t for t in tickets}
    reapprove = reapproved(tickets, set(reapprove), picked)
    if picked is not None:
        unknown = [i for i in picked if i not in by_id]
        if unknown:
            raise GateError(f"없는 티켓: {', '.join(unknown)}")
        chosen = [by_id[i] for i in picked]
    else:
        chosen = [t for t in tickets if t.status not in T.SATISFIED and (t.status != "blocked" or t.id in reapprove)]
    where = (cwd or repo_root(feature_dir(folder).resolve())).resolve()
    states: dict[str, str] = {}
    hint: list[str] = []  # 지금도 통과하는 확인(옛 동작 지킴)과 실패하는 확인이 섞인 티켓: 함께 될 수 있는지 증인 검사로 본다
    ordered: list[Result] = []
    for t in chosen:
        if t.status == "blocked" and t.id not in reapprove:
            states[t.id] = "BLOCKED"
            continue
        if t.problems:
            states[t.id] = "양식 오류"
            continue
        if not t.checks:
            states[t.id] = "검수만" if t.reviews else "확인 없음"
            continue
        if T.Doc(Path(t.path).read_text(encoding="utf-8-sig")).outside(RED_WAIVER):
            states[t.id] = "면제"
            continue
        runs = [Result("check", c.command, c.exit, c.expect, [t.id]) for c in t.checks]
        for r in runs:
            run(r, where, timeout)
        states[t.id] = ("막음" if any(r.refused for r in runs) else "실행 못 함" if any(r.exit is None for r in runs)
                        else "초록" if all(r.passed for r in runs) else "빨강")
        if states[t.id] == "빨강" and any(r.passed for r in runs):
            hint.append(t.id)
        ordered += runs
    verdict = "빨강" if set(states.values()) <= {"빨강", "면제", "검수만"} else "사람이 볼 티켓 있음"
    return {"mode": "red", "verdict": verdict, "cwd": str(where), "red": states, "witness_hint": hint,
            "results": [asdict(r) for r in ordered]}


def uncommitted(src: Path) -> set[str]:
    """git 저장소면 커밋 안 된 파일(새 파일·고친 파일)의 경로(소문자). 방금 쓴 기대 파일·확인 도구일 수 있어 덮어쓰지 않는다."""
    out = subprocess.run(["git", "-C", str(src), "status", "--porcelain", "-z", "--untracked-files=all"], capture_output=True)
    if out.returncode != 0:
        return set()
    names = set()
    items = iter(out.stdout.decode("utf-8", "replace").split("\0"))
    for item in items:
        if len(item) > 3:
            names.add(item[3:].casefold())
            if item[0] in "RC":  # 이름 바꿈은 옛 이름이 다음 칸에 따로 온다
                names.add(next(items, "").casefold())
    return names


def witness(folder: Path, proto: Path, picked: list[str] | None, smoke: bool, cwd: Path | None, timeout: float,
            previews: list[str] | None = None, reapprove: set[str] = frozenset()) -> dict:
    """증인 검사: 시험 구현으로 모든 확인을 함께 통과시킬 수 있는지 작업 트리 복사본에서 본다."""
    src = (cwd or repo_root(feature_dir(folder).resolve())).resolve()
    try:
        folder_rel = folder.resolve().relative_to(src)
        feat_rel = feature_dir(folder).resolve().relative_to(src)
    except ValueError:
        raise GateError(f"기능 폴더가 {src} 안에 없어요")
    proto = proto.resolve()
    patch = sorted(p for p in proto.rglob("*") if p.is_file()) if proto.is_dir() else []
    if not patch:
        raise GateError(f"시험 구현 폴더가 없거나 비었어요: {proto}")
    rels = [p.relative_to(proto) for p in patch]
    low = lambda r: r.as_posix().casefold()  # 윈도우는 대소문자를 가리지 않는다
    guarded = ((feat_rel / "issues").as_posix().casefold() + "/", (feat_rel / "spec.md").as_posix().casefold())
    bad = [r for r in rels if low(r).startswith(guarded[0]) or low(r) == guarded[1] or ".git" in low(r).split("/")]
    if bad:
        raise GateError("시험 구현이 티켓·명세(또는 .git)를 덮어써요: " + ", ".join(r.as_posix() for r in bad))
    fresh = uncommitted(src) if (src / ".git").exists() else set()
    bad = [r for r in rels if low(r) in fresh]
    if bad:
        raise GateError("시험 구현이 커밋 안 된 파일을 덮어써요(새 기대 파일·확인 도구일 수 있어요. 구현 파일만 넣거나, "
                        "구현 파일이면 먼저 커밋해요): " + ", ".join(r.as_posix() for r in bad))
    reapprove = reapproved(T.load(folder), set(reapprove), picked)
    if picked is None:
        picked = [t.id for t in T.load(folder) if t.status != "blocked" or t.id in reapprove]
    tmp = Path(tempfile.mkdtemp(prefix="witness-"))
    try:
        copy = tmp / src.name
        try:  # 무시 파일과 .git까지 통째로(빠진 자료 때문에 가짜 모순이 나지 않게, check 안의 git도 돌게)
            linked = (src / ".git").is_file()  # linked worktree의 .git 파일은 원본 index를 가리키니 복사하지 않는다
            shutil.copytree(src, copy, symlinks=True,
                            ignore=lambda d, names: [".git"] if linked and Path(d) == src else [])
            for p, rel in zip(patch, rels):
                (copy / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, copy / rel)
        except (OSError, shutil.Error) as e:
            raise GateError(f"작업 트리를 복사하지 못했어요: {e}")
        shows = [Result("preview", c, 0, None) for c in previews or []]  # 판정에 들지 않는 미리보기: 시험 구현이 실제로 찍는 것
        if shows:  # check가 만든 파일이 섞이지 않게 따로 복사해 먼저 돌린다
            look = tmp / "preview"
            try:
                shutil.copytree(copy, look, symlinks=True)
            except (OSError, shutil.Error) as e:
                raise GateError(f"미리보기용 복사본을 만들지 못했어요: {e}")
            for r in shows:
                run(r, look, timeout, head=6000)
        data = gate(copy / folder_rel, picked, smoke, copy, timeout, reapprove=reapprove, review=False, human=False)
        data["previews"] = [{"command": r.command, "exit": r.exit, "refused": r.refused, "output": r.output} for r in shows]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    data["cwd"] = f"{src}의 복사본"
    data["witness"] = {"from": str(proto), "files": [r.as_posix() for r in rels]}
    return data


def shown(r: dict) -> str:
    return f"{r['command']} => {r['exit_expected']}" + (f", {r['expect']}" if r["expect"] else "")


def red_report(data: dict) -> str:
    lines = [f"폴더: {data['cwd']}", "빨간 확인(구현 전에는 확인이 실패해야 해요):"]
    for tid, state in data["red"].items():
        if state == "초록":
            lines.append(f"초록 [{tid}] 확인이 모두 이미 통과해요: 바뀔 동작을 확인이 못 잡거나, 옛 동작을 고정해 요구와 "
                         "부딪히거나, 다른 티켓이 이미 그 일을 했어요. claim하지 말고 사람에게 물어요")
        elif state == "막음":
            lines.append(f"막음 [{tid}] check에 위험 명령이 있어 돌리지 않았어요. 사람이 확인해요")
        elif state == "실행 못 함":
            broken = [r["output"] for r in data["results"] if tid in r["tickets"] and r["exit"] is None]
            lines.append(f"실행 못 함 [{tid}] 확인 명령이 돌지 않았어요(고장 난 확인이에요): {'; '.join(broken)}")
        elif state == "양식 오류":
            lines.append(f"양식 오류 [{tid}] 티켓 양식이 틀려요. `tickets.py <기능 폴더> check`로 보고 고쳐요")
        elif state == "BLOCKED":
            lines.append(f"BLOCKED [{tid}] 사람이 풀기 전에는 보지 않아요")
        elif state == "확인 없음":
            lines.append(f"확인 없음 [{tid}] ```check 블록이 없어요. 티켓에 확인 명령을 적어야 해요")
        elif state == "검수만":
            lines.append(f"검수만 [{tid}] 명령 확인 없이 ```review 항목만 있어요. 구현 뒤 검수자가 판정해요"
                         "(승인 때 항목이 지금 글로 이미 참인지 사람이 함께 봐요)")
        elif state == "면제":
            lines.append(f"면제 [{tid}] `빨간 확인: 필요 없음` 줄이 있어요")
        else:
            failing = [shown(r) for r in data["results"] if tid in r["tickets"] and not r["passed"]]
            lines.append(f"빨강 [{tid}] 아직 실패하는 확인: {'; '.join(failing)}")
            if tid in data["witness_hint"]:
                keep = [shown(r) for r in data["results"] if tid in r["tickets"] and r["passed"]]
                lines.append(f"    지금도 통과하는 확인(옛 동작 지킴): {'; '.join(keep)}. 둘이 함께 될 수 있는지 "
                             "시험 구현을 만들어 `--witness <폴더>`로 보세요")
    if not data["red"]:
        lines.append("볼 티켓이 없어요")
    lines.append(f"판정: {data['verdict']}")
    return "\n".join(lines)


def text_report(data: dict) -> str:
    lines = [f"폴더: {data['cwd']}", f"티켓: {', '.join(data['tickets']) or '없음'}"]
    if "witness" in data:
        lines.insert(0, f"증인 검사: {data['witness']['from']}의 시험 구현 {len(data['witness']['files'])}개"
                        f"({', '.join(data['witness']['files'])})를 덮어쓴 복사본에서 돌렸어요")
    for r in data["results"]:
        if r["kind"] == "review":
            lines.append(f"{'통과' if r['passed'] else '실패'} [{','.join(r['tickets'])}] 검수: {r['command']} — 증거: {r['output']}")
            continue
        if r["kind"] == "human":
            lines.append(f"통과 [{','.join(r['tickets'])}] 사람 단계: {r['command']} — 기록: {r['output']}")
            continue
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
    for pd in data.get("review_pending", []):
        lines.append(f"검수 대기 [{pd['ticket']}] {pd['item']} => {pd['evidence']}")
    if data.get("review_pending"):
        lines.append("    ↑ 검수 항목은 이 관문이 판정하지 않아요. 구현한 쪽은 하나씩 직접 대조해 보고에 적고, 판정은 검수자가 해요")
    for hp in data.get("human_pending", []):
        lines.append(f"사람 차례 [{hp['ticket']}] {hp['n']}. {hp['item']} => {hp['evidence']}")
    if data.get("human_pending"):
        lines.append("    ↑ 사람 단계는 에이전트가 하지 않아요. 사람이 하거나 승인한 뒤 `tickets.py <기능 폴더> human-done <NN> <번호> "
                     "--evidence \"...\"`로 기록해요")
    if not data["results"] and not data.get("review_pending") and not data.get("human_pending"):
        lines.append("돌릴 확인이 없어요")
    for pv in data.get("previews", []):
        state = "막음" if pv["refused"] else "실행 못 함" if pv["exit"] is None else f"종료 {pv['exit']}"
        lines.append(f"미리보기(시험 구현이 찍은 것, 판정과 무관) {pv['command']} → {state}")
        lines += [f"    {l}" for l in pv["output"].rstrip().splitlines()]
        if pv["refused"] or pv["exit"] != 0:
            lines.append("    ↑ 미리보기가 정상으로 끝나지 않았어요. 이 출력을 \"이렇게 나올 거예요\"로 보여 주지 말아요")
    if "witness" in data and data["verdict"] == "실패":
        lines.append("시험 구현을 고쳐도 위 확인들을 함께 통과시킬 수 없으면, 실패한 확인과 통과한 확인이 서로 모순일 수 있어요. "
                     "기대 파일을 시험 구현에 맞춰 고치지 말고 사람에게 물어요")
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
    p.add_argument("--red", action="store_true",
                   help="구현 전 빨간 확인: 안 끝난 티켓(또는 --tickets)마다 check가 실패하는지. 빨강·면제만이면 종료 0, 아니면 1")
    p.add_argument("--witness", type=Path, metavar="폴더",
                   help="증인 검사: 시험 구현 파일을 같은 경로로 덮어쓴 복사본에서 확인을 함께 돌림(기본: BLOCKED 아닌 티켓 전부)")
    p.add_argument("--preview", action="append", metavar="명령",
                   help="--witness와 함께: 시험 구현 복사본에서 이 명령을 돌려 출력을 보여 줌(판정과 무관, 여러 번 가능)")
    p.add_argument("--reapprove", metavar="번호",
                   help="--red·--witness와 함께: 다시 승인하려고 고친 BLOCKED 티켓(쉼표)을 BLOCKED가 아닌 것처럼 봄")
    p.add_argument("--no-human", action="store_true",
                   help="```human(사람 단계)이 남아도 막지 않고 '사람 차례'로만 보임(implementer·merger·리뷰 관문. 닫기 관문은 빼지 않음)")
    p.add_argument("--no-review", action="store_true", help="```review 항목을 판정에 넣지 않고 검수 대기로만 보임(implementer 관문)")
    p.add_argument("--verdicts", type=Path, metavar="폴더", help="검수 판정 파일 폴더(기본: 저장소 옆 <이름>.wt)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    picked = [T.norm_id(x) for x in a.tickets.split(",") if x.strip()] if a.tickets else None
    again = {T.norm_id(x) for x in a.reapprove.split(",") if x.strip()} if a.reapprove else set()
    if again and not (a.red or a.witness):
        print("판정: BLOCKED — --reapprove는 --red나 --witness와 함께만 써요", file=sys.stderr)
        sys.exit(2)
    if a.preview and not a.witness:
        print("판정: BLOCKED — --preview는 --witness와 함께만 써요", file=sys.stderr)
        sys.exit(2)
    if (a.witness or a.red) and (a.base or a.tagged_smoke) or (a.witness and a.red):
        print("판정: BLOCKED — --red·--witness는 서로, 그리고 --base·--tagged-smoke와 함께 쓰지 않아요", file=sys.stderr)
        sys.exit(2)
    if a.red:
        try:
            data = red(a.folder, picked, a.cwd, a.timeout, again)
        except (GateError, SystemExit) as e:
            if isinstance(e, SystemExit) and not isinstance(e.code, str):
                raise
            print(f"판정: BLOCKED — {e}", file=sys.stderr)
            sys.exit(2)
        print(json.dumps(data, ensure_ascii=False, indent=2) if a.json else red_report(data))
        sys.exit(0 if data["verdict"] == "빨강" else 1)
    try:
        if a.witness:
            data = witness(a.folder, a.witness, picked, not a.no_smoke, a.cwd, a.timeout, a.preview, again)
        else:
            data = gate(a.folder, picked, not a.no_smoke, a.cwd, a.timeout, a.base, a.tagged_smoke,
                        review=not a.no_review, verdicts=a.verdicts, human=not a.no_human)
    except (GateError, SystemExit) as e:  # 입력·확인 방법 고장은 사람이 볼 일(BLOCKED)
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        print(f"판정: BLOCKED — {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(data, ensure_ascii=False, indent=2) if a.json else text_report(data))
    sys.exit({"통과": 0, "실패": 1, "BLOCKED": 2}[data["verdict"]])


if __name__ == "__main__":
    main()
