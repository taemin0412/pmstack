"""로컬 티켓(.scratch/<기능>/issues/NN-*.md)을 읽어 frontier·겹침·상태를 알려 준다.

사용: python -I -X utf8 tickets.py <기능 폴더 또는 issues 폴더> <명령> [--json]
명령:
  list                     티켓마다 번호, 상태, 막는 티켓, 고칠 파일, 확인 명령
  frontier                 지금 시작할 수 있는 티켓, 진행 중, 기다리는 티켓, BLOCKED와 그 뒤에 막힌 티켓
  overlap                  지금 함께 돌 수 있는 티켓 중 같은 파일을 고치는 짝
  check                    티켓 그래프와 양식 검사(오류가 있으면 종료 코드 1)
  set-status <NN> <상태>   Status 줄만 바꾼다(ready-for-agent, claimed, merged, done, blocked)

티켓에서 읽는 칸(앞의 ** 는 있어도 없어도 된다, 코드 블록 안의 줄은 무시한다):
  **Blocked by:** None / 없음 / 01, 03 (괄호 안 글은 무시, 항목마다 번호로 시작해야 한다)
  **Status:** ready-for-agent | claimed | merged | done | blocked
              merged·done·resolved는 뒤 티켓을 풀어 준다. ## BLOCKED 절이 있으면 blocked로 본다.
  **고칠 파일:** pnl.py, examples/x.txt   (모르면 "모름")
  ```check
  python check_sample.py => 0, OK        한 줄에 명령 하나: <명령> => <종료 코드>[, <출력에 있어야 할 글자>]
  ```
  ```review
  모든 숫자 주장 옆에 출처가 있다 => 주장과 출처를 줄 번호로 인용    명령으로 볼 수 없는 검수 항목: <항목> => <증거 모양>
  ```
  review 항목은 구현한 쪽이 아닌 검수자 서브에이전트가 판정한다(gate.py가 그 판정 파일을 읽는다).
  ```human
  실제 계좌로 1주 주문을 넣는다 => 체결 내역 화면의 주문 번호    되돌릴 수 없는 단계(돈·발행·삭제): <할 일> => <끝났다고 볼 증거>
  ```
  human 항목은 에이전트가 하지 않는다. 사람이 하거나 승인한 뒤 터미널에서 human-done으로 기록한다.
  **되돌릴 수 없는 일:** 있음: ... 이면 ```human 블록이 있어야 한다(check 오류).
  human-done <NN> <번호> --evidence "<한 일과 결과>" [--from-chat "<사용자가 채팅에 쓴 말 그대로>"]
      사람 단계를 티켓 끝 `## 사람이 한 일` 절에 기록한다. 키보드 입력을 받는 터미널에서만 돌고 티켓 번호를 다시 입력해야
      한다(서브에이전트·스크립트는 거부). --from-chat은 사용자가 채팅으로 "했다"고 한 말을 부모 세션이 옮겨 적을 때만 쓴다.
"""

import argparse
import datetime
import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I는 스크립트 폴더를 넣지 않는다
from danger import danger_reason  # noqa: E402

STATUSES = ("ready-for-agent", "claimed", "merged", "done", "blocked")
SATISFIED = {"merged", "done", "resolved"}  # 뒤 티켓을 풀어 주는 상태
FENCE = re.compile(r"^(?P<tick>`{3,})(?P<info>[^\r\n]*)\r?\n(?P<body>.*?)^(?P=tick)[ \t]*\r?$", re.M | re.S)
FIELD = re.compile(r"^(?:\*\*)?(?P<key>Blocked by|Status|고칠 파일|되돌릴 수 없는 일):(?:\*\*)?[ \t]*(?P<value>[^\r\n]*?)[ \t]*\r?$", re.M)
STATUS_LINE = re.compile(r"^(?P<pre>(?:\*\*)?Status:(?:\*\*)?[ \t]*)(?P<value>[^\r\n]*?)(?P<post>[ \t]*\r?)$", re.M)
SMOKE_TAG = re.compile(r"^@\d+(?:\s*,\s*\d+)*\s+")
HUMAN_SECTION = "## 사람이 한 일"
HUMAN_HEADING = re.compile(r"^## 사람이 한 일[ \t]*\r?$", re.M)
BLOCKED_SECTION = re.compile(r"^##[ \t]+BLOCKED\b[^\r\n]*\r?$", re.M)
CHECK_RESULT = re.compile(r"(?P<code>-?\d+)\s*(?:,\s*(?P<expect>.*))?")
TICKET_FILE = re.compile(r"(?P<id>\d{2,})-.+\.md")
BLOCKER_ITEM = re.compile(r"#?(?P<num>\d+)\b")


