"""Shared MuJoCo XML asset path resolution helpers."""

from pathlib import Path


def resolve_asset_paths(root, base_dir):
    """Resolve relative `<asset>` file attributes against `<compiler>` directories.

    Updates `file` attributes on asset children to absolute paths, clears
    `meshdir`/`texturedir`/`assetdir` attributes on `<compiler>` if present,
    and returns the list of resolved `Path` objects.
    """
    base_dir = Path(base_dir)
    compiler = root.find("compiler")
    resolved = []
    for asset in root.findall("asset/*"):
        file_attr = asset.get("file")
        if not file_attr:
            continue
        if compiler is None:
            directory = ""
        else:
            dir_key = "meshdir" if asset.tag == "mesh" else "texturedir"
            directory = compiler.get(dir_key, compiler.get("assetdir", ""))
        path = (base_dir / directory / file_attr).resolve()
        asset.set("file", str(path))
        resolved.append(path)
    if compiler is not None:
        for key in ("meshdir", "texturedir", "assetdir"):
            compiler.attrib.pop(key, None)
    return resolved
