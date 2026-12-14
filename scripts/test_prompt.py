"""prompt.py 시험. 사용: python -I -X utf8 scripts/test_prompt.py"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "prompt.py"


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

    def prompt(self, *args: str):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], capture_output=True, text=True,
                              encoding="utf-8")

    def implementer(self, num: str = "01", *more: str):
        return self.prompt("implementer", str(self.feature), num, "--base", self.base, "--branch", "spec/feat", *more)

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


if __name__ == "__main__":
    unittest.main()
