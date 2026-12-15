"""implement-spec의 다음 할 일 계산기.

사용: python -I -X utf8 next.py <기능 폴더> --base <승인 커밋> --branch <통합 브랜치> [--origin <처음 승인 커밋>] [--wt-root <폴더>] [--done 01,02] [--hold] [--resume] [--json]

통합 브랜치 폴더에서 돌린다. 티켓 상태 줄, 브랜치, worktree, 합친 커밋을 읽어 지금 할 일과 그 명령을 순서대로 낸다.
아무것도 바꾸지 않는다. 명령은 부모가 돌리고, 서브에이전트도 부모가 띄운다. 할 일을 하고 나면 다시 돌린다.

이름 규칙: implementer 브랜치 ticket/<기능>-<NN>, 리뷰 수정 브랜치 review/<기능>-fix-<이번에 합친 번호들>.
명령은 저장소 맨 위 폴더에서 돌린다(경로가 상대 경로).
worktree와 지시문 파일은 --wt-root(기본: 저장소 옆 <저장소 이름>.wt) 아래 <기능>-<NN>에 둔다.
상태 읽는 법: implementer 브랜치에 체크 표시(`- [x]`) 커밋이 있으면 끝남, 합친 커밋의 두 번째 부모가 그 브랜치 끝이면
합쳐짐, 통합 브랜치 폴더에 MERGE_HEAD가 있으면 merger가 합치는 중.
낡은 브랜치: 승인 커밋이 중간에 바뀌어(사람이 티켓을 고쳐 다시 승인) 브랜치가 지금 승인 커밋보다 먼저 갈라졌고, 그 사이에
그 티켓의 내용(Status 줄 빼고)이나 그 티켓 check가 쓰는 확인 파일이 바뀌었으면, 합치지 않고 restart를 낸다.
시작점(origin): 승인 커밋과 티켓 브랜치들이 갈라진 곳 중 가장 이른 곳. 승인이 바뀌어도 먼저 합친 티켓이 리뷰·요약에서 빠지지 않게
리뷰 기준점과 끝 요약의 log·diff는 여기서부터다. 지난 실행이 done으로 닫은 커밋보다 앞은 세지 않는다. 지난 실행을 done 없이
버려 남은 브랜치는 이번 것과 구별할 수 없으니, 승인 커밋을 바꿨으면 --origin <이번 실행의 처음 승인 커밋>으로 정해 준다.
--resume: 세션이 끊긴 뒤 이어받을 때. 앞 세션이 띄운 서브에이전트는 모두 멈춘 것으로 보고, 기다림 대신 relaunch(같은 worktree에서
reset 없이 이어 하는 지시문, 검수자·merger는 다시, 합치다 멈춘 merger는 git merge --abort)를 낸다. 돌고 있는 서브에이전트가 있으면 쓰지 않는다.
--hold: 사람의 답을 기다리는 동안(중간 멈춤, 방향 반대) 새 claim·start·restart·merge·리뷰·닫기·끝 보고를 할 일에서 빼고 "미룸"으로만 보인다.
검수(```review 항목이 있는 티켓): implementer가 끝나면 합치기 전에 verify(검수자 서브에이전트가 판정 파일
<기능>-<NN>.verdict.tsv를 씀). 그 브랜치 끝을 모두 통과로 판정했으면 merge, 실패면 rework(판정 파일을 .verdict-<n>.tsv로
옮기고 같은 worktree에서 implementer를 다시, 2번까지), 그래도 실패면 block(BLOCKED로 사람에게).
티켓 브랜치나 리뷰 수정이 이미 합친 검수 티켓 X의 파일을 고쳤으면 합치기 전에 그 브랜치 끝에서 X를 다시 verify(판정
<기능>-X.verdict.next.<source>.tsv, 지시문 <기능>-X.verifier.next.<source>.md, source는 02나 fix-01-02). 그 브랜치가 통합 브랜치 끝을
포함하지 않으면 먼저 catch-up(그 worktree에서 통합 브랜치를 합침: 합친 결과를 검수하게). 통과면 merge 명령이 원래 판정을
.verdict.prev.tsv로 백업하고 새 판정을 원래 자리로 옮긴다. 그 커밋이 통합 브랜치에 들어오지 못하면(merger BLOCKED, restart)
restore-verdict로 되돌린다. 실패면 티켓은 block, 리뷰 수정은 rework(fixer가 같은 fix worktree에서, 2번까지), 그래도 실패면 사람에게.
봉인(.seal)은 판정 자리로 옮길 때만 함께 옮기고, 보관용 이름(.verdict-<n>, .bad, .verdict.fix-*, 옛 브랜치 이름)으로 옮길 때는 지운다.
단계(phase): tickets, busy(합치는 중), review, close, done(끝), human(BLOCKED나 사람 단계 때문에 멈춤).
사람 단계(티켓의 ```human, 되돌릴 수 없는 일)는 에이전트가 하지 않는다: 닫기 전에 '사람이 볼 일'로 알리고, 모두 기록돼야 close가 나온다.
종료 코드: 0 계산함(할 일이 없어도), 2 입력·상태 오류.
"""

from __future__ import annotations

import argparse
import re
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tickets as T  # noqa: E402
from gate import decode, feature_dir, repo_root, seal_ok, seal_path  # noqa: E402
from prompt import guard_files  # noqa: E402

PY = "python -I -X utf8"
MAX_REWORK = 2  # 검수 실패 뒤 고쳐 다시 하는 횟수(done-gate의 "고치는 시도 2번")
LAUNCH = ("start", "relaunch", "merge", "verify", "fix", "rework", "merge-review")  # --resume이면 띄운 기록을 무시하고 다시 내는 띄우기 할 일(review는 보고 저장 전까지 늘 나옴)
HELD = ("claim", "start", "restart", "verify", "catch-up", "rework", "relaunch", "merge", "review", "fix", "merge-review", "close",
        "report")  # --hold 때 미루는 할 일
ARTIFACTS = "__pycache__·*.pyc·빌드 결과 같은 산출물"
STATUS_LINE = re.compile(r"^[\s*_-]*Status:")  # 낡음 판정에서 상태 줄은 빼고 비교
ADDED_DONE = re.compile(r"^\+[\s*_-]*Status:[\s*]*done[\s*]*$")  # 티켓을 done으로 닫은 diff 줄


class NextError(Exception):
    pass


@dataclass
class Action:
    kind: str
    say: str
    commands: list[str]
    tickets: list[str] = field(default_factory=list)


@dataclass
class Recheck:
    """reverify 결과: 합치려는 브랜치가 이미 합친 검수 티켓의 파일을 고쳤을 때 합치기 전에 할 것."""
    acts: list[Action] = field(default_factory=list)  # verify, 또는 하나뿐인 catch-up
    wait: list[str] = field(default_factory=list)  # 띄운 검수자를 기다림
    failed: list = field(default_factory=list)  # 다시 검수에 실패한 티켓
    moves: list[str] = field(default_factory=list)  # merge 명령 앞: 원래 판정 백업 → 새 판정을 원래 자리로
    rework: list = field(default_factory=list)  # fixer가 고칠 것 [(티켓, 옮길 판정 또는 None(이미 고치는 중), 고칠 판정 파일)]
    need_wt: bool = False  # 위 일은 그 브랜치 worktree에서 하는데 worktree가 없음


class Waits(list):
    """기다리는 것 목록. 띄운 서브에이전트의 보고·판정을 기다리는 줄은 agent()로 넣어 표시한다
    (--resume 안내는 이 표시로만 정한다: 문구에 기대지 않음). 막는 티켓·미룸·순서 기다림은 append()."""

    def __init__(self):
        super().__init__()
        self.agents = False

    def agent(self, *lines: str) -> None:
        self.extend(lines)
        self.agents = self.agents or bool(lines)


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


def out(repo: Path, *args: str) -> str:
    run = git(repo, *args)
    return decode(run.stdout).strip() if run.returncode == 0 else ""


def q(path: Path | str) -> str:
    return f'"{path}"'


