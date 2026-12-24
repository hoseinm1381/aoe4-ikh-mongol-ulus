"""Build a new Garrison ZIP from verified local release inputs (Python 3.11+)."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
RECIPE = json.loads((HERE / "release.json").read_bytes())


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract_bundle(path, expected, target):
    require(digest(path) == expected["zip"], f"Wrong release ZIP: {path.name}")
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read(RECIPE["id"] + "/garrison.json"))
        member, = manifest["members"]
        require(manifest["bundle_key"] == manifest["details"]["id"] == RECIPE["id"]
                and manifest["details"]["version"] == expected["version"]
                and member["role"] == "civilization"
                and member["mod_key"] == RECIPE["mod_key"]
                and member["path"] == RECIPE["mod_key"] + ".sga"
                and member["sha256"] == expected["sga"], "Unexpected Garrison manifest")
        with archive.open(RECIPE["id"] + "/" + member["path"]) as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    require(digest(target) == expected["sga"], "Input archive hash mismatch")
    return manifest


def run(*args):
    return json.loads(subprocess.check_output([str(arg) for arg in args]))


def members(tool, archive):
    listing = run(tool, "list", archive, "--verify")
    require(listing["archive"]["name"] == RECIPE["owner"]
            and listing["archive"]["verification"]["verified"], "Unverified SGA")
    inventory = {m["path"]: (m["size"], m["crc"]) for m in listing["members"]}
    require(len(inventory) == len(listing["members"]), "Duplicate SGA entry")
    return inventory


def edit_simulation(data):
    """Match the pinned source exactly, including its mixed line endings."""
    def edit(before, after, newline):
        nonlocal data
        old = before.replace("\n", newline).encode()
        require(data.count(old) == 1, "SCAR revision mismatch")
        data = data.replace(old, after.replace("\n", newline).encode())

    edit(
        """                        pos = target
""",
        """                        pos = World_Pos(target.x, target.y or pos.y, target.z)