def norm_id(number: str) -> str:
    return f"{int(number):02d}"


@dataclass
class Check:
    command: str
    exit: int
    expect: str | None


@dataclass
class Review:
    item: str  # 검수할 것
    evidence: str  # 판정에 붙일 증거의 모양


@dataclass
class Ticket:
    id: str
    title: str
    path: str
    status: str | None
    blocked_by: list[str] | None
    files: list[str] | None
    has_files_line: bool
    checks: list[Check] | None
    problems: list[str] = field(default_factory=list)
    reviews: list[Review] | None = None
    humans: list[Review] | None = None  # 사람이 할 되돌릴 수 없는 단계(item: 할 일, evidence: 끝났다고 볼 증거)
    humans_done: dict[int, str] = field(default_factory=dict)  # 번호(1부터) → 기록된 증거(항목 글이 지금과 같은 것만)
    irreversible: str | None = None  # **되돌릴 수 없는 일:** 칸 그대로

    def humans_pending(self) -> list[tuple[int, Review]]:
        return [(n, h) for n, h in enumerate(self.humans or [], 1) if n not in self.humans_done]


class Doc:
    """티켓 글. 코드 블록 안의 줄은 칸으로 읽지 않는다."""

    def __init__(self, text: str):
        self.text = text
        self.fences = list(FENCE.finditer(text))

    def outside(self, pattern: re.Pattern) -> list[re.Match]:
        return [m for m in pattern.finditer(self.text)
                if not any(f.start() <= m.start() < f.end() for f in self.fences)]

    def bodies(self, info: str) -> list[str]:
        return [f.group("body") for f in self.fences if f.group("info").strip() == info]

    def check_bodies(self) -> list[str]:
        return self.bodies("check")


def normalize_path(text: str) -> str:
    return posixpath.normpath(text.strip().strip("`").strip().replace("\\", "/"))


def parse_blocked_by(value: str, problems: list[str]) -> list[str]:
    head = value.strip().lower()
    if not head or head.startswith(("none", "없음")):
        return []
    blockers = []
    for item in re.split(r"[,、]", re.sub(r"\([^)]*\)", "", value)):
        item = item.strip()
        if not item:
            continue
        match = BLOCKER_ITEM.match(item)
        if match:
            blockers.append(norm_id(match.group("num")))
        else:
            problems.append(f"막는 티켓은 번호로 적어요: '{item}'")
            blockers.append(f"?{item}")  # 번호를 모르니 풀리지 않는 것으로 둔다
    return blockers


def parse_files(value: str) -> list[str] | None:
    if value.strip().strip("`") in ("", "모름"):
        return None
    return [normalize_path(part) for part in re.split(r"[,、]", value) if part.strip().strip("`")]


def parse_checks(bodies: list[str], problems: list[str]) -> list[Check]:
    checks = []
    for body in bodies:
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            command, sep, result = line.rpartition(" => ")
            match = CHECK_RESULT.fullmatch(result.strip()) if sep else None
            if not command.strip() or not match:
                problems.append(f"check 줄 모양이 틀려요(`<명령> => <종료 코드>[, <글자>]`): {line}")
                continue
            expect = match.group("expect")
            expect = expect.strip().strip("`\"'") if expect else None
            checks.append(Check(command.strip(), int(match.group("code")), expect or None))
    return checks


def parse_reviews(bodies: list[str], problems: list[str], kind: str = "review") -> list[Review]:
    reviews = []
    for body in bodies:
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            item, sep, evidence = line.rpartition(" => ")
            if not sep or not item.strip() or not evidence.strip():
                problems.append(f"{kind} 줄 모양이 틀려요(`<항목> => <증거 모양>`): {line}")
                continue
            if "\t" in item:
                problems.append(f"{kind} 항목에 탭을 쓰지 않아요: {line}")
                continue
            reviews.append(Review(" ".join(item.split()), evidence.strip()))
    return reviews


