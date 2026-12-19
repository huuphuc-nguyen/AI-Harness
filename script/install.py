"""Install AI-Harness templates into a project with Python 3.11+."""

import argparse
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ("website", "game-dev", "shared")


def claude_agent(agent):
    name = agent["name"].replace("_", "-")
    description = json.dumps(agent["description"], ensure_ascii=False)
    instructions = agent["developer_instructions"].strip()
    return f"---\nname: {name}\ndescription: {description}\n---\n\n{instructions}\n"


def collect(domains, claude):
    skills = set()
    agents = []
    for domain in domains:
        skills.update((ROOT / domain / "skills").glob("*/SKILL.md"))
        agents.extend((ROOT / domain / "agents").glob("*.toml"))
    if "website" in domains:
        skills.add(ROOT / "shared/skills/writing-guidelines/SKILL.md")

    files = {}
    names = set()

    def add(path, data, mode=0o644):
        if path in files:
            raise SystemExit(f"Duplicate destination: {path}")
        files[path] = (data, mode)

    agent_dir = Path(".claude/agents" if claude else ".codex/agents")
    skill_dir = Path(".claude/skills" if claude else ".agents/skills")
    for source in sorted(agents):
        agent = tomllib.loads(source.read_text())
        name = agent["name"].replace("_", "-") if claude else agent["name"]
        if name in names:
            raise SystemExit(f"Duplicate agent: {name}")
        names.add(name)
        if claude:
            add(agent_dir / source.with_suffix(".md").name, claude_agent(agent).encode())
        else:
            add(agent_dir / source.name, source.read_bytes())

    for entry in sorted(skills):
        folder = entry.parent
        for source in folder.rglob("*"):
            if not source.is_file():
                continue
            data = source.read_bytes()
            if claude and folder.name == "website-builder" and source.suffix == ".md":
                for agent in names:
                    original = agent.replace("-", "_")
                    data = data.replace(f"`{original}`".encode(), f"`{agent}`".encode())
            add(skill_dir / folder.name / source.relative_to(folder), data, source.stat().st_mode & 0o777)
    return files


def website_trigger():
    instructions = (ROOT / "global/AGENTS.md").read_text()
    heading = "## Website Development"
    section = instructions.split(heading, 1)[1].split("\n## ", 1)[0]
    return heading + section.rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domains", nargs="+", choices=(*DOMAINS, "all"))
    parser.add_argument("--target", type=Path, default=Path.cwd(), help="Existing project directory")
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ("codex", "claude", "both"):
        modes.add_argument("--" + mode, action="store_true")
    args = parser.parse_args()
    target = args.target.resolve()
    if not target.is_dir() or target.is_relative_to(ROOT):
        parser.error("Choose an existing project outside AI-Harness with --target.")

    domains = set(DOMAINS if "all" in args.domains else args.domains)
    pending = {}
    for claude in ([False, True] if args.both else [args.claude]):
        files = collect(domains, claude)
        instructions = Path("CLAUDE.md" if claude else "AGENTS.md")
        if "website" in domains:
            files[instructions] = (website_trigger().encode(), 0o644)

        for relative, (data, mode) in files.items():
            path = target / relative
            for part in reversed(relative.parents):
                parent = target / part
                if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                    parser.error(f"Invalid destination directory: {parent}")
            if path.is_symlink() or (path.exists() and not path.is_file()):
                parser.error(f"Invalid destination file: {path}")
            if path.exists():
                current = path.read_bytes()
                if current == data or (relative == instructions and data.rstrip() in current):
                    continue
                if relative != instructions or b"## Website Development" in current:
                    parser.error(f"Existing file differs: {path}")
                data = b"\n\n" + data
            pending[path] = (data, mode, path.exists())

    for path, (data, mode, append) in pending.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab" if append else "xb") as output:
            output.write(data)
        if not append:
            path.chmod(mode)
    print(f"Updated {len(pending)} files in {target}")


if __name__ == "__main__":
    main()
