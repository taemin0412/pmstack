"""gate.py 시험. 사용: python -I -X utf8 scripts/test_gate.py"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "gate.py"

OK_PY = 'import sys\nprint("OK " + " ".join(sys.argv[1:]))\n'
COUNT_PY = 'import pathlib\np = pathlib.Path("count.txt")\np.write_text(str(int(p.read_text() or 0) + 1) if p.exists() else "1")\nprint("OK")\n'
PROG_PY = 'import sys\nargs = sys.argv[1:]\nif "--a" in args and "--b" in args:\n    print("boom"); sys.exit(3)\nprint("fine", args)\n'
SLOW_PY = 'import time\ntime.sleep(5)\n'


def ticket(num: str, status: str, checks: list[str] | None, extra: str = "") -> str:
    lines = [f"# {num}: t{num}", "", "**Blocked by:** None", "", f"**Status:** {status}", "", "**고칠 파일:** x.py", ""]
    if checks is not None:
        lines += ["```check", *checks, "```", ""]
    return "\n".join(lines) + extra


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        for name, body in {"ok.py": OK_PY, "count.py": COUNT_PY, "prog.py": PROG_PY, "slow.py": SLOW_PY}.items():
            (self.repo / name).write_text(body, encoding="utf-8")
        self.feature = self.repo / ".scratch" / "feat"
        (self.feature / "issues").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> None:
        (self.feature / "issues" / name).write_text(text, encoding="utf-8")

    def spec(self, smoke: list[str]) -> None:
        (self.feature / "spec.md").write_text("# 명세\n\n```smoke\n" + "\n".join(smoke) + "\n```\n", encoding="utf-8")

    def gate(self, *args: str):
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--cwd", str(self.repo),
                              "--json", *args], capture_output=True, text=True, encoding="utf-8")
        data = json.loads(run.stdout) if run.stdout.strip().startswith("{") else None
        return run.returncode, data, run

    def test_default_runs_merged_and_done_only(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        self.write("02-b.md", ticket("02", "done", ["python ok.py b => 0, OK b"]))
        self.write("03-c.md", ticket("03", "ready-for-agent", ["python ok.py c => 0"]))
        self.write("04-d.md", ticket("04", "claimed", ["python ok.py d => 0"]))
        code, data, run = self.gate()
        self.assertEqual(code, 0, run.stdout + run.stderr)
        self.assertEqual(data["verdict"], "통과")
        self.assertEqual(sorted(r["command"] for r in data["results"]), ["python ok.py a", "python ok.py b"])

    def test_wrong_exit_or_missing_text_fails(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 1", "python ok.py b => 0, NOPE"]))
        code, data, _ = self.gate()
        self.assertEqual(code, 1)
        self.assertEqual(data["verdict"], "실패")
        self.assertEqual([r["passed"] for r in data["results"]], [False, False])
        self.assertIn("OK b", data["results"][1]["output"])

    def test_select_tickets(self):
        self.write("01-a.md", ticket("01", "claimed", ["python ok.py a => 0"]))
        self.write("02-b.md", ticket("02", "merged", ["python ok.py b => 0"]))
        code, data, _ = self.gate("--tickets", "1")
        self.assertEqual(code, 0)
        self.assertEqual([r["command"] for r in data["results"]], ["python ok.py a"])

    def test_blocked_ticket_is_not_run(self):
        self.write("01-a.md", ticket("01", "ready-for-agent", ["python count.py => 0"], extra="\n## BLOCKED\n"))
        code, data, _ = self.gate("--tickets", "01")
        self.assertEqual(code, 2)
        self.assertEqual(data["verdict"], "BLOCKED")
        self.assertFalse((self.repo / "count.txt").exists())

    def test_same_command_runs_once(self):
        self.write("01-a.md", ticket("01", "merged", ["python count.py => 0, OK"]))
        self.write("02-b.md", ticket("02", "merged", ["python count.py => 0, OK"]))
        code, data, _ = self.gate()
        self.assertEqual(code, 0)
        self.assertEqual((self.repo / "count.txt").read_text(), "1")
        self.assertEqual(data["results"][0]["tickets"], ["01", "02"])

    def test_dangerous_command_is_refused(self):
        (self.repo / "keep.txt").write_text("x", encoding="utf-8")
        self.write("01-a.md", ticket("01", "merged", ["rm -rf keep.txt => 0", "git push origin main => 0",
                                                      "python ok.py a => 0"]))
        code, data, _ = self.gate()
        self.assertEqual(code, 2)
        self.assertEqual(data["verdict"], "BLOCKED")
        self.assertTrue((self.repo / "keep.txt").exists())
        refused = [r for r in data["results"] if r["refused"]]
        self.assertEqual(len(refused), 2)

    def test_smoke_runs_every_combination(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.spec(["python prog.py {--a} {--b 1} => 0"])
        code, data, _ = self.gate()
        self.assertEqual(code, 1)
        smoke = [r for r in data["results"] if r["kind"] == "smoke"]
        self.assertEqual(sorted(r["command"] for r in smoke),
                         sorted(["python prog.py", "python prog.py --a", "python prog.py --b 1",
                                 "python prog.py --a --b 1"]))
        failed = [r["command"] for r in smoke if not r["passed"]]
        self.assertEqual(failed, ["python prog.py --a --b 1"])

    def test_no_smoke_flag(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.spec(["python prog.py {--a} {--b 1} => 0"])
        code, data, _ = self.gate("--no-smoke")
        self.assertEqual(code, 0)
        self.assertEqual([r["kind"] for r in data["results"]], ["check"])

    def test_too_many_combinations_is_an_error(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.spec(["python prog.py " + " ".join(f"{{--o{i}}}" for i in range(7)) + " => 0"])
        code, _, run = self.gate()
        self.assertNotIn(code, (0,))
        self.assertIn("64", run.stdout + run.stderr)

    def test_timeout_fails(self):
        self.write("01-a.md", ticket("01", "merged", ["python slow.py => 0"]))
        code, data, _ = self.gate("--timeout", "1")
        self.assertEqual(code, 1)
        self.assertIn("시간", data["results"][0]["output"])

    def test_nothing_to_check_is_blocked(self):
        self.write("01-a.md", ticket("01", "merged", None))
        code, data, _ = self.gate()
        self.assertEqual(code, 2)
        self.assertEqual(data["verdict"], "BLOCKED")

    # 리뷰에서 나온 경우들
    def test_no_merged_ticket_is_blocked_even_if_smoke_passes(self):
        self.write("01-a.md", ticket("01", "claimed", ["python ok.py a => 0"]))
        self.spec(["python ok.py {--x} => 0"])
        code, data, _ = self.gate()
        self.assertEqual(code, 2)
        self.assertEqual(data["verdict"], "BLOCKED")

    def test_more_dangerous_shapes_are_refused(self):
        (self.repo / "keep.txt").write_text("x", encoding="utf-8")
        bad = ["git -C . push => 0", "git.exe push => 0", "powershell -c Remove-Item keep.txt => 0",
               "cmd /c del keep.txt => 0", 'bash -c "rm -rf keep.txt" => 0',
               "python -c \"import os; os.remove('keep.txt')\" => 0", "git checkout -- . => 0", "git rm keep.txt => 0",
               "gh pr merge 3 => 0", "curl --request POST http://x => 0", "curl -d a=1 http://x => 0",
               "find . -delete => 0", "C:/Windows/System32/cmd.exe /c del keep.txt => 0"]
        self.write("01-a.md", ticket("01", "merged", bad))
        code, data, _ = self.gate()
        self.assertEqual(code, 2)
        self.assertTrue((self.repo / "keep.txt").exists())
        not_refused = [r["command"] for r in data["results"] if not r["refused"]]
        self.assertEqual(not_refused, [])

    def test_safe_commands_still_run(self):
        self.write("01-a.md", ticket("01", "merged", ["git --version => 0", "gh --version => 0, gh",
                                                      "python ok.py --data x => 0"]))
        _, data, _ = self.gate()
        self.assertEqual([r["refused"] for r in data["results"]], [False, False, False])

    @unittest.skipUnless(sys.platform == "win32", "Windows 경로")
    def test_windows_backslash_path(self):
        (self.repo / "sub").mkdir()
        (self.repo / "sub" / "ok.py").write_text(OK_PY, encoding="utf-8")
        self.write("01-a.md", ticket("01", "merged", [f"python {self.repo}\\sub\\ok.py z => 0, OK z"]))
        code, data, run = self.gate()
        self.assertEqual(code, 0, run.stdout)

    @unittest.skipUnless(sys.platform == "win32", "Windows 인코딩")
    def test_non_utf8_output_is_decoded(self):
        (self.repo / "cp.py").write_text('import sys\nsys.stdout.buffer.write("전체 손익".encode("cp949"))\n',
                                         encoding="utf-8")
        self.write("01-a.md", ticket("01", "merged", ["python cp.py => 0, 전체 손익"]))
        code, data, run = self.gate()
        self.assertEqual(code, 0, run.stdout)

    def test_input_errors_are_blocked(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.assertEqual(self.gate("--tickets", "9")[0], 2)
        self.spec(["python ok.py"])
        self.assertEqual(self.gate()[0], 2)

    def test_tagged_smoke_skips_untagged_lines(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.spec(["python ok.py {--x} => 0", "@01 python ok.py --y => 0"])
        code, data, _ = self.gate("--tagged-smoke")
        self.assertEqual(code, 0)
        smoke = sorted(r["command"] for r in data["results"] if r["kind"] == "smoke")
        self.assertEqual(smoke, ["python ok.py --y"])
        self.assertIn("태그 없음", " ".join(data["smoke_skipped"]))

    def test_smoke_line_waits_for_its_tickets(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        self.write("02-b.md", ticket("02", "ready-for-agent", ["python ok.py b => 0"], extra="\n## BLOCKED\n"))
        self.spec(["@01 python ok.py {--x} => 0", "@01,02 python prog.py {--a} {--b 1} => 0"])
        code, data, _ = self.gate()
        self.assertEqual(code, 0)
        smoke = sorted(r["command"] for r in data["results"] if r["kind"] == "smoke")
        self.assertEqual(smoke, ["python ok.py", "python ok.py --x"])
        self.assertIn("@01,02", " ".join(data["smoke_skipped"]))

    # --base: 확인 방법이 기준 커밋과 같은지
    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=True,
                              encoding="utf-8").stdout.strip()

    def commit_all(self, message: str) -> str:
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def start_repo(self) -> str:
        self.git("init", "-q")
        self.write("01-a.md", ticket("01", "ready-for-agent", ["python ok.py a => 0, OK a"]))
        self.spec(["python ok.py {--x} => 0"])
        return self.commit_all("base")

    def test_base_passes_when_only_status_changed(self):
        base = self.start_repo()
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        self.commit_all("merged")
        code, data, run = self.gate("--base", base)
        self.assertEqual(code, 0, run.stdout + run.stderr)

    def test_base_blocks_weakened_check(self):
        base = self.start_repo()
        self.write("01-a.md", ticket("01", "merged", ["python ok.py => 0"]))
        code, data, _ = self.gate("--base", base)
        self.assertEqual(code, 2)
        self.assertIn("확인 방법", data["skipped"]["01"])
        self.assertEqual([r for r in data["results"] if r["kind"] == "check"], [])

    def test_base_blocks_changed_smoke(self):
        base = self.start_repo()
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        self.spec(["python ok.py => 0"])
        code, data, _ = self.gate("--base", base)
        self.assertEqual(code, 2)
        self.assertIn("smoke", " ".join(data["skipped"].values()))

    def test_base_blocks_ticket_missing_at_base(self):
        base = self.start_repo()
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        self.write("02-b.md", ticket("02", "merged", ["python ok.py b => 0"]))
        code, data, _ = self.gate("--base", base)
        self.assertEqual(code, 2)
        self.assertIn("02", data["skipped"])

    def test_base_blocks_ticket_deleted_since_base(self):
        self.start_repo()
        self.write("02-b.md", ticket("02", "merged", ["python ok.py b => 0"]))
        base = self.commit_all("02 추가")
        (self.feature / "issues" / "02-b.md").unlink()
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        code, data, _ = self.gate("--base", base)
        self.assertEqual(code, 2)
        self.assertIn("02", data["skipped"])

    def test_base_ignores_bom(self):
        self.git("init", "-q")
        self.write("01-a.md", ticket("01", "ready-for-agent", ["python ok.py a => 0, OK a"]))
        (self.feature / "spec.md").write_bytes("\ufeff```smoke\npython ok.py {--x} => 0\n```\n".encode("utf-8"))
        base = self.commit_all("base")
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0, OK a"]))
        code, data, run = self.gate("--base", base)
        self.assertEqual(code, 0, run.stdout + run.stderr)
        self.assertEqual(len([r for r in data["results"] if r["kind"] == "smoke"]), 2)

    def test_bad_base_is_blocked(self):
        self.start_repo()
        code, _, run = self.gate("--base", "없는커밋")
        self.assertEqual(code, 2)
        self.assertIn("없는커밋", run.stderr)

    def test_cwd_dot_reports_absolute_folder(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--cwd", ".", "--json"],
                             capture_output=True, text=True, encoding="utf-8", cwd=self.repo)
        data = json.loads(run.stdout)
        self.assertTrue(Path(data["cwd"]).is_absolute())
        self.assertEqual(Path(data["cwd"]).resolve(), self.repo.resolve())

    def test_text_report_shows_verdict(self):
        self.write("01-a.md", ticket("01", "merged", ["python ok.py a => 0"]))
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "--cwd", str(self.repo)],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0)
        self.assertIn("판정: 통과", run.stdout)
        self.assertIn("python ok.py a", run.stdout)


if __name__ == "__main__":
    unittest.main()