def read_ticket(path: Path) -> Ticket:
    doc = Doc(path.read_text(encoding="utf-8-sig"))
    fields: dict[str, str] = {}
    for m in doc.outside(FIELD):
        fields.setdefault(m.group("key"), m.group("value"))
    title_line = next((l for l in doc.text.splitlines() if l.startswith("# ")), "")
    title = re.sub(r"^#\s*\d+\s*[:.]\s*", "", title_line).strip() or path.stem
    problems: list[str] = []
    status = fields.get("Status")
    if doc.outside(BLOCKED_SECTION):
        status = "blocked"
    bodies = doc.check_bodies()
    review_bodies = doc.bodies("review")
    human_bodies = doc.bodies("human")
    humans = parse_reviews(human_bodies, problems, "human") if human_bodies else None
    return Ticket(
        id=norm_id(TICKET_FILE.fullmatch(path.name).group("id")),
        title=title,
        path=str(path),
        status=status,
        blocked_by=parse_blocked_by(fields["Blocked by"], problems) if "Blocked by" in fields else None,
        files=parse_files(fields["고칠 파일"]) if "고칠 파일" in fields else None,
        has_files_line="고칠 파일" in fields,
        checks=parse_checks(bodies, problems) if bodies else None,
        problems=problems,
        reviews=parse_reviews(review_bodies, problems) if review_bodies else None,
        humans=humans,
        humans_done=parse_humans_done(doc, humans or []),
        irreversible=fields.get("되돌릴 수 없는 일"),
    )


def parse_humans_done(doc: "Doc", humans: list[Review]) -> dict[int, str]:
    """코드 블록 밖 `## 사람이 한 일` 제목 아래(다음 `## ` 제목 전까지)의 `- [번호] 할 일 — 증거` 줄.
    번호의 항목 글이 지금 ```human 블록과 같을 때만 한 것으로 본다(항목 글에 ` — `가 있어도 되게 앞부분 전체로 대조)."""
    heads = doc.outside(HUMAN_HEADING)
    if not heads or not humans:
        return {}
    done = {}
    for m in re.compile(r"^.*$", re.M).finditer(doc.text, heads[0].end()):
        if any(f.start() <= m.start() < f.end() for f in doc.fences):
            continue  # 코드 블록 안 줄은 기록이 아니다
        line = " ".join(m.group().split())
        if line.startswith("## "):
            break
        for n, h in enumerate(humans, 1):
            prefix = f"- [{n}] {h.item} — "
            if n not in done and line.startswith(prefix):
                done[n] = line[len(prefix):].strip()
    return done


def linked_worktree(where: Path) -> bool:
    """where가 git의 추가 worktree(서브에이전트 작업 폴더) 안인지: 그 안이면 git-dir과 git-common-dir이 다르다."""
    dirs = subprocess.run(["git", "-C", str(where), "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"],
                          capture_output=True, text=True)
    return dirs.returncode == 0 and len(set(dirs.stdout.split())) == 2


