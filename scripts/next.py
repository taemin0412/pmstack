"""implement-spec의 다음 할 일 계산기.

사용: python -I -X utf8 next.py <기능 폴더> --base <승인 커밋> --branch <통합 브랜치> [--wt-root <폴더>] [--done 01,02] [--json]

통합 브랜치 폴더에서 돌린다. 티켓 상태 줄, 브랜치, worktree, 합친 커밋을 읽어 지금 할 일과 그 명령을 순서대로 낸다.
아무것도 바꾸지 않는다. 명령은 부모가 돌리고, 서브에이전트도 부모가 띄운다. 할 일을 하고 나면 다시 돌린다.

이름 규칙: implementer 브랜치 ticket/<기능>-<NN>, 리뷰 수정 브랜치 review/<기능>-fix-<이번에 합친 번호들>.
명령은 저장소 맨 위 폴더에서 돌린다(경로가 상대 경로).
worktree와 지시문 파일은 --wt-root(기본: 저장소 옆 <저장소 이름>.wt) 아래 <기능>-<NN>에 둔다.
상태 읽는 법: implementer 브랜치에 체크 표시(`- [x]`) 커밋이 있으면 끝남, 합친 커밋의 두 번째 부모가 그 브랜치 끝이면
합쳐짐, 통합 브랜치 폴더에 MERGE_HEAD가 있으면 merger가 합치는 중.
단계(phase): tickets, busy(합치는 중), review, close, done(끝), human(BLOCKED 때문에 멈춤).
종료 코드: 0 계산함(할 일이 없어도), 2 입력·상태 오류.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tickets as T  # noqa: E402
from gate import decode, feature_dir, repo_root  # noqa: E402

PY = "python -I -X utf8"


class NextError(Exception):
    pass


@dataclass
class Action:
    kind: str
    say: str
    commands: list[str]
    tickets: list[str] = field(default_factory=list)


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
        merges = out(self.repo, "log", "--merges", "--format=%P", f"{self.base}..HEAD").splitlines()
        self.merged_tips = {sha for line in merges for sha in line.split()[1:]}  # 합친 커밋의 두 번째 부모부터
        self.worktrees = {Path(line[9:]).resolve() for line in out(self.repo, "worktree", "list", "--porcelain").splitlines()
                          if line.startswith("worktree ")}
        self.done_ids = {T.norm_id(x) for x in (a.done or "").split(",") if x.strip()}
        self.merging = git(self.repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0

    # 경로와 명령
    def ticket_rel(self, t: T.Ticket) -> str:
        return Path(t.path).resolve().relative_to(self.repo).as_posix()

    def wt(self, suffix: str) -> Path:
        return self.wt_root / f"{self.name}-{suffix}"

    def tool(self, script: str) -> str:
        return f"{PY} {q(HERE / script)}"

    def tickets_cmd(self, *args: str) -> str:
        return f"{self.tool('tickets.py')} {q(self.rel)} {' '.join(args)}"

    def set_status(self, ids: list[str], status: str, message: str) -> list[str]:
        files = " ".join(q(self.ticket_rel(self.by_id[i])) for i in ids)
        return [self.tickets_cmd("set-status", i, status) for i in ids] + [f'git commit -m "{message}" -- {files}']

    def gate_cmd(self, ids: list[str]) -> str:
        return f"{self.tool('gate.py')} {q(self.rel)} --tickets {','.join(ids)} --base {self.base}"

    # 브랜치
    def sha(self, ref: str) -> str:
        return out(self.repo, "rev-parse", "--verify", "-q", f"refs/heads/{ref}")

    def is_merged(self, ref: str) -> bool:
        sha = self.sha(ref)
        return bool(sha) and sha in self.merged_tips

    def ahead(self, ref: str) -> int:
        return int(out(self.repo, "rev-list", "--count", f"HEAD..refs/heads/{ref}") or 0)

    def ticked(self, ref: str, t: T.Ticket) -> bool:
        diff = out(self.repo, "diff", f"HEAD...refs/heads/{ref}", "--", self.ticket_rel(t))
        return any(line.startswith("+") and "- [x]" in line.lower() for line in diff.splitlines())

    def launched(self, brief: Path, ref: str) -> bool:
        """merger 지시문이 '띄움' 표시인지: 비어 있지 않고(prompt.py가 실패하면 빈 파일) 그 브랜치 끝 커밋보다 나중에 만들어짐."""
        if not brief.is_file() or brief.stat().st_size == 0:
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
    waiting: list[str] = []
    human: list[str] = []
    result = {"feature": s.rel, "branch": s.branch, "tip": s.tip, "base": s.base, "wt_root": str(s.wt_root)}

    def done(phase: str) -> dict:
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
        waiting.append("merger가 합치는 중(MERGE_HEAD 있음): merger 보고를 기다려요. merger가 끝났는데 남아 있으면 사람이 봐요")
        return done("busy")

    front = T.frontier(s.tickets)
    for tid, root in front["stuck"].items():
        human.append(f"{tid}: BLOCKED 티켓 {root}에 막혀 시작하지 않아요")
    cleanup: list[str] = []
    set_merged: list[str] = []
    to_merge: list[T.Ticket] = []
    to_start: list[T.Ticket] = []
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
        elif s.ahead(branch) and (s.ticked(branch, t) or t.id in s.done_ids):
            to_merge.append(t)
        elif not has_wt:
            old = f"{branch}-old-{s.sha(branch)[:7]}"
            actions.append(Action(
                "restart",
                f"{t.id}: 브랜치 {branch}는 있는데 worktree가 없어요(BLOCKED를 풀었거나 정리됨). 옛 브랜치는 이름을 바꿔 "
                f"증거로 남기고, next.py를 다시 돌리면 새로 시작(start)이 나와요. 옛 작업을 이어 가려면 대신 "
                f"`git worktree add {q(wt)} {branch}`로 worktree를 되살리고 implementer 지시문으로 띄워요",
                [f"git branch -m {branch} {old}"], [t.id]))
        elif s.ahead(branch):
            waiting.append(f"{t.id}: implementer가 구현 중이에요(체크 표시 커밋 전). 보고를 기다려요. 보고가 '통과'인데 "
                           f"체크 표시가 없으면(증명한 기준 0개) `--done {t.id}`를 붙여 다시 돌려요")
        else:
            waiting.append(f"{t.id}: implementer 진행 중(worktree 있음, 브랜치 {branch}에 아직 커밋 없음). 보고를 기다려요. "
                           f"이 세션에서 띄운 기록이 없을 때만 {q(s.wt_root / f'{s.name}-{t.id}.implementer.md')}로 띄워요")
    for tid, missing in front["waiting"].items():
        waiting.append(f"{tid}: {', '.join(missing)}이 합쳐지기를 기다려요")

    if cleanup:
        actions.append(Action("cleanup", "끝난(또는 BLOCKED) 티켓의 worktree를 정리해요(브랜치는 남겨요)", cleanup))
    # 2. 합쳐진 티켓의 상태부터(다음 merger 지시문이 그 상태를 읽음)
    if set_merged:
        actions.append(Action("set-merged", "merger가 합친 티켓을 merged로 바꿔 커밋해요",
                              s.set_status(set_merged, "merged", f"{s.name} {','.join(set_merged)} merged"), set_merged))
        return done("tickets")
    # 3. 시작할 티켓
    if front["frontier"]:
        ids = front["frontier"]
        shared = [p for p in T.overlap(s.tickets)["overlaps"] if set(p["tickets"]) & set(ids)]
        say = ("먼저 빨간 확인을 돌려요(구현 전에는 check가 실패해야 해요). 종료 1이면 `빨강`·`면제`가 아닌 티켓(초록·막음·확인 없음)은 "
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
    # 4. merger는 하나씩(같은 폴더에서 합침). 지시문 파일이 있으면 띄운 것으로 본다(두 번 띄우지 않게)
    launched = [t for t in to_merge if s.launched(s.wt_root / f"{s.name}-{t.id}.merger.md", f"ticket/{s.name}-{t.id}")]
    if launched:
        t = launched[0]
        waiting.append(f"{t.id}: merger를 띄웠어요(지시문 {q(s.wt_root / f'{s.name}-{t.id}.merger.md')} 있음). 보고를 기다려요. "
                       "merger가 BLOCKED로 끝났으면(합친 커밋 없음) 그 기록을 티켓 끝 `## BLOCKED` 절로 붙여요")
        waiting += [f"{o.id}: 끝났어요. 앞 merger가 끝난 뒤 합쳐요" for o in to_merge if o is not t]
    elif to_merge:
        t = to_merge[0]
        brief = s.wt_root / f"{s.name}-{t.id}.merger.md"
        actions.append(Action(
            "merge",
            f"{t.id} implementer가 끝났어요. 보고와 브랜치를 대조한 뒤(바뀐 파일, `스킬:` 줄에 '안 부름'·'실패'가 없는지) "
            f"merger 지시문을 지금 만들고 바로 merger를 통합 브랜치 폴더에서 띄워요. BLOCKED 보고면 그 기록을 티켓 끝 "
            f"`## BLOCKED` 절로 붙이고(커밋하지 않음) merger는 띄우지 않아요",
            [f"git diff --stat {s.branch}...ticket/{s.name}-{t.id}",
             f"{s.tool('prompt.py')} merger {q(s.rel)} {t.id} --source ticket/{s.name}-{t.id} --base {s.base} "
             f"--branch {s.branch} > {q(brief)}"],
            [t.id]))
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
                [f"git log --oneline {s.base}..HEAD", f"git diff --stat {s.base}..HEAD", s.gate_cmd(finished)], finished))
        return done("human" if human else "done")
    rnd = "-".join(merged)  # 이번 차례에 합친 티켓. 옛 차례의 리뷰 기록과 섞이지 않게 이름에 붙인다
    review = f"review/{s.name}-fix-{rnd}"
    rwt = s.wt(f"fix-{rnd}")
    close = ([s.gate_cmd(merged + [t.id for t in s.tickets if t.status == "done"])]
             + s.set_status(merged, "done", f"{s.name} {','.join(merged)} done"))
    report = s.wt_root / f"{s.name}-review-{rnd}.md"
    if not s.sha(review) and not report.is_file():
        actions.append(Action(
            "review",
            f"모든 티켓이 합쳐졌어요. (1) 통합 관문을 돌려요. 통과가 아니면 멈추고 사람에게 보고해요. (2) Skill "
            f"`pmstack:standards-review`로 기준점 {s.base}부터 리뷰하고 보고를 {q(report)}에 저장해요. 저장한 뒤 "
            "next.py를 다시 돌리면 고칠 길(fix)과 닫는 길(close)이 나와요",
            [s.gate_cmd(merged)], merged))
        return done("review")
    if not s.sha(review):
        brief = s.wt_root / f"{s.name}-fix-{rnd}.fixer.md"
        actions.append(Action(
            "fix",
            f"리뷰 보고 {q(report)}에 고칠 지적(Standards·Spec)이 있으면 이 길: worktree와 fixer 지시문을 만들고, 서브에이전트에게 "
            f"worktree 폴더 {q(rwt)}와 지시문 {q(brief)}만 주고 '읽고 그대로 따르라'고 해요. 거짓 지적은 보고에서 지우고 이유를 적어요",
            [f"git worktree add -b {review} {q(rwt)} HEAD",
             f"{s.tool('prompt.py')} fixer {q(s.rel)} --tickets {','.join(merged)} --base {s.base} --branch {s.branch} "
             f"--review {q(report)} > {q(brief)}"],
            merged))
        actions.append(Action("close", "고칠 지적이 없으면(fix 대신) 이 길: 통합 관문을 다시 돌려 통과하면 done으로 닫아요",
                              close, merged))
        return done("review")
    if s.is_merged(review):
        actions.append(Action("close", "리뷰 수정이 합쳐졌어요. 통합 관문을 다시 돌려 통과하면 티켓을 done으로 닫고 정리해요",
                              close + ([f"git worktree remove {q(rwt)}"] if rwt.resolve() in s.worktrees else []), merged))
        return done("close")
    if s.ahead(review) and s.launched(s.wt_root / f"{s.name}-fix-{rnd}.merger.md", review):
        waiting.append(f"리뷰 수정 merger를 띄웠어요(지시문 {q(s.wt_root / f'{s.name}-fix-{rnd}.merger.md')} 있음). 보고를 "
                       "기다려요. merger가 BLOCKED로 끝났으면(합친 커밋 없음) 사람에게 보고해요")
        return done("review")
    if s.ahead(review):
        brief = s.wt_root / f"{s.name}-fix-{rnd}.merger.md"
        actions.append(Action(
            "merge-review",
            "fixer가 커밋했어요. 보고를 대조한 뒤(지적별 고침/BLOCKED, `스킬:` 줄) 리뷰 수정 merger를 지금 만들어 띄워요. "
            "fixer가 BLOCKED로 남긴 지적은 사람이 볼 일로 보고해요",
            [f"git diff --stat {s.branch}...{review}",
             f"{s.tool('prompt.py')} merger {q(s.rel)} --review-branch {review} --tickets {','.join(merged)} "
             f"--base {s.base} --branch {s.branch} > {q(brief)}"],
            merged))
        return done("review")
    waiting.append(f"fixer 진행 중(브랜치 {review}에 아직 커밋 없음). 보고를 기다려요. 고친 것 없이 끝났으면 닫기: "
                   + " ; ".join(close))
    return done("review")


TITLES = {"tickets": "티켓 진행", "busy": "합치는 중", "review": "리뷰", "close": "닫기", "done": "끝", "human": "멈춤: 사람이 볼 일만 남음"}


def text(data: dict) -> str:
    lines = [f"기능: {data['feature']}  (통합 브랜치 {data['branch']}, 끝 {data['tip']}, 승인 {data['base']})",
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
