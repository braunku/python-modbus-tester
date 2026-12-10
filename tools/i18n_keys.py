"""List every UI string that needs a translation, and check app/static/i18n.js covers them.

    python tools/i18n_keys.py            # report missing translations (exit 1 if any)
"""
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
LANGS = ("zh", "de", "es")
# values that arrive from the server and are translated when shown
SERVER_KEYS = ["running", "finished", "cancelled", "interrupted", "queued", "done", "error",
               "PASS", "FAIL", "WARN", "INFO", "at end", "throughout",
               "connect", "layout", "inputs", "sensor diagnostics", "digital_outputs", "analog_outputs",
               "fans", "test cases", "safe state", "run",
               "Broken wire / sensor open", "Short circuit / underrange", "Broken wire / below 4 mA",
               "Overrange (> 20 mA)",
               "RTD reads the 850 °C limit (overrange): open sensor or broken wire",
               "RTD reads the -200 °C limit: sensor or wiring short-circuited",
               "Current below 4 mA: open loop, broken wire or transmitter without power",
               "Current above 20 mA: transmitter fault or short to supply",
               "RTD reads the 150 °C limit (overrange): open sensor or broken wire",
               "RTD reads the -30 °C limit: sensor or wiring short-circuited"]


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


class P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.keys, self.stack = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-i18n-ph" in a and a.get("placeholder"):
            self.keys.append(norm(a["placeholder"]))
        if "data-i18n-title" in a and a.get("title"):
            self.keys.append(norm(a["title"]))
        if a.get("data-i18n-html"):
            self.keys.append(a["data-i18n-html"])
        self.stack.append((tag, "data-i18n" in a, []))

    def handle_data(self, data):
        for st in self.stack:
            st[2].append(data)

    def handle_endtag(self, tag):
        while self.stack:
            t, flag, buf = self.stack.pop()
            if flag:
                self.keys.append(norm(html.unescape("".join(buf))))
            if t == tag:
                break


def keys():
    p = P()
    p.feed((STATIC / "index.html").read_text())
    js = (STATIC / "app.js").read_text()
    js_keys = re.findall(r'\bt\(\s*"((?:[^"\\]|\\.)*)"', js)
    js_keys += [k for a, b in re.findall(r'\bt\(\s*[^()"]*\?\s*"((?:[^"\\]|\\.)*)"\s*:\s*"((?:[^"\\]|\\.)*)"', js) for k in (a, b)]
    out = []
    for k in p.keys + [json.loads(f'"{k}"') for k in js_keys] + SERVER_KEYS:
        if k and k not in out:
            out.append(k)
    return out


def dictionary():
    src = (STATIC / "i18n.js").read_text()
    m = re.search(r"/\*DICT\*/(.*)/\*END\*/", src, re.S)
    return json.loads(m.group(1))      # the dictionary is kept as strict JSON


if __name__ == "__main__":
    ks = keys()
    d = dictionary()
    missing = {lang: [k for k in ks if k not in d.get(lang, {})] for lang in LANGS}
    unused = sorted({k for lang in LANGS for k in d.get(lang, {}) if k not in ks})
    print(f"{len(ks)} keys")
    for lang, m in missing.items():
        print(f"{lang}: {len(m)} missing")
        for k in m:
            print("   ", json.dumps(k, ensure_ascii=False))
    if unused:
        print("unused:", unused)
    sys.exit(1 if any(missing.values()) else 0)