def human_done(tickets: list[Ticket], ticket_id: str, n: int, evidence: str, from_chat: str | None) -> str:
    """사람 단계를 티켓 끝에 기록한다. 사람만: 터미널에서 티켓 번호를 다시 입력받거나, 사용자의 채팅 말을 그대로 옮겨 적는다."""
    target = next((t for t in tickets if t.id == ticket_id), None)
    if target is None:
        raise SystemExit(f"티켓 {ticket_id}이 없어요")
    if target.status not in SATISFIED:
        raise SystemExit(f"티켓 {ticket_id}은 아직 합쳐지지 않았어요(상태 {target.status}). 사람 단계는 검수·관문을 거친 코드가 "
                         "통합 브랜치에 합쳐진 뒤에 해요")
    if linked_worktree(Path(target.path).parent) or linked_worktree(Path.cwd()):  # 티켓 경로도, 돌리는 자리도
        raise SystemExit("worktree(서브에이전트 작업 폴더)에서는 기록하지 않아요. 통합 브랜치 폴더에서 돌려요")
    if not target.humans or not 1 <= n <= len(target.humans):
        raise SystemExit(f"티켓 {ticket_id}에 사람 단계 {n}번이 없어요(```human 블록)")
    if n in target.humans_done:
        raise SystemExit(f"티켓 {ticket_id}의 사람 단계 {n}번은 이미 기록돼 있어요")
    if not evidence.strip() or "\n" in evidence:
        raise SystemExit("--evidence에 한 일과 결과를 한 줄로 적어요")
    item = target.humans[n - 1]
    if from_chat is not None:
        if not from_chat.strip():
            raise SystemExit("--from-chat에는 사용자가 채팅에 쓴 말을 그대로 적어요")
        who = f"채팅으로 확인: \"{' '.join(from_chat.split())}\""
    else:
        refuse = ("사람이 터미널에서 직접 돌려요(입력을 받을 수 없는 곳에서는 기록하지 않아요). 서브에이전트는 이 명령을 "
                  "돌리지 않아요. Git Bash(mintty)에서 막히면 PowerShell에서 돌리거나, 채팅으로 Claude에게 했다고 말해요")
        if not console_input():
            raise SystemExit(refuse)
        print(f"티켓 {ticket_id}의 사람 단계 {n}: {item.item}\n끝났다고 볼 증거: {item.evidence}\n적을 증거: {evidence}")
        try:
            answer = input(f"정말 했거나 승인했으면 티켓 번호({ticket_id})를 입력해요: ")
        except EOFError:
            raise SystemExit("\n입력이 없어 기록하지 않았어요") from None
        if answer.strip().lstrip("0") != ticket_id.lstrip("0"):
            raise SystemExit("번호가 달라 기록하지 않았어요")
        who = "터미널에서 확인"
    path = Path(target.path)
    raw = path.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    stamp = datetime.datetime.now().isoformat(timespec="minutes")
    line = f"- [{n}] {item.item} — {' '.join(evidence.split())} ({who}, {stamp})"
    text = raw.rstrip("\r\n") + nl + (nl + HUMAN_SECTION + nl + nl if not Doc(raw).outside(HUMAN_HEADING) else "") + line + nl
    path.write_bytes(text.encode("utf-8"))
    return f"{ticket_id}: 사람 단계 {n} 기록함. 이 티켓 파일만 커밋해요"


def console_input() -> bool:
    """표준 입력이 사람이 치는 터미널인가. Windows는 NUL 장치(`< /dev/null`)도 isatty가 참이라 콘솔인지 따로 본다."""
    if not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt
    from ctypes import wintypes
    try:
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    except OSError:
        return False
    get_mode = ctypes.WinDLL("kernel32").GetConsoleMode
    get_mode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    get_mode.restype = wintypes.BOOL
    return bool(get_mode(handle, ctypes.byref(wintypes.DWORD())))


def issues_dir(folder: Path) -> Path:
    if not folder.is_dir():
        raise SystemExit(f"폴더가 없어요: {folder}")
    return folder / "issues" if (folder / "issues").is_dir() else folder


def load(folder: Path) -> list[Ticket]:
    paths = [p for p in issues_dir(folder).glob("*.md") if TICKET_FILE.fullmatch(p.name)]
    paths.sort(key=lambda p: (int(TICKET_FILE.fullmatch(p.name).group("id")), p.name))
    return [read_ticket(p) for p in paths]


def blocked_root(ticket: Ticket, by_id: dict[str, Ticket], seen: set[str]) -> str | None:
    """이 티켓이 (거슬러 올라가) BLOCKED 티켓에 막혀 있으면 그 BLOCKED 티켓 번호."""
    for dep in ticket.blocked_by or []:
        if dep in seen or dep not in by_id:
            continue
        seen.add(dep)
        if by_id[dep].status == "blocked":
            return dep
        root = blocked_root(by_id[dep], by_id, seen)
        if root:
            return root
    return None


def frontier(tickets: list[Ticket]) -> dict:
    by_id = {t.id: t for t in tickets}
    satisfied = {t.id for t in tickets if t.status in SATISFIED}
    result = {"frontier": [], "claimed": [], "waiting": {}, "blocked": [], "stuck": {}, "other": {}}
    for t in tickets:
        if t.status == "blocked":
            result["blocked"].append(t.id)
            continue
        if t.status in SATISFIED:
            continue
        root = blocked_root(t, by_id, {t.id})
        if root:
            result["stuck"][t.id] = root
        elif t.status == "claimed":
            result["claimed"].append(t.id)
        elif t.status == "ready-for-agent":
            missing = [d for d in t.blocked_by or [] if d not in satisfied]
            if missing:
                result["waiting"][t.id] = missing
            else:
                result["frontier"].append(t.id)
        else:
            result["other"][t.id] = t.status
    return result


