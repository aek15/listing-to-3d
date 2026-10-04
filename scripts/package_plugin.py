#!/usr/bin/env python3
"""Build and check the private skill plugin using Python's standard library."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SKILL_FILES = (
    "SKILL.md", "agents/openai.yaml", "references/source-analysis.md",
    "references/scene-and-validation.md", "scripts/contact_sheet.py",
)


def build():
    manifest = json.loads((ROOT / "plugin/plugin.json").read_text())
    name, version = manifest["name"], manifest["version"]
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", name):
        raise ValueError("Invalid package name")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Version must be a strict semantic version")
    if any(k in manifest for k in ("skills", "mcpServers", "apps", "interface")):
        raise ValueError("Portable manifest has legacy top-level fields")
    ui = manifest["extensions"]["com.openai"]["interface"]
    if len(ui["shortDescription"]) > 30:
        raise ValueError("Plugin subtitle exceeds 30 characters")
    if not isinstance(ui["defaultPrompt"], str) or not ui["defaultPrompt"].strip():
        raise ValueError("A default prompt is required")
    files = {
        "plugin.json": ROOT / "plugin/plugin.json",
        "README.md": ROOT / "plugin/README.md",
        "assets/icon.svg": ROOT / "plugin/assets/icon.svg",
        **{f"skills/{name}/{p}": ROOT / p for p in SKILL_FILES},
    }
    for relative, path in files.items():
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or symlinked source: {relative}")
        path.resolve().relative_to(ROOT)
    for field in ("logo", "composerIcon"):
        value = ui[field]
        if not value.startswith("./") or ".." in PurePosixPath(value).parts:
            raise ValueError(f"Invalid asset path: {field}")
        if value[2:] not in files:
            raise ValueError(f"Missing asset: {field}")
    icon = ET.parse(files["assets/icon.svg"]).getroot()
    if min(int(icon.attrib[k]) for k in ("width", "height")) < 48:
        raise ValueError("Icon is too small")
    if files["assets/icon.svg"].stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Icon exceeds 5 MiB")
    skill = (ROOT / "SKILL.md").read_text()
    if not skill.startswith(f"---\nname: {name}\ndescription: "):
        raise ValueError("Skill frontmatter and directory name must match")
    for target in re.findall(r"\]\((references/[^)]+)\)", skill):
        if f"skills/{name}/{target}" not in files:
            raise ValueError(f"Unpackaged skill reference: {target}")
    compile((ROOT / "scripts/contact_sheet.py").read_text(), "contact_sheet.py", "exec")

    # The account service added this compatibility overlay to the first release.
    # Keep it synchronized while retaining one maintained portable manifest.
    compatibility = {
        "interface": ui, "name": name, "version": version,
        "description": manifest["description"], "author": manifest["author"],
        "keywords": manifest.get("keywords", []), "skills": "./skills",
    }
    contents = {relative: path.read_bytes() for relative, path in files.items()}
    contents[".codex-plugin/plugin.json"] = (json.dumps(compatibility, indent=2) + "\n").encode()

    destination = ROOT / "dist" / f"{name}-{version}.zip"
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative, data in sorted(contents.items()):
            info = zipfile.ZipInfo(f"{name}/{relative}", (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
        if set(archive.namelist()) != {f"{name}/{p}" for p in contents}:
            raise ValueError("ZIP contains unexpected files")
        for relative, data in contents.items():
            if archive.read(f"{name}/{relative}") != data:
                raise ValueError(f"Packaged content differs: {relative}")
    print(json.dumps({"archive": str(destination), "files": len(contents),
                      "subtitle_length": len(ui["shortDescription"]),
                      "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()}, indent=2))


if __name__ == "__main__":
    build()
