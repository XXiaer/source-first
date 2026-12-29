"""Preview or create a project-only command hook. Never merge or overwrite settings."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
TARGETS = {
    "codex": ".codex/hooks.json",
    "claude-code": ".claude/settings.local.json",
    "cursor": ".cursor/hooks.json",
    "antigravity": ".agents/hooks.json",
    "github-copilot": ".github/hooks/source-first.json",
    "opencode": ".opencode/plugins/source-first/index.ts",
    "opencode-v1": ".opencode/plugins/source-first.ts",
}


def render(name, project, followup, used_repairs):
    if followup and name not in ("codex", "claude-code", "cursor"):
        raise ValueError("This adapter cannot request continuation")
    exe = Path(sys.executable).as_posix()
    args = ["-IB", (HERE / "bridge.py").as_posix(), name]
    if name in ("opencode", "opencode-v1"):
        args[-1] = "opencode"
        filename = "v1.ts" if name == "opencode-v1" else "index.ts"
        template = (HERE / "opencode" / filename).read_text(encoding="utf-8")
        return template.replace('"@argv@"', json.dumps([exe] + args))
    if followup:
        args += ["--allow-followup", "--used-repairs", str(used_repairs),
                 "--state", (project / (".source-first-" + name + ".sqlite")).as_posix()]
    template = (HERE / name / "example.json").read_text(encoding="utf-8")
    if name == "github-copilot":
        filled = template.replace('"@python@"', json.dumps(exe)).replace('"@args@"', json.dumps(args))
    else:
        if not all(re.fullmatch(r"[\w /.:()\-]+", part) for part in [exe] + args):
            raise ValueError("Unsupported shell metacharacters in paths")
        command = " ".join('"' + part + '"' if re.search(r"[ ()]", part) else part for part in [exe] + args)
        filled = template.replace('"@command@"', json.dumps(command))
    return json.dumps(json.loads(filled), indent=2) + "\n"


def configure(args):
    project = args.project.resolve(strict=True)
    if not project.is_dir() or project in (Path.home().resolve(), Path(project.anchor)):
        raise ValueError("Specify a dedicated project directory")
    target = project / TARGETS[args.platform]
    if target.resolve() != target or target.is_symlink():
        raise ValueError("Refusing redirected settings")
    content = render(args.platform, project, args.allow_followup, args.used_repairs)
    if target.exists():
        if target.read_bytes() != content.encode():
            raise ValueError("Existing settings differ. Merge the example manually.")
        action = "remove" if args.remove else "unchanged"
    else:
        action = "absent" if args.remove else "create"
    if args.apply:
        if action == "create":
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(content.encode())
        elif action == "remove":
            target.unlink()
    return {"target": str(target), "action": action, "apply": args.apply, "content": content}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=TARGETS)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--allow-followup", action="store_true")
    parser.add_argument("--used-repairs", type=int, choices=(0, 1, 2), default=0)
    args = parser.parse_args()
    try:
        print(json.dumps(configure(args)))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"action": "refused", "error": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
