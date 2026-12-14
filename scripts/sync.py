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


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    out = ROOT / "skills"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()

    overlays = {k: (ROOT / v).read_text(encoding="utf-8") for k, v in manifest["overlays"].items()}
    made: dict[str, str] = {}
    renamed: dict[str, str] = {}

    for src_name, source in manifest["sources"].items():
        skills = find_skills(source)
        for missing in set(source["exclude"]) | set(source["rename"]):
            if missing not in skills:
                sys.exit(f"{src_name}: manifest에 적힌 스킬이 원본에 없음: {missing}")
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

    # 점검: 모든 스킬 머리말의 name이 폴더 이름과 같은지, description이 있는지
    for skill_md in sorted(out.glob("*/SKILL.md")):
        head = FRONTMATTER.match(skill_md.read_text(encoding="utf-8"))
        name = re.search(r"^name:\s*(.+)$", head.group(1), re.M) if head else None
        if not head or not name or name.group(1).strip() != skill_md.parent.name:
            sys.exit(f"머리말 name이 폴더와 다름: {skill_md}")
        if not re.search(r"^description:", head.group(1), re.M):
            sys.exit(f"description 없음: {skill_md}")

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
