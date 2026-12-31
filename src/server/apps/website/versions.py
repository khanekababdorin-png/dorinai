"""T-108: addresses that change when the content changes. The host tells browsers to keep data/*.json for 14 days and
js / css for one year, so a file whose address does not change is seen OLD for days. In every built page each local
js / css file gets ?v=<short hash of its content>, and app.js carries the hash of the data files (DATA_V)."""
import hashlib
import re

_ASSET_RE = re.compile(r'((?:href|src)=")(assets/(?:css|js)/[^"?#]+\.(?:css|js))(?:\?[^"]*)?(")')
_DATA_V_RE = re.compile(r"/\*data-v\*/'[^']*'/\*end\*/")


def short_hash(*parts: bytes) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(len(p).to_bytes(8, "big"))
        h.update(p)
    return h.hexdigest()[:10]


def local_assets(doc: str) -> list[str]:
    """Paths of the local js / css files a page loads."""
    return [m.group(2) for m in _ASSET_RE.finditer(doc)]


def stamp_page(doc: str, read) -> str:
    """The page with ?v=<hash> on every local js / css. `read(path)` -> bytes of the BUILT file, or None."""
    def sub(m):
        body = read(m.group(2))
        return m.group(0) if body is None else f"{m.group(1)}{m.group(2)}?v={short_hash(body)}{m.group(3)}"
    return _ASSET_RE.sub(sub, doc)


def stamp_data(js: str, data_files: list[bytes]) -> str:
    """app.js with the hash of the data files, so data/*.json also get a new address when they change."""
    return _DATA_V_RE.sub(f"/*data-v*/'{short_hash(*data_files)}'/*end*/", js)
