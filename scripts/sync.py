"""vendor 원본 + manifest.json + overlays → skills/, agents/ 를 만든다.

skills/ 와 agents/ 는 이 스크립트의 결과물이다. 직접 고치지 말고 manifest.json, overlays/, src/ 를 고친 뒤 다시 돌린다.
사용: python -I -X utf8 scripts/sync.py
"""

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)
NAME_LINE = re.compile(r"^name:\s*.*$", re.M)


def find_skills(source: dict) -> dict[str, Path]:
    """원본에서 스킬 폴더를 찾는다. 이름(폴더 이름) → 폴더."""
    base = ROOT / source["root"]
    groups = source.get("groups")
    dirs = [base / g for g in groups] if groups else [base]
    found: dict[str, Path] = {}
    for d in dirs:
        for skill_md in sorted(d.glob("*/SKILL.md")):
            name = skill_md.parent.name
            if name in found:
                sys.exit(f"원본 안에서 이름이 겹침: {name} ({found[name]}, {skill_md.parent})")
            found[name] = skill_md.parent
    return found


def apply_rewrite(text: str, rewrite: dict) -> str:
    for old, new in rewrite.items():
        text = text.replace(old, new)
    return text


def rewrite_folder(folder: Path, rewrite: dict) -> None:
    """SKILL.md 말고 딸린 글 파일(playbooks/, references/ 등)에도 바꿔 쓰기를 한다."""
    for f in folder.rglob("*.md"):
        if f.name == "SKILL.md" and f.parent == folder:
            continue
        old = f.read_text(encoding="utf-8")
        new = apply_rewrite(old, rewrite)
        if new != old:
            f.write_text(new, encoding="utf-8", newline="\n")


def rewrite_skill(skill_md: Path, new_name: str, rewrite: dict, overlay: str | None) -> None:
    text = skill_md.read_text(encoding="utf-8")
    m = FRONTMATTER.match(text)
    if not m:
        sys.exit(f"머리말(---) 없음: {skill_md}")
    head, body = m.group(1), text[m.end():]
    head = NAME_LINE.sub(f"name: {new_name}", head, count=1) if NAME_LINE.search(head) else f"name: {new_name}\n{head}"
    head, body = apply_rewrite(head, rewrite), apply_rewrite(body, rewrite)
    if overlay:
        body = overlay.rstrip() + "\n\n" + body
    skill_md.write_text(f"---\n{head}\n---\n{body}", encoding="utf-8", newline="\n")


def load_overlays(table: dict) -> dict[str, str]:
    """덧붙임 표: 이름 → 파일 하나 또는 여러 개. 여러 개면 적힌 순서대로 위에서부터 붙는다."""
    loaded: dict[str, str] = {}
    for name, value in table.items():
        paths = [value] if isinstance(value, str) else value
        if not isinstance(paths, list) or not paths:
            sys.exit(f"덧붙임 값이 비었거나 모양이 틀림: {name}")
        if len(set(paths)) != len(paths):
            sys.exit(f"같은 덧붙임 파일을 두 번 적음: {name}")
        parts = []
        for p in paths:
            if not (ROOT / p).is_file():
                sys.exit(f"덧붙임 파일이 없음: {p} ({name})")
            text = (ROOT / p).read_text(encoding="utf-8").strip()
            if not text:
                sys.exit(f"덧붙임 파일이 비었음: {p}")
            if re.search(r"(?<![a-z])pstack:", text):
                sys.exit(f"덧붙임에 pstack: 이 들어 있음(pmstack: 으로 쓴다): {p}")
            parts.append(text)
        loaded[name] = "\n\n".join(parts)
    return loaded


