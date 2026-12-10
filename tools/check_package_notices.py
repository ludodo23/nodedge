"""Verify distribution notices against the checked-out source files."""
from pathlib import Path, PurePosixPath
import tarfile
import zipfile


def check(entries, read, required):
    for source in required:
        matches = [
            name for name in entries
            if PurePosixPath(name).parts[-len(source.parts):] == source.parts
        ]
        if not matches or not any(read(name) == source.read_bytes() for name in matches):
            raise SystemExit(f"Missing or altered distribution notice: {source}")


def main():
    required = [Path(name) for name in ("LICENSE.fr", "LICENSE.en", "NOTICE.md", "AUTHORS.rst")]
    required.extend(sorted(Path("LICENSES").glob("*.txt")))
    wheels = list(Path("dist").glob("*.whl"))
    sdists = list(Path("dist").glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise SystemExit("Expected exactly one wheel and one sdist")
    with zipfile.ZipFile(wheels[0]) as archive:
        check(archive.namelist(), archive.read, required)
    with tarfile.open(sdists[0]) as archive:
        files = {member.name: member for member in archive.getmembers() if member.isfile()}
        check(files, lambda name: archive.extractfile(files[name]).read(), required)
    print("All required notices verified in wheel and sdist")


if __name__ == "__main__":
    main()
