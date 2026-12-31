"""T-108: branch name, address, phone and hours come from ONE place (the branches data). A text of a page that the owner
has not rewritten follows them: «همه‌روزه از ساعت …» in the footer, the phone in the Google text of a branch page …"""
import re


class Facts:
    def __init__(self, src_branches, branches):
        now = {b["id"]: b for b in branches}
        self.pairs = [(s, now[s["id"]]) for s in src_branches]
        self.changed = any(s[f] != b[f] for s, b in self.pairs for f in ("name", "address", "phoneDisplay", "hours"))
        self.mixed_hours = len({b["hours"] for _, b in self.pairs}) > 1
        self.words = {}
        alternatives = []
        for s, b in self.pairs:
            for f in ("name", "phoneDisplay"):
                self.words[s[f]] = b[f]
            parts = [re.escape(p.strip()) for p in s["address"].split("،") if p.strip()]
            if len(parts) > 1:                               # the whole address or two or more parts of it in a row
                one = "|".join(sorted(parts, key=len, reverse=True))
                alternatives.append((f"a_{s['id']}", rf"(?:{one})(?:،\s*(?:{one}))+"))
        literal = sorted({re.escape(w) for w in self.words}, key=len, reverse=True)
        self.address = {name: b["address"] for (s, b) in self.pairs for name in [f"a_{s['id']}"]}
        self.same_address = {f"a_{s['id']}": s["address"] == b["address"] for s, b in self.pairs}
        self.hours = {}
        for s, b in self.pairs:
            self.hours.setdefault(s["hours"], []).append(b["hours"])
        groups = [f"(?P<{n}>{p})" for n, p in alternatives]
        groups.append("(?P<w>" + "|".join(literal) + ")")
        groups.append("(?P<h>" + "|".join(sorted((re.escape(h) for h in self.hours), key=len, reverse=True)) + ")")
        self.regex = re.compile("|".join(groups))

    def on_page(self, page=None):
        """A function text -> text for one page. On a branch page the hours are those of that branch; elsewhere only
        when all branches have the same hours (otherwise the text is left for the owner, see Site.notes)."""
        own = next((b["hours"] for _, b in self.pairs if b["id"] == page), None)

        def apply(text):
            if not self.changed:
                return text

            def sub(m):
                kind = m.lastgroup
                if kind == "w":
                    return self.words[m.group(0)]
                if kind == "h":
                    now = {own} if own else set(self.hours[m.group(0)])
                    return next(iter(now)) if len(now) == 1 else m.group(0)
                return m.group(0) if self.same_address[kind] else self.address[kind]
            return self.regex.sub(sub, text)
        return apply