class State:
    def __init__(self, a: argparse.Namespace):
        self.feature = feature_dir(a.folder).resolve()
        self.repo = repo_root(self.feature).resolve()
        self.name = self.feature.name
        self.rel = self.feature.relative_to(self.repo).as_posix()
        self.branch = a.branch
        current = out(self.repo, "branch", "--show-current")
        if current != a.branch:
            raise NextError(f"통합 브랜치 {a.branch}에서 돌려요(지금: {current or '브랜치 없음'})")
        self.base = out(self.repo, "rev-parse", "--short", "--verify", f"{a.base}^{{commit}}")
        if not self.base:
            raise NextError(f"승인 커밋이 없어요: {a.base}")
        self.tip = out(self.repo, "rev-parse", "--short", "HEAD")
        self.wt_root = Path(a.wt_root).resolve() if a.wt_root else self.repo.parent / f"{self.repo.name}.wt"
        self.tickets = T.load(self.feature)
        if not self.tickets:
            raise NextError(f"티켓이 없어요: {self.feature}")
        errors, _ = T.check(self.tickets)
        if errors:
            raise NextError("tickets check 오류: " + "; ".join(errors))
        self.by_id = {t.id: t for t in self.tickets}
        self.hold = a.hold
        self.resume = a.resume
        self.given_origin = a.origin
        self.origin = self.find_origin()
        merges = out(self.repo, "log", "--merges", "--format=%P", f"{self.origin}..HEAD").splitlines()
        self.merged_tips = {sha for line in merges for sha in line.split()[1:]}  # 합친 커밋의 두 번째 부모부터
        self.worktrees = {Path(line[9:]).resolve() for line in out(self.repo, "worktree", "list", "--porcelain").splitlines()
                          if line.startswith("worktree ")}
        self.done_ids = {T.norm_id(x) for x in (a.done or "").split(",") if x.strip()}
        self.merging = git(self.repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0

    def fork_at(self, ref: str) -> int | None:
        """브랜치가 통합 브랜치 줄기(첫 부모)에서 갈라진 곳의 줄기 위치(0 = HEAD, 클수록 오래됨).
        브랜치의 첫 부모를 따라가므로, implementer가 나중에 통합 브랜치를 합쳐도 처음 갈라진 곳이 나온다."""
        if ref not in self.forks:
            self.forks[ref] = None
            with subprocess.Popen(["git", "-C", str(self.repo), "rev-list", "--first-parent", f"refs/heads/{ref}"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as p:
                for c in p.stdout:  # 줄기에 닿으면 바로 멈춘다(긴 히스토리를 끝까지 읽지 않게)
                    if c.strip() in self.where:
                        self.forks[ref] = self.where[c.strip()]
                        break
                p.kill()
        return self.forks[ref]

    def closed_at(self, oldest: int) -> int | None:
        """줄기에서 line[oldest] 뒤부터 승인 커밋까지, 티켓을 done으로 닫은 가장 최근 커밋의 위치."""
        log = out(self.repo, "log", "--first-parent", "-p", "-U0", "--format=%x01%H", "-G", r"Status:[[:space:]*]*done",
                  f"{self.line[oldest]}..{self.line[self.base_at]}", "--", f"{self.rel}/issues")
        for chunk in log.split("\x01")[1:]:
            sha, _, diff = chunk.partition("\n")
            if any(ADDED_DONE.match(l) for l in diff.splitlines()):
                return self.where.get(sha.strip())
        return None

    def find_origin(self) -> str:
        """승인 커밋과, 이번 실행의 티켓 브랜치들이 줄기에서 갈라진 곳 중 가장 이른 곳. 지난 실행이 티켓을 done으로
        닫은 커밋보다 앞으로는 가지 않는다(남겨 둔 지난 브랜치가 리뷰·요약에 다시 들어오지 않게)."""
        self.line = out(self.repo, "rev-list", "--first-parent", "HEAD").splitlines()
        self.where = {sha: n for n, sha in enumerate(self.line)}
        self.forks: dict[str, int | None] = {}
        self.base_at = self.where.get(out(self.repo, "rev-parse", f"{self.base}^{{commit}}"))
        if self.base_at is None:
            raise NextError(f"승인 커밋 {self.base}가 통합 브랜치 {self.branch}의 줄기(첫 부모)에 없어요. --base를 확인해요")
        self.origin_from: list[str] = []
        if self.given_origin:
            at = self.where.get(out(self.repo, "rev-parse", f"{self.given_origin}^{{commit}}"))
            if at is None or at < self.base_at:
                raise NextError(f"--origin {self.given_origin}는 승인 커밋 {self.base}이거나 그보다 앞의 줄기 커밋이어야 해요")
            self.origin_from = ["--origin"]
            return out(self.repo, "rev-parse", "--short", self.line[at])
        forks = {t.id: f for t in self.tickets if t.status != "done" and self.sha(f"ticket/{self.name}-{t.id}")
                 for f in [self.fork_at(f"ticket/{self.name}-{t.id}")] if f is not None and f > self.base_at}
        if forks:
            floor = self.closed_at(max(forks.values()))
            forks = {i: f for i, f in forks.items() if floor is None or f <= floor}
        if not forks:
            return self.base
        oldest = max(forks.values())
        self.origin_from = sorted(i for i, f in forks.items() if f == oldest)
        return out(self.repo, "rev-parse", "--short", self.line[oldest])

    def origin_note(self) -> str:
        if self.origin_from == ["--origin"]:
            return "--origin으로 정함"
        return f"티켓 {', '.join(self.origin_from)} 브랜치가 갈라진 곳"

    # 경로와 명령
    def ticket_rel(self, t: T.Ticket) -> str:
        return Path(t.path).resolve().relative_to(self.repo).as_posix()

    def added_records(self, source: str) -> list[str]:
        """source 브랜치가 통합 브랜치에 없는 사람 단계 기록(`## 사람이 한 일`)을 더했으면 그 티켓 번호.
        기록은 사람이 통합 브랜치 폴더에서만 하니, 서브에이전트 브랜치에서 온 기록은 받지 않는다."""
        found = []
        for t in self.tickets:
            if not t.humans:
                continue
            rel = self.ticket_rel(t)
            def records(ref: str) -> dict:
                text = out(self.repo, "show", f"{ref}:{rel}")
                return T.parse_humans_done(T.Doc(text), t.humans) if text else {}
            mine = records(self.branch)
            if any(mine.get(n) != ev for n, ev in records(source).items()):
                found.append(t.id)
        return found

    def wt(self, suffix: str) -> Path:
        return self.wt_root / f"{self.name}-{suffix}"

    def tool(self, script: str) -> str:
        return f"{PY} {q(HERE / script)}"

    def tickets_cmd(self, *args: str) -> str:
        return f"{self.tool('tickets.py')} {q(self.rel)} {' '.join(args)}"

    def set_status(self, ids: list[str], status: str, message: str) -> list[str]:
        files = " ".join(q(self.ticket_rel(self.by_id[i])) for i in ids)
        return [self.tickets_cmd("set-status", i, status) for i in ids] + [f'git commit -m "{message}" -- {files}']

    def gate_cmd(self, ids: list[str], human: bool = True) -> str:
        """human이 거짓이면 남은 사람 단계(```human)를 막지 않고 '사람 차례'로만 보인다(리뷰 앞 관문). 닫기 관문은 참."""
        return (f"{self.tool('gate.py')} {q(self.rel)} --tickets {','.join(ids)} --base {self.base}" + self.verdicts_opt("--verdicts")
                + ("" if human or not any(self.by_id[i].humans for i in ids) else " --no-human"))

    def human_steps(self, ids: list[str]) -> list[str]:
        """닫기 전에 사람이 할 되돌릴 수 없는 단계(```human) 중 아직 기록되지 않은 것."""
        lines = []
        for i in ids:
            t = self.by_id[i]
            for n, h in t.humans_pending():
                lines.append(f"{i}: 사람 단계 {n}. {h.item} (끝났다고 볼 증거: {h.evidence}). 에이전트는 하지 않아요. 사람이 하거나 "
                             f"승인해 끝낸 뒤 터미널에서 `{self.tickets_cmd('human-done', i, str(n))} --evidence \"<한 일과 결과>\"`로 "
                             f"기록하고 그 티켓 파일만 커밋해요(`git commit -m \"{i} 사람 단계 {n}\" -- {q(self.ticket_rel(t))}`). "
                             "사용자가 채팅으로 했다고 하면 부모 세션이 `--from-chat \"<그 말 그대로>\"`를 붙여 기록해요")
        return lines

    def verdicts_opt(self, flag: str) -> str:
        """검수 항목이 있는 기능이면 판정 파일 폴더를 도구에 넘긴다(gate.py --verdicts, prompt.py --wt-root)."""
        return f" {flag} {q(self.wt_root)}" if any(t.reviews for t in self.tickets) else ""

    # 검수
    def verdict(self, t: T.Ticket) -> Path:
        return self.wt_root / f"{self.name}-{t.id}.verdict.tsv"

    def failed_verdicts(self, t: T.Ticket) -> list[Path]:
        """검수에 실패해 옮겨 둔 판정 파일(.verdict-<n>.tsv), 오래된 것부터."""
        found = self.wt_root.glob(f"{self.name}-{t.id}.verdict-*.tsv")
        return sorted((p for p in found if p.stem.rsplit("-", 1)[-1].isdigit()), key=lambda p: int(p.stem.rsplit("-", 1)[-1]))

    def backup(self, t: T.Ticket) -> Path:
        """다시 검수한 판정을 원래 자리로 옮기기 전에 원래 판정을 둘 곳(그 브랜치를 합치지 못하면 restore-verdict로 되돌린다)."""
        return self.wt_root / f"{self.name}-{t.id}.verdict.prev.tsv"

    def src_key(self, source: str) -> str:
        """다시 검수 파일 이름에 넣는 source: ticket/<기능>-02 → 02, review/<기능>-fix-01-02 → fix-01-02."""
        leaf = source.rsplit("/", 1)[-1]
        return leaf[len(self.name) + 1:] if leaf.startswith(f"{self.name}-") else leaf

    def catch_up_mark(self, source: str) -> Path:
        """catch-up 명령이 합치기 직전에 남기는 표시: 이 브랜치를 넘겼다(--done 기억)·합치기를 시도했다(충돌 뒤 다시 띄운 지시문과 비교)."""
        return self.wt_root / f"{self.name}-{self.src_key(source)}.catch-up"

    def recheck(self, t: T.Ticket, source: str) -> Path:
        """이미 합친 검수 티켓을 source 브랜치 끝에서 다시 검수한 판정(통과하면 원래 판정 자리로 옮긴다).
        source마다 따로 둔다: 함께 쓰면 다른 source의 검수자를 기다리거나 그 판정을 덮는다."""
        return self.wt_root / f"{self.name}-{t.id}.verdict.next.{self.src_key(source)}.tsv"

    @staticmethod
    def verdict_lines(path: Path) -> list[str]:
        return [l for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()] if path.is_file() else []

    def verdict_commit(self, path: Path) -> str:
        """판정 파일 첫 줄 `commit<탭><해시>`의 커밋(전체 해시). 없거나 풀 수 없으면 ''."""
        lines = self.verdict_lines(path)
        head = lines[0].split("\t") if lines else []
        if len(head) != 2 or head[0] != "commit":
            return ""
        return out(self.repo, "rev-parse", "--verify", "-q", f"{head[1].strip()}^{{commit}}")

    def verdict_state(self, t: T.Ticket, ref: str, path: Path | None = None) -> str | None:
        """판정 파일이 이 브랜치 끝을 판정했으면 '통과'·'실패'·'모양'(줄 모양이나 항목 글이 틀림: 다시 검수),
        아니면 None(없거나 낡음)."""
        path = path or self.verdict(t)
        commit = self.verdict_commit(path)
        if not commit or commit != self.sha(ref):
            return None
        lines = self.verdict_lines(path)
        if len(lines) < 2 or not seal_ok(path, lines[1], self.sha(ref)):
            return "모양"  # 봉인이 없거나 틀림: 이 지시문의 검수자가 쓴 판정이 아니다. 치우고 다시 검수
        rows = [l.split("\t", 3) for l in lines[2:]]
        items = [" ".join(r[1].split()) for r in rows if len(r) == 4]
        if len(items) != len(rows) or items != [r.item for r in t.reviews or []] or \
                any(r[2].strip() not in ("통과", "실패") for r in rows):
            return "모양"  # 검수자가 형식을 어김: 구현 탓이 아니니 고친 시도로 세지 않고 다시 검수
        return "통과" if all(r[2].strip() == "통과" for r in rows) else "실패"

    def verifier_brief(self, t: T.Ticket, source: str | None = None) -> Path:
        """검수자 지시문. 이미 합친 티켓을 source 브랜치 끝에서 다시 검수할 때는 source마다 이름을 따로 둔다
        (처음 검수나 다른 source의 지시문 시각과 섞이면 띄우지 않은 검수자를 기다린다)."""
        return self.wt_root / (f"{self.name}-{t.id}.verifier.next.{self.src_key(source)}.md" if source
                               else f"{self.name}-{t.id}.verifier.md")

    @staticmethod
    def move_verdict(src: Path, dst: Path) -> list[str]:
        """판정 파일을 판정 자리로 옮기는 명령(다시 검수 통과 → 원래 자리, 백업과 되돌리기): 봉인도 함께 옮긴다."""
        return [f"mv {q(src)} {q(dst)}"] + ([f"mv {q(seal_path(src))} {q(seal_path(dst))}"] if seal_path(src).is_file() else [])

    @staticmethod
    def archive_verdict(src: Path, dst: Path) -> list[str]:
        """판정 파일을 보관용 이름(.verdict-<n>, .bad, .verdict.fix-*, 옛 브랜치 이름)으로 옮기고 봉인은 지운다. 봉인은
        (비밀값, 커밋)만 서명하니, 남기면(옮겨도) 보관한 판정을 판정 자리로 되돌려 '실패'를 '통과'로 고쳐 쓸 수 있다.
        보관한 판정은 시도 횟수와 고칠 항목으로만 읽는다(봉인을 보지 않음)."""
        return [f"mv {q(src)} {q(dst)}", f"rm -f {q(seal_path(src))}"]

    def redo_verify(self, t: T.Ticket, path: Path, source: str, wt: Path, why: str, again: bool = False) -> Action:
        """검수자를 (다시) 띄우는 할 일. 모양이 틀린 판정 파일이 있으면 먼저 치운다."""
        brief = self.verifier_brief(t, source if again else None)
        bad = self.archive_verdict(path, path.with_name(path.name.replace('.tsv', '.bad.tsv'))) \
            if self.verdict_state(t, source, path) == "모양" else []
        return Action(
            "verify",
            f"{why} 판단 몫 모델로 새 서브에이전트에게 지시문 파일 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요"
            "(구현한 implementer·fixer에게 시키지 않아요). 검수자는 읽기만 하고 판정 파일 하나만 써요",
            bad + [f"{self.tool('prompt.py')} verifier {q(self.rel)} {t.id} --base {self.base} --branch {self.branch} "
                   f"--source {source} --worktree {q(wt)} --out {q(path)}{self.verdicts_opt('--wt-root')} > {q(brief)}"],
            [t.id])

    def relaunch_implementer(self, t: T.Ticket, rework: Path | None = None) -> Action:
        """보고 없이 멈춘 implementer를 같은 worktree에서 이어 하게 다시 띄운다(--resume)."""
        brief = self.wt_root / f"{self.name}-{t.id}.implementer.md"
        return Action(
            "relaunch",
            f"{t.id}: 앞 세션의 implementer가 보고 없이 멈췄다고 봐요(--resume). 같은 worktree {q(self.wt(t.id))}에서 이어 하는 "
            f"지시문을 만들어 새 implementer에게 worktree 폴더와 지시문 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요(백그라운드). "
            "지시문은 reset하지 않고 커밋된 일·커밋 안 된 변경을 먼저 보게 해요",
            [f"{self.tool('prompt.py')} implementer {q(self.rel)} {t.id} --base {self.base} --branch {self.branch} --resume"
             + (f" --rework {q(rework)}" if rework else "") + f"{self.verdicts_opt('--wt-root')} > {q(brief)}"],
            [t.id])

    def verifier_waiting(self, t: T.Ticket, path: Path, source: str | None = None) -> str:
        brief = self.verifier_brief(t, source)
        return (f"{t.id}: 검수자를 띄웠어요(지시문 {q(brief)}). 판정 파일 {q(path)}을 기다려요. 검수자가 판정 파일 없이 "
                f"끝났으면(BLOCKED 보고 등) 그 보고를 사람에게 넘기거나, 지시문 파일을 지우고 next.py를 다시 돌려 새 검수자를 띄워요")

    def rework_verdicts(self, t: T.Ticket, tag: str) -> list[Path]:
        """리뷰 수정(tag: fix-<합친 번호>)을 다시 검수했다가 실패해 fixer에게 돌려준 판정(.verdict.<tag>-<n>.tsv), 오래된 것부터."""
        stem = f"{self.name}-{t.id}.verdict.{tag}-"
        found = [p for p in self.wt_root.glob(f"{stem}*.tsv") if p.name[len(stem):-4].isdigit()]
        return sorted(found, key=lambda p: int(p.name[len(stem):-4]))

    def reverify(self, source: str, wt: Path, ids: list[str], worker: Path, tag: str | None = None) -> Recheck:
        """source 브랜치가 이미 합친 검수 티켓의 고칠 파일을 바꿨으면, 그 판정은 지금 내용을 덮지 않는다
        (gate.py가 '다시 검수'로 막음). 합치기 전에 source 끝에서 다시 검수한다. source가 통합 브랜치 끝을 포함하지
        않으면 그 끝의 판정은 합친 결과(먼저 합친 구현·고침 + source)를 덮지 못하니 먼저 catch-up(통합 브랜치를 합침).
        tag가 있으면(리뷰 수정) 실패한 판정을 fixer에게 돌려 같은 worktree에서 고치게 한다(MAX_REWORK번까지).
        ids는 catch-up 할 일의 티켓(티켓 브랜치면 그 티켓, 리뷰 수정이면 합친 티켓들), worker는 그 브랜치를 맡은 implementer·fixer
        지시문(catch-up이 충돌해 다시 띄웠으면 그 끝보다 새것: 합치는 중으로 기다린다)."""
        touched = set(out(self.repo, "diff", "--name-only", f"{self.branch}...{source}").splitlines())
        behind = git(self.repo, "merge-base", "--is-ancestor", self.branch, source).returncode != 0
        r = Recheck()
        lag: list[tuple[T.Ticket, list[str]]] = []
        for t in self.tickets:
            hit = sorted(set(t.files or []) & touched)
            if not (t.reviews and t.status in T.SATISFIED and hit) or self.verdict_state(t, source) == "통과":
                continue
            temp, brief = self.recheck(t, source), self.verifier_brief(t, source)
            state = self.verdict_state(t, source, temp)
            sent = self.rework_verdicts(t, tag) if tag else []
            if state is None and sent and self.newer_than_tip(sent[-1], source):
                r.rework.append((t, None, sent[-1]))  # fixer가 고치는 중(새 커밋 전)
            elif state is None and not self.resume and self.newer_than_tip(brief, source) and brief.stat().st_size > 0:
                r.wait.append(self.verifier_waiting(t, temp, source))
            elif behind:
                lag.append((t, hit))  # 이 끝의 판정(통과든 실패든)은 합친 결과를 덮지 못한다
            elif state == "통과":  # 원래 판정은 통합 브랜치에 들어간 것일 때만 백업(아직 못 합친 판정이 진짜 백업을 덮지 않게)
                now = self.verdict_commit(self.verdict(t))
                keep = self.move_verdict(self.verdict(t), self.backup(t)) if now and self.contains(now, "HEAD") \
                    else [f"rm -f {q(seal_path(self.verdict(t)))}"]
                r.moves += keep + self.move_verdict(temp, self.verdict(t))
            elif state == "실패" and tag and len(sent) < MAX_REWORK:
                r.rework.append((t, temp, self.wt_root / f"{self.name}-{t.id}.verdict.{tag}-{len(sent) + 1}.tsv"))
            elif state == "실패":
                r.failed.append(t)
            else:
                r.acts.append(self.redo_verify(
                    t, temp, source, wt,
                    f"{t.id}: {source}가 이미 합친 검수 티켓 {t.id}의 파일({', '.join(hit)})을 고쳐요. 그 판정은 고치기 전 내용이라, "
                    f"합치기 전에 {source} 끝에서 다시 검수해요(원래 판정 파일은 그대로 두고 {q(temp)}에 써요).", again=True))
        who = "리뷰 수정 fixer" if tag else "implementer"
        if lag and not (r.wait or r.rework):  # 그 worktree에서 검수자·fixer가 도는 동안은 합치지 않는다
            mark = self.catch_up_mark(source)
            if not self.resume and worker.is_file() and worker.stat().st_size > 0 and self.newer_than_tip(worker, source) \
                    and mark.is_file() and worker.stat().st_mtime >= mark.stat().st_mtime:  # 합치기를 시도한 뒤 다시 띄운 것만
                r.wait.append(f"{', '.join(ids)}: catch-up이 충돌해 다시 띄운 {who}가 통합 브랜치 {self.branch}를 합치는 중이에요(지시문 "
                              f"{q(worker)}). 보고를 기다려요. 합친 커밋이 생기면 새 끝에서 다시 검수가 나와요")
            else:
                r.acts = [self.catch_up(source, wt, ids, who, lag)]
        r.need_wt = wt.resolve() not in self.worktrees and bool(r.acts or r.wait or r.rework)
        return r

    def catch_up(self, source: str, wt: Path, ids: list[str], who: str, lag: list) -> Action:
        return Action(
            "catch-up",
            f"{source}가 이미 합친 검수 티켓의 파일을 고쳤어요({'; '.join(f'{t.id}: ' + ', '.join(hit) for t, hit in lag)}). 그런데 "
            f"{source}는 통합 브랜치 {self.branch}의 끝을 포함하지 않아, 그 끝에서 다시 검수해도 합친 결과(먼저 합친 구현·고침과 이 "
            f"브랜치)를 덮지 못해요. {who} 보고를 받은 뒤(아직 돌고 있으면 기다려요) 먼저 {source}의 worktree에서 통합 브랜치 끝을 합쳐요. 충돌이 나면 `git -C {q(wt)} merge --abort`로 "
            f"되돌리고, {who}를 같은 worktree에서 이어 하는 지시문(--resume, 늘 쓰는 지시문 파일 이름)으로 다시 띄우면서 '통합 브랜치 {self.branch}를 "
            f"`git merge --no-ff {self.branch}`로 합치고 충돌을 풀어 커밋한 뒤 관문을 다시 돌려 보고하라'고 덧붙여요. "
            "합친 뒤 next.py를 다시 돌리면 새 끝에서 다시 검수(verify)가 나와요",
            [f"touch {q(self.catch_up_mark(source))}", f"git -C {q(wt)} merge --no-ff --no-edit {self.branch}"], ids)

    def restore_verdicts(self) -> tuple[list[str], list[str]]:
        """다시 검수한 판정으로 원래 판정을 덮었는데(merge 명령의 옮기기) 그 커밋이 통합 브랜치에 들어오지 못했고(merger
        BLOCKED, restart, 그 브랜치에 새 커밋) 그 브랜치가 더는 합칠 차례가 아니면, 백업한 원래 판정을 제자리로 되돌리는
        명령과 그 티켓들. 되돌리지 않으면 관문이 '검수한 커밋이 HEAD에 없음'으로 계속 막는다."""
        pending = {self.sha(f"ticket/{self.name}-{t.id}") for t in self.tickets if t.status == "claimed"}
        merged = [t.id for t in self.tickets if t.status == "merged"]
        if merged:
            pending.add(self.sha(f"review/{self.name}-fix-{'-'.join(merged)}"))
        pending.discard("")
        cmds: list[str] = []
        ids: list[str] = []
        for t in self.tickets:
            prev, cur = self.backup(t), self.verdict(t)
            if not (t.reviews and t.status in T.SATISFIED and prev.is_file()):
                continue
            now = self.verdict_commit(cur)
            if now and (now in pending or self.contains(now, "HEAD")):
                continue
            back = self.verdict_commit(prev)
            if back and self.contains(back, "HEAD"):
                cmds += [f"rm -f {q(seal_path(cur))}"] + self.move_verdict(prev, cur)
                ids.append(t.id)
        return cmds, ids

    def retire_verdicts(self, t: T.Ticket, old: str) -> list[str]:
        """restart할 때 옛 브랜치의 판정 파일을 옛 브랜치 이름으로 옮겨 증거로 남긴다(새 브랜치의 시도 횟수와 섞이지 않게)."""
        stem = f"{self.name}-{t.id}."
        found = [p for p in [self.verdict(t)] + self.failed_verdicts(t) if p.is_file()]
        return [c for p in found for c in self.archive_verdict(p, p.with_name(f"{stem}{old.rsplit(chr(47), 1)[-1]}.{p.name[len(stem):]}"))]

    def restart_without_wt(self, t: T.Ticket) -> Action:
        branch, wt = f"ticket/{self.name}-{t.id}", self.wt(t.id)
        old = f"{branch}-old-{self.sha(branch)[:7]}"
        return Action(
            "restart",
            f"{t.id}: 브랜치 {branch}는 있는데 worktree가 없어요(BLOCKED를 풀었거나 정리됨). 검수·고치기·다시 띄우기는 그 worktree에서 "
            f"하니 그대로 이어 갈 수 없어요. 옛 브랜치는 이름을 바꿔 증거로 남기고, next.py를 다시 돌리면 새로 시작(start)이 나와요. "
            f"옛 작업을 이어 가려면 대신 `git worktree add {q(wt)} {branch}`로 worktree를 되살린 뒤 next.py를 다시 돌려요",
            [f"git branch -m {branch} {old}"] + self.retire_verdicts(t, old), [t.id])

    def newer_than_tip(self, path: Path, ref: str, own: bool = False) -> bool:
        """path가 브랜치 끝 커밋보다 나중에 만들어졌는지. own이면 그 브랜치가 스스로 한 마지막 커밋(첫 부모 줄의 합치기 아닌 커밋)
        과 비교한다: 뒤에 붙은 catch-up 합치기 커밋이 앞서 넘긴 기록을 지우지 않게."""
        rev = ["--first-parent", "--no-merges"] if own else []
        tip_time = int(out(self.repo, "log", "-1", *rev, "--format=%ct", f"refs/heads/{ref}") or 0)
        return path.is_file() and path.stat().st_mtime >= tip_time

    # 브랜치
    def sha(self, ref: str) -> str:
        return out(self.repo, "rev-parse", "--verify", "-q", f"refs/heads/{ref}")

    def is_merged(self, ref: str) -> bool:
        sha = self.sha(ref)
        return bool(sha) and sha in self.merged_tips

    def stale(self, ref: str, t: T.Ticket) -> bool:
        """승인 커밋보다 먼저 갈라졌고, 그 뒤 이 티켓의 내용이나 확인 파일이 바뀐 브랜치(옛 구현은 바뀐 요구를 모른다)."""
        at = self.fork_at(ref)
        if at is not None and at <= self.base_at:
            return False
        if at is None:
            return True
        fork = self.line[at]
        rel = self.ticket_rel(t)

        def body(rev: str) -> list[str]:
            return [l for l in out(self.repo, "show", f"{rev}:{rel}").splitlines() if not STATUS_LINE.match(l)]
        if body(fork) != body(self.base):
            return True
        files = guard_files(self.repo, [t], [], set(t.files or []))
        return bool(files) and git(self.repo, "diff", "--quiet", fork, self.base, "--", *files).returncode != 0

    def ahead(self, ref: str) -> int:
        return int(out(self.repo, "rev-list", "--count", f"HEAD..refs/heads/{ref}") or 0)

    def contains(self, commit: str, ref: str) -> bool:
        return git(self.repo, "merge-base", "--is-ancestor", commit, ref).returncode == 0

    def handed_on(self, t: T.Ticket, ref: str) -> bool:
        """implementer 다음 단계(merger·검수자 지시문)를 이 브랜치 끝 뒤에 만들었는지. 그렇다면 끝난 것으로 본다:
        체크 표시 없이 --done으로 넘긴 티켓도 다음 실행에서 --done 없이 merger·검수자를 기다리고, --resume이면 다시 낸다."""
        briefs = [self.wt_root / f"{self.name}-{t.id}.merger.md", self.verifier_brief(t)] + \
            list(self.wt_root.glob(f"{self.name}-*.verifier.next.{self.src_key(ref)}.md"))  # 이 브랜치 끝에서 다른 티켓을 다시 검수
        made = [p for p in briefs if p.is_file() and p.stat().st_size > 0] + [self.catch_up_mark(ref)]  # 표시는 빈 파일
        return any(self.newer_than_tip(p, ref, own=True) for p in made)

    def needs_verify(self, t: T.Ticket, ref: str) -> bool:
        return bool(t.reviews) and self.verdict_state(t, ref) != "통과"

    def exhausted(self, t: T.Ticket, ref: str) -> bool:
        """검수에서 고친 시도를 다 쓰고 또 실패함: block할 차례(worktree가 없어도. restart로 시도 횟수를 지우지 않게)."""
        return self.verdict_state(t, ref) == "실패" and len(self.failed_verdicts(t)) >= MAX_REWORK

    def ticked(self, ref: str, t: T.Ticket) -> bool:
        diff = out(self.repo, "diff", f"HEAD...refs/heads/{ref}", "--", self.ticket_rel(t))
        return any(line.startswith("+") and "- [x]" in line.lower() for line in diff.splitlines())

    def launched(self, brief: Path, ref: str) -> bool:
        """merger 지시문이 '띄움' 표시인지: 비어 있지 않고(prompt.py가 실패하면 빈 파일) 그 브랜치 끝 커밋보다 나중에 만들어짐.
        --resume이면 앞 세션이 띄운 것은 모두 멈춘 것으로 보아 '띄움'이 아니다(다시 띄울 할 일이 나옴)."""
        if self.resume or not brief.is_file() or brief.stat().st_size == 0:
            return False
        tip_time = int(out(self.repo, "log", "-1", "--format=%ct", f"refs/heads/{ref}") or 0)
        return brief.stat().st_mtime >= tip_time

    def committed_status(self, t: T.Ticket) -> str | None:
        text = out(self.repo, "show", f"HEAD:{self.ticket_rel(t)}")
        return status_field(text) if text else None


def status_field(text: str) -> str | None:
    values = [m.group("value") for m in T.Doc(text).outside(T.FIELD) if m.group("key") == "Status"]
    return values[0] if values else None


def plan(s: State) -> dict:
    actions: list[Action] = []
    waiting = Waits()
    human: list[str] = []
    result = {"feature": s.rel, "branch": s.branch, "tip": s.tip, "base": s.base, "origin": s.origin,
              "origin_note": s.origin_note() if s.origin != s.base else "", "wt_root": str(s.wt_root)}

    def done(phase: str) -> dict:
        if s.hold:  # 미룬 할 일에는 아래 --resume 안내를 붙이지 않는다
            for a in [a for a in actions if a.kind in HELD]:
                actions.remove(a)
                waiting.append(f"멈춤(--hold) 중이라 미뤘어요: [{a.kind}] {', '.join(a.tickets)}. 사람이 답한 뒤 --hold 없이 다시 돌려요")
        if waiting.agents and not s.resume:  # 띄운 서브에이전트를 기다릴 때만
            waiting.append("세션이 새로 시작됐거나 서브에이전트가 보고 없이 끝났으면(알림은 왔는데 보고가 없음, 또는 지시문을 만든 지 "
                           "오래됐는데 커밋이 없음) `--resume`을 붙여 다시 돌려요: 앞 세션이 띄운 것을 모두 멈춘 것으로 보고 다시 띄울 "
                           "할 일을 내요. 아직 돌고 있는 서브에이전트가 있으면 붙이지 않아요(둘이 같은 worktree를 고침)")
        if s.resume and any(a.kind in LAUNCH and a.commands != ["git merge --abort"] for a in actions):
            waiting.append("다시 띄운 뒤에는 --resume 없이 돌려요(붙이면 방금 띄운 서브에이전트를 또 띄워요)")
        return {**result, "phase": phase, "actions": [asdict(a) for a in actions], "waiting": waiting, "human": human}

    # 1. 바꾸고 커밋하지 않은 Status 줄
    changed = [t for t in s.tickets if t.status != "blocked"  # BLOCKED 기록은 커밋하지 않고 남긴다(done-gate 4절)
               and status_field(Path(t.path).read_text(encoding="utf-8-sig")) != s.committed_status(t)]
    if changed:
        files = " ".join(q(s.ticket_rel(t)) for t in changed)
        actions.append(Action("commit-status", "Status 줄을 바꾸고 커밋하지 않은 티켓이 있어요. 그 티켓 파일만 커밋해요",
                              [f'git commit -m "{s.name}: 티켓 상태" -- {files}'], [t.id for t in changed]))
        return done("tickets")
    if s.merging:
        if s.resume:
            actions.append(Action(
                "relaunch",
                "merger가 합치다 멈췄어요(MERGE_HEAD 있음). 합치던 것만 취소하고(`git merge --abort`: 합치기 전 상태로, 작업 트리의 "
                "다른 수정은 남음) --resume으로 next.py를 다시 돌리면 merger를 다시 띄울 할 일이 나와요", ["git merge --abort"], []))
            return done("busy")
        waiting.agent("merger가 합치는 중(MERGE_HEAD 있음): merger 보고를 기다려요. merger가 보고하고 끝났는데 남아 있으면 사람이 봐요"
                       "(보고 없이 끝났으면 아래 --resume 안내대로)")
        return done("busy")

    front = T.frontier(s.tickets)
    for tid, root in front["stuck"].items():
        human.append(f"{tid}: BLOCKED 티켓 {root}에 막혀 시작하지 않아요")
    cleanup: list[str] = []
    set_merged: list[str] = []
    to_merge: list[T.Ticket] = []
    to_start: list[T.Ticket] = []
    to_verify: list[T.Ticket] = []
    for t in s.tickets:
        branch, wt = f"ticket/{s.name}-{t.id}", s.wt(t.id)
        has_wt = wt.resolve() in s.worktrees
        if t.status == "blocked":
            note = f" worktree {q(wt)}는 사람이 원인을 본 뒤 지워요" if has_wt else ""
            human.append(f"{t.id}: BLOCKED(티켓 끝 `## BLOCKED` 절). 사람이 풀기 전에는 다시 띄우지 않아요.{note}")
            continue
        if t.status in T.SATISFIED:
            if has_wt:
                cleanup.append(f"git worktree remove {q(wt)}")
            continue
        if t.status != "claimed" or t.id in front["stuck"]:
            continue
        if not s.sha(branch):
            to_start.append(t)
        elif s.is_merged(branch):
            set_merged.append(t.id)
        elif s.stale(branch, t):
            old = f"{branch}-old-{s.sha(branch)[:7]}"
            actions.append(Action(
                "restart",
                f"{t.id}: 브랜치 {branch}는 지금 승인 커밋 {s.base}보다 먼저 갈라졌고, 그 뒤 이 티켓(또는 그 확인 파일)이 바뀌었어요"
                f"(사람이 고쳐 다시 승인). 옛 구현은 바뀐 요구를 모르니 합치지 않아요. 그 worktree에서 implementer가 아직 돌고 있지 "
                f"않은지 본 뒤 정리하고(거부되면 `git -C {q(wt)} status --short --untracked-files=all`로 보고, 다시 생기는 "
                f"{ARTIFACTS}뿐일 때만 --force), 옛 브랜치는 이름을 바꿔 증거로 남겨요. next.py를 다시 돌리면 새로 시작(start)이 나와요",
                ([f"git worktree remove {q(wt)}"] if has_wt else []) + [f"git branch -m {branch} {old}"]
                + s.retire_verdicts(t, old), [t.id]))
        elif s.ahead(branch) and (s.ticked(branch, t) or t.id in s.done_ids or s.handed_on(t, branch)) \
                and (has_wt or not s.needs_verify(t, branch) or s.exhausted(t, branch)):  # 검수·rework는 그 worktree에서 한다
            (to_verify if s.needs_verify(t, branch) else to_merge).append(t)
        elif not has_wt:
            actions.append(s.restart_without_wt(t))
        elif s.resume:
            actions.append(s.relaunch_implementer(t))  # 체크 표시 전에 멈춘 implementer(커밋이 있든 없든)
        elif s.ahead(branch):
            waiting.agent(f"{t.id}: implementer가 구현 중이에요(체크 표시 커밋 전). 보고를 기다려요. 보고가 '통과'인데 "
                           f"체크 표시가 없으면(증명한 기준 0개) `--done {t.id}`를 붙여 다시 돌려요")
        else:
            waiting.agent(f"{t.id}: implementer 진행 중(worktree 있음, 브랜치 {branch}에 아직 커밋 없음). 보고를 기다려요. "
                           f"이 세션에서 띄운 기록이 없을 때만 {q(s.wt_root / f'{s.name}-{t.id}.implementer.md')}로 띄워요")
    for tid, missing in front["waiting"].items():
        waiting.append(f"{tid}: 막는 티켓({', '.join(missing)})이 합쳐지면 시작해요")

    if cleanup:
        actions.append(Action("cleanup", "끝난(또는 BLOCKED) 티켓의 worktree를 정리해요(브랜치는 남겨요). 추적 안 되는 파일 때문에 "
                              "거부되면 `git -C <worktree> status --short --untracked-files=all`로 보고, 다시 생기는 "
                              f"{ARTIFACTS}뿐일 때만 `--force`를 붙여요", cleanup))
    # 2. 합쳐진 티켓의 상태부터(다음 merger 지시문이 그 상태를 읽음)
    if set_merged:
        actions.append(Action("set-merged", "merger가 합친 티켓을 merged로 바꿔 커밋해요",
                              s.set_status(set_merged, "merged", f"{s.name} {','.join(set_merged)} merged"), set_merged))
        return done("tickets")
    # 2-1. 다시 검수한 판정으로 덮은 원래 판정: 그 브랜치를 합치지 못했으면 되돌린다(다음 merge의 옮기기와 섞이지 않게 먼저)
    restore, restored = s.restore_verdicts()
    if restore:
        actions.append(Action(
            "restore-verdict",
            f"티켓 {', '.join(restored)}: 다시 검수한 판정으로 원래 판정을 덮었는데, 그 판정의 커밋이 통합 브랜치에 들어오지 않았어요"
            "(merger가 BLOCKED로 끝났거나, 그 브랜치를 restart했거나 새 커밋이 생김). 백업한 원래 판정을 봉인과 함께 제자리로 "
            "되돌려요. 그 브랜치를 다시 합칠 때는 다시 검수가 또 나와요", restore, restored))
        return done("tickets")
    # 3. 시작할 티켓
    if front["frontier"]:
        ids = front["frontier"]
        shared = [p for p in T.overlap(s.tickets)["overlaps"] if set(p["tickets"]) & set(ids)]
        say = ("먼저 빨간 확인을 돌려요(구현 전에는 check가 실패해야 해요). 종료 1이면 `빨강`·`면제`·`검수만`이 아닌 티켓(초록·막음·확인 없음)은 "
               "claim 명령에서 빼고, 그 티켓 끝에 `## BLOCKED` 절(빨간 확인 결과와 사람에게 물을 질문)을 붙이고 "
               "`set-status <NN> blocked`를 해요(커밋하지 않아요. 그래야 다시 claim으로 나오지 않아요). 초록은 확인이 바뀔 동작을 못 잡거나, 옛 동작을 고정해 요구와 부딪히거나, "
               "다른 티켓이 이미 그 일을 했다는 뜻이에요. 나머지 frontier 티켓을 claimed로 바꿔 그 티켓 파일만 커밋하고, next.py를 다시 돌리면 시작 명령이 나와요")
        if shared:
            say += ". 같은 파일을 고치는 티켓이 함께 돌아요(merger가 충돌을 풀어요): " + \
                   "; ".join(f"{' · '.join(p['tickets'])}: {', '.join(p['files'])}" for p in shared)
        red_cmd = f"{s.tool('gate.py')} {q(s.rel)} --red --tickets {','.join(ids)}"
        actions.append(Action("claim", say, [red_cmd] + s.set_status(ids, "claimed", f"{s.name} {','.join(ids)} claimed"), ids))
    for t in to_start:
        branch, wt = f"ticket/{s.name}-{t.id}", s.wt(t.id)
        brief = s.wt_root / f"{s.name}-{t.id}.implementer.md"
        actions.append(Action(
            "start",
            f"{t.id} implementer를 띄워요: worktree를 만들고 지시문을 만든 뒤, 서브에이전트에게 worktree 폴더 {q(wt)}와 "
            f"지시문 파일 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요(백그라운드로, 여러 개면 동시에)",
            [f"git worktree add -b {branch} {q(wt)} HEAD",
             f"{s.tool('prompt.py')} implementer {q(s.rel)} {t.id} --base {s.base} --branch {s.branch} > {q(brief)}"],
            [t.id]))
    # 3-1. 검수: 검수 항목이 있는 티켓은 implementer가 아닌 검수자가 판정한 뒤에 합친다
    for t in to_verify:
        branch, wt = f"ticket/{s.name}-{t.id}", s.wt(t.id)
        verdict, brief = s.verdict(t), s.verifier_brief(t)
        failed = s.failed_verdicts(t)
        state = s.verdict_state(t, branch)
        if s.exhausted(t, branch):
            actions.append(Action(
                "block",
                f"{t.id}: 검수에서 세 번 실패했어요(고친 시도 2번). 판정 파일 {q(verdict)}와 앞선 판정 "
                f"{', '.join(q(p) for p in failed)}의 실패 항목·증거를 티켓 끝 `## BLOCKED` 절로 붙이고 BLOCKED로 바꿔요"
                "(커밋하지 않아요). 이 티켓은 합치지 않고, 사람이 항목이나 구현을 본 뒤 풀어요",
                [s.tickets_cmd("set-status", t.id, "blocked")], [t.id]))
        elif state == "실패":
            moved = verdict.with_name(f"{s.name}-{t.id}.verdict-{len(failed) + 1}.tsv")
            impl = s.wt_root / f"{s.name}-{t.id}.implementer.md"
            actions.append(Action(
                "rework",
                f"{t.id}: 검수자가 실패로 판정했어요(판정 파일 {q(verdict)}). 판정 파일을 옮겨 증거로 남기고, 실패 항목을 넣은 "
                f"지시문을 만들어 같은 worktree {q(wt)}에서 implementer를 다시 띄워요(백그라운드). 고친 시도 {len(failed) + 1}/{MAX_REWORK}",
                s.archive_verdict(verdict, moved) +
                [f"{s.tool('prompt.py')} implementer {q(s.rel)} {t.id} --base {s.base} --branch {s.branch} --rework {q(moved)}"
                 f"{s.verdicts_opt('--wt-root')} > {q(impl)}"],
                [t.id]))
        elif state is None and failed and s.newer_than_tip(failed[-1], branch):
            if s.resume:
                actions.append(s.relaunch_implementer(t, failed[-1]))
            else:
                waiting.agent(f"{t.id}: implementer가 검수 실패 항목을 고치는 중이에요(새 커밋 전). 보고를 기다려요")
        elif state is None and not s.resume and s.newer_than_tip(brief, branch) and brief.stat().st_size > 0:
            waiting.agent(s.verifier_waiting(t, verdict))
        else:
            why = (f"{t.id}: 판정 파일 {q(verdict)}의 줄 모양·항목 글이 티켓과 다르거나 봉인이 맞지 않아요(검수자가 형식을 어겼거나, "
                   "이 커밋에 대해 띄운 검수자가 쓴 판정이 아님: 누가 썼는지 보고에 적어요). 고친 시도로 세지 "
                   "않고 그 파일을 치운 뒤 새 검수자로 다시 검수해요." if state == "모양" else
                   f"{t.id}: implementer가 끝났어요. 합치기 전에 검수자를 띄워요: 보고와 브랜치를 대조한 뒤(아래 diff, `스킬:` 줄) "
                   "지시문을 만들어요.")
            act = s.redo_verify(t, verdict, branch, wt, why)
            act.commands.insert(0, f"git diff --stat {s.branch}...{branch}")
            actions.append(act)
    # 4. merger는 하나씩(같은 폴더에서 합침). 지시문 파일이 있으면 띄운 것으로 본다(두 번 띄우지 않게)
    launched = [t for t in to_merge if s.launched(s.wt_root / f"{s.name}-{t.id}.merger.md", f"ticket/{s.name}-{t.id}")]
    if launched:
        t = launched[0]
        waiting.agent(f"{t.id}: merger를 띄웠어요(지시문 {q(s.wt_root / f'{s.name}-{t.id}.merger.md')} 있음). 보고를 기다려요. "
                       "merger가 BLOCKED로 끝났으면(합친 커밋 없음) 그 기록을 티켓 끝 `## BLOCKED` 절로 붙여요")
        waiting += [f"{o.id}: 끝났어요. 앞 merger가 끝난 뒤 합쳐요" for o in to_merge if o is not t]
    elif to_merge:
        t = to_merge[0]
        source = f"ticket/{s.name}-{t.id}"
        brief = s.wt_root / f"{s.name}-{t.id}.merger.md"
        rc = s.reverify(source, s.wt(t.id), [t.id], s.wt_root / f"{s.name}-{t.id}.implementer.md")
        forged = s.added_records(source)
        if forged:
            actions.append(Action(
                "block",
                f"{t.id}: 브랜치가 티켓 {', '.join(forged)}의 `## 사람이 한 일`(사람 단계 기록)을 더하거나 바꿨어요. 이 기록은 사람만 "
                f"통합 브랜치에서 하니 합치지 않아요. {t.id} 티켓 끝 `## BLOCKED` 절에 적고 BLOCKED로 바꿔요(커밋하지 않아요)",
                [s.tickets_cmd("set-status", t.id, "blocked")], [t.id]))
        elif rc.failed:
            actions.append(Action(
                "block",
                f"{t.id}: 이미 합친 검수 티켓 {', '.join(b.id for b in rc.failed)}의 파일을 고쳤는데, {t.id} 브랜치 끝에서 다시 검수했더니 "
                f"실패했어요(판정 파일 {', '.join(q(s.recheck(b, source)) for b in rc.failed)}). 그 실패 항목·증거를 {t.id} 티켓 끝 "
                f"`## BLOCKED` 절로 붙이고 BLOCKED로 바꿔요(커밋하지 않아요). {t.id}는 합치지 않아요(합친 티켓의 판정은 그대로)",
                [s.tickets_cmd("set-status", t.id, "blocked")], [t.id]))
        elif rc.need_wt:
            actions.append(s.restart_without_wt(t))
        elif rc.acts or rc.wait:
            actions += rc.acts
            waiting.agent(*rc.wait)
        else:
            actions.append(Action(
                "merge",
                f"{t.id} implementer가 끝났어요. 보고와 브랜치를 대조한 뒤(아래 diff의 바뀐 파일이 보고와 같은지, {ARTIFACTS}이 "
                f"커밋되지 않았는지(있으면 implementer에게 `git rm --cached`로 추적만 빼게 하고 합치지 않음), `스킬:` 줄에 "
                f"'안 부름'·'실패'가 없는지) "
                f"merger 지시문을 지금 만들고 바로 merger를 통합 브랜치 폴더에서 띄워요. BLOCKED 보고면 그 기록을 티켓 끝 "
                f"`## BLOCKED` 절로 붙이고(커밋하지 않음) merger는 띄우지 않아요",
                [f"git diff --stat {s.branch}...{source}"] + rc.moves +
                [f"{s.tool('prompt.py')} merger {q(s.rel)} {t.id} --source {source} --base {s.base} "
                 f"--branch {s.branch}{s.verdicts_opt('--wt-root')} > {q(brief)}"],
                [t.id]))
    if to_merge and not launched:
        waiting += [f"{o.id}: 끝났어요. 앞 merger가 끝난 뒤 합쳐요" for o in to_merge[1:]]
    open_ids = [t.id for t in s.tickets if t.status not in T.SATISFIED and t.status != "blocked"
                and t.id not in front["stuck"]]
    if open_ids or actions or waiting:
        return done("tickets")

    # 5. 모두 합쳐짐: 통합 관문 → 리뷰 → 리뷰 수정 → 닫기
    merged = [t.id for t in s.tickets if t.status == "merged"]
    if not merged:
        finished = [t.id for t in s.tickets if t.status in T.SATISFIED]
        if finished:  # 만든 것이 있을 때만 끝 요약(전부 BLOCKED면 사람이 볼 일만 남는다)
            reviews = sorted(s.wt_root.glob(f"{s.name}-review-*.md"), key=lambda p: p.stat().st_mtime)
            where = [f"결정 기록 {q(s.wt_root / f'{s.name}-trail.tsv')}"] + ([f"리뷰 보고 {q(reviews[-1])}"] if reviews else [])
            actions.append(Action(
                "report",
                "끝났어요. 사람에게 결정용 요약을 보고해요(질문이 아니라 보고. 날것의 로그는 붙이지 않고 위치만): 사용자의 목표 한 줄, "
                "만든 것(티켓마다 한 줄), 실제 출력 핵심(아래 관문 결과와 프로그램을 돌린 결과 몇 줄), 리뷰에서 고친 것·남긴 것, "
                f"사람이 볼 일(BLOCKED·결정할 것), 원본 위치(통합 브랜치 {s.branch}, {', '.join(where)}). "
                "통합 브랜치를 main에 합치는 일은 사람이 해요",
                [f"git log --oneline {s.origin}..HEAD", f"git diff --stat {s.origin}..HEAD", s.gate_cmd(finished)], finished))
        return done("human" if human else "done")
    rnd = "-".join(merged)  # 이번 차례에 합친 티켓. 옛 차례의 리뷰 기록과 섞이지 않게 이름에 붙인다
    review = f"review/{s.name}-fix-{rnd}"
    rwt = s.wt(f"fix-{rnd}")
    all_ids = sorted(merged + [t.id for t in s.tickets if t.status == "done"])  # 앞서 끝난 티켓이 깨지지 않았는지도 본다
    gate_all = s.gate_cmd(all_ids)
    gate_review = s.gate_cmd(all_ids, human=False)
    steps = s.human_steps(merged)
    close = ([gate_all]
             + s.set_status(merged, "done", f"{s.name} {','.join(merged)} done"))
    report = s.wt_root / f"{s.name}-review-{rnd}.md"
    if not s.sha(review) and not report.is_file():
        actions.append(Action(
            "review",
            f"모든 티켓이 합쳐졌어요. (1) 통합 관문을 돌려요. 통과가 아니면 멈추고 사람에게 보고해요. (2) Skill "
            f"`pmstack:standards-review`로 기준점 {s.origin}부터 리뷰하고"
            + (f"(승인 커밋 {s.base}가 중간에 바뀌어, 먼저 합친 티켓이 빠지지 않게 처음 갈라진 곳부터: {s.origin_note()}. "
               "이번 실행의 처음 승인 커밋과 다르면 next.py에 --origin <처음 승인 커밋>을 붙여 다시 돌려요)" if s.origin != s.base else "")
            + f" 보고를 {q(report)}에 저장해요. 리뷰 서브에이전트에게는 읽기만 시키고, 이 통합 브랜치 폴더에서 "
            "`git stash`·`reset`·`checkout`·`clean`·`commit`을 하지 말라고(실험은 저장소 밖 복사본에서) 지시문에 적어요. "
            "저장한 뒤 next.py를 다시 돌리면 고칠 길(fix)과 닫는 길(close)이 나와요",
            [gate_review], merged))
        human += steps
        return done("review")
    if not s.sha(review):
        brief = s.wt_root / f"{s.name}-fix-{rnd}.fixer.md"
        actions.append(Action(
            "fix",
            f"리뷰 보고 {q(report)}에 고칠 지적(Standards·Spec)이 있으면 이 길: worktree와 fixer 지시문을 만들고, 서브에이전트에게 "
            f"worktree 폴더 {q(rwt)}와 지시문 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요. 거짓 지적은 보고에서 지우고 이유를 적어요",
            [f"git worktree add -b {review} {q(rwt)} HEAD",
             f"{s.tool('prompt.py')} fixer {q(s.rel)} --tickets {','.join(merged)} --base {s.base} --branch {s.branch} "
             f"--review {q(report)}{s.verdicts_opt('--wt-root')} > {q(brief)}"],
            merged))
        if steps:
            human += steps
            human.append("고칠 지적이 없으면(fix 대신) 사람 단계를 기록한 뒤 next.py를 다시 돌리면 닫는 길(close)이 나와요")
        else:
            actions.append(Action("close", "고칠 지적이 없으면(fix 대신) 이 길: 통합 관문을 다시 돌려 통과하면 done으로 닫아요",
                                  close, merged))
        return done("review")
    if s.is_merged(review) and steps:
        human += steps
        return done("human")
    if s.is_merged(review):
        actions.append(Action("close", "리뷰 수정이 합쳐졌어요. 통합 관문을 다시 돌려 통과하면 티켓을 done으로 닫고 정리해요"
                              f"(worktree 정리가 거부되면 남은 것이 다시 생기는 {ARTIFACTS}뿐일 때만 --force)",
                              close + ([f"git worktree remove {q(rwt)}"] if rwt.resolve() in s.worktrees else []), merged))
        return done("close")
    fix_moves: list[str] = []
    if s.ahead(review) and not s.launched(s.wt_root / f"{s.name}-fix-{rnd}.merger.md", review):
        # 리뷰 수정이 검수 티켓의 파일을 고쳤으면, 그 내용은 아직 아무도 검수하지 않았다: 합치기 전에 다시 검수
        forged = s.added_records(review)
        if forged:
            human.append(f"리뷰 수정 브랜치 {review}가 티켓 {', '.join(forged)}의 `## 사람이 한 일`(사람 단계 기록)을 더하거나 바꿨어요. "
                         "이 기록은 사람만 통합 브랜치에서 하니 합치지 않아요. 사람이 봐요")
            return done("human")
        rc = s.reverify(review, rwt, merged, s.wt_root / f"{s.name}-fix-{rnd}.fixer.md", f"fix-{rnd}")
        if rc.failed:
            human += [f"{t.id}: 리뷰 수정 뒤 다시 검수했더니 {MAX_REWORK}번 고쳐도 실패했어요(판정 파일 {q(s.recheck(t, review))}). "
                      "리뷰 수정을 합치지 않고 사람이 봐요" for t in rc.failed]
            waiting.agent(*rc.wait)
            return done("human")
        if rc.need_wt:
            human.append(f"리뷰 수정 브랜치 {review}는 있는데 worktree {q(rwt)}가 없어요. 다시 검수·고치기는 그 worktree에서 하니 "
                         f"`git worktree add {q(rwt)} {review}`로 되살린 뒤 next.py를 다시 돌려요")
            return done("human")
        actions += rc.acts
        waiting.agent(*rc.wait)
        fix_moves = rc.moves
        brief = s.wt_root / f"{s.name}-fix-{rnd}.fixer.md"
        fixer = (f"{s.tool('prompt.py')} fixer {q(s.rel)} --tickets {','.join(merged)} --base {s.base} --branch {s.branch} "
                 f"--review {q(report)}{s.verdicts_opt('--wt-root')}")
        new = [r for r in rc.rework if r[1] is not None]
        fixing = [r for r in rc.rework if r[1] is None]
        if new and (rc.acts or rc.wait or fixing):  # 다른 검수가 돌거나 fixer가 이미 고치는 중: 한 worktree에 하나씩
            waiting.append(f"다시 검수에 실패한 {', '.join(t.id for t, _, _ in new)}은 지금 도는 검수·고치기를 기다려요. 끝나면 fixer에게 돌려요")
        elif new:
            actions.append(Action(
                "rework",
                f"리뷰 수정을 다시 검수했더니 실패했어요({', '.join(t.id for t, _, _ in new)}). 판정을 옮기고 같은 fix worktree "
                f"{q(rwt)}에서 실패 항목만 고치는 지시문을 만들어, 새 fixer에게 worktree 폴더와 지시문 {q(brief)}만 주고 '읽고 그대로 "
                f"따르라'고 해요(이 리뷰 차례에 {MAX_REWORK}번까지)",
                [c for t, temp, dst in new for c in s.archive_verdict(temp, dst)]
                + [fixer + "".join(f" --rework {q(dst)}" for _, _, dst in new) + f" > {q(brief)}"],
                merged))
        elif fixing:
            files = "".join(f" --rework {q(dst)}" for _, _, dst in fixing)
            if s.resume:
                actions.append(Action(
                    "relaunch",
                    f"앞 세션의 fixer가 다시 검수 실패를 고치다 보고 없이 멈췄다고 봐요(--resume). 같은 worktree {q(rwt)}에서 이어 하는 "
                    f"지시문을 만들어 새 fixer에게 worktree 폴더와 지시문 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요",
                    [fixer + files + f" --resume > {q(brief)}"], merged))
            else:
                waiting.agent(f"fixer가 다시 검수 실패 항목을 고치는 중이에요({', '.join(t.id for t, _, _ in fixing)}, 새 커밋 전). "
                               "보고를 기다려요. fixer가 커밋 없이 끝났으면(고칠 수 없다고 봄) 그 보고를 사람에게 넘겨요")
        if rc.acts or rc.wait or rc.rework:  # human에는 앞 단계의 BLOCKED 줄이 있을 수 있다: 그것만으로 멈추지 않는다
            return done("review")
    if s.ahead(review) and s.launched(s.wt_root / f"{s.name}-fix-{rnd}.merger.md", review):
        waiting.agent(f"리뷰 수정 merger를 띄웠어요(지시문 {q(s.wt_root / f'{s.name}-fix-{rnd}.merger.md')} 있음). 보고를 "
                       "기다려요. merger가 BLOCKED로 끝났으면(합친 커밋 없음) 사람에게 보고해요")
        return done("review")
    if s.ahead(review):
        brief = s.wt_root / f"{s.name}-fix-{rnd}.merger.md"
        actions.append(Action(
            "merge-review",
            f"fixer가 커밋했어요. 보고를 대조한 뒤(지적별 고침/BLOCKED, 아래 diff가 보고와 같은지, {ARTIFACTS}이 없는지, "
            "`스킬:` 줄) 리뷰 수정 merger를 지금 만들어 띄워요. "
            "fixer가 BLOCKED로 남긴 지적은 사람이 볼 일로 보고해요. fixer 보고가 없으면(세션이 끊김) 대조할 수 없으니 합치지 말고 "
            f"`{s.tool('prompt.py')} fixer {q(s.rel)} --tickets {','.join(merged)} --base {s.base} --branch {s.branch} "
            f"--review {q(report)} --resume{s.verdicts_opt('--wt-root')} > {q(s.wt_root / f'{s.name}-fix-{rnd}.fixer.md')}`로 "
            "같은 worktree에서 fixer를 이어 하게 띄워 보고를 받아요",
            [f"git diff --stat {s.branch}...{review}"] + fix_moves +
            [f"{s.tool('prompt.py')} merger {q(s.rel)} --review-branch {review} --tickets {','.join(merged)} "
             f"--base {s.base} --branch {s.branch}{s.verdicts_opt('--wt-root')} > {q(brief)}"],
            merged))
        return done("review")
    if s.resume and rwt.resolve() not in s.worktrees:
        human.append(f"리뷰 수정 브랜치 {review}는 있는데 worktree {q(rwt)}가 없어요. 이어 하려면 `git worktree add {q(rwt)} {review}`로 "
                     "되살린 뒤 --resume으로 다시 돌려요")
        return done("human")
    if s.resume:
        brief = s.wt_root / f"{s.name}-fix-{rnd}.fixer.md"
        actions.append(Action(
            "relaunch",
            f"앞 세션의 fixer가 보고 없이 멈췄다고 봐요(--resume). 같은 worktree {q(rwt)}에서 이어 하는 지시문을 만들어 새 fixer에게 "
            f"worktree 폴더와 지시문 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요",
            [f"{s.tool('prompt.py')} fixer {q(s.rel)} --tickets {','.join(merged)} --base {s.base} --branch {s.branch} "
             f"--review {q(report)} --resume{s.verdicts_opt('--wt-root')} > {q(brief)}"], merged))
        return done("review")
    waiting.agent(f"fixer 진행 중(브랜치 {review}에 아직 커밋 없음). 보고를 기다려요. 고친 것 없이 끝났으면 닫기: "
                   + " ; ".join(close))
    human += steps  # 닫기 전에 사람이 할 일: 리뷰 수정과 함께 해 둘 수 있다
    return done("review")


TITLES = {"tickets": "티켓 진행", "busy": "합치는 중", "review": "리뷰", "close": "닫기", "done": "끝", "human": "멈춤: 사람이 볼 일만 남음"}


def text(data: dict) -> str:
    lines = [f"기능: {data['feature']}  (통합 브랜치 {data['branch']}, 끝 {data['tip']}, 승인 {data['base']}"
             + (f", 시작점 {data['origin']}({data['origin_note']})" if data.get("origin", data["base"]) != data["base"] else "")
             + ")",
             f"단계: {TITLES[data['phase']]}"]
    if data["actions"]:
        lines.append("지금 할 일:")
        for n, a in enumerate(data["actions"], 1):
            lines.append(f"{n}. [{a['kind']}] {a['say']}")
            lines += [f"   {c}" for c in a["commands"]]
    else:
        lines.append("지금 할 일: 없음")
    for title, key in (("기다리는 것", "waiting"), ("사람이 볼 일", "human")):
        if data[key]:
            lines.append(f"{title}:")
            lines += [f"- {w}" for w in data[key]]
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description="implement-spec의 다음 할 일 계산기(아무것도 바꾸지 않음)")
    p.add_argument("folder", type=Path, help="기능 폴더(.scratch/<기능>)")
    p.add_argument("--base", required=True, help="승인 커밋")
    p.add_argument("--branch", required=True, help="통합 브랜치(지금 폴더의 브랜치여야 함)")
    p.add_argument("--wt-root", help="worktree·지시문을 둘 폴더(기본: 저장소 옆 <이름>.wt)")
    p.add_argument("--done", help="체크 표시 없이도 끝난 implementer 티켓 번호(쉼표). 보고가 '통과'인데 증명한 기준이 0개일 때")
    p.add_argument("--origin", metavar="커밋",
                   help="리뷰·끝 요약의 시작점. 승인 커밋을 중간에 바꿨으면 이번 실행의 처음 승인 커밋을 준다(없으면 자동)")
    p.add_argument("--resume", action="store_true",
                   help="세션이 끊긴 뒤: 앞 세션이 띄운 서브에이전트는 모두 멈춘 것으로 보고, 기다리는 대신 다시 띄울 할 일을 낸다")
    p.add_argument("--hold", action="store_true",
                   help="사람의 답을 기다리는 동안: 서브에이전트를 띄우거나 상태를 넘기는 할 일(claim·start·restart·relaunch·verify·"
                        "catch-up·rework·merge·리뷰·fix·merge-review·닫기·끝 보고)을 미룸으로만 보임")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    try:
        data = plan(State(a))
    except (NextError, SystemExit) as e:
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        print(f"계산할 수 없어요: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(data, ensure_ascii=False, indent=2) if a.json else text(data))


if __name__ == "__main__":
    main()
