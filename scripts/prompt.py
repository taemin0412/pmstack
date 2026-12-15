"""implement-spec 서브에이전트 지시문을 틀(templates/)에서 만든다. 부모가 말로 쓰지 않고 이 출력을 그대로 넘긴다.

사용:
  python -I -X utf8 prompt.py implementer <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> [--rework <검수 판정 파일>] [--resume]
  python -I -X utf8 prompt.py verifier <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> --source <implementer 브랜치> --worktree <폴더> [--out <판정 파일>]
  python -I -X utf8 prompt.py merger <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> --source <implementer 브랜치>
  python -I -X utf8 prompt.py merger <기능 폴더> --review-branch <리뷰 수정 브랜치> --tickets 01,02 --base <승인 커밋> --branch <통합 브랜치>
  python -I -X utf8 prompt.py fixer <기능 폴더> --tickets 01,02 --base <승인 커밋> --branch <통합 브랜치> --review <리뷰 보고 파일> [--rework <판정 파일> ...] [--resume]

--rework: 검수 실패 뒤 같은 worktree에서 실패 항목만 고치게 한다. --resume: 앞 서브에이전트가 끊긴 같은 worktree에서 이어 한다.
둘 다 1단계에서 reset하지 않는다(앞서 한 일이 지워지지 않게).
검수자(verifier): ```review 항목을 implementer가 아닌 눈으로 판정해 판정 파일(gate.py가 읽음)을 쓰게 한다.
만들기 전에 막는 것(종료 코드 2): 없는 티켓, BLOCKED 티켓, check·review 블록이 모두 없거나 고칠 파일 줄이 없는 티켓, 양식 오류,
check·smoke의 위험 명령, 없는 커밋·브랜치, implementer인데 통합 브랜치 끝에 그 티켓이 claimed로 커밋되지 않음.
지킬 확인 파일: 모든 티켓의 check와 명세 smoke 명령에 나오는 저장소 안 파일 중, 이번 일이 고칠 파일이 아닌 것.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tickets as T  # noqa: E402
from danger import danger_reason, split_command  # noqa: E402
from gate import MERGED, decode, feature_dir, make_seal, repo_root, verdict_path, verdict_root  # noqa: E402

TEMPLATES = HERE.parent / "templates"
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


class PromptError(Exception):
    """지시문을 만들 수 없다. 부모는 띄우지 않고 사람에게 알린다."""


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


def commit_of(repo: Path, ref: str, what: str) -> str:
    run = git(repo, "rev-parse", "--verify", "--quiet", "--short", f"{ref}^{{commit}}")
    if run.returncode != 0:
        raise PromptError(f"{what} '{ref}'을 찾을 수 없어요")
    return decode(run.stdout).strip()


def smoke_commands(feature: Path) -> list[str]:
    spec = feature / "spec.md"
    if not spec.is_file():
        return []
    lines = []
    for fence in T.Doc(spec.read_text(encoding="utf-8-sig")).fences:
        if fence.group("info").strip() == "smoke":
            lines += [l.strip() for l in fence.group("body").splitlines() if l.strip() and not l.strip().startswith("#")]
    problems: list[str] = []
    checks = T.parse_checks([re.sub(r"^@[\d,\s]+?\s+(?=\S)", "", l) for l in lines], problems)
    if problems:
        raise PromptError("명세의 smoke 블록: " + "; ".join(problems))
    return [re.sub(r"[{}]", "", c.command) for c in checks]


def refuse_danger(commands: list[str], where: str) -> None:
    for command in commands:
        reason = danger_reason(command)
        if reason:
            raise PromptError(f"{where}에 돌리면 안 되는 명령이 있어요({reason}): {command}")


def usable(t: T.Ticket) -> None:
    if t.status == "blocked":
        raise PromptError(f"티켓 {t.id}은 BLOCKED예요. 사람이 풀기 전에는 띄우지 않아요")
    if t.problems:
        raise PromptError(f"티켓 {t.id} 양식 오류: " + "; ".join(t.problems))
    if not t.checks and not t.reviews:
        raise PromptError(f"티켓 {t.id}에 ```check·```review 블록이 없어요. 관문이 확인할 수 없어요")
    if not t.has_files_line or t.files is None:
        raise PromptError(f"티켓 {t.id}에 고칠 파일 줄이 없거나 '모름'이에요. 지킬 확인 파일을 정할 수 없어요")
    refuse_danger([c.command for c in t.checks or []], f"티켓 {t.id}의 check 블록")


def guard_files(repo: Path, tickets: list[T.Ticket], smoke: list[str], own: set[str]) -> list[str]:
    """check·smoke 명령에 나오는 저장소 안 파일·폴더 중, 이번 일이 고칠 파일(폴더면 그 아래 포함)과 겹치지 않는 것."""
    commands = [c.command for t in tickets for c in t.checks or []] + smoke
    found: set[str] = set()
    for command in commands:
        try:
            words = split_command(command)
        except ValueError:
            raise PromptError(f"check·smoke 줄의 따옴표가 닫히지 않았어요: {command}") from None
        for word in words:
            if word.startswith("-"):
                if "=" not in word:
                    continue
                word = word.split("=", 1)[1]
            if not word:
                continue
            path = (repo / word).resolve()
            if path != repo and path.is_relative_to(repo) and path.exists():
                found.add(path.relative_to(repo).as_posix())

    def overlaps(f: str) -> bool:
        return any(f == o or f.startswith(o.rstrip("/") + "/") or o.startswith(f + "/") for o in own)
    return sorted(f for f in found if not overlaps(f))


def quoted(paths: list[str]) -> str:
    return " ".join(f'"{p}"' for p in paths)


def status_at(repo: Path, commit: str, ticket: T.Ticket) -> str | None:
    rel = Path(ticket.path).resolve().relative_to(repo).as_posix()
    run = git(repo, "show", f"{commit}:{rel}")
    if run.returncode != 0:
        return None
    statuses = [m.group("value") for m in T.Doc(decode(run.stdout)).outside(T.FIELD) if m.group("key") == "Status"]
    return statuses[0] if statuses else None


def render(name: str, values: dict[str, str]) -> str:
    text = (TEMPLATES / f"{name}.md").read_text(encoding="utf-8")
    missing = sorted(set(PLACEHOLDER.findall(text)) - set(values))
    if missing:
        raise PromptError(f"틀 {name}.md의 빈칸을 채울 값이 없어요: {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], text)


def quote(path: Path | str) -> str:
    return f'"{path}"'


def skill(name: str) -> str:
    """이 플러그인의 스킬 이름. 플러그인 스킬은 `<플러그인>:<스킬>`로만 불린다(접두어 없이 부르면 실패)."""
    manifest = HERE.parent / ".claude-plugin" / "plugin.json"
    plugin = json.loads(manifest.read_text(encoding="utf-8")).get("name") if manifest.is_file() else None
    return f"{plugin}:{name}" if plugin else name


def norm(number: str) -> str:
    try:
        return T.norm_id(number)
    except ValueError:
        raise PromptError(f"티켓 번호는 숫자예요: {number!r}") from None


def picked_ids(text: str | None, by_id: dict[str, T.Ticket]) -> list[str]:
    picked = [norm(x) for x in (text or "").split(",") if x.strip()]
    unknown = [i for i in picked if i not in by_id]
    if not picked or unknown:
        raise PromptError(f"없는 티켓: {', '.join(unknown) or '(번호 없음)'}")
    return picked


def other_tickets(t: T.Ticket, tickets: list[T.Ticket]) -> str:
    lines = []
    for o in tickets:
        if o.id == t.id or o.status in T.SATISFIED:
            continue
        note = " (이 티켓 뒤에 할 일: 이 티켓에 막혀 있음)" if t.id in (o.blocked_by or []) else ""
        lines.append(f"- {o.id}: {o.title}{note}")
    return "다른 열린 티켓:\n" + "\n".join(lines) if lines else "다른 열린 티켓: 없음"


def guard_step_text(branch: str, source: str, guard: list[str]) -> str:
    if not guard:
        return "지킬 확인 파일이 없어 이 단계는 건너뛴다."
    return (f"확인 파일이 바뀌지 않았는지 본다:\n\n   ```\n   git diff --stat {branch}...{source} -- {quoted(guard)}\n   ```\n\n"
            "   (점 세 개: 합칠 브랜치가 갈라진 뒤 바꾼 것만 본다.) 출력이 비어 있어야 한다. 무언가 나오면 합치지 말고, "
            "바뀐 파일 목록과 함께 BLOCKED로 보고한다.")


def review_lines(t: T.Ticket) -> str:
    return "\n".join(f"{n}. {r.item} => {r.evidence}" for n, r in enumerate(t.reviews or [], 1))


def human_section(t: T.Ticket) -> str:
    if not t.humans:
        return ""
    return ("\n\n   이 티켓에는 사람이 할 되돌릴 수 없는 단계(```human: 돈·발행·삭제)가 있다. 너는 그 단계를 하지 않는다: 그 앞까지"
            "(그 단계가 쓸 코드·설정·미리 보기)만 만들고, 단계를 실행하는 명령은 돌리지 않으며 `tickets.py human-done`도 돌리지 "
            "않는다. 관문은 이 단계를 '사람 차례'로만 보인다. done-gate의 '되돌릴 수 없는 일이 있으면 BLOCKED'는 이 단계에 "
            "쓰지 않는다: 관문이 '사람 차례'만 남기고 통과하면 BLOCKED로 보고하지 않는다(판정은 통과). "
            "보고에 사람이 할 일을 어떻게 하면 되는지(명령·화면) 한 줄씩 적는다."
            "\n\n   ```human\n" + "\n".join(f"   {h.item} => {h.evidence}" for h in t.humans) + "\n   ```")


def review_section(t: T.Ticket) -> str:
    if not t.reviews:
        return ""
    only = "" if t.checks else (" 이 티켓은 명령 확인 없이 검수 항목만 있으니 tdd는 부르지 않고(스킬 줄에 `해당 없음`), "
                                "위 관문 명령은 형식 검사와 검수 대기 목록만 보인다.")
    return ("\n\n   이 티켓에는 명령으로 볼 수 없는 검수 항목(```review)이 있다. 판정은 이 일을 하지 않은 검수자 서브에이전트가 "
            "하니, 관문은 `--no-review`로 이 항목을 '검수 대기'로만 보인다." + only + " 쓰기 전에 항목마다 지금 글이 왜 아직 "
            "안 되는지 직접 대조해 적고(빨간 단계), 쓴 뒤 다시 하나씩 대조해 항목별로 근거(파일:줄, 명령과 출력, 출처)를 "
            "보고에 넣는다. 네 대조로 맞은 항목이 증명하는 수용 기준도 `- [x]`로 바꿔 커밋한다(체크 표시가 있어야 부모가 끝난 줄 "
            "안다. 검수자가 실패로 보면 다시 하기에서 고친다). 항목 글을 고치지 않는다.\n\n   ```review\n"
            + "\n".join(f"   {r.item} => {r.evidence}" for r in t.reviews) + "\n   ```")


def rework_section(paths: list[Path] | None) -> str:
    """검수 실패 뒤 다시 하기. 판정 파일마다(fixer는 여러 티켓) 실패한 항목을 보인다."""
    if not paths:
        return ""
    lines = []
    for path in paths:
        if not path.is_file():
            raise PromptError(f"검수 판정 파일이 없어요: {path}")
        rows = [l.split("\t", 3) for l in path.read_text(encoding="utf-8-sig").splitlines()[1:] if l.strip()]
        failed = [r for r in rows if len(r) == 4 and r[2].strip() != "통과"]
        if not failed:
            raise PromptError(f"검수 판정 파일에 실패한 항목이 없어요: {path}")
        lines += [f"- {r[1]} — 검수자 증거: {r[3]} (판정 파일 {quote(path)})" for r in failed]
    return ("\n## 다시 하기 (검수 실패)\n\n이 절이 위 순서의 '만든다·고친다'보다 먼저다: 앞서 한 일(티켓 구현, 리뷰 지적 고침)은 "
            "이미 커밋돼 있으니 다시 하지 않고, 아래 실패 항목만 고친 뒤 관문·보고 단계를 그대로 한다. "
            "이 worktree에는 앞서 한 커밋이 있다. 검수자가 아래 항목을 실패로 봤다. 이미 한 커밋은 "
            "지우지 않고, 실패한 항목만 고쳐 새 커밋으로 남긴다. 검수자의 증거가 틀렸다고 생각되면 고치지 말고 그 근거와 함께 "
            "BLOCKED로 보고한다.\n\n" + "\n".join(lines) + "\n")


def start_step(tip: str, again: bool) -> str:
    """1단계. 처음이면 시작 커밋에서 출발했는지 보고 아니면 reset. 다시 하기·이어 하기면 이미 이 일을 하던 worktree라
    reset하지 않는다(그 사이 통합 브랜치가 앞서 갔으면 시작 커밋이 HEAD의 조상이 아니어서, reset이 앞서 한 일을 지운다)."""
    if not again:
        return (f"1. 이 worktree가 시작 커밋에서 출발했는지 본다: `git merge-base --is-ancestor {tip} HEAD`. 아니면 "
                f"**이 worktree 안에서만** `git reset --hard {tip}`을 한다.")
    return ("1. 이 worktree는 앞서 이 일을 하던 곳이다. `git reset`·`checkout`·`stash`·`clean`을 하지 않는다. `git status`와 "
            f"`git log --oneline {tip}..HEAD`로 지금까지 한 일을 본다(그 사이 통합 브랜치가 앞서 갔으면 3단계에서 합친다).")


def resume_section(resume: bool) -> str:
    if not resume:
        return ""
    return ("\n## 이어 하기 (앞 서브에이전트가 끊김)\n\n앞서 이 worktree에서 일하던 서브에이전트가 보고 없이 멈췄다(세션이 끊김). "
            "커밋된 일(`git log`)과 커밋 안 된 변경(`git status`, `git diff`)을 먼저 보고, 맞는 것은 이어 쓰고 틀린 것은 고친다. "
            "커밋 안 된 변경을 이해할 수 없으면 지우지 말고 BLOCKED로 보고한다. 이미 끝나 있으면(관문 통과, 체크 표시 커밋) 다시 "
            "만들지 말고 관문만 돌려 보고한다.\n")


def build(a: argparse.Namespace) -> str:
    feature = feature_dir(a.folder).resolve()
    repo = repo_root(feature).resolve()
    tickets = T.load(a.folder)
    by_id = {t.id: t for t in tickets}
    base = commit_of(repo, a.base, "승인 커밋")
    tip = commit_of(repo, a.branch, "통합 브랜치")
    smoke = smoke_commands(feature)
    refuse_danger(smoke, "명세의 smoke 블록")
    feature_rel = feature.relative_to(repo).as_posix()
    gate_py = quote(HERE / "gate.py")
    common = {"branch": a.branch, "base": base, "tip": tip, "repo": str(repo), "spec_rel": f"{feature_rel}/spec.md",
              "skill_tdd": skill("tdd"), "skill_done_gate": skill("done-gate")}

    merged_now = {o.id for o in tickets if o.status in MERGED}
    vroot = (a.wt_root or verdict_root(repo)).resolve()

    def verdicts(ids: list[str]) -> str:  # 검수 항목이 있는 티켓을 관문이 볼 때 판정 파일 폴더
        return f" --verdicts {quote(vroot)}" if any(by_id[i].reviews for i in ids if i in by_id) else ""

    def with_merged(ids: list[str]) -> list[str]:
        return sorted(set(ids) | merged_now, key=int)

    def no_human(ids: list[str]) -> str:  # 사람 단계는 닫기 전에만 막는다: 만들고 합치는 관문은 '사람 차례'로만 보인다
        return " --no-human" if any(by_id[i].humans for i in ids if i in by_id) else ""

    def merger_gate(ids: list[str]) -> str:
        return (f"python -I -X utf8 {gate_py} {quote(feature)} --tickets {','.join(ids)} --tagged-smoke"
                f" --cwd {quote(repo)} --base {base}" + verdicts(ids) + no_human(ids))

    review_mode = a.role == "merger" and a.review_branch
    if a.role == "fixer" or review_mode:
        picked = picked_ids(a.tickets, by_id)
        for i in picked:
            usable(by_id[i])
        own = {f for i in picked for f in by_id[i].files or []}
        guard = guard_files(repo, tickets, smoke, own)
        gate_ids = with_merged(picked)
        if a.role == "fixer":
            again = bool(a.rework or a.resume)
            return render("fixer", {**common, "review": a.review, "tickets": ", ".join(gate_ids),
                                    "start_step": start_step(tip, again), "resume_section": resume_section(a.resume),
                                    "rework_section": rework_section(a.rework),
                                    "guard": quoted(guard) or "(없음)",
                                    "gate_cmd": f"python -I -X utf8 {gate_py} {feature_rel} --tickets {','.join(gate_ids)}"
                                                f" --cwd . --base {base}"
                                                # 리뷰 수정이 검수한 글을 고치면 판정은 낡는다: 다시 검수는 합치기 전 부모(next.py verify) 몫
                                                + (" --no-review" if any(by_id[i].reviews for i in gate_ids) else "")
                                                + no_human(gate_ids)})
        not_merged = [i for i in picked if by_id[i].status not in MERGED]
        if not_merged:
            raise PromptError(f"리뷰 수정은 합친 티켓 위에서만 합쳐요. 아직 안 합친 티켓: {', '.join(not_merged)}")
        commit_of(repo, a.review_branch, "리뷰 수정 브랜치")
        return render("merger", {**common, "what": f"리뷰 수정, 합친 티켓 {', '.join(picked)} 위",
                                 "source": a.review_branch, "guard": quoted(guard) or "(없음)",
                                 "guard_step": guard_step_text(a.branch, a.review_branch, guard),
                                 "gate_tickets": ", ".join(gate_ids), "gate_cmd": merger_gate(gate_ids),
                                 "after": "합친 뒤 부모가 통합 관문을 다시 돌린다."})

    ticket_id = norm(a.ticket)
    if ticket_id not in by_id:
        raise PromptError(f"티켓 {ticket_id}이 없어요")
    t = by_id[ticket_id]
    usable(t)
    if a.role == "verifier" and t.status in MERGED:
        pass  # 리뷰 수정이 이미 합친 검수 티켓의 파일을 고쳤을 때 다시 검수
    elif t.status != "claimed" or status_at(repo, tip, t) != "claimed":
        raise PromptError(f"티켓 {t.id}이 통합 브랜치 끝({tip})에 claimed로 커밋돼 있지 않아요. "
                          f"`set-status {t.id} claimed` 뒤 그 티켓 파일만 커밋하고 다시 만들어요")
    waiting = [d for d in t.blocked_by or [] if d not in by_id or by_id[d].status not in T.SATISFIED]
    if waiting:
        raise PromptError(f"티켓 {t.id}은 아직 합치지 않은 티켓 {', '.join(waiting)}에 막혀 있어요. frontier를 다시 봐요")
    guard = guard_files(repo, tickets, smoke, set(t.files or []))
    values = {**common, "id": t.id, "title": t.title, "files": ", ".join(t.files or []),
              "guard": quoted(guard) or "(없음)",
              "ticket_rel": Path(t.path).resolve().relative_to(repo).as_posix()}
    if a.role == "implementer":
        return render("implementer", {**values, "other_tickets": other_tickets(t, tickets),
                                      "check_lines": "\n".join(f"   {c.command} => {c.exit}" + (f", {c.expect}" if c.expect else "")
                                                               for c in t.checks or []) or "   (없음: 검수 항목만 있는 티켓)",
                                      "review_section": review_section(t) + human_section(t),
                                      "rework_section": rework_section(a.rework),
                                      "start_step": start_step(tip, bool(a.rework or a.resume)),
                                      "resume_section": resume_section(a.resume),
                                      "gate_cmd": f"python -I -X utf8 {gate_py} {feature_rel} --tickets {t.id} --no-smoke"
                                                  + (" --no-review" if t.reviews else "") + no_human([t.id])
                                                  + f" --cwd . --base {base}"})
    if a.role == "verifier":
        if T.linked_worktree(Path.cwd()):
            raise PromptError("검수자 지시문은 worktree(서브에이전트 작업 폴더)에서 만들지 않아요. 검수 비밀값이 들어 있어요. "
                              "통합 브랜치 폴더에서 돌려요")
        if not t.reviews:
            raise PromptError(f"티켓 {t.id}에 ```review 항목이 없어요. 검수자가 볼 것이 없어요")
        commit = commit_of(repo, a.source, "implementer 브랜치")
        wt = a.worktree.resolve()
        head = git(wt, "rev-parse", "--short", "HEAD")
        if head.returncode != 0 or decode(head.stdout).strip() != commit:
            raise PromptError(f"검수할 폴더 {wt}의 HEAD가 {a.source} 끝({commit})이 아니에요")
        out = (a.out or verdict_path(vroot, a.folder, t.id)).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        nonce = make_seal(out, decode(git(repo, "rev-parse", "--verify", f"{a.source}^{{commit}}").stdout).strip())
        return render("verifier", {**values, "source": a.source, "commit": commit, "worktree": str(wt), "out": str(out),
                                   "review_lines": review_lines(t), "seal": nonce,
                                   "verdict_example": f"commit\\t{commit}\nseal\\t{nonce}\n" + "\n".join(
                                       f"{n}\\t{r.item}\\t통과|실패\\t<증거 한 줄>" for n, r in enumerate(t.reviews, 1))})
    commit_of(repo, a.source, "implementer 브랜치")
    gate_ids = with_merged([t.id])
    return render("merger", {**values, "what": f"티켓 {t.id}: {t.title}", "source": a.source,
                             "guard_step": guard_step_text(a.branch, a.source, guard),
                             "gate_tickets": ", ".join(gate_ids), "gate_cmd": merger_gate(gate_ids),
                             "after": "티켓 상태(`merged`)는 부모가 바꾼다."})


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="implement-spec 서브에이전트 지시문 만들기", allow_abbrev=False)
    sub = p.add_subparsers(dest="role", required=True)
    for role in ("implementer", "merger", "fixer", "verifier"):
        s = sub.add_parser(role, allow_abbrev=False)
        s.add_argument("folder", type=Path)
        if role in ("implementer", "verifier"):
            s.add_argument("ticket")
        if role in ("implementer", "fixer"):
            s.add_argument("--rework", type=Path, action="append", help="검수 실패 뒤 다시 하기: 검수 판정 파일(fixer는 여러 번 줄 수 있음)")
            s.add_argument("--resume", action="store_true", help="앞 서브에이전트가 보고 없이 멈춘 worktree에서 이어 하기")
        if role == "verifier":
            s.add_argument("--source", required=True, help="검수할 implementer 브랜치")
            s.add_argument("--worktree", required=True, type=Path, help="그 브랜치가 꺼내진 worktree 폴더")
            s.add_argument("--out", type=Path, help="판정 파일(기본: 저장소 옆 <이름>.wt/<기능>-<NN>.verdict.tsv)")
        if role == "merger":
            s.add_argument("ticket", nargs="?", help="합칠 티켓 번호(리뷰 수정이면 빼고 --review-branch)")
            s.add_argument("--source", help="합칠 implementer 브랜치")
            s.add_argument("--review-branch", help="합칠 리뷰 수정 브랜치(--tickets와 함께)")
        s.add_argument("--base", required=True, help="승인 커밋")
        s.add_argument("--wt-root", type=Path, help="검수 판정 파일 폴더(next.py의 --wt-root, 기본: 저장소 옆 <이름>.wt)")
        s.add_argument("--branch", required=True, help="통합 브랜치")
        if role in ("merger", "fixer"):
            s.add_argument("--tickets", required=role == "fixer", help="합친 티켓 번호(쉼표)")
        if role == "fixer":
            s.add_argument("--review", required=True, help="리뷰 보고 파일 경로")
    a = p.parse_args()
    if a.role == "merger" and not ((a.ticket and a.source and not a.review_branch and not a.tickets) or
                                   (a.review_branch and a.tickets and not a.ticket)):
        print("만들 수 없어요: merger는 `<NN> --source <브랜치>` 또는 `--review-branch <브랜치> --tickets <번호>` 중 하나로 불러요",
              file=sys.stderr)
        sys.exit(2)
    try:
        print(build(a))
    except (PromptError, SystemExit) as e:
        if isinstance(e, SystemExit) and not isinstance(e.code, str):
            raise
        print(f"만들 수 없어요: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
