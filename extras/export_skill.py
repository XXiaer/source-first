"""Export the tested text-only delivery profile from this checkout into a new directory."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SUPPORT = ROOT / "extras"


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def check_entry(text, expected):
    data = text.replace("\r\n", "\n").encode("utf8")
    if digest(data) != expected:
        raise ValueError("The delivery entry differs from the one used in the replication.")
    return data


def payload():
    """Only the recorded public runtime files are eligible. Do not copy a working directory."""
    expected = read(ROOT/"docs/replication-counts.json")["hashes"]["T"]
    files = read(SUPPORT/"delivery-files.json")
    if files["SKILL.md"] != expected:
        raise ValueError("Mismatched experiment and delivery manifest")
    out = {}
    for name, checksum in files.items():
        parts = name.split("/")
        if (any(k in ("", ".", "..") or "\\" in k or ":" in k for k in parts)
                or (name not in {"SKILL.md", "LICENSE", "CHANGELOG.md", "README.md", "skill-dependencies.json"}
                    and (len(parts) < 2 or parts[0] not in {"scripts", "schemas", "references"}
                         or Path(name).suffix not in {".json", ".csv", ".md", ".py"}))):
            raise ValueError("Unexpected path in delivery manifest")
        source = {"SKILL.md": ROOT/"evals/v42/profiles/delivery.txt",
                  "README.md": SUPPORT/"delivery-readme.txt"}.get(name, ROOT/name)
        if source.is_symlink() or ROOT not in source.resolve(strict=True).parents:
            raise ValueError("Delivery file outside repository")
        raw = source.read_bytes()
        if digest(raw.replace(b"\r\n", b"\n")) != checksum:
            raise ValueError("File differs from the tested snapshot: "+name)
        if name == "SKILL.md":
            raw = check_entry(raw.decode("utf8"), expected)
        elif name == "skill-dependencies.json":
            meta = json.loads(raw.decode("utf-8-sig"))
            meta.update(entry_profile="delivery", entry_sha256=expected)
            raw = (json.dumps(meta, ensure_ascii=False, indent=2)+"\n").encode("utf8")
        elif name == "README.md":
            raw = raw.replace(b"\r\n", b"\n")
        out[name] = raw
    return out


def export(parent):
    output = Path(parent).expanduser().resolve()/"source-first"
    if ROOT == output or ROOT in output.parents:
        raise ValueError("Please choose a new destination outside the source checkout")
    if output.exists() or output.is_symlink():
        raise FileExistsError("Destination exists. Keep the current installation and use another parent directory.")
    data = payload()
    output.mkdir(parents=True, exist_ok=False)
    # Write the entry last. An incomplete extraction must not be discoverable as a skill.
    entry = data.pop("SKILL.md")
    for name, content in [*data.items(), ("SKILL.md", entry)]:
        file = output/name
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            stream.write(content)
        if file.read_bytes() != content:
            raise OSError("Unexpected output while extracting "+name)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path, help="Create a new source-first/ here, outside the checkout")
    args = parser.parse_args()
    try:
        directory = export(args.parent)
    except (OSError, KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Created", directory)
    print("Entry SHA-256", digest((directory/"SKILL.md").read_bytes()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
