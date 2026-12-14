"""implement-spec 서브에이전트 지시문을 틀(templates/)에서 만든다. 부모가 말로 쓰지 않고 이 출력을 그대로 넘긴다.

사용:
  python -I -X utf8 prompt.py implementer <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치>
  python -I -X utf8 prompt.py merger <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> --source <implementer 브랜치>
  python -I -X utf8 prompt.py merger <기능 폴더> --review-branch <리뷰 수정 브랜치> --tickets 01,02 --base <승인 커밋> --branch <통합 브랜치>
  python -I -X utf8 prompt.py fixer <기능 폴더> --tickets 01,02 --base <승인 커밋> --branch <통합 브랜치> --review <리뷰 보고 파일>

만들기 전에 막는 것(종료 코드 2): 없는 티켓, BLOCKED 티켓, check 블록이나 고칠 파일 줄이 없는 티켓, 양식 오류,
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
from gate import MERGED, decode, feature_dir, repo_root  # noqa: E402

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
    if not t.checks:
        raise PromptError(f"티켓 {t.id}에 ```check 블록이 없어요. 관문이 확인할 수 없어요")
    if not t.has_files_line or t.files is None:
        raise PromptError(f"티켓 {t.id}에 고칠 파일 줄이 없거나 '모름'이에요. 지킬 확인 파일을 정할 수 없어요")
    refuse_danger([c.command for c in t.checks], f"티켓 {t.id}의 check 블록")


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

    def with_merged(ids: list[str]) -> list[str]:
        return sorted(set(ids) | merged_now, key=int)

    def merger_gate(ids: list[str]) -> str:
        return (f"python -I -X utf8 {gate_py} {quote(feature)} --tickets {','.join(ids)} --tagged-smoke"
                f" --cwd {quote(repo)} --base {base}")

    review_mode = a.role == "merger" and a.review_branch
    if a.role == "fixer" or review_mode:
        picked = picked_ids(a.tickets, by_id)
        for i in picked:
            usable(by_id[i])
        own = {f for i in picked for f in by_id[i].files or []}
        guard = guard_files(repo, tickets, smoke, own)
        gate_ids = with_merged(picked)
        if a.role == "fixer":
            return render("fixer", {**common, "review": a.review, "tickets": ", ".join(gate_ids),
                                    "guard": quoted(guard) or "(없음)",
                                    "gate_cmd": f"python -I -X utf8 {gate_py} {feature_rel} --tickets {','.join(gate_ids)}"
                                                f" --cwd . --base {base}"})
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
    if t.status != "claimed" or status_at(repo, tip, t) != "claimed":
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
                                                               for c in t.checks),
                                      "gate_cmd": f"python -I -X utf8 {gate_py} {feature_rel} --tickets {t.id} --no-smoke"
                                                  f" --cwd . --base {base}"})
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
    for role in ("implementer", "merger", "fixer"):
        s = sub.add_parser(role, allow_abbrev=False)
        s.add_argument("folder", type=Path)
        if role == "implementer":
            s.add_argument("ticket")
        if role == "merger":
            s.add_argument("ticket", nargs="?", help="합칠 티켓 번호(리뷰 수정이면 빼고 --review-branch)")
            s.add_argument("--source", help="합칠 implementer 브랜치")
            s.add_argument("--review-branch", help="합칠 리뷰 수정 브랜치(--tickets와 함께)")
        s.add_argument("--base", required=True, help="승인 커밋")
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
