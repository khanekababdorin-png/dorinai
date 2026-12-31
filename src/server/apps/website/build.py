"""The public site built from the current source and one saved content (the draft or a release).

`Site(saved)` is the one builder for the preview, the export and the zip."""
import json
import re
from pathlib import Path

from . import merge, slots, source, versions
from .merge import LeftOut


class Site:
    def __init__(self, saved: dict):
        self.saved = saved
        self.data, self.left_out = {}, []
        for name in source.DATA_NAMES:
            self.data[name], left = merge.MERGERS[name](source.source_json(name), saved.get(name))
            self.left_out += left
        self.left_out += [LeftOut(f"{'متن' if kind == 'texts' else 'عکس'} در صفحه‌ی «{page_label(key)}»",
                                  saved[kind][key]["value"], (kind, key)) for kind, key in slots.stale_overrides(saved)]
        self._built = {}

    # ------------------------------------------------------------ files
    def generated(self) -> list[str]:
        """Every file that is not a plain copy of the source."""
        return ([f"{p}.html" for p in source.pages()] + [f"data/{n}.json" for n in source.DATA_NAMES]
                + ["assets/js/app.js"])

    def build(self, path: str):
        """Bytes of one generated file, or None when the source file is used unchanged."""
        if path not in self._built:
            self._built[path] = self._build(path)
        return self._built[path]

    def read(self, path: str):
        body = self.build(path)
        if body is None:
            f = source.source_file(path)
            body = f.read_bytes() if f else None
        return body

    def _build(self, path):
        if path.endswith(".html") and "/" not in path and Path(path).stem in source.pages():
            return versions.stamp_page(self.page(Path(path).stem), self.read).encode("utf-8")
        m = re.fullmatch(r"data/(site|menu|branches|packs)\.json", path)
        if m:
            return json.dumps(self.data[m.group(1)], ensure_ascii=False, indent=1).encode("utf-8")
        if path == "assets/js/app.js":
            js = (source.source_dir() / path).read_bytes().decode("utf-8")
            return versions.stamp_data(js, [self.build(f"data/{n}.json") for n in source.DATA_NAMES]).encode("utf-8")
        return None

    def page(self, page: str) -> str:
        return slots.bake_page(page, self.saved)


def page_label(key: str) -> str:
    page = key.split(".")[0]
    return source.PAGE_LABELS.get(page, page)