""",
        "\n",
    )
    edit(
        '        for _, id in ipairs(ids) do',
        """        -- Creation assigns IDs. Resolve simultaneous transformations in a stable order.
        table.sort(ids)
        for _, id in ipairs(ids) do""",
        "\n",
    )
    return data


def refresh_declaration(data, previous, current):
    """Update just the pinned dispatcher digest in the opt-in declaration."""
    declaration = json.loads(data)
    entry, = declaration["scripts"]
    require(declaration["schema"] == "garrison.civilizations/v1"
            and declaration["owner"] == RECIPE["owner"]
            and entry == {"member": RECIPE["simulation"], "sha256": previous}
            and current == RECIPE["members"][RECIPE["simulation"]]
            and previous != current
            and data.count(previous.encode()) == 1, "Invalid dispatcher declaration")
    return data.replace(previous.encode(), current.encode())


def assemble(tool, base, work):
    current = work / "original.sga"
    manifest = extract_bundle(base, RECIPE["base"], current)
    before = members(tool, current)
    changes = {}
    changed = RECIPE["members"]
    require(changed.keys() <= before.keys(), "Unrecognized archive entry")
    for path in changed:
        require(re.fullmatch(r"[a-z0-9_./-]+", path) and not path.startswith("/")
                and ".." not in path and "flag_tile" not in path, "Invalid member name")

    script = work / "simulation.scar"
    run(tool, "extract-member", current, RECIPE["simulation"], script)
    previous = digest(script)
    script.write_bytes(edit_simulation(script.read_bytes()))
    changes[RECIPE["simulation"]] = script
    marker_name = "garrison/civilizations.json"
    marker = work / "civilizations.json"
    run(tool, "extract-member", current, marker_name, marker)
    marker.write_bytes(refresh_declaration(marker.read_bytes(), previous, digest(script)))
    changes[marker_name] = marker

    # Every active texture and its legacy alias has its own internal texture name.
    for name in changed:
        if name.startswith("ui/") and name.endswith(".rrtex"):
            changes[name] = HERE / "textures" / name

    require(changes.keys() == changed.keys(), "Incomplete change set")
    for path, file in changes.items():
        require(digest(file) == changed[path], f"Unexpected replacement: {path}")
    batch = work / "changes.txt"
    batch.write_text("".join(f"{n}={changes[n]}\n" for n in sorted(changes)), encoding="utf-8")
    result = work / "output.sga"
    run(tool, "set-members", current, batch, result)
    after = members(tool, result)
    require(before.keys() == after.keys()
            and {n for n in before if before[n] != after[n]} == changed.keys(),
            "Unexpected archive differences")
    for name in changed:
        check = work / "verify" / name
        check.parent.mkdir(parents=True, exist_ok=True)
        run(tool, "extract-member", result, name, check)
        require(digest(check) == changed[name], f"Failed SGA readback: {name}")
    manifest["members"][0]["sha256"] = digest(result)
    return manifest, result


def package(base, path, manifest, archive, *, release=RECIPE):
    details = manifest["details"]
    version = release["version"]
    details.update(version=version, updated=release["date"], changelog=release["changes"])
    prefix = RECIPE["id"] + "/"
    old_cover = prefix + details["cover"]
    cover = HERE / "catalog-flag.webp"
    if "cover_sha256" in release:
        require(details["cover"] in ("cover.png", "cover.webp") and digest(cover) == release["cover_sha256"],
                "Unexpected catalog cover")
        details["cover"] = "cover.webp"
    with zipfile.ZipFile(base) as src, zipfile.ZipFile(path, "x") as dst:
        for name in sorted(src.namelist()):
            replace_cover = "cover_sha256" in release and name == old_cover
            info = zipfile.ZipInfo(prefix + details["cover"] if replace_cover else name, (2026, 12, 24, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 32
            if replace_cover:
                dst.writestr(info, cover.read_bytes())
            elif name == prefix + manifest["members"][0]["path"]:
                with archive.open("rb") as raw, dst.open(info, "w") as out:
                    shutil.copyfileobj(raw, out)
            elif name == prefix + "garrison.json":
                dst.writestr(info, json.dumps(manifest, indent=2, ensure_ascii=False).encode())
            elif name == prefix + "START-HERE.txt":
                text = src.read(name).decode("utf-8")
                text = re.sub(r"\d+\.\d+\.\d+", version, text, count=1) if re.search(
                    r"\d+\.\d+\.\d+", text.splitlines()[0]) else text
                text = re.sub(r"[\w-]+-Garrison-\d+\.\d+\.\d+\.zip", path.name, text)
                dst.writestr(info, text.encode())
            else:
                dst.writestr(info, src.read(name))
    with zipfile.ZipFile(path) as candidate:
        require(candidate.testzip() is None, "ZIP readback failed")
        require(json.loads(candidate.read(prefix + "garrison.json")) == manifest, "Manifest mismatch")
        if "cover_sha256" in release:
            new_cover = prefix + details["cover"]
            require(candidate.namelist().count(new_cover) == 1
                    and (old_cover == new_cover or old_cover not in candidate.namelist())
                    and hashlib.sha256(candidate.read(new_cover)).hexdigest() == release["cover_sha256"],
                    "Cover readback failed")
        with candidate.open(prefix + manifest["members"][0]["path"]) as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest()
                    == manifest["members"][0]["sha256"], "Packaged SGA mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, nargs="?", default=Path(RECIPE["base"]["name"]))
    parser.add_argument("--archiver", default="sga-archiver", help="Garrison sga-archiver 0.3.0")
    parser.add_argument("--out", type=Path, default=Path("dist"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    name = f"{RECIPE['id']}-{RECIPE['version']}.zip"
    target = args.out / name
    require(not target.exists(), f"Already exists: {target}")
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        work = Path(temp).resolve()
        manifest, result = assemble(args.archiver, args.base, work)
        package(args.base, work / name, manifest, result)
        with (work / name).open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        require(digest(target) == digest(work / name), "Final copy failed")
    print(f"{digest(target)}  {target}")


if __name__ == "__main__":
    main()
