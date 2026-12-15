"""prompt.py 시험. 사용: python -I -X utf8 scripts/test_prompt.py"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "prompt.py"
sys.path.insert(0, str(TOOL.parent))
import os as _os, tempfile as _tempfile  # noqa: E402
_os.environ["PMSTACK_VERDICT_KEY"] = str(Path(_tempfile.gettempdir()) / "pmstack-test-verdict.key")  # 실제 열쇠를 건드리지 않음
from gate import seal_digest  # noqa: E402


def ticket(num: str, status: str, checks: list[str], files: str | None = "pnl.py", extra: str = "") -> str:
    lines = [f"# {num}: 티켓{num}", "", "**Blocked by:** None", "", f"**Status:** {status}", ""]
    if files is not None:
        lines += [f"**고칠 파일:** {files}", ""]
    lines += ["```check", *checks, "```", "", "- [ ] 기준"]
    return "\n".join(lines) + extra + "\n"


class Prompt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.feature = self.repo / ".scratch" / "feat"
        (self.feature / "issues").mkdir(parents=True)
        (self.repo / "examples").mkdir()
        for name in ("pnl.py", "check_case.py", "check_sample.py", "examples/a.expected.txt",
                     "examples/b.expected.txt", "examples/sample.csv"):
            (self.repo / name).write_text("x\n", encoding="utf-8")
        (self.feature / "spec.md").write_text(
            "# 명세\n\n```smoke\n@01,02 python pnl.py examples/sample.csv {--a} => 0\n```\n", encoding="utf-8")
        self.write("01-a.md", ticket("01", "claimed", ["python check_case.py examples/a.expected.txt --a => 0, OK",
                                                       "python check_sample.py => 0, OK"]))
        self.write("02-b.md", ticket("02", "ready-for-agent", ["python check_case.py examples/b.expected.txt => 0, OK"]))
        self.git("init", "-q", "-b", "spec/feat")
        self.base = self.commit("준비")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> None:
        (self.feature / "issues" / name).write_text(text, encoding="utf-8")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=True,
                              encoding="utf-8").stdout.strip()

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)
        return self.git("rev-parse", "--short", "HEAD")

    def prompt(self, *args: str, cwd: Path | None = None):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8")

    def implementer(self, num: str = "01", *more: str):
        return self.prompt("implementer", str(self.feature), num, "--base", self.base, "--branch", "spec/feat", *more)

    def test_rework_and_resume_never_reset(self):
        first = self.implementer()
        self.assertIn("reset --hard", first.stdout)  # 처음: 시작 커밋에서 출발하지 않았으면 reset
        again = self.implementer("01", "--resume")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("reset --hard", again.stdout)  # 이어 하기: 앞서 한 일이 지워지지 않게
        self.assertIn("이어 하기", again.stdout)
        self.assertNotIn("{{", again.stdout)
        fix = self.prompt("fixer", str(self.feature), "--tickets", "01", "--base", self.base, "--branch", "spec/feat",
                          "--review", str(Path(self.tmp.name) / "r.md"), "--resume")
        self.assertNotIn("reset --hard", fix.stdout)
        self.assertIn("이어 하기", fix.stdout)

    def test_implementer_has_everything_filled(self):
        run = self.implementer()
        self.assertEqual(run.returncode, 0, run.stderr)
        out = run.stdout
        self.assertNotIn("{{", out)
        self.assertIn(".scratch/feat/issues/01-a.md", out)
        self.assertIn("--tickets 01 --no-smoke --cwd . --base " + self.base, out)
        self.assertIn("python check_case.py examples/a.expected.txt --a => 0, OK", out)
        self.assertIn("spec/feat", out)

    def test_guard_files_are_check_files_of_all_tickets_minus_own_files(self):
        out = self.implementer().stdout
        guard = next(l for l in out.splitlines() if l.startswith("지킬 확인 파일:"))
        for name in ("check_case.py", "check_sample.py", "examples/a.expected.txt", "examples/b.expected.txt",
                     "examples/sample.csv"):
            self.assertIn(name, guard)
        self.assertNotIn("pnl.py", guard.replace("examples/", ""))

    def test_implementer_needs_claimed_committed(self):
        self.write("02-b.md", ticket("02", "claimed", ["python check_case.py examples/b.expected.txt => 0, OK"]))
        run = self.implementer("02")  # 작업 트리에만 claimed, 커밋 안 함
        self.assertEqual(run.returncode, 2)
        self.assertIn("claimed", run.stderr)
        self.commit("02 claimed")
        self.assertEqual(self.implementer("02").returncode, 0)

    def test_implementer_refuses_ready_ticket(self):
        run = self.implementer("02")
        self.assertEqual(run.returncode, 2)

    def test_refuses_dangerous_check(self):
        self.write("01-a.md", ticket("01", "claimed", ["git push origin main => 0"]))
        self.commit("위험")
        run = self.implementer()
        self.assertEqual(run.returncode, 2)
        self.assertIn("git push", run.stderr)

    def test_refuses_dangerous_smoke(self):
        (self.feature / "spec.md").write_text("```smoke\nrm -rf examples => 0\n```\n", encoding="utf-8")
        self.commit("위험 smoke")
        run = self.implementer()
        self.assertEqual(run.returncode, 2)
        self.assertIn("smoke", run.stderr)

    def test_refuses_blocked_ticket(self):
        self.write("01-a.md", ticket("01", "claimed", ["python check_sample.py => 0, OK"], extra="\n## BLOCKED\n"))
        self.commit("blocked")
        self.assertEqual(self.implementer().returncode, 2)

    def test_refuses_ticket_without_files_line(self):
        self.write("01-a.md", ticket("01", "claimed", ["python check_sample.py => 0, OK"], files=None))
        self.commit("파일 줄 없음")
        run = self.implementer()
        self.assertEqual(run.returncode, 2)
        self.assertIn("고칠 파일", run.stderr)

    def test_unknown_ticket(self):
        self.assertEqual(self.implementer("09").returncode, 2)

    def test_merger(self):
        self.git("branch", "ticket/01-a")
        run = self.prompt("merger", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/01-a")
        self.assertEqual(run.returncode, 0, run.stderr)
        out = run.stdout
        self.assertNotIn("{{", out)
        self.assertIn("diff --stat spec/feat...ticket/01-a --", out)
        self.assertIn('"examples/a.expected.txt"', out)
        self.assertIn("examples/a.expected.txt", out)
        self.assertIn("merge --no-commit --no-ff ticket/01-a", out)
        self.assertIn("--tickets 01 --tagged-smoke --cwd", out)  # 합친 티켓이 없으면 이 티켓만, smoke는 태그 있는 줄만
        self.assertNotIn("--no-smoke", out)
        self.assertIn("--base " + self.base, out)
        self.assertIn("merge --abort", out)

    def test_fixer(self):
        run = self.prompt("fixer", str(self.feature), "--tickets", "01,02", "--base", self.base, "--branch",
                          "spec/feat", "--review", "C:/notes/review.md")
        self.assertEqual(run.returncode, 0, run.stderr)
        out = run.stdout
        self.assertNotIn("{{", out)
        self.assertIn("--tickets 01,02 --cwd . --base " + self.base, out)
        self.assertNotIn("--no-smoke", out)
        self.assertIn("C:/notes/review.md", out)

    def guard_line(self, out: str) -> str:
        return next(l for l in out.splitlines() if l.startswith("지킬 확인 파일:"))

    def test_guard_handles_space_option_value_script_and_folder(self):
        (self.repo / "my data").mkdir()
        (self.repo / "my data" / "x.csv").write_text("x\n", encoding="utf-8")
        (self.repo / "fixtures").mkdir()
        (self.repo / "check.sh").write_text("x\n", encoding="utf-8")
        (self.repo / "golden.txt").write_text("x\n", encoding="utf-8")
        self.write("02-b.md", ticket("02", "ready-for-agent", ['python check_case.py "my data/x.csv" => 0',
                                                              "python check_case.py --expected=golden.txt fixtures => 0",
                                                              "./check.sh => 0"]))
        self.commit("다양한 모양")
        guard = self.guard_line(self.implementer().stdout)
        for name in ('"my data/x.csv"', '"golden.txt"', '"fixtures"', '"check.sh"'):
            self.assertIn(name, guard)

    def test_own_folder_is_not_guarded(self):
        (self.repo / "src").mkdir()
        (self.repo / "src" / "a.py").write_text("x\n", encoding="utf-8")
        self.write("01-a.md", ticket("01", "claimed", ["python src/a.py => 0", "python check_sample.py => 0, OK"],
                                     files="src"))
        self.commit("폴더")
        guard = self.guard_line(self.implementer().stdout)
        self.assertNotIn("src/a.py", guard)
        self.assertIn("check_sample.py", guard)

    def test_unclosed_quote_in_other_ticket_is_exit_2(self):
        self.write("02-b.md", ticket("02", "ready-for-agent", ['python check_case.py "abc => 0']))
        self.commit("따옴표")
        run = self.implementer()
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertNotIn("Traceback", run.stderr)

    # 실전 실행에서 나온 문제
    def test_skill_names_have_plugin_prefix(self):
        for out in (self.implementer().stdout,
                    self.prompt("fixer", str(self.feature), "--tickets", "01", "--base", self.base, "--branch",
                                "spec/feat", "--review", "r.md").stdout):
            self.assertIn("`pmstack:tdd`", out)
            self.assertIn("`pmstack:done-gate`", out)
            self.assertNotIn("`tdd`", out)
            self.assertNotIn("`done-gate`", out)

    def test_implementer_lists_other_open_tickets(self):
        self.write("03-c.md", ticket("03", "ready-for-agent", ["python check_sample.py => 0, OK"]).replace(
            "**Blocked by:** None", "**Blocked by:** 01"))
        self.write("04-d.md", ticket("04", "done", ["python check_sample.py => 0, OK"]))
        self.commit("03, 04")
        out = self.implementer().stdout
        self.assertIn("02: 티켓02", out)
        self.assertIn("03: 티켓03", out)
        self.assertNotIn("04: 티켓04", out)  # 닫힌 티켓은 안 보여 줌
        self.assertIn("이 티켓 뒤", out)  # 03은 01에 막혀 있음을 알려 줌

    def test_merger_gate_includes_already_merged_tickets(self):
        self.write("02-b.md", ticket("02", "merged", ["python check_case.py examples/b.expected.txt => 0, OK"]))
        self.commit("02 merged")
        self.git("branch", "ticket/01-a")
        out = self.prompt("merger", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/01-a").stdout
        self.assertIn("--tickets 01,02 --tagged-smoke --cwd", out)

    def test_merger_for_review_branch(self):
        self.write("01-a.md", ticket("01", "merged", ["python check_case.py examples/a.expected.txt --a => 0, OK"]))
        self.write("02-b.md", ticket("02", "merged", ["python check_case.py examples/b.expected.txt => 0, OK"]))
        self.commit("둘 다 merged")
        self.git("branch", "review/fix")
        run = self.prompt("merger", str(self.feature), "--review-branch", "review/fix", "--tickets", "01,02",
                          "--base", self.base, "--branch", "spec/feat")
        self.assertEqual(run.returncode, 0, run.stderr)
        out = run.stdout
        self.assertNotIn("{{", out)
        self.assertIn("merge --no-commit --no-ff review/fix", out)
        self.assertIn("diff --stat spec/feat...review/fix --", out)
        self.assertIn("--tickets 01,02 --tagged-smoke --cwd", out)
        self.assertNotIn("pnl.py\"", out.split("지킬 확인 파일:")[1].splitlines()[0])

    def test_review_merger_needs_merged_tickets(self):
        self.git("branch", "review/fix")
        run = self.prompt("merger", str(self.feature), "--review-branch", "review/fix", "--tickets", "01,02",
                          "--base", self.base, "--branch", "spec/feat")
        self.assertEqual(run.returncode, 2)

    def test_merger_needs_ticket_or_review_branch(self):
        run = self.prompt("merger", str(self.feature), "--base", self.base, "--branch", "spec/feat")
        self.assertEqual(run.returncode, 2)

    # 2차 리뷰 지적
    def test_implementer_refuses_when_blocker_not_merged(self):
        self.write("01-a.md", ticket("01", "merged", ["python check_sample.py => 0, OK"]))
        self.write("03-c.md", ticket("03", "claimed", ["python check_sample.py => 0, OK"]).replace(
            "**Blocked by:** None", "**Blocked by:** 01, 02"))
        self.commit("03 claimed")
        run = self.prompt("implementer", str(self.feature), "03", "--base", self.base, "--branch", "spec/feat")
        self.assertEqual(run.returncode, 2)
        self.assertIn("02", run.stderr)

    def test_non_numeric_ids_exit_2(self):
        run = self.prompt("implementer", str(self.feature), "abc", "--base", self.base, "--branch", "spec/feat")
        self.assertEqual(run.returncode, 2, run.stderr)
        run = self.prompt("fixer", str(self.feature), "--tickets", "x1", "--base", self.base, "--branch",
                          "spec/feat", "--review", "r.md")
        self.assertEqual(run.returncode, 2, run.stderr)

    def test_merger_gate_uses_tagged_smoke_only(self):
        self.git("branch", "ticket/01-a")
        out = self.prompt("merger", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/01-a").stdout
        self.assertIn("--tagged-smoke", out)

    def test_review_merger_and_fixer_gate_include_all_merged(self):
        self.write("01-a.md", ticket("01", "merged", ["python check_sample.py => 0, OK"]))
        self.write("02-b.md", ticket("02", "done", ["python check_sample.py => 0, OK"]))
        self.commit("merged")
        self.git("branch", "review/fix")
        out = self.prompt("merger", str(self.feature), "--review-branch", "review/fix", "--tickets", "01",
                          "--base", self.base, "--branch", "spec/feat").stdout
        self.assertIn("--tickets 01,02 ", out)
        out = self.prompt("fixer", str(self.feature), "--tickets", "01", "--base", self.base, "--branch",
                          "spec/feat", "--review", "r.md").stdout
        self.assertIn("--tickets 01,02 ", out)

    def test_merger_ticket_mode_refuses_tickets_option(self):
        self.git("branch", "ticket/01-a")
        run = self.prompt("merger", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/01-a", "--tickets", "02")
        self.assertEqual(run.returncode, 2)

    def test_reports_must_name_skills(self):
        out = self.implementer().stdout
        self.assertIn("스킬:", out)

    def test_bad_base(self):
        run = self.prompt("implementer", str(self.feature), "01", "--base", "없는커밋", "--branch", "spec/feat")
        self.assertEqual(run.returncode, 2)


    # 검수 항목(```review)
    REVIEW = "\n```review\n출처가 있다 => 줄 인용\n```\n"

    def review_ticket(self, status: str = "claimed") -> None:
        text = "\n".join(["# 03: 문서", "", "**Blocked by:** None", "", f"**Status:** {status}", "", "**고칠 파일:** README.md",
                          "", "- [ ] 기준"]) + self.REVIEW
        self.write("03-c.md", text)
        self.base = self.commit("03")

    def test_implementer_human_step_is_not_blocked(self):
        self.write("01-a.md", ticket("01", "claimed", ["python check_case.py examples/a.expected.txt --a => 0, OK"],
                                     extra="\n\n```human\n실제 계좌로 1주 주문 => 체결 번호\n```\n"))
        self.base = self.commit("사람 단계")
        run = self.implementer()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("실제 계좌로 1주 주문", run.stdout)
        self.assertIn("BLOCKED로 보고하지 않는다", run.stdout)  # done-gate의 '되돌릴 수 없는 일이면 BLOCKED'와 부딪히지 않게

    def test_implementer_of_review_only_ticket(self):
        self.review_ticket()
        run = self.implementer("03")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--no-review", run.stdout)
        self.assertIn("검수 항목만", run.stdout)
        self.assertIn("수용 기준도 `- [x]`로", run.stdout)  # 체크가 없으면 next.py가 끝난 줄 모른다
        self.assertIn("출처가 있다 => 줄 인용", run.stdout)
        self.assertNotIn("{{", run.stdout)

    def test_verifier(self):
        self.review_ticket()
        wt = Path(self.tmp.name) / "wt03"
        self.git("worktree", "add", "-q", "-b", "ticket/feat-03", str(wt), "HEAD")
        out = Path(self.tmp.name) / "v.tsv"
        run = self.prompt("verifier", str(self.feature), "03", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/feat-03", "--worktree", str(wt), "--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("1. 출처가 있다 => 줄 인용", run.stdout)
        self.assertIn(f"commit\\t{self.base}", run.stdout)
        self.assertIn(str(out.resolve()), run.stdout)
        seal = out.with_name(out.name + ".seal").read_text(encoding="utf-8").strip()  # 비밀값의 해시만 파일에
        nonce = run.stdout.split("seal\\t", 1)[1].split()[0]
        full = self.git("rev-parse", "ticket/feat-03")
        self.assertEqual(seal, seal_digest(nonce, full))
        self.assertNotIn(nonce, seal)
        self.assertNotIn("{{", run.stdout)
        no_review = self.prompt("verifier", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat",
                                "--source", "ticket/feat-03", "--worktree", str(wt))
        self.assertEqual(no_review.returncode, 2)
        self.assertIn("review 항목이 없어요", no_review.stderr)
        inside = self.prompt("verifier", str(self.feature), "03", "--base", self.base, "--branch", "spec/feat",
                             "--source", "ticket/feat-03", "--worktree", str(wt), "--out", str(out), cwd=wt)
        self.assertEqual(inside.returncode, 2)  # worktree(implementer 자리)에서는 검수 비밀값을 내주지 않는다
        self.assertIn("worktree", inside.stderr)
        self.git("worktree", "remove", str(wt))

    def test_verifier_refuses_worktree_not_at_source(self):
        self.review_ticket()
        self.git("branch", "ticket/feat-03", "HEAD~1")
        run = self.prompt("verifier", str(self.feature), "03", "--base", self.base, "--branch", "spec/feat",
                          "--source", "ticket/feat-03", "--worktree", str(self.repo))
        self.assertEqual(run.returncode, 2)
        self.assertIn("HEAD가", run.stderr)

    def test_rework_lists_failed_items(self):
        self.review_ticket()
        verdict = Path(self.tmp.name) / "v.tsv"
        verdict.write_text(f"commit\t{self.base}\n1\t출처가 있다\t실패\t3번째 줄에 출처 없음\n", encoding="utf-8")
        run = self.implementer("03", "--rework", str(verdict))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("다시 하기", run.stdout)
        self.assertIn("출처가 있다 — 검수자 증거: 3번째 줄에 출처 없음", run.stdout)
        verdict.write_text(f"commit\t{self.base}\n1\t출처가 있다\t통과\t있음\n", encoding="utf-8")
        self.assertEqual(self.implementer("03", "--rework", str(verdict)).returncode, 2)

    def test_merger_gate_reads_verdicts(self):
        self.review_ticket()
        root = Path(self.tmp.name) / "wtroot"
        run = self.prompt("merger", str(self.feature), "03", "--base", self.base, "--branch", "spec/feat",
                          "--source", "spec/feat", "--wt-root", str(root))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(f'--verdicts "{root.resolve()}"', run.stdout)
        plain = self.prompt("merger", str(self.feature), "01", "--base", self.base, "--branch", "spec/feat", "--source", "spec/feat")
        self.assertNotIn("--verdicts", plain.stdout)  # 검수 항목 없는 티켓만이면 그대로

    def test_fixer_gate_leaves_reviews_pending(self):
        self.review_ticket("merged")
        run = self.prompt("fixer", str(self.feature), "--tickets", "03", "--base", self.base, "--branch", "spec/feat",
                          "--review", str(Path(self.tmp.name) / "r.md"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--no-review", run.stdout)
        self.assertNotIn("--verdicts", run.stdout)

    def test_refuses_ticket_without_check_and_review(self):
        self.write("03-c.md", "\n".join(["# 03: x", "", "**Blocked by:** None", "", "**Status:** claimed", "",
                                          "**고칠 파일:** a.md", ""]))
        self.base = self.commit("03")
        run = self.implementer("03")
        self.assertEqual(run.returncode, 2)
        self.assertIn("check·```review 블록이 없어요", run.stderr)


if __name__ == "__main__":
    unittest.main()
