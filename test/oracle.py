#!/usr/bin/env python3
"""Differential oracle for the binaric-json library.

Runs each public root against a temporary copy of the project store (deleted
on exit) and compares the result with Python's ``json.loads`` / ``json.dumps``.
It never touches the repository's real ``.binaric/`` store: the store is copied
into a ``tempfile.mkdtemp()`` directory and the ``binaric`` binary is invoked
from ``PATH``.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BINARIC = shutil.which("binaric") or "binaric"

MISSING = object()


def py_loads(s):
    """Python json.loads, but reject NaN/Infinity/-Infinity (non-RFC 8259)."""
    def bad(c):
        raise ValueError(f"non-finite constant {c}")
    return json.loads(s, parse_constant=bad)


def parse_rust_string(s, i):
    """Parse a Rust `{:?}` string literal starting at s[i] == '"'. Returns (value, next_i)."""
    assert s[i] == '"', s[i:i + 20]
    i += 1
    out = []
    while True:
        c = s[i]
        if c == '"':
            return "".join(out), i + 1
        if c == "\\":
            nxt = s[i + 1]
            if nxt == "\\":
                out.append("\\"); i += 2
            elif nxt == '"':
                out.append('"'); i += 2
            elif nxt == "'":
                out.append("'"); i += 2
            elif nxt == "n":
                out.append("\n"); i += 2
            elif nxt == "r":
                out.append("\r"); i += 2
            elif nxt == "t":
                out.append("\t"); i += 2
            elif nxt == "0":
                out.append("\0"); i += 2
            elif nxt == "u":
                k = s.index("}", i + 2)
                out.append(chr(int(s[i + 3:k], 16)))
                i = k + 1
            else:
                raise AssertionError(f"unknown rust escape \\{nxt} in {s!r}")
        else:
            out.append(c)
            i += 1


def parse_results(text):
    """Parse the `results=[...]` line printed by `binaric run`."""
    text = text.strip()
    m = re.match(r"results=\[(.*)\]$", text, re.S)
    if not m:
        raise AssertionError(f"unrecognized results line: {text[:200]!r}")
    body = m.group(1)
    items = []
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if body.startswith("Bool(true)", i):
            items.append(True); i += len("Bool(true)")
        elif body.startswith("Bool(false)", i):
            items.append(False); i += len("Bool(false)")
        elif body.startswith("I64(", i):
            j = body.index(")", i)
            items.append(int(body[i + 4:j])); i = j + 1
        elif body.startswith("Str(", i):
            val, i = parse_rust_string(body, i + 4)
            i += 1  # closing ')'
            items.append(val)
        elif body.startswith("Bytes(", i):
            j = body.index(")", i)
            items.append(body[i + 6:j]); i = j + 1
        else:
            raise AssertionError(f"unrecognized value at {i} in {body!r}")
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if body[i] == ",":
            i += 1
        elif body[i] == "]":
            break
        else:
            raise AssertionError(f"expected ',' or ']' at {i} in {body!r}")
    return items


class Runner:
    def __init__(self, lib, store):
        self.lib = lib
        self.store = store

    def run(self, root, *args):
        proc = subprocess.run(
            [BINARIC, "run", str(self.lib / (root + ".sexpr")),
             "--store", str(self.store), "--fuel", "unlimited", *map(str, args)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"binaric run {root} failed (rc={proc.returncode}): {proc.stderr[:300]!r}"
            )
        # `binaric run` prints the results line on stderr
        return parse_results(proc.stderr)


def py_get_path(doc, path):
    d = py_loads(doc)
    if path == "":
        return d
    cur = d
    for seg in path.split("."):
        if isinstance(cur, dict):
            if seg not in cur:
                return MISSING
            cur = cur[seg]
        elif isinstance(cur, list):
            if not (seg.isascii() and seg.isdigit()):
                return MISSING
            idx = int(seg)
            if idx < 0 or idx >= len(cur):
                return MISSING
            cur = cur[idx]
        else:
            return MISSING
    return cur


def json_int_ok(s):
    if not re.fullmatch(r"-?(0|[1-9][0-9]*)", s):
        return None
    v = int(s)
    if -2**63 <= v <= 2**63 - 1:
        return v
    return None


def main():
    tmp = tempfile.mkdtemp(prefix="binaric-json-oracle-")
    try:
        store = Path(tmp) / "store"
        lib = Path(tmp) / "lib"
        shutil.copytree(REPO / ".binaric", store)
        shutil.copytree(REPO / "lib", lib)
        r = Runner(lib, store)

        cases = 0
        fails = []

        def check(name, cond, detail=""):
            nonlocal cases
            cases += 1
            if not cond:
                fails.append((name, detail))

        def eq(name, a, b, detail=""):
            check(name, a == b, f"{a!r} != {b!r} {detail}")

        # ---------- json_validate / json_type (differential) ----------
        valid_docs = [
            "null", "true", "false", "0", "-0", "42", "-17", "0.5", "1e10",
            "1E+10", "-1.2e-3", '"hello"', '""', '"a\\\"b"', "[]", "{}",
            "[1,2,3]", '{"a":1}', '{"a":{"b":[1,2,{"c":null}]}}',
            "  {\"a\": [1, 2]}  ", "\t\n\r {}", '"\\u0041"', '"\\u20AC"',
            '"\\uD83D\\uDE00"', '{"k":true,"n":null,"s":"x","arr":[1,2.5]}',
            '{"a":[{"b":[{"c":[{"d":[{"e":[1]}]}]}]}]}',
        ]
        invalid_docs = [
            "", "   ", "+1", "01", "-01", "00", "1.", "1.e3", ".5", "-",
            "1e", "1e+", "[1,]", "[,1]", '{"a":1,}', '{"a" 1}', "{a:1}",
            '"abc', '{"a":1', "[1,2", "null x", "tru", "nul", "truex",
            "[1}", "{1]", '"a\nb"', '"a\\qb"', '"\\uD83D"', '"\\uDE00"',
            '"a\x01b"', "nan", "NaN", "Infinity", "-Infinity",
        ]
        for s in valid_docs:
            eq(f"validate-valid {s!r}", r.run("json_validate", s)[0], True)
            py = py_loads(s)
            typ = {type(None): 1, bool: 2, int: 3, float: 3, str: 4, list: 5, dict: 6}[type(py)]
            eq(f"type-valid {s!r}", r.run("json_type", s)[0], typ)
        for s in invalid_docs:
            eq(f"validate-invalid {s!r}", r.run("json_validate", s)[0], False)
            eq(f"type-invalid {s!r}", r.run("json_type", s)[0], 0)

        # ---------- json_get (differential, unique keys) ----------
        get_docs = [
            '{"a":1,"b":2,"c":3}',
            '{"a":{"x":[1,2,3]},"b":"hi","c":null,"d":true}',
            '{"k1":[10,20,30],"k2":{"deep":{"deeper":[0]}}}',
            '{"escaped":"val","a\\\"b":5,"c\\\\d":6,"e\\u0041":7}',
        ]
        for doc in get_docs:
            d = py_loads(doc)
            for k in d:
                ok, raw = r.run("json_get", doc, k)
                eq(f"get {doc!r}[{k!r}] ok", ok, True)
                eq(f"get {doc!r}[{k!r}] val", py_loads(raw), d[k])
            ok, raw = r.run("json_get", doc, "zzz_absent_key")
            eq(f"get absent {doc!r}", ok, False)
        # escaped keys
        eq("get escaped key", r.run("json_get", '{"a\\\"b":1}', 'a"b'), [True, "1"])
        eq("get unicode key", r.run("json_get", '{"\\u0041":2}', "A"), [True, "2"])
        # malformed object
        eq("get malformed", r.run("json_get", '{"a":1,}', "a")[0], False)

        # ---------- json_array_len / json_array_get (differential) ----------
        arr_docs = ["[]", "[1]", "[1,2,3]", '[[1,2],[3,4],[]]', '[{"a":1},null,true,"s",2.5]']
        for doc in arr_docs:
            d = py_loads(doc)
            ok, n = r.run("json_array_len", doc)
            eq(f"arr_len {doc!r} ok", ok, True)
            eq(f"arr_len {doc!r} n", n, len(d))
            for i in range(len(d)):
                ok2, raw = r.run("json_array_get", doc, i)
                eq(f"arr_get {doc!r}[{i}] ok", ok2, True)
                eq(f"arr_get {doc!r}[{i}] val", py_loads(raw), d[i])
            ok3, _ = r.run("json_array_get", doc, len(d))
            eq(f"arr_get {doc!r}[len] absent", ok3, False)
        eq("arr_len non-array", r.run("json_array_len", "{}")[0], False)
        eq("arr_get negative", r.run("json_array_get", "[1,2]", -1)[0], False)

        # ---------- json_get_path (differential) ----------
        path_doc = {
            "crawl": {
                "catalogs": [
                    {"repo_slug": "alpha", "packages": [{"name": "p1", "seq": 1},
                                                        {"name": "p2", "seq": 2}]},
                    {"repo_slug": "beta", "packages": []},
                ],
                "updated_ms": 1700000000000,
            },
            "schema_version": 1,
            "name": "binaric-directory",
        }
        path_doc_s = json.dumps(path_doc)
        paths = ["", "name", "schema_version", "crawl.updated_ms",
                 "crawl.catalogs.0.repo_slug", "crawl.catalogs.1.repo_slug",
                 "crawl.catalogs.0.packages.0.name", "crawl.catalogs.0.packages.1.seq",
                 "crawl.catalogs.1.packages"]
        for p in paths:
            expect = py_get_path(path_doc_s, p)
            ok, raw = r.run("json_get_path", path_doc_s, p)
            eq(f"path {p!r} ok", ok, True, str(expect))
            eq(f"path {p!r} val", py_loads(raw), expect)
        for p in ["missing", "crawl.missing", "crawl.catalogs.2", "crawl.catalogs.0.bad",
                  "crawl.catalogs.-1", "crawl.catalogs.x", "crawl.catalogs.0.repo_slug.x"]:
            ok, raw = r.run("json_get_path", path_doc_s, p)
            eq(f"path missing {p!r}", ok, False, raw)

        # ---------- json_as_str (differential) ----------
        str_literals = ['""', '"hi"', '"a\\\"b"', '"a\\\\b"', '"a\\/b"',
                        '"\\b\\f\\n\\r\\t"', '"\\u0041\\u0042"', '"\\u20AC"',
                        '"\\uD83D\\uDE00"', '"mixed \\u0041 and \\uD83D\\uDE00"',
                        '"\\u0000\\u001f"']
        for lit in str_literals:
            ok, s = r.run("json_as_str", lit)
            eq(f"as_str {lit!r} ok", ok, True)
            eq(f"as_str {lit!r} val", s, py_loads(lit))
        for bad in ['"\\uD83D"', '"\\uDE00"', '"\\q"', '"unterminated', '42', '"a\x01b"']:
            eq(f"as_str bad {bad!r}", r.run("json_as_str", bad)[0], False)

        # ---------- json_as_i64 (differential) ----------
        int_cases = ["0", "-0", "42", "-17", "9223372036854775807", "-9223372036854775808",
                     "9223372036854775808", "-9223372036854775809", "1.0", "1e5", "01",
                     "-01", "+1", " 1", "1 ", "", "-", "12345678901234567890",
                     "-12345678901234567890"]
        for s in int_cases:
            ok, v = r.run("json_as_i64", s)
            expect = json_int_ok(s)
            if expect is None:
                eq(f"as_i64 {s!r} reject", ok, False, str(v))
            else:
                eq(f"as_i64 {s!r} ok", ok, True)
                eq(f"as_i64 {s!r} val", v, expect)

        # ---------- json_as_bool / json_is_null ----------
        for s, exp in [("true", (True, True)), ("false", (True, False)),
                       ("  true  ", (True, True)), ("1", (False, False)),
                       ('"true"', (False, False)), ("null", (False, False))]:
            eq(f"as_bool {s!r}", list(r.run("json_as_bool", s)), list(exp))
        for s, exp in [("null", True), ("  null  ", True), ("0", False), ("true", False),
                       ('"null"', False), ("[null]", False)]:
            eq(f"is_null {s!r}", r.run("json_is_null", s)[0], exp)

        # ---------- typed getters ----------
        eq("get_str", list(r.run("json_get_str", '{"a":"x"}', "a")), [True, "x"])
        eq("get_str bad", list(r.run("json_get_str", '{"a":1}', "a")), [False, ""])
        eq("get_i64", list(r.run("json_get_i64", '{"a":7}', "a")), [True, 7])
        eq("get_bool", list(r.run("json_get_bool", '{"a":true}', "a")), [True, True])

        # ---------- builders (differential vs json.dumps) ----------
        for s in ["", "plain", 'a"b', "a\\b", "line1\nline2\ttab", "\b\f\r",
                  "ctrl\x01\x1f", "héllo wörld", "emoji 😀 🎉", "quote\"and\\slash"]:
            eq(f"escape {s!r}", r.run("json_escape", s)[0],
               json.dumps(s, ensure_ascii=False)[1:-1])
            eq(f"quote {s!r}", r.run("json_quote", s)[0],
               json.dumps(s, ensure_ascii=False))
        for k, v in [("k", "v"), ("a\"b", "c\\d"), ("key", "line\nbreak")]:
            eq(f"kv_str {k!r},{v!r}", r.run("json_kv_str", k, v)[0],
               json.dumps(k, ensure_ascii=False) + ":" + json.dumps(v, ensure_ascii=False))
        eq("kv_i64", r.run("json_kv_i64", "k", 5)[0], '"k":5')
        eq("kv_i64 neg", r.run("json_kv_i64", "k", -9223372036854775808)[0],
           '"k":-9223372036854775808')
        eq("kv_bool t", r.run("json_kv_bool", "k", True)[0], '"k":true')
        eq("kv_bool f", r.run("json_kv_bool", "k", False)[0], '"k":false')
        eq("kv_raw", r.run("json_kv_raw", "k", '{"a":[1,2]}')[0], '"k":{"a":[1,2]}')
        eq("join both", r.run("json_join_comma", "a", "b")[0], "a,b")
        eq("join a empty", r.run("json_join_comma", "", "b")[0], "b")
        eq("join b empty", r.run("json_join_comma", "a", "")[0], "a")
        eq("join both empty", r.run("json_join_comma", "", "")[0], "")
        eq("wrap_obj", r.run("json_wrap_obj", 'a,b')[0], "{a,b}")
        eq("wrap_arr", r.run("json_wrap_arr", 'a,b')[0], "[a,b]")

        # ---------- builder round-trip ----------
        def build_obj(entries):
            body = ""
            for i, (root, args) in enumerate(entries):
                frag = r.run(root, *args)[0]
                body = r.run("json_join_comma", body, frag)[0]
            return r.run("json_wrap_obj", body)[0]

        built = build_obj([
            ("json_kv_str", ("name", "binaric-json")),
            ("json_kv_i64", ("seq", 42)),
            ("json_kv_bool", ("pure", True)),
            ("json_kv_raw", ("deps", "[]")),
        ])
        eq("builder round-trip validate", r.run("json_validate", built)[0], True)
        eq("builder round-trip loads", py_loads(built),
           {"name": "binaric-json", "seq": 42, "pure": True, "deps": []})

        # ---------- duplicate keys: first-match ----------
        eq("dup key first-match", list(r.run("json_get", '{"a":1,"a":2}', "a")), [True, "1"])
        eq("dup key nested first-match",
           list(r.run("json_get_path", '{"a":{"x":1},"a":{"x":2}}', "a.x")), [True, "1"])
        ok, raw = r.run("json_array_get", '[{"a":1},{"a":2}]', 1)
        eq("dup in array elem", py_loads(raw), {"a": 2})

        # ---------- malformed inputs (structural) ----------
        malformed = ['{"a":1,}', '[1,2,]', '{"a" 1}', '{"a":}', '[,1]',
                     '[1 2]', '{"a":1 "b":2}', '"\\u12"', '{"a":1}}', '[[1]]extra',
                     'true false', '{"a":1}\n[2]']
        for s in malformed:
            eq(f"malformed {s!r}", r.run("json_validate", s)[0], False)

        # ---------- >64 nesting depth ----------
        eq("depth 64 valid", r.run("json_validate", "[" * 64 + "]" * 64)[0], True)
        eq("depth 65 invalid", r.run("json_validate", "[" * 65 + "]" * 65)[0], False)
        eq("depth 65 type", r.run("json_type", "[" * 65 + "]" * 65)[0], 0)

        # ---------- > 80 KiB documents and strings (no 64 KB buf_new wall) ----------
        big_arr = json.dumps(list(range(20000)))           # ~129 KB
        eq("big doc validate", r.run("json_validate", big_arr)[0], True)
        eq("big doc type", r.run("json_type", big_arr)[0], 5)
        eq("big doc len", r.run("json_array_len", big_arr)[1], 20000)
        eq("big doc get", py_loads(r.run("json_array_get", big_arr, 19999)[1]), 19999)

        big_str = ("A" * 90000) + 'quote " backslash \\ tab\t newline\n'
        eq("big escape validate", r.run("json_validate", r.run("json_quote", big_str)[0])[0], True)
        esc = r.run("json_escape", big_str)[0]
        eq("big escape equals dumps", esc, json.dumps(big_str, ensure_ascii=False)[1:-1])
        unesc = r.run("json_as_str", r.run("json_quote", big_str)[0])
        eq("big escape/unescape roundtrip", unesc, [True, big_str])

        # big JSON string literal with escapes, decoded by json_as_str
        big_lit = json.dumps(big_str, ensure_ascii=False)
        eq("big literal as_str", list(r.run("json_as_str", big_lit)), [True, big_str])

        # ---------- summary ----------
        print(f"oracle: {cases} cases, {len(fails)} failures")
        if fails:
            for name, detail in fails[:50]:
                print(f"  FAIL {name}: {detail}")
            print(f"  ... and {len(fails) - 50} more" if len(fails) > 50 else "")
            return 1
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