def overlap(tickets: list[Ticket]) -> dict:
    state = frontier(tickets)
    runnable = [t for t in tickets if t.id in state["frontier"] or t.id in state["claimed"]]
    pairs = []
    for i, a in enumerate(runnable):
        for b in runnable[i + 1:]:
            shared = sorted(set(a.files or []) & set(b.files or []))
            if shared:
                pairs.append({"tickets": [a.id, b.id], "files": shared})
    return {"overlaps": pairs, "unknown_files": [t.id for t in runnable if t.files is None]}


def find_cycle(tickets: list[Ticket]) -> list[str] | None:
    graph = {t.id: list(t.blocked_by or []) for t in tickets}
    color: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        color[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if nxt not in graph:
                continue
            if color.get(nxt) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if nxt not in color:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        color[node] = 2
        return None

    for node in graph:
        if node not in color:
            found = visit(node)
            if found:
                return found
    return None


def check(tickets: list[Ticket]) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    ids = [t.id for t in tickets]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"번호 {dup}인 티켓이 둘 이상이에요")
    known = set(ids)
    for t in tickets:
        where = f"{t.id}({Path(t.path).name})"
        errors += [f"{where}: {p}" for p in t.problems]
        if t.status is None:
            errors.append(f"{where}: Status 줄이 없어요")
        elif t.status not in STATUSES and t.status != "resolved":
            warnings.append(f"{where}: 상태 '{t.status}'는 {', '.join(STATUSES)} 중 하나가 아니에요(frontier에서 '기타'로 나와요)")
        if t.blocked_by is None:
            errors.append(f"{where}: Blocked by 줄이 없어요")
        for dep in t.blocked_by or []:
            if dep.startswith("?"):
                continue  # 이미 위에서 알렸다
            if dep == t.id:
                errors.append(f"{where}: 자기 자신에게 막혀 있어요")
            elif dep not in known:
                errors.append(f"{where}: 없는 티켓 {dep}에 막혀 있어요")
        if t.status not in SATISFIED:
            if not t.has_files_line:
                warnings.append(f"{where}: 고칠 파일 줄이 없어요(겹침을 알 수 없어요)")
            if (t.irreversible or "").strip().startswith("있음") and not t.humans:
                (errors if t.status == "ready-for-agent" else warnings).append(  # 이미 시작한 티켓은 진행을 막지 않고 알리기만
                    f"{where}: 되돌릴 수 없는 일이 '있음'인데 ```human 블록이 없어요(사람이 할 단계와 끝났다고 볼 증거를 적어요)")
            if t.reviews and not t.files:
                errors.append(f"{where}: ```review 항목이 있으면 고칠 파일을 적어야 해요(모르면 검수 뒤 내용이 바뀌었는지 볼 수 없어요)")
            if t.checks is None and t.reviews is None:
                warnings.append(f"{where}: ```check·```review 블록이 없어요(관문이 확인할 수 없어요)")
            for c in t.checks or []:
                reason = danger_reason(c.command)
                if reason:
                    errors.append(f"{where}: check 블록에 돌리면 안 되는 명령이 있어요({reason}): {c.command}")
    cycle = find_cycle(tickets)
    if cycle:
        errors.append(f"막는 관계가 순환해요: {' → '.join(cycle)}")
    return errors, warnings


def check_spec(folder: Path) -> list[str]:
    """명세(spec.md)의 ```smoke 줄도 모양과 위험 명령을 본다. 관문이 돌리기 전에 미리 알린다."""
    spec = (folder.parent if folder.name == "issues" else folder) / "spec.md"
    if not spec.is_file():
        return []
    errors: list[str] = []
    for fence in Doc(spec.read_text(encoding="utf-8-sig")).fences:
        if fence.group("info").strip() != "smoke":
            continue
        for line in fence.group("body").splitlines():
            line = SMOKE_TAG.sub("", line.strip())
            problems: list[str] = []
            for c in parse_checks([line], problems):
                reason = danger_reason(re.sub(r"[{}]", "", c.command))
                if reason:
                    errors.append(f"spec.md smoke: 돌리면 안 되는 명령이 있어요({reason}): {c.command}")
            errors += [f"spec.md smoke: {p}" for p in problems]
    return errors


