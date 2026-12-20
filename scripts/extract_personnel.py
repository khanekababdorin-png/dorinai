"""T-067 (owner, D-087): unpack ONLY the personnel documents folder «پرسنل» from a server backup's uploads.tar.gz
into <day folder>\\پرسنل, so the owner can search a person's name in Windows Explorer and open their folder.

Called by scripts/pull-server-backup.ps1 after the checksums matched (the .ps1 holds no Persian text: PowerShell 5.1
would misread it). Safe: only regular files / folders under «<uploads>/پرسنل/» are written, never a link, an absolute
path or «..» (tarfile filter "data"). The archive itself stays unchanged next to it.

Usage: python extract_personnel.py <uploads.tar.gz> <day folder>
Exit 0 = done (or no personnel folder in the archive: prints a note), 1 = error."""
import sys
import tarfile
from pathlib import Path, PurePosixPath

FOLDER = "پرسنل"


def extract(archive: Path, day_dir: Path) -> int:
    out = day_dir / FOLDER
    n = 0
    with tarfile.open(archive, "r:gz", encoding="utf-8") as tar:
        for m in tar:
            parts = PurePosixPath(m.name).parts
            if len(parts) < 3 or parts[1] != FOLDER or not (m.isfile() or m.isdir()):
                continue
            rel = PurePosixPath(*parts[2:])
            if rel.is_absolute() or ".." in rel.parts:
                continue
            m.name = str(rel)
            tar.extract(m, out, filter="data")
            n += m.isfile()
    return n


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 1
    archive, day_dir = Path(argv[1]), Path(argv[2])
    if not archive.is_file():
        print("no uploads.tar.gz - nothing to unpack")
        return 0
    try:
        n = extract(archive, day_dir)
    except (OSError, tarfile.TarError) as e:
        print(f"personnel unpack failed: {e}")
        return 1
    print(f"personnel documents unpacked: {n} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
