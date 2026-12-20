# FEEDBACK: Binaric compiler/skill friction

Notes from building `binaric-json` (a 100% pure Binaric JSON library). None of
these blocked the work, but each cost a debugging cycle.

## 1. `binaric run` prints `results=[...]` on **stderr**, not stdout

`binaric run <file.sexpr> ...` emits the `results=[...]` line on stderr while
stdout is empty (exit code 0). A naive `subprocess` capture of stdout gets an
empty string. `binaric store run` prints a JSON object on stdout instead, so
the two runners have inconsistent result channels. The skill only shows
`store run` output; it would help to state that `binaric run` result lines go
to stderr.

## 2. `store run` has no `--fuel` flag; only `binaric run` does

`binaric store run <name> [--store <dir>] ...` treats `--fuel unlimited` as two
extra positional arguments (error: "program expects 1 argument(s), got 3").
Large inputs therefore cannot be run through the in-memory store runner; you
must use `binaric run <file.sexpr> --fuel unlimited` instead. It would be nice
for `store run` to accept `--fuel` too (or for the default fuel to be higher).

## 3. Default fuel (10,000 steps) is easy to exhaust with eager helpers

My first `value_at` helper invoked `scan_string` / `scan_literal` /
`scan_number` unconditionally and then selected the right result with nested
`if`s. That is idiomatic for pure dataflow, but it made a 64-deep-nesting
document blow the default fuel budget (each `scan_string` on a non-string
position scans to EOF). I had to rewrite it to dispatch lazily (only the
matching scanner runs). Worth a skill note: prefer lazy `if`-guarded calls
over "compute-all-then-select" in hot loop helpers.

## 4. `.sexpr` string literal escapes differ from JSON escapes

The `.sexpr` string parser supports `\\`, `\"`, `\n`, `\r`, `\t`, `\0`, and
`\u{...}` (a Rust-style unicode scalar escape). It does **not** support `\b`
or `\f`, and a bare `\u` is a parse error ("expected '{' after \\u"). To write
a JSON `\uXXXX` escape in a test constant you must double the backslash
(`"\\u0041"`). A short "string literal escapes" table in the skill would
prevent this confusion.

## 5. Unquoted shell heredocs silently corrupt backslashes

Not a Binaric issue, but it bit me: `cat > file <<EOF` collapses `\\` into
`\`, so test literals like `(const str "a\\\"b")` became `a\"b` (parse error
or wrong value). Use `<<'EOF'` for any `.sexpr` content containing backslashes.

## 6. Recursion via `@name` is not authorable in `.sexpr`

`binaric store put x.sexpr --name x` fails with "subgraph not found: x" when
`x.sexpr` calls `@x` (the name is not yet bound while it is being checked), and
there is no obvious fixpoint/self-reference spelling. The interpreter's test
suite exercises self-calls at the IR level, but the `.sexpr` surface cannot
express them. I avoided recursion entirely by encoding the open-container
stack in a single 64-bit mask (which also gives the required 64-level depth
limit for free). Documenting the intended way to write a recursive `.sexpr`
would be very useful.

## 7. `theta` auto-threading changes the output arity

Referencing an outer non-constant binding inside a `theta` body auto-threads it
as a loop invariant, which changes the number of values the `theta` produces
(e.g. a 2-state loop becomes a 4-output loop). The checker accepts a
mismatched destructuring and silently drops the threaded invariant. To keep
arity predictable I threaded every loop-invariant byte slice and length
explicitly in the state list, matching the existing library convention
("rebind every constant locally"). The skill should warn that auto-threading
changes result arity.

## 8. `buf_new` 65,535-byte cap confirmed; chunking is verbose

`buf_new` caps at 65535 bytes as documented. Writing a correct chunked builder
(≤ 32 KiB chunks, roll-over before the worst-case multi-byte unit, and slicing
the frozen chunk to the valid byte count before `bytes_concat`) is easy to get
wrong. A small "chunked output" recipe in the skill (with the freeze→slice→
concat idiom) would save time.

## 9. Sum return types need double parentheses

Confirmed from `binaric-primitives`: a bare `(sum ...)` in return position is
parsed as a list of return types. I avoided sum types entirely (all 22 roots
return `bool`/`i64`/`str` tuples), so this did not affect me, but it remains a
sharp edge worth a dedicated example in the skill.