def prepend_after_frontmatter(path: Path, overlay: str) -> None:
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER.match(text)
    if not m:
        sys.exit(f"머리말(---) 없음: {path}")
    path.write_text(text[:m.end()] + overlay + "\n\n" + text[m.end():], encoding="utf-8", newline="\n")


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))

    # ── 결과물을 지우기 전에 할 수 있는 검사는 모두 여기서 한다(실패해도 skills/가 그대로 남게) ──
    found = {src_name: find_skills(source) for src_name, source in manifest["sources"].items()}
    for src_name, source in manifest["sources"].items():
        for missing in set(source["exclude"]) | set(source["rename"]):
            if missing not in found[src_name]:
                sys.exit(f"{src_name}: manifest에 적힌 스킬이 원본에 없음: {missing}")

    overlays = load_overlays(manifest["overlays"])
    agent_overlays = load_overlays(manifest.get("agent_overlays", {}))
    handwritten = {Path(rel).name for rel in manifest["handwritten"]}
    targets = {
        source["rename"].get(n, n)
        for src_name, source in manifest["sources"].items()
        for n in found[src_name]
        if n not in source["exclude"]
    }
    if set(overlays) & handwritten:
        sys.exit("직접 쓴 스킬에는 덧붙임을 달 수 없음(src/ 파일을 직접 고친다): " + ", ".join(sorted(set(overlays) & handwritten)))
    if missing_targets := sorted(set(overlays) - targets):
        sys.exit(
            "덧붙임을 붙일 스킬이 결과물에 없음: " + ", ".join(missing_targets)
            + "\n원본(vendor)에서 스킬 이름이 바뀌었거나 빠졌는지 보고, manifest.json의 overlays 이름을 새 이름으로 고친다."
        )
    if missing_agents := sorted(a for a in agent_overlays if not (ROOT / manifest["agents"] / f"{a}.md").exists()):
        sys.exit("덧붙임을 붙일 에이전트가 원본에 없음: " + ", ".join(missing_agents))

    out = ROOT / "skills"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    made: dict[str, str] = {}
    renamed: dict[str, str] = {}

    for src_name, source in manifest["sources"].items():
        skills = found[src_name]
        for name, folder in skills.items():
            if name in source["exclude"]:
                continue
            new = source["rename"].get(name, name)
            if new in made:
                sys.exit(f"이름 충돌: {new} ({made[new]} 와 {src_name})")
            shutil.copytree(folder, out / new)
            rewrite_skill(out / new / "SKILL.md", new, source.get("rewrite", {}), overlays.get(new))
            rewrite_folder(out / new, source.get("rewrite", {}))
            made[new] = src_name
            if new != name:
                renamed[name] = new

    for rel in manifest["handwritten"]:
        folder = ROOT / rel
        name = folder.name
        if name in made:
            sys.exit(f"직접 쓴 스킬 이름이 겹침: {name}")
        shutil.copytree(folder, out / name)
        made[name] = "직접 씀"

    refs = out / "guide" / "references"
    refs.mkdir(parents=True, exist_ok=True)
    for dst, ref in manifest["guide_references"].items():
        text = (ROOT / ref["path"]).read_text(encoding="utf-8")
        text = apply_rewrite(text, manifest["sources"][ref["source"]].get("rewrite", {}))
        (refs / dst).write_text(text, encoding="utf-8", newline="\n")

    agents = ROOT / "agents"
    if agents.exists():
        shutil.rmtree(agents)
    shutil.copytree(ROOT / manifest["agents"], agents)
    for a in agents.glob("*.md"):
        a.write_text(apply_rewrite(a.read_text(encoding="utf-8"), manifest["sources"]["pstack"]["rewrite"]), encoding="utf-8", newline="\n")
    for name, text in agent_overlays.items():
        prepend_after_frontmatter(agents / f"{name}.md", text)

    # 점검: 모든 스킬 머리말의 name이 폴더 이름과 같은지, description이 있는지
    for skill_md in sorted(out.glob("*/SKILL.md")):
        head = FRONTMATTER.match(skill_md.read_text(encoding="utf-8"))
        name = re.search(r"^name:\s*(.+)$", head.group(1), re.M) if head else None
        if not head or not name or name.group(1).strip() != skill_md.parent.name:
            sys.exit(f"머리말 name이 폴더와 다름: {skill_md}")
        if not re.search(r"^description:", head.group(1), re.M):
            sys.exit(f"description 없음: {skill_md}")

    # 덧붙임이 실제로 결과물에 들어갔는지 검사한다(관문 한 줄이 빠지면 관문이 안 열린다)
    for name, text in overlays.items():
        if text not in (out / name / "SKILL.md").read_text(encoding="utf-8"):
            sys.exit(f"덧붙임이 결과물에 안 들어감: {name}")
    for name, text in agent_overlays.items():
        if text not in (agents / f"{name}.md").read_text(encoding="utf-8"):
            sys.exit(f"덧붙임이 에이전트에 안 들어감: {name}")

    # pstack 원본 이름(pstack:)이 결과물에 남았는지 검사한다
    left = [str(f.relative_to(ROOT)) for f in list(out.rglob("*.md")) + list(agents.glob("*.md")) if re.search(r"(?<![a-z])pstack:", f.read_text(encoding="utf-8"))]
    if left:
        sys.exit("pstack: 이 남은 파일: " + ", ".join(left[:10]))

    # 이름을 바꾼 스킬을 옛 이름으로 부르는 곳이 남았는지 알려 준다(고치지는 않음)
    for old, new in renamed.items():
        hits = [p.parent.name for p in out.glob("*/SKILL.md") if p.parent.name != new and re.search(rf"[/`]{re.escape(old)}\b", p.read_text(encoding="utf-8"))]
        if hits:
            print(f"참고: 옛 이름 '{old}'(→ '{new}')을 부르는 스킬: {', '.join(sorted(set(hits)))}")

    count: dict[str, int] = {}
    for v in made.values():
        count[v] = count.get(v, 0) + 1
    print("만든 스킬:", len(made), count)
    print("이름 바꿈:", renamed)
    print("에이전트:", sorted(a.name for a in agents.glob("*.md")))


if __name__ == "__main__":
    main()
