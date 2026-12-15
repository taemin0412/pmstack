"""next.py 시험. 사용: python -I -X utf8 scripts/test_next.py"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "next.py"
sys.path.insert(0, str(TOOL.parent))
import os as _os, tempfile as _tempfile  # noqa: E402
_os.environ["PMSTACK_VERDICT_KEY"] = str(Path(_tempfile.gettempdir()) / "pmstack-test-verdict.key")  # 실제 열쇠를 건드리지 않음
from gate import seal_digest  # noqa: E402


def ticket(num: str, status: str, blocked: str = "None", extra: str = "") -> str:
    return "\n".join([f"# {num}: 티켓{num}", "", f"**Blocked by:** {blocked}", "", f"**Status:** {status}", "",
                      "**고칠 파일:** pnl.py", "", "```check", "python check_sample.py => 0, OK", "```", "",
                      "- [ ] 기준"]) + extra + "\n"


class Next(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "r"
        self.wt = root / "wt"
        self.feature = self.repo / ".scratch" / "feat"
        (self.feature / "issues").mkdir(parents=True)
        (self.repo / "pnl.py").write_text("x\n", encoding="utf-8")
        (self.repo / "check_sample.py").write_text("print('OK')\n", encoding="utf-8")
        (self.feature / "spec.md").write_text("# 명세\n", encoding="utf-8")
        self.write("01", ticket("01", "ready-for-agent"))
        self.write("02", ticket("02", "ready-for-agent", blocked="01"))
        self.git("init", "-q", "-b", "spec/feat")
        self.base = self.commit("준비")

    def tearDown(self):
        subprocess.run(["git", "-C", str(self.repo), "worktree", "prune"], capture_output=True)
        self.tmp.cleanup()

    def path(self, num: str) -> Path:
        return self.feature / "issues" / f"{num}-t.md"

    def write(self, num: str, text: str) -> None:
        self.path(num).write_text(text, encoding="utf-8")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(["git", "-C", str(cwd or self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              capture_output=True, text=True, check=True, encoding="utf-8").stdout.strip()

    def commit(self, message: str, cwd: Path | None = None) -> str:
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-qm", message, cwd=cwd)
        return self.git("rev-parse", "--short", "HEAD", cwd=cwd)

    def status(self, num: str, status: str, blocked: str = "None") -> None:
        self.write(num, ticket(num, status, blocked))
        self.commit(f"{num} {status}")

    def next(self, *more: str):
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--base", self.base,
                              "--branch", "spec/feat", "--wt-root", str(self.wt), "--json", *more],
                             capture_output=True, text=True, encoding="utf-8")
        data = json.loads(run.stdout) if run.stdout.strip().startswith("{") else None
        return run, data

    def kinds(self, data) -> list[str]:
        return [a["kind"] for a in data["actions"]]

    def implement(self, num: str, finish: bool = True) -> Path:
        """implementer가 일한 것처럼: worktree에 구현 커밋, 끝났으면 체크 표시 커밋."""
        wt = self.wt / f"feat-{num}"
        self.git("worktree", "add", "-q", "-b", f"ticket/feat-{num}", str(wt), "HEAD")
        (wt / "pnl.py").write_text(f"x {num}\n", encoding="utf-8")
        self.commit(f"{num} 구현", cwd=wt)
        if finish:
            p = wt / ".scratch" / "feat" / "issues" / f"{num}-t.md"
            p.write_text(p.read_text(encoding="utf-8").replace("- [ ] 기준", "- [x] 기준"), encoding="utf-8")
            self.commit(f"{num} 체크", cwd=wt)
        return wt

    def merge(self, branch: str) -> None:
        self.git("merge", "-q", "--no-ff", "--no-edit", "-X", "theirs", branch)

    # 처음
    def test_claims_frontier_only(self):
        run, data = self.next()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.kinds(data), ["claim"])
        self.assertEqual(data["actions"][0]["tickets"], ["01"])
        self.assertIn("set-status 01 claimed", "\n".join(data["actions"][0]["commands"]))
        self.assertIn('gate.py" ".scratch/feat" --red --tickets 01', data["actions"][0]["commands"][0])  # claim 전에 빨간 확인
        self.assertTrue(any("02" in w for w in data["waiting"]))
        self.assertFalse(any("--resume" in w for w in data["waiting"]))  # 띄운 서브에이전트가 없으면 이어받기 안내도 없음

    def test_parallel_frontier_with_shared_file(self):
        self.write("02", ticket("02", "ready-for-agent"))
        self.commit("02 막힘 없음")
        run, data = self.next()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(data["actions"][0]["tickets"], ["01", "02"])
        self.assertIn("01 · 02: pnl.py", data["actions"][0]["say"])
        self.assertIn("## BLOCKED", data["actions"][0]["say"])  # 초록 티켓은 BLOCKED로 기록해야 다시 claim이 안 나온다

    def test_uncommitted_status_comes_first(self):
        self.write("01", ticket("01", "claimed"))
        run, data = self.next()
        self.assertEqual(self.kinds(data), ["commit-status"])
        self.assertIn("01-t.md", "\n".join(data["actions"][0]["commands"]))

    def test_start_after_claim_commit(self):
        self.status("01", "claimed")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["start"])
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn("worktree add -b ticket/feat-01", cmds)
        self.assertIn('prompt.py" implementer', cmds)
        self.assertIn(str(self.wt / "feat-01.implementer.md"), cmds)

    def test_running_implementer_is_waiting(self):
        self.status("01", "claimed")
        self.git("worktree", "add", "-q", "-b", "ticket/feat-01", str(self.wt / "feat-01"), "HEAD")
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("01" in w and "implementer" in w for w in data["waiting"]))

    def test_unfinished_branch_is_waiting(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])

    def test_finished_branch_gets_merger(self):
        self.status("01", "claimed")
        self.implement("01")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn('prompt.py" merger', cmds)
        self.assertIn("--source ticket/feat-01", cmds)

    def test_merge_in_progress_is_busy(self):
        self.status("01", "claimed")
        self.implement("01")
        self.git("merge", "--no-commit", "--no-ff", "ticket/feat-01")
        run, data = self.next()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("merger" in w for w in data["waiting"]))
        self.git("merge", "--abort")

    def test_merged_branch_sets_status(self):
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        _, data = self.next()
        self.assertEqual(self.kinds(data)[0], "set-merged")
        self.assertIn("set-status 01 merged", "\n".join(data["actions"][0]["commands"]))

    def test_after_merged_next_ticket_and_cleanup(self):
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "merged")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["cleanup", "claim"])
        self.assertEqual(data["actions"][1]["tickets"], ["02"])

    def test_launched_merger_is_waiting(self):
        self.status("01", "claimed")
        self.implement("01")
        self.wt.mkdir(exist_ok=True)
        (self.wt / "feat-01.merger.md").write_text("지시문", encoding="utf-8")  # 부모가 만들고 띄움
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("01" in w and "merger" in w for w in data["waiting"]))
        self.assertTrue(any("--resume" in w for w in data["waiting"]))  # 띄운 서브에이전트를 기다리면 이어받기 안내

    def test_resume_hint_follows_agent_marks_not_wording(self):
        sys.path.insert(0, str(TOOL.parent))
        import next as N
        w = N.Waits()
        w.append("02: 막는 티켓(01)을 기다려요")  # 글자에 "기다려요"가 있어도 표시가 없으면 서브에이전트 기다림이 아님
        self.assertFalse(w.agents)
        w.agent()
        self.assertFalse(w.agents)
        w.agent("01: merger 보고를 받으면 합쳐요")  # 글자와 상관없이 표시로 정함
        self.assertTrue(w.agents)
        w += ["03: 끝났어요"]
        self.assertIsInstance(w, N.Waits)
        self.assertTrue(w.agents)

    # 끊긴 실행 이어받기(--resume)
    def test_resume_relaunches_stopped_implementer(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)  # 체크 표시 전에 멈춤
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("--resume" in w for w in data["waiting"]))  # 언제 --resume을 쓰는지 알려 줌
        _, data = self.next("--resume")
        self.assertEqual(self.kinds(data), ["relaunch"])
        self.assertIn("implementer", data["actions"][0]["commands"][0])
        self.assertIn("--resume", data["actions"][0]["commands"][0])

    def test_resume_relaunches_merger_and_aborts_half_merge(self):
        self.status("01", "claimed")
        self.implement("01")
        self.wt.mkdir(exist_ok=True)
        (self.wt / "feat-01.merger.md").write_text("지시문", encoding="utf-8")
        _, data = self.next("--resume")
        self.assertEqual(self.kinds(data), ["merge"])  # 띄운 기록을 멈춘 것으로 보고 다시 만듦
        self.assertTrue(any("--resume 없이" in w for w in data["waiting"]))  # 다시 띄운 뒤 또 --resume이면 merger가 둘
        self.git("merge", "--no-commit", "--no-ff", "ticket/feat-01")
        _, data = self.next("--resume")
        self.assertEqual(self.kinds(data), ["relaunch"])
        self.assertEqual(data["actions"][0]["commands"], ["git merge --abort"])
        self.git("merge", "--abort")

    def test_resume_is_held_by_hold(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)
        _, data = self.next("--resume", "--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("[relaunch]" in w for w in data["waiting"]))
        self.assertFalse(any("--resume 없이" in w for w in data["waiting"]))  # 미룬 할 일에는 다시 띄운 뒤 안내가 없음

    def test_branch_adding_human_record_is_not_merged(self):
        self.write("01", ticket("01", "claimed", extra="\n```human\n실제 주문 => 체결 번호\n```"))
        self.base = self.commit("01 사람 단계, claimed")
        wt = self.implement("01")
        p = wt / ".scratch" / "feat" / "issues" / "01-t.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n## 사람이 한 일\n\n- [1] 실제 주문 — 가짜 (채팅으로 확인)\n", encoding="utf-8")
        self.commit("01 기록(서브에이전트가 씀)", cwd=wt)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["block"])
        self.assertIn("사람이 한 일", data["actions"][0]["say"])

    def test_one_merger_at_a_time(self):
        self.write("02", ticket("02", "claimed"))
        self.status("01", "claimed")
        self.implement("01")
        self.implement("02")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])
        self.assertEqual(data["actions"][0]["tickets"], ["01"])
        self.assertTrue(any("02" in w for w in data["waiting"]))

    # 리뷰와 닫기
    def all_merged(self) -> None:
        for num in ("01", "02"):
            self.status(num, "claimed", "None")
            self.implement(num)
            self.merge(f"ticket/feat-{num}")
            self.status(num, "merged", "None")
            self.git("worktree", "remove", "--force", str(self.wt / f"feat-{num}"))

    def test_review_phase(self):
        self.all_merged()
        _, data = self.next()
        self.assertEqual(data["phase"], "review")
        self.assertEqual(self.kinds(data), ["review"])
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn("--tickets 01,02 --base " + self.base, cmds)
        self.assertIn("pmstack:standards-review", data["actions"][0]["say"])
        self.assertNotIn("worktree add", cmds)  # 리뷰 보고가 생기기 전에는 fixer 길을 내지 않음
        self.assertNotIn("done", cmds)

    def test_review_gate_includes_earlier_done_tickets(self):
        self.status("01", "done")  # 앞선 실행에서 끝난 티켓
        self.status("02", "claimed")
        self.implement("02")
        self.merge("ticket/feat-02")
        self.status("02", "merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-02"))
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["review"])
        self.assertIn("--tickets 01,02 --base", "\n".join(data["actions"][0]["commands"]))

    def test_review_report_offers_fix_or_close(self):
        self.all_merged()
        self.wt.mkdir(exist_ok=True)
        (self.wt / "feat-review-01-02.md").write_text("## Standards\n1. 지적\n", encoding="utf-8")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["fix", "close"])
        fix, close = ("\n".join(a["commands"]) for a in data["actions"])
        self.assertIn("worktree add -b review/feat-fix-01-02", fix)
        self.assertIn('prompt.py" fixer', fix)
        self.assertIn("set-status 01 done", close)
        self.assertNotIn("done", fix)

    def test_human_steps_hold_close(self):
        self.all_merged()
        self.write("02", ticket("02", "merged", blocked="01", extra="\n```human\n실제 주문 => 체결 번호\n```"))
        self.base = self.commit("02 사람 단계 승인")
        _, data = self.next()
        self.assertIn("--no-human", data["actions"][0]["commands"][0])  # 리뷰 앞 관문은 사람 단계로 멈추지 않음
        self.assertTrue(any("사람 단계 1" in h and "human-done" in h for h in data["human"]))
        (self.wt / "feat-review-01-02.md").write_text("## Standards\n없음\n", encoding="utf-8")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["fix"])  # 사람 단계가 남아 닫는 길은 아직 없음
        with open(self.path("02"), "a", encoding="utf-8") as f:
            f.write("\n## 사람이 한 일\n\n- [1] 실제 주문 — 체결 77 (터미널에서 확인, 2026-12-14T10:00)\n")
        self.commit("02 사람 단계 1")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["fix", "close"])
        self.assertNotIn("--no-human", "\n".join(data["actions"][1]["commands"]))

    def test_review_branch_gets_review_merger(self):
        self.all_merged()
        wt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(wt), "HEAD")
        (wt / "pnl.py").write_text("fixed\n", encoding="utf-8")
        self.commit("리뷰 수정", cwd=wt)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge-review"])
        self.assertIn("--review-branch review/feat-fix-01-02 --tickets 01,02", "\n".join(data["actions"][0]["commands"]))

    def test_launched_review_merger_is_waiting(self):
        self.all_merged()
        wt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(wt), "HEAD")
        (wt / "pnl.py").write_text("fixed\n", encoding="utf-8")
        self.commit("리뷰 수정", cwd=wt)
        (self.wt / "feat-fix-01-02.merger.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("merger" in w for w in data["waiting"]))

    def test_review_merged_closes(self):
        self.all_merged()
        wt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(wt), "HEAD")
        (wt / "pnl.py").write_text("fixed\n", encoding="utf-8")
        self.commit("리뷰 수정", cwd=wt)
        self.merge("review/feat-fix-01-02")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["close"])
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn("gate.py", cmds)
        self.assertIn("set-status 02 done", cmds)
        self.assertIn("worktree remove", cmds)

    def test_all_done(self):
        self.status("01", "done")
        self.status("02", "resolved")
        _, data = self.next()
        self.assertEqual(data["phase"], "done")
        self.assertEqual(self.kinds(data), ["report"])  # 끝: 멈추지 않고 결정용 요약을 낸다
        report = data["actions"][0]
        self.assertIn("결정용 요약", report["say"])
        self.assertIn("git log --oneline", "\n".join(report["commands"]))
        self.assertIn("--tickets 01,02", "\n".join(report["commands"]))
        self.assertIn("feat-trail.tsv", report["say"])  # 결정 기록 위치

    def test_stale_review_of_another_round_is_ignored(self):
        self.wt.mkdir(exist_ok=True)
        (self.wt / "feat-review-01.md").write_text("옛 리뷰", encoding="utf-8")
        self.git("branch", "review/feat-fix-01")
        self.all_merged()
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["review"])

    # 2차 리뷰 지적
    def test_uncommitted_blocked_status_is_not_committed(self):
        self.status("01", "claimed")
        self.write("01", ticket("01", "blocked", extra="\n## BLOCKED\n\n- 이유: 요구 충돌\n"))
        _, data = self.next()
        self.assertNotIn("commit-status", self.kinds(data))
        self.assertIn("01", " ".join(data["human"]))

    def test_blocked_keeps_worktree(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)
        self.write("01", ticket("01", "claimed", extra="\n## BLOCKED\n\n- 이유: x\n"))
        _, data = self.next()
        self.assertNotIn("cleanup", self.kinds(data))
        self.assertIn(str(self.wt / "feat-01"), " ".join(data["human"]))

    def test_empty_or_old_merger_brief_is_not_launched(self):
        self.status("01", "claimed")
        self.implement("01")
        self.wt.mkdir(exist_ok=True)
        brief = self.wt / "feat-01.merger.md"
        brief.write_text("", encoding="utf-8")  # prompt.py가 실패해도 > 가 빈 파일을 만든다
        self.assertEqual(self.kinds(self.next()[1]), ["merge"])
        brief.write_text("옛 지시문", encoding="utf-8")
        os.utime(brief, (1_000_000_000, 1_000_000_000))  # 브랜치 끝 커밋보다 오래됨
        self.assertEqual(self.kinds(self.next()[1]), ["merge"])

    def test_branch_without_worktree_restarts(self):
        self.status("01", "claimed")
        self.git("branch", "ticket/feat-01")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])
        self.assertIn("branch -m ticket/feat-01 ticket/feat-01-old-", "\n".join(data["actions"][0]["commands"]))

    def test_done_flag_marks_unticked_branch_finished(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)
        self.assertEqual(self.kinds(self.next()[1]), [])
        self.assertEqual(self.kinds(self.next("--done", "01")[1]), ["merge"])

    def test_paths_are_quoted(self):
        _, data = self.next()
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn('".scratch/feat" set-status 01 claimed', cmds)
        self.assertIn('-- ".scratch/feat/issues/01-t.md"', cmds)

    # 사람이 볼 일과 오류
    def test_blocked_ticket_goes_to_human(self):
        self.status("01", "claimed")
        self.write("01", ticket("01", "claimed", extra="\n## BLOCKED\n\n- 이유: 요구 충돌\n"))  # 커밋 안 한 기록
        run, data = self.next()
        self.assertEqual(run.returncode, 0, run.stderr)
        human = " ".join(data["human"])
        self.assertIn("01", human)
        self.assertIn("02", human)  # 01에 막힘
        self.assertEqual(data["phase"], "human")
        self.assertNotIn("report", self.kinds(data))  # 만든 것이 없으면 끝 요약도 없다

    def test_no_tickets_exit_2(self):
        for f in (self.feature / "issues").glob("*.md"):
            f.unlink()
        run, _ = self.next()
        self.assertEqual(run.returncode, 2)
        self.assertIn("티켓", run.stderr)

    def test_wrong_branch_exit_2(self):
        self.git("checkout", "-q", "-b", "other")
        run, _ = self.next()
        self.assertEqual(run.returncode, 2)
        self.assertIn("spec/feat", run.stderr)

    # 사람이 티켓을 고쳐 다시 승인(새 승인 커밋)
    def reapprove(self, num: str, message: str) -> str:
        self.write(num, ticket(num, "claimed", extra="\n바뀐 요구"))
        self.base = self.commit(message)
        return self.base

    def test_reapproved_ticket_with_ticked_branch_restarts(self):
        self.status("01", "claimed")
        self.implement("01")  # 체크 표시까지 끝난 옛 구현
        self.reapprove("01", "01 다시 승인")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])  # 옛 구현을 합치라고 하지 않는다
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn(f'git worktree remove "{self.wt / "feat-01"}"', cmds)
        self.assertIn("git branch -m ticket/feat-01 ticket/feat-01-old-", cmds)

    def test_unrelated_ticket_still_merges_after_reapproval(self):
        self.write("02", ticket("02", "claimed"))
        self.status("01", "claimed")
        self.implement("01")
        self.implement("02")
        self.reapprove("02", "02 다시 승인")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart", "merge"])
        self.assertEqual(data["actions"][0]["tickets"], ["02"])
        self.assertEqual(data["actions"][1]["tickets"], ["01"])  # 바뀌지 않은 티켓은 다시 시작하지 않는다

    def test_changed_check_file_makes_branch_stale(self):
        self.status("01", "claimed")
        self.implement("01")
        (self.repo / "check_sample.py").write_text("print('OK 2')\n", encoding="utf-8")
        self.base = self.commit("확인 도구 다시 승인")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])

    def test_base_moved_without_ticket_change_still_merges(self):
        self.status("01", "claimed")
        self.implement("01")
        (self.feature / "spec.md").write_text("# 명세\n덧붙임\n", encoding="utf-8")
        self.base = self.commit("명세만 다시 승인")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])

    def test_review_starts_where_first_ticket_branched(self):
        self.write("02", ticket("02", "claimed"))
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        new = self.reapprove("02", "02 다시 승인")
        self.implement("02")
        self.merge("ticket/feat-02")
        self.status("02", "merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-02"))
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["review"])
        self.assertNotEqual(data["origin"], new)
        self.assertIn(f"기준점 {data['origin']}부터", data["actions"][0]["say"])
        log = self.git("log", "--format=%s", f"{data['origin']}..HEAD")
        self.assertIn("01 구현", log)  # 먼저 합친 티켓도 리뷰에 든다
        self.assertIn("git stash", data["actions"][0]["say"])  # 리뷰 서브에이전트 금지 명령

    def test_hold_defers_progress_but_keeps_bookkeeping(self):
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("미뤘어요" in w and "[claim]" in w for w in data["waiting"]))
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), ["set-merged"])  # 이미 합친 것의 상태 기록은 미루지 않는다

    def test_old_run_branches_do_not_widen_review(self):
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "done")  # 지난 실행이 닫음(브랜치는 남김)
        self.status("02", "done")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.write("03", ticket("03", "ready-for-agent"))
        self.base = self.commit("03 승인")
        _, data = self.next()
        self.assertEqual(data["origin"], self.base)  # 지난 실행이 갈라진 곳까지 거슬러 가지 않는다

    def test_reopened_done_ticket_is_not_set_merged(self):
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "done")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.reapprove("01", "01 다시 열어 승인")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])  # 지난 실행의 합치기를 이번 것으로 보지 않는다

    def test_stale_even_after_implementer_merges_new_base(self):
        self.status("01", "claimed")
        wt = self.implement("01", finish=False)
        self.reapprove("01", "01 다시 승인")
        self.git("merge", "-q", "--no-edit", "-X", "ours", "spec/feat", cwd=wt)  # implementer가 통합 브랜치 끝을 합침
        p = wt / ".scratch" / "feat" / "issues" / "01-t.md"
        p.write_text(p.read_text(encoding="utf-8").replace("- [ ] 기준", "- [x] 기준"), encoding="utf-8")
        self.commit("01 체크", cwd=wt)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])

    def test_hold_defers_final_report(self):
        self.status("01", "done")
        self.status("02", "done")
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("[report]" in w for w in data["waiting"]))

    def test_base_off_first_parent_line_exit_2(self):
        self.status("01", "claimed")
        self.implement("01")
        self.base = self.git("rev-parse", "--short", "ticket/feat-01")  # 통합 브랜치 줄기에 없는 커밋
        run, _ = self.next()
        self.assertEqual(run.returncode, 2)
        self.assertIn("줄기", run.stderr + run.stdout)

    def test_origin_note_and_override(self):
        first = self.base
        self.write("02", ticket("02", "claimed"))
        self.status("01", "claimed")
        self.implement("01")
        self.implement("02")
        self.reapprove("02", "02 다시 승인")
        _, data = self.next()
        self.assertEqual(data["origin_note"], "티켓 01, 02 브랜치가 갈라진 곳")
        run, data = self.next("--origin", first)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(data["origin"], self.git("rev-parse", "--short", first))
        self.assertEqual(data["origin_note"], "--origin으로 정함")
        self.git("tag", "-a", "-m", "처음 승인", "first-approval", first)
        run, data = self.next("--origin", "first-approval")  # annotated tag도 커밋으로 푼다
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(data["origin"], self.git("rev-parse", "--short", first))
        self.assertEqual(self.next("--origin", self.git("rev-parse", "--short", "ticket/feat-01"))[0].returncode, 2)  # 줄기 밖

    def test_abandoned_run_needs_origin(self):
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "merged")  # 지난 실행을 done 없이 버림(브랜치 남음)
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.write("02", ticket("02", "ready-for-agent"))
        self.base = self.commit("새 실행 승인")
        _, data = self.next()
        self.assertNotEqual(data["origin"], self.base)  # 구조로는 구별할 수 없다(그래서 어느 브랜치 때문인지 보인다)
        self.assertIn("01", data["origin_note"])
        _, data = self.next("--origin", self.base)
        self.assertEqual(data["origin"], self.git("rev-parse", "--short", self.base))

    def test_reopen_commit_is_not_a_close(self):
        self.status("02", "done")  # 지난 일: 02를 닫음(01 브랜치보다 먼저)
        self.status("01", "claimed")
        self.implement("01")
        self.merge("ticket/feat-01")
        self.status("01", "merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.write("02", ticket("02", "claimed"))
        self.base = self.commit("02 다시 열기: done 줄을 지우기만")
        _, data = self.next()
        self.assertEqual(data["origin_note"], "티켓 01 브랜치가 갈라진 곳")  # done을 지운 커밋은 닫은 커밋이 아니다

    def test_text_output(self):
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--base", self.base,
                              "--branch", "spec/feat", "--wt-root", str(self.wt)], capture_output=True, text=True,
                             encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("지금 할 일", run.stdout)
        self.assertIn("set-status 01 claimed", run.stdout)


    # 검수 항목(```review): 합치기 전에 검수자
    REVIEW = "\n```review\n출처가 있다 => 줄 인용\n```"

    def review_claimed(self) -> None:
        self.write("01", ticket("01", "claimed", extra=self.REVIEW))
        self.base = self.commit("01 검수 항목, claimed")

    def verdict(self, mark: str, commit: str | None = None, name: str = "feat-01.verdict.tsv", item: str = "출처가 있다",
                seal: bool = True) -> Path:
        self.wt.mkdir(exist_ok=True)
        tip = commit or self.git("rev-parse", "--short", "ticket/feat-01")
        p = self.wt / name
        p.write_text(f"commit\t{tip}\nseal\tn1\n1\t{item}\t{mark}\t증거\n", encoding="utf-8")
        if seal:
            p.with_name(p.name + ".seal").write_text(seal_digest("n1", self.git("rev-parse", tip)), encoding="utf-8")
        return p

    def merged_review_then_02(self) -> None:
        """01(검수 티켓)을 검수·합친 뒤, 01과 같은 파일(pnl.py)을 고친 02가 끝난 상태."""
        self.review_claimed()
        self.implement("01")
        self.verdict("통과")
        self.merge("ticket/feat-01")
        self.write("01", ticket("01", "merged", extra=self.REVIEW))
        self.commit("01 merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.status("02", "claimed", blocked="01")
        self.implement("02")

    def test_ticket_touching_merged_reviewed_file_reverifies(self):
        self.merged_review_then_02()
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])  # 02가 01의 pnl.py를 고침: 합치기 전에 01을 다시 검수
        cmd = data["actions"][0]["commands"][-1]
        self.assertIn("verifier", cmd)
        self.assertIn("--source ticket/feat-02", cmd)
        self.assertIn("feat-01.verdict.next.02.tsv", cmd)
        self.assertIn("feat-01.verifier.next.02.md", cmd)  # 처음 검수 지시문과 따로(시각이 섞이면 띄운 적 없는데 기다림)
        (self.wt / "feat-01.verifier.md").write_text("옛 지시문", encoding="utf-8")  # 02 끝보다 새것이어도
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        tip = self.git("rev-parse", "--short", "ticket/feat-02")
        self.verdict("실패", commit=tip, name="feat-01.verdict.next.02.tsv")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["block"])  # 02가 01의 검수 항목을 깸: 02를 합치지 않음
        self.assertEqual(data["actions"][0]["tickets"], ["02"])
        self.verdict("통과", commit=tip, name="feat-01.verdict.next.02.tsv")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])
        cmds = data["actions"][0]["commands"]
        old, prev, new = (self.wt / f"feat-01.{n}" for n in ("verdict.tsv", "verdict.prev.tsv", "verdict.next.02.tsv"))
        self.assertEqual(cmds[1:5], [f'mv "{old}" "{prev}"', f'mv "{old}.seal" "{prev}.seal"',  # 원래 판정은 백업
                                     f'mv "{new}" "{old}"', f'mv "{new}.seal" "{old}.seal"'])  # 새 판정을 원래 자리로 옮긴 뒤 merger

    def test_resume_relaunches_verifier_and_rework(self):
        self.review_claimed()
        self.implement("01")
        (self.wt / "feat-01.verifier.md").write_text("지시문", encoding="utf-8")  # 검수자를 띄웠는데 멈춤
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        _, data = self.next("--resume")
        self.assertEqual(self.kinds(data), ["verify"])
        self.verdict("실패")
        self.verdict("실패", name="feat-01.verdict-1.tsv")
        (self.wt / "feat-01.verdict.tsv").unlink()
        (self.wt / "feat-01.verdict.tsv.seal").unlink()  # rework로 옮긴 뒤: implementer가 고치는 중에 멈춤
        _, data = self.next()
        self.assertTrue(any("고치는 중" in w for w in data["waiting"]))
        _, data = self.next("--resume")
        self.assertEqual(self.kinds(data), ["relaunch"])
        cmd = data["actions"][0]["commands"][0]
        self.assertIn("--resume", cmd)
        self.assertIn("--rework", cmd)

    def test_restart_retires_old_verdicts(self):
        self.review_claimed()
        wt = self.implement("01", finish=False)
        self.verdict("실패", name="feat-01.verdict-1.tsv")
        self.git("worktree", "remove", "--force", str(wt))
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])
        cmds = data["actions"][0]["commands"]
        moves = [c for c in cmds if c.startswith("mv ")]
        self.assertEqual(len(moves), 1)  # 새 브랜치의 시도 횟수와 섞이지 않게
        self.assertIn("feat-01-old-", moves[0])
        self.assertIn(f'rm -f "{self.wt / "feat-01.verdict-1.tsv.seal"}"', cmds)  # 보관한 판정의 봉인은 지움

    def test_verdict_without_seal_is_verified_again(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("통과", seal=False)  # implementer가 스스로 쓴 것 같은 판정: 봉인 없음
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        self.assertTrue(any(".bad.tsv" in c for c in data["actions"][0]["commands"]))

    def test_rework_archives_verdict_and_drops_seal(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("실패")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["rework"])
        cmds = data["actions"][0]["commands"]
        self.assertEqual([c for c in cmds if c.startswith("mv ")],
                         [f'mv "{self.wt / "feat-01.verdict.tsv"}" "{self.wt / "feat-01.verdict-1.tsv"}"'])
        # 봉인을 남기면(옮겨도) 보관한 판정을 제자리로 되돌려 실패를 통과로 고쳐 쓸 틈이 생긴다
        self.assertIn(f'rm -f "{self.wt / "feat-01.verdict.tsv.seal"}"', cmds)
        self.apply(cmds[:2])
        self.assertEqual(sorted(p.name for p in self.wt.glob("feat-01.verdict*")), ["feat-01.verdict-1.tsv"])

    def test_malformed_verdict_is_verified_again_not_rework(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("통과", item="출처가 있음(바꿔 씀)")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        self.assertTrue(any(".bad.tsv" in c for c in data["actions"][0]["commands"]))
        self.assertEqual(list(self.wt.glob("feat-01.verdict-*.tsv")), [])

    def test_verify_before_merge_then_merge_after_pass(self):
        self.review_claimed()
        self.implement("01")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        cmds = "\n".join(data["actions"][0]["commands"])
        self.assertIn("verifier", cmds)
        self.assertIn("--source ticket/feat-01", cmds)
        self.assertIn("feat-01.verdict.tsv", cmds)
        self.assertIn("--wt-root", cmds)
        self.verdict("통과")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])
        self.assertIn("--wt-root", "\n".join(data["actions"][0]["commands"]))

    def test_launched_verifier_is_waited_for(self):
        self.review_claimed()
        self.implement("01")
        (self.wt / "feat-01.verifier.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("검수자를 띄웠어요" in w for w in data["waiting"]))

    def test_stale_verdict_for_old_tip_means_verify_again(self):
        self.review_claimed()
        wt = self.implement("01")
        old = self.git("rev-parse", "--short", "ticket/feat-01")
        (wt / "pnl.py").write_text("y\n", encoding="utf-8")
        self.commit("더 고침", cwd=wt)
        self.verdict("통과", commit=old)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])

    def test_failed_verdict_means_rework_then_block(self):
        self.review_claimed()
        wt = self.implement("01")
        self.verdict("실패")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["rework"])
        cmds = data["actions"][0]["commands"]
        self.assertIn("feat-01.verdict-1.tsv", cmds[0])
        self.assertIn(".seal", cmds[1])  # 봉인도 함께 옮김
        self.assertIn("--rework", cmds[2])
        (self.wt / "feat-01.verdict.tsv").rename(self.wt / "feat-01.verdict-1.tsv")
        _, data = self.next()  # 옮긴 뒤 새 커밋 전: implementer가 고치는 중
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("고치는 중" in w for w in data["waiting"]))
        os.utime(self.wt / "feat-01.verdict-1.tsv", (1, 1))  # 고친 커밋이 판정보다 나중
        (wt / "pnl.py").write_text("y\n", encoding="utf-8")
        self.commit("다시 고침", cwd=wt)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        (self.wt / "feat-01.verdict-2.tsv").write_text("x", encoding="utf-8")
        self.verdict("실패")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["block"])
        self.assertIn("set-status 01 blocked", data["actions"][0]["commands"][0])

    def reviewed_and_fixed(self, fixed_file: str) -> None:
        """01(검수 티켓)·02를 합치고 리뷰 보고를 쓴 뒤, fixer가 fixed_file을 고쳐 커밋한 상태."""
        self.review_claimed()
        self.implement("01")
        self.verdict("통과")
        self.merge("ticket/feat-01")
        self.write("01", ticket("01", "merged", extra=self.REVIEW))
        self.commit("01 merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.status("02", "claimed", blocked="01")
        wt2 = self.implement("02")
        self.merge("ticket/feat-02")
        self.status("02", "merged", blocked="01")
        self.git("worktree", "remove", "--force", str(wt2))
        (self.wt / "feat-review-01-02.md").write_text("지적", encoding="utf-8")
        rwt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(rwt), "HEAD")
        (rwt / fixed_file).write_text("고침\n", encoding="utf-8")
        self.commit("리뷰 수정", cwd=rwt)

    def test_fix_phase_not_stopped_by_blocked_ticket(self):
        self.write("03", ticket("03", "blocked", extra="\n## BLOCKED\n\n- 이유: 요구 충돌\n"))
        self.reviewed_and_fixed("notes.md")  # 검수 티켓 파일이 아님
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge-review"])  # BLOCKED 티켓(사람이 볼 일)만으로 멈추지 않음
        self.assertTrue(any("03" in h for h in data["human"]))

    def test_fix_touching_reviewed_file_is_verified_again(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("통과")
        self.merge("ticket/feat-01")
        self.status("01", "merged")
        self.write("01", ticket("01", "merged", extra=self.REVIEW))
        self.commit("01 merged(검수 항목 유지)")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.status("02", "claimed", blocked="01")
        wt2 = self.implement("02")
        self.merge("ticket/feat-02")
        self.status("02", "merged", blocked="01")
        self.git("worktree", "remove", "--force", str(wt2))
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["review"])
        (self.wt / "feat-review-01-02.md").write_text("지적: pnl.py 고치기", encoding="utf-8")
        rwt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(rwt), "HEAD")
        (rwt / "pnl.py").write_text("고침\n", encoding="utf-8")
        self.commit("리뷰 수정", cwd=rwt)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])  # 01(검수 티켓)의 pnl.py를 고침
        self.assertIn("--source review/feat-fix-01-02", data["actions"][0]["commands"][-1])
        tip = self.git("rev-parse", "--short", "review/feat-fix-01-02")
        self.verdict("통과", commit=tip, name="feat-01.verdict.next.fix-01-02.tsv")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge-review"])
        self.assertTrue(data["actions"][0]["commands"][1].startswith("mv "))

    def test_fix_reverify_failure_goes_back_to_fixer(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("통과")
        self.merge("ticket/feat-01")
        self.write("01", ticket("01", "merged", extra=self.REVIEW))
        self.commit("01 merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        self.status("02", "claimed", blocked="01")
        wt2 = self.implement("02")
        self.merge("ticket/feat-02")
        self.status("02", "merged", blocked="01")
        self.git("worktree", "remove", "--force", str(wt2))
        (self.wt / "feat-review-01-02.md").write_text("지적: pnl.py 고치기", encoding="utf-8")
        rwt = self.wt / "feat-fix-01-02"
        self.git("worktree", "add", "-q", "-b", "review/feat-fix-01-02", str(rwt), "HEAD")
        for attempt in (1, 2, 3):
            (rwt / "pnl.py").write_text(f"고침 {attempt}\n", encoding="utf-8")
            self.commit(f"리뷰 수정 {attempt}", cwd=rwt)
            tip = self.git("rev-parse", "--short", "review/feat-fix-01-02")
            _, data = self.next()
            self.assertEqual(self.kinds(data), ["verify"], data)
            self.verdict("실패", commit=tip, name="feat-01.verdict.next.fix-01-02.tsv")
            _, data = self.next()
            if attempt == 3:  # 두 번 고쳐도 실패: 사람이 봄
                self.assertEqual(self.kinds(data), [])
                self.assertEqual(data["phase"], "human")
                self.assertTrue(any("리뷰 수정 뒤 다시 검수" in h for h in data["human"]))
                break
            self.assertEqual(self.kinds(data), ["rework"])
            cmds = data["actions"][0]["commands"]
            dst = self.wt / f"feat-01.verdict.fix-01-02-{attempt}.tsv"
            self.assertIn(f"--rework \"{dst}\"", cmds[-1])
            self.assertIn('prompt.py" fixer', cmds[-1])
            self.apply(cmds)
            self.assertFalse(dst.with_name(dst.name + ".seal").exists())  # 보관한 판정에는 봉인이 없다
            _, data = self.next()
            self.assertTrue(any("고치는 중" in w for w in data["waiting"]), data)
            _, data = self.next("--resume")
            self.assertEqual(self.kinds(data), ["relaunch"])
            self.assertIn("--resume", data["actions"][0]["commands"][0])
            os.utime(dst, (1, 1))  # fixer의 다음 커밋이 이 판정보다 나중

    def test_hold_defers_rework(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("실패")
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("[rework]" in w for w in data["waiting"]))

    def test_hold_defers_verify(self):
        self.review_claimed()
        self.implement("01")
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("[verify]" in w for w in data["waiting"]))

    # 다시 검수가 합친 결과를 덮는지
    def apply(self, commands: list[str]) -> None:
        """next.py 명령 중 판정 파일 옮기기(mv)·지우기(rm -f)를 부모처럼 실행한다."""
        for c in commands:
            if m := re.fullmatch(r'mv "(.+?)" "(.+?)"', c):
                os.replace(m.group(1), m.group(2))
            elif m := re.fullmatch(r'rm -f "(.+?)"', c):
                Path(m.group(1)).unlink(missing_ok=True)
            elif m := re.fullmatch(r'touch "(.+?)"', c):
                Path(m.group(1)).touch()

    def gate(self, ids: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL.parent / "gate.py"), str(self.feature), "--tickets", ids,
                               "--base", self.base, "--verdicts", str(self.wt), "--no-human"],
                              capture_output=True, text=True, encoding="utf-8", cwd=self.repo)

    def two_after_reviewed(self) -> None:
        """01(검수 티켓)을 합친 뒤, 01의 pnl.py에서 서로 다른 줄을 고친 02·03이 함께 끝난 상태."""
        self.write("03", ticket("03", "ready-for-agent", blocked="01"))
        (self.repo / "pnl.py").write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
        self.commit("03 추가")
        self.review_claimed()
        self.implement("01")
        self.verdict("통과")
        self.merge("ticket/feat-01")
        self.write("01", ticket("01", "merged", extra=self.REVIEW))
        self.commit("01 merged")
        self.git("worktree", "remove", "--force", str(self.wt / "feat-01"))
        (self.repo / "pnl.py").write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
        self.commit("01 위에 줄 여러 개")
        self.write("02", ticket("02", "claimed", blocked="01"))
        self.write("03", ticket("03", "claimed", blocked="01"))
        self.commit("02 03 claimed")
        for num, new in (("02", "A\nb\nc\nd\ne\n"), ("03", "a\nb\nc\nd\nE\n")):
            wt = self.wt / f"feat-{num}"
            self.git("worktree", "add", "-q", "-b", f"ticket/feat-{num}", str(wt), "HEAD")
            (wt / "pnl.py").write_text(new, encoding="utf-8")
            self.commit(f"{num} 구현", cwd=wt)
            p = wt / ".scratch" / "feat" / "issues" / f"{num}-t.md"
            p.write_text(p.read_text(encoding="utf-8").replace("- [ ] 기준", "- [x] 기준"), encoding="utf-8")
            self.commit(f"{num} 체크", cwd=wt)

    def recheck_and_merge(self, num: str) -> None:
        """다시 검수 통과 → merge 할 일의 옮기기 → merger가 합침 → merged."""
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"], data)
        cmd = data["actions"][0]["commands"][-1]
        self.assertIn(f"--source ticket/feat-{num}", cmd)
        self.assertIn(f"feat-01.verdict.next.{num}.tsv", cmd)  # source마다 따로
        self.assertIn(f"feat-01.verifier.next.{num}.md", cmd)
        (self.wt / f"feat-01.verifier.next.{num}.md").write_text("지시문", encoding="utf-8")  # 부모가 검수자를 띄움
        self.verdict("통과", commit=self.git("rev-parse", "--short", f"ticket/feat-{num}"), name=f"feat-01.verdict.next.{num}.tsv")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"], data)
        self.apply(data["actions"][0]["commands"])
        self.git("merge", "-q", "--no-ff", "--no-edit", f"ticket/feat-{num}")
        self.status(num, "merged", blocked="01")
        self.git("worktree", "remove", "--force", str(self.wt / f"feat-{num}"))

    def test_parallel_recheck_catches_up_before_verify(self):
        self.two_after_reviewed()
        self.recheck_and_merge("02")
        _, data = self.next()  # 03은 02를 합친 통합 브랜치 끝을 모른다: 그 끝에서 검수해도 합친 결과를 덮지 못함
        self.assertEqual(self.kinds(data), ["catch-up"], data)
        self.assertFalse(any("검수자를 띄웠어요" in w for w in data["waiting"]))  # 02의 지시문을 03의 것으로 보지 않음
        act = data["actions"][0]
        self.assertEqual(act["tickets"], ["03"])
        self.assertEqual(act["commands"], [f'touch "{self.wt / "feat-03.catch-up"}"',
                                           f'git -C "{self.wt / "feat-03"}" merge --no-ff --no-edit spec/feat'])
        self.assertIn("merge --abort", act["say"])
        self.git("merge", "-q", "--no-ff", "--no-edit", "spec/feat", cwd=self.wt / "feat-03")
        self.recheck_and_merge("03")
        self.assertEqual((self.repo / "pnl.py").read_text(encoding="utf-8").split(), ["A", "b", "c", "d", "E"])
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["review"])
        g = self.gate("01,02,03")
        self.assertEqual(g.returncode, 0, g.stdout)  # 두 고침을 합친 결과를 검수했다

    def test_catch_up_conflict_waits_for_relaunched_implementer(self):
        self.two_after_reviewed()
        self.recheck_and_merge("02")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["catch-up"])
        self.apply(data["actions"][0]["commands"][:1])  # 표시를 남기고 합치다 충돌 → merge --abort
        (self.wt / "feat-03.implementer.md").write_text("합치라는 지시문", encoding="utf-8")  # 충돌해 implementer를 다시 띄움
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("합치는 중" in w for w in data["waiting"]), data["waiting"])
        self.assertEqual(self.kinds(self.next("--resume")[1]), ["catch-up"])

    def test_relaunched_implementer_without_catch_up_is_not_merging(self):
        self.two_after_reviewed()
        self.recheck_and_merge("02")
        (self.wt / "feat-03.implementer.md").write_text("이어 하라는 지시문", encoding="utf-8")  # --resume으로 다시 띄움(합치기 시도 전)
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["catch-up"], data["waiting"])  # 충돌한 적이 없으니 '합치는 중'으로 기다리지 않음

    def test_done_flag_is_remembered_when_catch_up_comes_first(self):
        self.two_after_reviewed()
        self.recheck_and_merge("02")
        wt = self.wt / "feat-03"
        self.git("reset", "-q", "--hard", "HEAD~1", cwd=wt)  # 03은 체크 표시 없이 끝남(보고는 통과)
        _, data = self.next("--done", "03")
        self.assertEqual(self.kinds(data), ["catch-up"])
        self.apply(data["actions"][0]["commands"])
        self.git("merge", "-q", "--no-ff", "--no-edit", "spec/feat", cwd=wt)
        self.assertEqual(self.kinds(self.next()[1]), ["verify"])  # --done 없이도 끝난 것으로 봄(지시문 없이 catch-up만 했어도)

    def test_done_flag_is_remembered_through_recheck_and_catch_up(self):
        self.two_after_reviewed()
        wt = self.wt / "feat-02"
        self.git("reset", "-q", "--hard", "HEAD~1", cwd=wt)  # 02는 체크 표시 없이 끝남(보고는 통과)
        self.assertEqual(self.kinds(self.next("--done", "02")[1]), ["verify"])
        (self.wt / "feat-01.verifier.next.02.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()  # --done 없이: 01을 다시 검수하는 검수자를 기다림
        self.assertTrue(any("검수자를 띄웠어요" in w for w in data["waiting"]), data["waiting"])
        self.verdict("통과", commit=self.git("rev-parse", "--short", "ticket/feat-02"), name="feat-01.verdict.next.02.tsv")
        (self.repo / "notes.md").write_text("통합 브랜치가 앞으로 감\n", encoding="utf-8")
        self.commit("앞으로")
        self.assertEqual(self.kinds(self.next()[1]), ["catch-up"])
        self.git("merge", "-q", "--no-ff", "--no-edit", "spec/feat", cwd=wt)
        self.assertEqual(self.kinds(self.next()[1]), ["verify"])  # 합치기 커밋 뒤에도 끝난 것으로 봄

    def test_exhausted_review_ticket_without_worktree_blocks(self):
        self.review_claimed()
        wt = self.implement("01")
        self.verdict("실패", name="feat-01.verdict-1.tsv")
        self.verdict("실패", name="feat-01.verdict-2.tsv")
        self.verdict("실패")
        self.git("worktree", "remove", "--force", str(wt))
        self.assertEqual(self.kinds(self.next()[1]), ["block"])  # restart로 시도 횟수를 지우지 않음

    def test_hold_defers_catch_up(self):
        self.two_after_reviewed()
        self.recheck_and_merge("02")
        _, data = self.next("--hold")
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("[catch-up]" in w for w in data["waiting"]))

    def test_review_branch_behind_catches_up(self):
        self.reviewed_and_fixed("pnl.py")
        (self.repo / "notes.md").write_text("사람이 더함\n", encoding="utf-8")
        self.commit("통합 브랜치가 앞으로 감")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["catch-up"], data)
        self.assertEqual(data["actions"][0]["commands"],
                         [f'touch "{self.wt / "feat-fix-01-02.catch-up"}"',
                          f'git -C "{self.wt / "feat-fix-01-02"}" merge --no-ff --no-edit spec/feat'])
        self.assertIn("fixer", data["actions"][0]["say"])
        self.git("merge", "-q", "--no-ff", "--no-edit", "spec/feat", cwd=self.wt / "feat-fix-01-02")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["verify"])
        self.assertIn("feat-01.verdict.next.fix-01-02.tsv", data["actions"][0]["commands"][-1])

    def test_blocked_merger_after_recheck_restores_verdict(self):
        self.merged_review_then_02()
        original = (self.wt / "feat-01.verdict.tsv").read_text(encoding="utf-8")
        tip = self.git("rev-parse", "--short", "ticket/feat-02")
        self.verdict("통과", commit=tip, name="feat-01.verdict.next.02.tsv")
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["merge"])
        cmds = data["actions"][0]["commands"]
        backup = self.wt / "feat-01.verdict.prev.tsv"
        self.assertIn(f'mv "{self.wt / "feat-01.verdict.tsv"}" "{backup}"', cmds)  # 원래 판정을 백업한 뒤 덮음
        self.apply(cmds)
        (self.wt / "feat-02.merger.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()
        self.assertEqual(self.kinds(data), [])  # merger가 도는 동안은 되돌리지 않음
        self.write("02", ticket("02", "claimed", blocked="01", extra="\n## BLOCKED\n\n- 충돌\n"))  # merger가 BLOCKED로 끝남
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restore-verdict"], data)
        self.apply(data["actions"][0]["commands"])
        self.assertEqual((self.wt / "feat-01.verdict.tsv").read_text(encoding="utf-8"), original)
        self.assertTrue((self.wt / "feat-01.verdict.tsv.seal").is_file())  # 제자리 옮기기라 봉인도 함께
        g = self.gate("01")
        self.assertEqual(g.returncode, 0, g.stdout)
        _, data = self.next()
        self.assertNotIn("restore-verdict", self.kinds(data))

    def test_unmerged_verdict_is_not_backed_up(self):
        self.two_after_reviewed()
        original = self.verdict("통과", commit=self.git("rev-parse", "--short", "ticket/feat-01"), name="feat-01.verdict.prev.tsv")
        self.verdict("통과", commit=self.git("rev-parse", "--short", "ticket/feat-03"))  # 03 merge의 옮기기 뒤(03은 아직 안 합침)
        self.verdict("통과", commit=self.git("rev-parse", "--short", "ticket/feat-02"), name="feat-01.verdict.next.02.tsv")
        _, data = self.next("--resume")  # merger 기록을 무시해 02가 먼저 합칠 차례
        self.assertEqual(self.kinds(data), ["merge"])
        self.assertEqual(data["actions"][0]["tickets"], ["02"])
        cmds = data["actions"][0]["commands"]
        self.assertFalse(any("verdict.prev.tsv" in c for c in cmds))  # 아직 못 합친 03의 판정이 진짜 백업을 덮지 않음
        self.assertIn(f'rm -f "{self.wt / "feat-01.verdict.tsv.seal"}"', cmds)
        self.assertTrue(original.is_file())

    def test_restart_after_recheck_move_restores_verdict(self):
        self.merged_review_then_02()
        self.verdict("통과", commit=self.git("rev-parse", "--short", "ticket/feat-02"), name="feat-01.verdict.next.02.tsv")
        self.apply(self.next()[1]["actions"][0]["commands"])
        self.git("worktree", "remove", "--force", str(self.wt / "feat-02"))
        self.git("branch", "-m", "ticket/feat-02", "ticket/feat-02-old-x")  # restart
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restore-verdict"])

    # --done은 한 번만
    def test_done_flag_is_remembered_by_merger_brief(self):
        self.status("01", "claimed")
        self.implement("01", finish=False)
        self.assertEqual(self.kinds(self.next("--done", "01")[1]), ["merge"])
        (self.wt / "feat-01.merger.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()  # --done 없이
        self.assertEqual(self.kinds(data), [])
        self.assertTrue(any("merger를 띄웠어요" in w for w in data["waiting"]), data["waiting"])
        self.assertEqual(self.kinds(self.next("--resume")[1]), ["merge"])

    def test_done_flag_is_remembered_by_verifier_brief(self):
        self.review_claimed()
        self.implement("01", finish=False)
        self.assertEqual(self.kinds(self.next("--done", "01")[1]), ["verify"])
        (self.wt / "feat-01.verifier.md").write_text("지시문", encoding="utf-8")
        _, data = self.next()
        self.assertTrue(any("검수자를 띄웠어요" in w for w in data["waiting"]), data["waiting"])
        self.assertEqual(self.kinds(self.next("--resume")[1]), ["verify"])

    # worktree가 없는 끝난 검수 티켓
    def test_ticked_review_branch_without_worktree_restarts(self):
        self.review_claimed()
        wt = self.implement("01")
        self.git("worktree", "remove", "--force", str(wt))
        _, data = self.next()
        self.assertEqual(self.kinds(data), ["restart"])  # 없는 worktree로 검수·rework를 내지 않음
        self.verdict("실패")
        self.assertEqual(self.kinds(self.next()[1]), ["restart"])
        self.assertEqual(self.kinds(self.next("--resume")[1]), ["restart"])

    def test_passed_review_ticket_without_worktree_still_merges(self):
        self.review_claimed()
        wt = self.implement("01")
        self.verdict("통과")
        self.git("worktree", "remove", "--force", str(wt))
        self.assertEqual(self.kinds(self.next()[1]), ["merge"])  # merger는 통합 브랜치 폴더에서 합친다

    # 봉인: 보관할 때는 지우고, 제자리로 옮길 때만 함께
    def test_archived_verdicts_drop_seal(self):
        self.review_claimed()
        self.implement("01")
        self.verdict("통과", item="바꿔 씀")
        cmds = self.next()[1]["actions"][0]["commands"]
        self.assertTrue(any(c.startswith("mv ") and ".bad.tsv" in c for c in cmds))
        self.assertIn(f'rm -f "{self.wt / "feat-01.verdict.tsv.seal"}"', cmds)
        self.assertFalse(any(c.startswith("mv ") and ".seal" in c for c in cmds))


if __name__ == "__main__":
    unittest.main()