def set_status(tickets: list[Ticket], ticket_id: str, status: str) -> str:
    if status not in STATUSES:
        raise SystemExit(f"상태 '{status}'는 쓸 수 없어요. {', '.join(STATUSES)} 중 하나예요")
    target = next((t for t in tickets if t.id == ticket_id), None)
    if target is None:
        raise SystemExit(f"티켓 {ticket_id}이 없어요")
    path = Path(target.path)
    doc = Doc(path.read_bytes().decode("utf-8"))
    if doc.outside(BLOCKED_SECTION) and status != "blocked":
        raise SystemExit(f"티켓 {ticket_id}에 ## BLOCKED 절이 있어요. 사람이 그 절을 지운 뒤에 상태를 바꿔요")
    lines = doc.outside(STATUS_LINE)
    if not lines:
        raise SystemExit(f"티켓 {ticket_id}에 Status 줄이 없어요")
    m = lines[0]
    new = doc.text[:m.start("value")] + status + doc.text[m.end("value"):]
    if new != doc.text:
        path.write_bytes(new.encode("utf-8"))
    return f"{ticket_id}: {status}"


def show(data, as_json: bool, text: str) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2) if as_json else text)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="로컬 티켓 도구", allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("command", choices=["list", "frontier", "overlap", "check", "set-status", "human-done"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--evidence", help="human-done: 한 일과 결과(한 줄)")
    parser.add_argument("--from-chat", help="human-done: 사용자가 채팅에 쓴 말 그대로(부모 세션만)")
    parser.add_argument("--json", action="store_true")
    a = parser.parse_args()
    tickets = load(a.folder)

    if a.command == "list":
        rows = [f"{t.id} [{t.status}] {t.title} | 막힘: {', '.join(t.blocked_by or []) or '-'}"
                f" | 파일: {', '.join(t.files) if t.files else '모름'} | 확인 {len(t.checks or [])}개"
                + (f" | 검수 {len(t.reviews)}개" if t.reviews else "")
                + (f" | 사람 단계 {len(t.humans) - len(t.humans_pending())}/{len(t.humans)}" if t.humans else "") for t in tickets]
        show({"tickets": [asdict(t) for t in tickets]}, a.json, "\n".join(rows) or "티켓 없음")
    elif a.command == "frontier":
        s = frontier(tickets)
        text = "\n".join([
            f"지금 시작: {', '.join(s['frontier']) or '없음'}",
            f"진행 중: {', '.join(s['claimed']) or '없음'}",
            "기다림: " + (", ".join(f"{k}(← {', '.join(v)})" for k, v in s["waiting"].items()) or "없음"),
            f"BLOCKED: {', '.join(s['blocked']) or '없음'}",
            "BLOCKED 뒤에 막힘: " + (", ".join(f"{k}(← {v})" for k, v in s["stuck"].items()) or "없음"),
            "기타 상태: " + (", ".join(f"{k}({v})" for k, v in s["other"].items()) or "없음"),
        ])
        show(s, a.json, text)
    elif a.command == "overlap":
        o = overlap(tickets)
        lines = [f"{' · '.join(p['tickets'])}: {', '.join(p['files'])}" for p in o["overlaps"]] or ["겹침 없음"]
        if o["unknown_files"]:
            lines.append(f"고칠 파일 모름: {', '.join(o['unknown_files'])}")
        show(o, a.json, "\n".join(lines))
    elif a.command == "check":
        errors, warnings = check(tickets)
        errors += check_spec(a.folder)
        show({"errors": errors, "warnings": warnings}, a.json,
             "\n".join([f"오류: {e}" for e in errors] + [f"경고: {w}" for w in warnings]) or "문제 없음")
        if errors:
            sys.exit(1)
    elif a.command == "set-status":
        if len(a.args) != 2 or not a.args[0].isdigit():
            raise SystemExit("사용: set-status <NN> <상태>")
        print(set_status(tickets, norm_id(a.args[0]), a.args[1]))
    elif a.command == "human-done":
        if len(a.args) != 2 or not all(x.isdigit() for x in a.args) or a.evidence is None:
            raise SystemExit('사용: human-done <NN> <번호> --evidence "<한 일과 결과>"')
        print(human_done(tickets, norm_id(a.args[0]), int(a.args[1]), a.evidence, a.from_chat))


if __name__ == "__main__":
    main()
