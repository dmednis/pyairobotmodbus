"""Source distributions leave out private checkout-only paths."""

import shutil
import tarfile
from pathlib import Path

from hatchling.builders.sdist import SdistBuilder

PROJECT = Path(__file__).parents[1]
PRIVATE_PATHS = ("scratch", ".claude", "docs/plans")


def test_sdist_excludes_private_checkout_paths(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(PROJECT / name, root / name)
    shutil.copytree(
        PROJECT / "src",
        root / "src",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (root / "docs").mkdir()
    (root / "docs" / "register-reference.md").write_text("reference\n")
    # In a checkout, scratch is a symlink into a shared notes directory.
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "private.md").write_text("private\n")
    (root / "scratch").symlink_to(notes, target_is_directory=True)
    for name in (".claude", "docs/plans"):
        (root / name).mkdir()
        (root / name / "private.md").write_text("private\n")

    builder = SdistBuilder(str(root))
    (artifact,) = builder.build(directory=str(tmp_path / "dist"), versions=["standard"])

    with tarfile.open(artifact) as sdist:
        names = {name.split("/", 1)[1] for name in sdist.getnames() if "/" in name}
    assert "src/pyairobotmodbus/client.py" in names
    assert "docs/register-reference.md" in names
    assert not [
        name
        for name in names
        for private in PRIVATE_PATHS
        if name == private or name.startswith(f"{private}/")
    ]
