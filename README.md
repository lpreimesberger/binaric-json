# binaric-json

A clean, reusable, **100% pure** RFC 8259 JSON library written entirely in
Binaric `.sexpr` RVSDG source. It provides a strict validator, a
raw-slice navigator (no AST), typed decoders, and chunked builders suitable
for package-indexing sites, REST APIs, and config files.

* **Pure (`[]` effects)**: every public root has an empty effect list, so any
  Binaric app or library can import it cleanly.
* **Zero external dependencies**: built only from `prim` ops (`bytes_at`,
  `bytes_slice`, `bytes_concat`, `buf_*`, arithmetic) — no packages required.
* **Raw-slice navigation**: `json_get`, `json_array_get`, and `json_get_path`
  return the matched value's trimmed JSON `str` substring, which composes
  directly into further `json_get` / `json_array_get` / `json_as_*` calls.
* **No 64 KB wall**: readers scan with `bytes_at` and return views with
  `bytes_slice` (never `buf_new` on the whole document), so multi-MB index
  JSON works. Builders (`json_escape`, `json_as_str`) process in ≤ 32 KiB
  chunks concatenated with `bytes_concat`.
* **Deterministic duplicate-key semantics**: **first-match** — the first
  occurrence of a key in an object wins.
* **Bounded nesting**: documents nested deeper than 64 levels are rejected
  (validation returns invalid / `false`).

## Public roots

| root | signature | description |
| --- | --- | --- |
| `json_validate` | `(str) -> (bool)` | strict RFC 8259 validation of the whole input |
| `json_type` | `(str) -> (i64)` | `0`=invalid `1`=null `2`=bool `3`=number `4`=string `5`=array `6`=object |
| `json_get` | `(str obj, str key) -> (bool, str)` | first-match top-level object key lookup; returns raw JSON value slice |
| `json_array_len` | `(str arr) -> (bool, i64)` | `(true, count)` if `arr` is a valid JSON array |
| `json_array_get` | `(str arr, i64 idx) -> (bool, str)` | 0-based element lookup; returns raw element slice |
| `json_get_path` | `(str doc, str path) -> (bool, str)` | dot-separated path across objects and arrays |
| `json_as_str` | `(str val) -> (bool, str)` | decode a JSON string literal (escapes + surrogate pairs) |
| `json_as_i64` | `(str val) -> (bool, i64)` | parse an exact RFC 8259 integer into signed `i64` |
| `json_as_bool` | `(str val) -> (bool, bool)` | `(true,true)`/`(true,false)` for `true`/`false` |
| `json_is_null` | `(str val) -> (bool)` | `true` iff the trimmed value is `null` |
| `json_get_str` | `(str obj, str key) -> (bool, str)` | `json_get` + `json_as_str` |
| `json_get_i64` | `(str obj, str key) -> (bool, i64)` | `json_get` + `json_as_i64` |
| `json_get_bool` | `(str obj, str key) -> (bool, bool)` | `json_get` + `json_as_bool` |
| `json_escape` | `(str) -> (str)` | escape a string body (no surrounding quotes) |
| `json_quote` | `(str) -> (str)` | `"<json_escape(s)>"` |
| `json_kv_str` | `(str key, str val) -> (str)` | `"<esc(key)>":"<esc(val)>"` |
| `json_kv_i64` | `(str key, i64 val) -> (str)` | `"<esc(key)>":<val>` |
| `json_kv_bool` | `(str key, bool val) -> (str)` | `"<esc(key)>":true\|false` |
| `json_kv_raw` | `(str key, str raw_json) -> (str)` | `"<esc(key)>":<raw_json>` |
| `json_join_comma` | `(str a, str b) -> (str)` | comma-join with no leading/trailing comma |
| `json_wrap_obj` | `(str body) -> (str)` | `"{" + body + "}"` |
| `json_wrap_arr` | `(str body) -> (str)` | `"[" + body + "]"` |

## Semantics notes

* **Validation** follows RFC 8259 strictly: whitespace is only `0x20`, `\t`,
  `\n`, `\r`; strings reject unescaped control bytes `< 0x20`; `\uXXXX` and
  UTF-16 surrogate pairs are validated (lone surrogates rejected); numbers
  follow `-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?` with no leading
  zeros, no `+1`, no trailing `.`; `true`/`false`/`null` must be exact; no
  trailing commas and no trailing tokens after the root value.
* **Duplicate keys**: `json_get` and `json_get_path` use **first-match**.
* **Depth limit**: containers nested deeper than 64 levels are rejected.
  The validator encodes the open-container stack in a single 64-bit mask, so
  this bound is structural, not a runtime heuristic.
* **Navigation** validates the whole document first, then walks it with
  structural skipping; returned values are trimmed raw `str` slices.
* **`json_as_i64`** accepts `0`, `-0` (→ `0`), `9223372036854775807`,
  `-9223372036854775808`; rejects overflow, floats, exponents, leading zeros,
  `+1`, and non-numbers.
* **`json_get_path`** treats a segment as a key when the current node is an
  object and as a non-negative base-10 index when it is an array. An empty
  path returns `(true, trimmed_doc)` if the document is valid.

## Build and test

```sh
binaric project import-dir lib      # store every lib/*.sexpr (bottom-up DAG)
binaric project import-dir test     # store the test wrappers
binaric project check               # 0 errors
binaric project test                # 100% of native tests pass
binaric project build --all         # writes dist/binaric-json.bnr
binaric bundle inspect dist/binaric-json.bnr
python3 test/oracle.py              # differential tests vs Python json
```

## Published package

The library ships as one signed package in the catalog published at
<https://lpreimesberger.github.io/binaric-json>. Trust keys are committed in
[`keys/`](keys/).

| field | value |
| --- | --- |
| package | `binaric-json` (seq 1) |
| bundle id | `91c5b07504de6f052ad598c4da8a128d31a37456cebab04165cb0c12bc936f72` |
| author fingerprint | `d330227ca04ca3303d74d0ba31b67f207725f0b8c671b6077db85fb6a218e023` |
| license | `MIT` |

```sh
binaric pkg search --index https://lpreimesberger.github.io/binaric-json \
  --trust keys/catalog.bpub.json
binaric pkg get d330227ca04ca3303d74d0ba31b67f207725f0b8c671b6077db85fb6a218e023/binaric-json \
  --index https://lpreimesberger.github.io/binaric-json \
  --trust keys/author.bpub.json --catalog-trust keys/catalog.bpub.json
```

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Creative Artistic Technology Camp.
