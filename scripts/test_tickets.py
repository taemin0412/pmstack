"""tickets.py 시험. 사용: python -I -X utf8 scripts/test_tickets.py"""

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "tickets.py"
HUMAN = "\n\n```human\n실제 계좌로 1주 주문 => 체결 번호\n```\n"


def ticket(num: str, title: str, blocked: str = "None (can start immediately)", status: str = "ready-for-agent",
           files: str | None = "pnl.py", checks: list[str] | None = None, extra: str = "") -> str:
    lines = [f"# {num}: {title}", "", "**What to build:** 무언가.", "", f"**Blocked by:** {blocked}", "",
             f"**Status:** {status}", ""]
    if files is not None:
        lines += [f"**고칠 파일:** {files}", ""]
    lines += ["**확인 방법:** 아래 명령.", ""]
    if checks is not None:
        lines += ["```check", *checks, "```", ""]
    lines += ["- [ ] 기준 1", extra]
    return "\n".join(lines)


class Tickets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.feature = Path(self.tmp.name) / "feat"
        (self.feature / "issues").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.feature / "issues" / name
        path.write_text(text, encoding="utf-8")
        return path

    def run_tool(self, *args: str, folder: Path | None = None, cwd: Path | None = None):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(folder or self.feature), *args], cwd=cwd,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")  # 사람 콘솔에서 돌려도 입력을 기다리지 않게

    def json_of(self, *args: str):
        run = self.run_tool(*args, "--json")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return json.loads(run.stdout)

    # 사람 단계(```human)
    def test_irreversible_needs_human_block(self):
        self.write("01-a.md", ticket("01", "가", checks=["python x.py => 0"], extra="\n**되돌릴 수 없는 일:** 있음: 실제 주문\n"))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1)
        self.assertIn("```human", run.stdout)
        self.write("01-a.md", ticket("01", "가", checks=["python x.py => 0"],
                                     extra="\n**되돌릴 수 없는 일:** 있음: 실제 주문" + HUMAN))
        self.assertEqual(self.run_tool("check").returncode, 0)

    def test_human_done_records_and_is_read_back(self):
        path = self.write("01-a.md", ticket("01", "가", checks=["python x.py => 0"], extra=HUMAN))
        early = self.run_tool("human-done", "01", "1", "--evidence", "x", "--from-chat", "했어")
        self.assertNotEqual(early.returncode, 0)  # 합쳐지기 전에는 기록 안 함
        self.assertIn("합쳐지지 않았", early.stderr)
        path = self.write("01-a.md", ticket("01", "가", status="merged", checks=["python x.py => 0"], extra=HUMAN))
        self.assertEqual(self.json_of("list")["tickets"][0]["humans_done"], {})
        piped = self.run_tool("human-done", "01", "1", "--evidence", "체결 123")  # 입력 없는 곳(서브에이전트)에서는 거부
        self.assertNotEqual(piped.returncode, 0)
        self.assertNotIn("사람이 한 일", path.read_text(encoding="utf-8"))
        nul = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(self.feature), "human-done", "01", "1",
                              "--evidence", "x"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(nul.returncode, 0)  # Windows는 NUL도 isatty가 참: 콘솔인지 따로 보고 거부(오류 화면 아님)
        self.assertIn("터미널에서 직접", nul.stderr)
        self.assertNotIn("Traceback", nul.stderr)
        run = self.run_tool("human-done", "01", "1", "--evidence", "체결 123", "--from-chat", "주문 넣었어")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 사람이 한 일", text)
        self.assertIn('채팅으로 확인: "주문 넣었어"', text)
        self.assertTrue(self.json_of("list")["tickets"][0]["humans_done"]["1"].startswith("체결 123 (채팅으로 확인"))
        self.assertNotEqual(self.run_tool("human-done", "01", "1", "--evidence", "x", "--from-chat", "y").returncode, 0)  # 두 번 안 됨
        self.assertNotEqual(self.run_tool("human-done", "01", "2", "--evidence", "x", "--from-chat", "y").returncode, 0)  # 없는 번호
        # 항목 글을 바꾸면 옛 기록은 지금 항목을 덮지 않는다
        path.write_text(text.replace("실제 계좌로 1주 주문", "실제 계좌로 2주 주문", 1), encoding="utf-8")
        self.assertEqual(self.json_of("list")["tickets"][0]["humans_done"], {})

    def test_human_done_refused_in_linked_worktree(self):
        repo = Path(self.tmp.name) / "repo"
        feature = repo / "feat"
        (feature / "issues").mkdir(parents=True)
        (feature / "issues" / "01-a.md").write_text(ticket("01", "가", status="merged", checks=["python x.py => 0"], extra=HUMAN),
                                                     encoding="utf-8")
        git = lambda *a, cwd=repo: subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                                   capture_output=True, text=True, check=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-qm", "준비")
        wt = Path(self.tmp.name) / "wt"
        git("worktree", "add", "-q", "-b", "w", str(wt))
        run = self.run_tool("human-done", "01", "1", "--evidence", "x", "--from-chat", "했어", folder=wt / "feat")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("worktree", run.stderr)
        inside = self.run_tool("human-done", "01", "1", "--evidence", "x", "--from-chat", "했어", folder=feature, cwd=wt)
        self.assertNotEqual(inside.returncode, 0)  # worktree 안에서 통합 브랜치 폴더 경로를 넘겨도 거부
        self.assertIn("worktree", inside.stderr)
        ok = self.run_tool("human-done", "01", "1", "--evidence", "x", "--from-chat", "했어", folder=feature)
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_human_record_with_dash_in_item_and_fenced_lines(self):
        block = "\n\n```human\n주문 — 실계좌로 1주 => 체결 번호\n```\n"
        self.write("01-a.md", ticket("01", "가", status="merged", checks=["python x.py => 0"], extra=block
                                     + "\n## 사람이 한 일\n\n```\n- [1] 주문 — 실계좌로 1주 — 가짜(코드 블록 안)\n```\n"))
        self.assertEqual(self.json_of("list")["tickets"][0]["humans_done"], {})
        self.write("01-a.md", ticket("01", "가", status="merged", checks=["python x.py => 0"], extra=block
                                     + "\n## 사람이 한 일\n\n- [1] 주문 — 실계좌로 1주 — 체결 9 (터미널에서 확인)\n"))
        self.assertEqual(self.json_of("list")["tickets"][0]["humans_done"], {"1": "체결 9 (터미널에서 확인)"})

    def test_irreversible_without_human_only_warns_once_started(self):
        self.write("01-a.md", ticket("01", "가", status="claimed", checks=["python x.py => 0"],
                                     extra="\n**되돌릴 수 없는 일:** 있음: 실제 주문\n"))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertIn("경고", run.stdout)

    # 읽기
    def test_list_reads_fields(self):
        self.write("01-a.md", ticket("01", "가", files="`pnl.py`, examples/x.txt",
                                     checks=["python check_sample.py => 0, OK", "python x.py --a b => 1"]))
        self.write("02-b.md", ticket("02", "나", blocked="01 (가, 2건)"))
        data = self.json_of("list")
        a, b = data["tickets"]
        self.assertEqual((a["id"], a["title"], a["status"]), ("01", "가", "ready-for-agent"))
        self.assertEqual(a["files"], ["pnl.py", "examples/x.txt"])
        self.assertEqual(a["checks"], [{"command": "python check_sample.py", "exit": 0, "expect": "OK"},
                                       {"command": "python x.py --a b", "exit": 1, "expect": None}])
        self.assertEqual(b["blocked_by"], ["01"])  # 괄호 안 숫자(2건)는 번호가 아니다

    def test_issues_folder_also_accepted(self):
        self.write("01-a.md", ticket("01", "가"))
        data = json.loads(self.run_tool("list", "--json", folder=self.feature / "issues").stdout)
        self.assertEqual([t["id"] for t in data["tickets"]], ["01"])

    def test_blocked_section_overrides_status(self):
        self.write("01-a.md", ticket("01", "가", extra="\n## BLOCKED\n\n- 이유: 충돌\n"))
        self.assertEqual(self.json_of("list")["tickets"][0]["status"], "blocked")

    # frontier
    def test_frontier_waits_for_done_blockers(self):
        self.write("01-a.md", ticket("01", "가", status="done"))
        self.write("02-b.md", ticket("02", "나", blocked="01"))
        self.write("03-c.md", ticket("03", "다", blocked="02"))
        self.write("04-d.md", ticket("04", "라", status="claimed"))
        data = self.json_of("frontier")
        self.assertEqual(data["frontier"], ["02"])
        self.assertEqual(data["claimed"], ["04"])
        self.assertEqual(data["waiting"], {"03": ["02"]})

    def test_frontier_reports_tickets_stuck_behind_blocked(self):
        self.write("01-a.md", ticket("01", "가", extra="\n## BLOCKED\n"))
        self.write("02-b.md", ticket("02", "나", blocked="01"))
        self.write("03-c.md", ticket("03", "다", blocked="02"))
        data = self.json_of("frontier")
        self.assertEqual(data["frontier"], [])
        self.assertEqual(data["blocked"], ["01"])
        self.assertEqual(data["stuck"], {"02": "01", "03": "01"})
        self.assertEqual(data["waiting"], {})

    # 겹침
    def test_overlap_between_runnable_tickets(self):
        self.write("01-a.md", ticket("01", "가", files="pnl.py"))
        self.write("02-b.md", ticket("02", "나", files="pnl.py, README.md"))
        self.write("03-c.md", ticket("03", "다", files="other.py"))
        self.write("04-d.md", ticket("04", "라", files=None))
        self.write("05-e.md", ticket("05", "마", files="pnl.py", status="done"))
        data = self.json_of("overlap")
        self.assertEqual(data["overlaps"], [{"tickets": ["01", "02"], "files": ["pnl.py"]}])
        self.assertEqual(data["unknown_files"], ["04"])

    def test_overlap_path_spelling_does_not_hide_overlap(self):
        self.write("01-a.md", ticket("01", "가", files="./src/pnl.py"))
        self.write("02-b.md", ticket("02", "나", files="src\\pnl.py"))
        self.assertEqual(self.json_of("overlap")["overlaps"], [{"tickets": ["01", "02"], "files": ["src/pnl.py"]}])

    # 상태 바꾸기
    def test_set_status_rewrites_only_status_line(self):
        path = self.write("01-a.md", ticket("01", "가"))
        before = path.read_text(encoding="utf-8")
        run = self.run_tool("set-status", "01", "claimed")
        self.assertEqual(run.returncode, 0, run.stderr)
        after = path.read_text(encoding="utf-8")
        self.assertEqual(after, before.replace("**Status:** ready-for-agent", "**Status:** claimed"))
        self.assertEqual(self.run_tool("set-status", "01", "claimed").returncode, 0)  # 두 번 해도 같다
        self.assertEqual(path.read_text(encoding="utf-8"), after)

    def test_set_status_keeps_crlf(self):
        path = self.feature / "issues" / "01-a.md"
        path.write_bytes(ticket("01", "가").replace("\n", "\r\n").encode("utf-8"))
        self.run_tool("set-status", "01", "done")
        raw = path.read_bytes()
        self.assertIn(b"**Status:** done\r\n", raw)
        self.assertNotIn(b"\r\r", raw)

    def test_set_status_rejects_unknown_status_and_id(self):
        self.write("01-a.md", ticket("01", "가"))
        bad = self.run_tool("set-status", "01", "finished")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("finished", bad.stderr)
        self.assertNotEqual(self.run_tool("set-status", "09", "done").returncode, 0)

    def test_set_status_refuses_to_close_blocked_ticket(self):
        path = self.write("01-a.md", ticket("01", "가", extra="\n## BLOCKED\n"))
        before = path.read_text(encoding="utf-8")
        run = self.run_tool("set-status", "01", "done")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("BLOCKED", run.stderr)
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    # 리뷰에서 나온 경우들
    def test_merged_and_resolved_unblock_next_ticket(self):
        self.write("01-a.md", ticket("01", "가", status="merged"))
        self.write("02-b.md", ticket("02", "나", status="resolved"))
        self.write("03-c.md", ticket("03", "다", blocked="01, 02"))
        self.assertEqual(self.json_of("frontier")["frontier"], ["03"])

    def test_unknown_status_is_reported_not_hidden(self):
        self.write("01-a.md", ticket("01", "가", status="needs-triage"))
        self.assertEqual(self.json_of("frontier")["other"], {"01": "needs-triage"})

    def test_blocked_by_title_is_an_error(self):
        self.write("01-a.md", ticket("01", "가"))
        self.write("02-b.md", ticket("02", "나", blocked="수수료 티켓"))
        self.write("03-c.md", ticket("03", "다", blocked="01 v2 수수료"))
        data = self.json_of("frontier")
        self.assertNotIn("02", data["frontier"])
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1)
        self.assertIn("02", run.stdout)
        self.assertEqual(json.loads(self.run_tool("list", "--json").stdout)["tickets"][2]["blocked_by"], ["01"])

    def test_plain_field_lines_are_read(self):
        text = ticket("01", "가").replace("**Status:** ready-for-agent", "Status: claimed") \
                                .replace("**Blocked by:** None (can start immediately)", "Blocked by: None")
        path = self.write("01-a.md", text)
        self.assertEqual(self.json_of("list")["tickets"][0]["status"], "claimed")
        self.run_tool("set-status", "01", "done")
        self.assertIn("Status: done", path.read_text(encoding="utf-8"))

    def test_fields_inside_code_blocks_are_ignored(self):
        fake = "\n```markdown\n**Status:** done\n## BLOCKED\n```\n"
        text = ticket("01", "가").replace("**What to build:** 무언가.", "**What to build:** 무언가." + fake)
        path = self.write("01-a.md", text)
        t = self.json_of("list")["tickets"][0]
        self.assertEqual(t["status"], "ready-for-agent")
        self.run_tool("set-status", "01", "claimed")
        after = path.read_text(encoding="utf-8")
        self.assertIn("```markdown\n**Status:** done\n", after)
        self.assertIn("**Status:** claimed", after)

    def test_all_check_blocks_are_read(self):
        text = ticket("01", "가", checks=["python a.py => 0"], extra="\n```check\npython b.py\n```\n")
        self.write("01-a.md", text)
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1)
        self.assertIn("python b.py", run.stdout)

    def test_blocked_heading_with_note(self):
        self.write("01-a.md", ticket("01", "가", extra="\n## BLOCKED (사람 확인 필요)\n"))
        self.assertEqual(self.json_of("list")["tickets"][0]["status"], "blocked")
        self.assertNotEqual(self.run_tool("set-status", "01", "done").returncode, 0)

    def test_three_digit_ids(self):
        self.write("99-a.md", ticket("99", "가", status="done"))
        self.write("100-b.md", ticket("100", "나", blocked="99"))
        data = self.json_of("frontier")
        self.assertEqual(data["frontier"], ["100"])

    # 검사
    def test_check_finds_graph_errors(self):
        self.write("01-a.md", ticket("01", "가", blocked="02"))
        self.write("02-b.md", ticket("02", "나", blocked="01"))
        self.write("03-c.md", ticket("03", "다", blocked="07"))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1)
        self.assertIn("순환", run.stdout)
        self.assertIn("07", run.stdout)

    def test_check_warns_on_old_format_but_passes(self):
        self.write("01-a.md", ticket("01", "가", files=None, checks=None))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertIn("고칠 파일", run.stdout)
        self.assertIn("check", run.stdout)

    def test_check_rejects_bad_check_line(self):
        self.write("01-a.md", ticket("01", "가", checks=["python x.py"]))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1)
        self.assertIn("=>", run.stdout)

    def test_check_rejects_dangerous_check_command(self):
        self.write("01-a.md", ticket("01", "가", checks=["git push origin main => 0", "python ok.py => 0"]))
        self.write("02-b.md", ticket("02", "나", status="done", checks=["rm -rf build => 0"]))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertIn("01", run.stdout)
        self.assertIn("git push", run.stdout)
        self.assertNotIn("02(", run.stdout)  # 이미 닫힌 티켓은 다시 돌지 않으니 따지지 않는다

    def test_check_rejects_dangerous_smoke_command(self):
        self.write("01-a.md", ticket("01", "가", checks=["python ok.py => 0"]))
        (self.feature / "spec.md").write_text("```smoke\n@01 git push origin main => 0\npython ok.py {--x} => 0\n```\n",
                                              encoding="utf-8")
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertIn("smoke", run.stdout)
        self.assertIn("git push", run.stdout)

    def test_missing_folder_is_an_error(self):
        run = self.run_tool("list", folder=Path(self.tmp.name) / "없음")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("없", run.stderr)


    # 검수 항목(```review)
    def test_review_block_is_read_and_counts_as_a_check(self):
        self.write("01-a.md", ticket("01", "문서", extra="\n```review\n모든 숫자 옆에  출처가 있다 => 줄 인용\n# 주석\n```\n"))
        t = self.json_of("list")["tickets"][0]
        self.assertEqual(t["reviews"], [{"item": "모든 숫자 옆에 출처가 있다", "evidence": "줄 인용"}])
        self.assertIsNone(t["checks"])
        self.assertNotIn("블록이 없어요", self.run_tool("check").stdout)
        self.assertIn("검수 1개", self.run_tool("list").stdout)

    def test_review_ticket_needs_files(self):
        self.write("01-a.md", ticket("01", "문서", files="모름", extra="\n```review\n출처가 있다 => 줄 인용\n```\n"))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertIn("고칠 파일을 적어야", run.stdout)

    def test_bad_review_line_is_an_error(self):
        self.write("01-a.md", ticket("01", "문서", extra="\n```review\n증거 모양이 없는 항목\n```\n"))
        run = self.run_tool("check")
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertIn("review 줄 모양", run.stdout)

    def test_no_check_and_no_review_warns(self):
        self.write("01-a.md", ticket("01", "x"))
        self.assertIn("```check·```review 블록이 없어요", self.run_tool("check").stdout)


if __name__ == "__main__":
    unittest.main()
