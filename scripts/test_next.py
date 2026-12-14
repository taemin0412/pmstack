"""next.py 시험. 사용: python -I -X utf8 scripts/test_next.py"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "next.py"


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

    def test_text_output(self):
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--base", self.base,
                              "--branch", "spec/feat", "--wt-root", str(self.wt)], capture_output=True, text=True,
                             encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("지금 할 일", run.stdout)
        self.assertIn("set-status 01 claimed", run.stdout)


if __name__ == "__main__":
    unittest.main()
