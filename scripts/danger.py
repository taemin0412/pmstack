"""위험 명령 검사: 관문이 셸 없이 돌릴 명령 중 되돌릴 수 없거나 밖으로 내보내는 모양을 찾는다.

gate.py(돌리기 전)와 tickets.py check(티켓 단계)가 함께 쓴다.
"""

import os
import re
import shlex
from pathlib import Path

# 안전장치: 완벽하지 않다. 1차 방어는 티켓 단계의 위험 명령 대조이고, 이것은 흔한 모양만 막는 안전띠다.
DANGER_PROGRAMS = {"rm", "del", "erase", "rd", "rmdir", "mv", "move", "cp", "copy", "remove-item", "clear-content",
                   "set-content", "out-file", "shutdown", "format", "cmd", "shred", "truncate", "dd"}
SHELLS = {"bash", "sh", "zsh", "dash", "fish", "powershell", "pwsh"}
INLINE_FLAGS = {"-c", "/c", "/k", "-command", "-encodedcommand", "-e", "-r", "--eval", "-ec"}
INTERPRETERS = {"python", "python3", "py", "node", "ruby", "perl", "php", "deno"}
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
GIT_DANGER = {"push", "clean", "rm", "filter-branch", "filter-repo", "update-ref", "gc", "prune", "reflog"}
GH_SAFE = {"view", "list", "status", "diff", "checks", "--version", "version", "help", "--help"}
CURL_SEND = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--json", "-F", "--form", "-T",
             "--upload-file"}
DANGER_PATTERNS = [
    r"\b(npm|yarn|pnpm|cargo)\s+publish\b", r"\btwine\s+upload\b", r"\bdocker\s+(push|rm|rmi|prune|system)\b",
    r"\bkubectl\s+(delete|apply)\b", r"\bterraform\s+(destroy|apply)\b", r"\bsed\s+-i", r"\b(DROP|TRUNCATE)\s+TABLE\b",
    r"\bDELETE\s+FROM\b",
]


def split_command(command: str) -> list[str]:
    """명령을 낱말로 나눈다. Windows에서는 역슬래시 경로를 지킨다."""
    if os.name != "nt":
        return shlex.split(command)
    words = shlex.split(command, posix=False)
    return [w[1:-1] if len(w) >= 2 and w[0] == w[-1] and w[0] in "\"'" else w for w in words]


def program_name(word: str) -> str:
    name = Path(word.replace("\\", "/")).name.lower()
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        name = name.removesuffix(ext)
    return name


def git_danger(args: list[str]) -> str | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_OPTS_WITH_VALUE else 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1:]
    if sub in GIT_DANGER:
        return f"git {sub}"
    if sub == "reset" and "--hard" in rest:
        return "git reset --hard"
    if sub in ("checkout", "restore") and ("." in rest or "--" in rest):
        return f"git {sub}로 고친 내용을 버릴 수 있어요"
    if sub == "branch" and any(a in ("-D", "-d", "--delete") for a in rest):
        return "git branch 지우기"
    if sub == "stash" and any(a in ("drop", "clear") for a in rest):
        return "git stash 지우기"
    if sub == "tag" and "-d" in rest:
        return "git tag 지우기"
    return None


def inline_code(args: list[str]) -> bool:
    """프로그램 파일(첫 옵션 아닌 낱말) 앞에 -c/-e 같은 인라인 코드 옵션이 있나."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in INLINE_FLAGS or (args[i][:2] in ("-c", "-e") and len(args[i]) > 2 and args[i][1] in "ce"):
            return True
        i += 2 if args[i] in ("-x", "-w", "-o") else 1
    return False


def danger_reason(command: str) -> str | None:
    try:
        words = split_command(command)
    except ValueError:
        return "따옴표가 닫히지 않았어요"
    if not words:
        return "빈 명령이에요"
    prog, args = program_name(words[0]), words[1:]
    lowered = [a.lower() for a in args]
    if prog in DANGER_PROGRAMS:
        return f"'{words[0]}'는 파일을 지우거나 덮어쓰거나 다른 명령을 돌릴 수 있어요"
    if prog in ("powershell", "pwsh") and "-file" not in lowered:
        return "PowerShell 글 명령은 돌리지 않아요(-File 스크립트로 적어요)"
    if (prog in SHELLS or prog in INTERPRETERS) and inline_code(lowered):
        return "셸·인터프리터에 넣은 인라인 코드(-c/-e)는 돌리지 않아요(스크립트 파일로 적어요)"
    if prog == "git":
        reason = git_danger(args)
        if reason:
            return reason
    if prog == "gh" and not any(a in GH_SAFE for a in lowered[:2]):
        return "gh는 조회(view, list, status, diff, checks)만 돌려요"
    if prog == "curl":
        for i, a in enumerate(args):
            method = args[i + 1].upper() if a in ("-X", "--request") and i + 1 < len(args) else \
                (a[2:].upper() if a.startswith("-X") and len(a) > 2 else None)
            if a in CURL_SEND or a.startswith("--data") or (method and method not in ("GET", "HEAD")):
                return "curl로 밖에 보내는 명령이에요"
    if prog == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok") for a in lowered):
        return "find로 지우거나 다른 명령을 돌릴 수 있어요"
    for pattern in DANGER_PATTERNS:
        if re.search(pattern, command, re.I):
            return "되돌릴 수 없거나 밖으로 내보내는 명령 모양이에요"
    return None
