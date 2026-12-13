# IxayaWtoM Keyboard

A keyboard layout that sits next to the built-in ones: hold the right `Alt` and you get the accented
character directly — `AltGr+e` → `é`, `AltGr+n` → `ñ`, `AltGr+a` → `á` — instead of typing a dead key
first and then the letter.

**Name.** The product is **IxayaWtoM** (full name: *IxayaWtoM Keyboard*). The layout compiler limits
the project name to eight characters, so the source declares `KBD ixayawto` and the build emits
`ixayawto.dll`. This is the only place where the identifier is shortened; keys, characters, dead keys,
locale and copyright are unaffected.

## What is in this repository

| Path | What it is |
|---|---|
| `ixayawto.klc` | The layout source, rebuilt from the shipped binary. ASCII only. |
| `kbd2klc.py` | The extractor that produced it: binary → `.klc`, Python 3 standard library only. |
| `docs/reconstruction.md` | Where the source came from and what could not be recovered. |
| `docs/matrix.md` | The full `(virtual key, shift state) → character` grid read out of the binary. |
| `docs/model.json` | The decoded tables (modifiers, `VK_TO_WCHARS`, key names, scan maps) as JSON. |
| `REPORT.md` | The reconstruction report: measurements, rare cases, validation. |
| `tests/test_klc.py` | Tests for the extractor, including the dead-key path this layout does not use. |

## Status: source rebuilt, verified by table comparison

The source file was lost and the layout shipped as a compiled binary. `ixayawto.klc` was reconstructed
by decoding `KBDTABLES` out of that binary. It is a **functional equivalent, not the original file**:
the author's comments, the row order and the internal grouping of tables are gone.

The reconstruction is verified by comparing tables, not by compiling: there is no compiler in this
environment, so what is proven is that the grid the `.klc` describes is identical, cell by cell, to the
grid in the binary.

| Check | Result |
|---|---|
| `LAYOUT` rows | 50 |
| Cells compared, binary vs `.klc` | 250 |
| Differences | 0 |
| Architectures of the shipped package (`amd64`, `i386`, `ia64`, `wow64`) | 4/4 produce the same file, byte for byte |
| `sha256` of the reconstructed `.klc`, all four | `7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9` |
| Size | 5 878 bytes |
| Extractor tests | 5/5 pass |

What is **not** verified: the file has not been compiled and the layout has not been typed on. Table
equivalence is the strongest statement that can be made without the compiler, and that is all this
table claims.

## Build

```sh
kbdutool -u -m ixayawto.klc      # AMD64 DLL (64-bit)
kbdutool -u -x ixayawto.klc      # x86 DLL (32-bit)
```

`kbdutool` is the command-line compiler of the layout editor. `-u` selects a Unicode source, which is
what this file is: every non-ASCII cell is written as a hex code point. `-m` builds for AMD64 and `-x`
for x86 (`x86` is the tool's default); mind that `-a` (lower case) means *non-Unicode*, the opposite of
what is wanted here. The shipped package also carried IA64 and WOW64 binaries: `-i` builds IA64, and
`-o` builds WOW64 on the versions whose help lists it (3.40 does, 3.13 does not).

The switches above are the ones in the tool's own `-?` help. It is not available here, so this block
has not been executed — which is why the evidence above is a table comparison and not a build log.
Once a DLL is built from this source, it is packaged with that editor's installer.

## Install

**Nothing to install yet.** No DLL has been built from this source, so there is no installer produced
from it. The installers of the shipped 1.0.3.4 distribution predate this source, are not rebuilt from
it, and are not attached to this repository either.

The source itself is one command away:

```sh
git clone https://github.com/Ixaya/ixayawtom.git
```

When a build exists and has been typed on, this section will carry the exact install steps and the
output of a clean install. Until then it stays empty rather than describing a download that does not
exist.

## Reproduce the source from the binary

The distribution package is not modified: work on a copy. The commands use wildcards because each
architecture folder of the package holds exactly one binary, and this way the inherited file names are
not reproduced here.

```sh
cp -r <package-1.0.3.4> /tmp/pkg

python3 kbd2klc.py /tmp/pkg/amd64/*.dll -o ixayawto.klc
```

All four binaries of the package give the same file:

```sh
for a in amd64 i386 ia64 wow64; do
    python3 kbd2klc.py /tmp/pkg/$a/*.dll -o /tmp/ixayawto-$a.klc
done
sha256sum /tmp/ixayawto-*.klc
# 7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  (all four)
```

`i386` and `wow64` are PE32 and the extractor parses that format itself. `wow64` is the awkward one:
PE32 with 8-byte pointers inside the tables, so the pointer width is probed instead of inferred from
the header. `ia64` cannot be followed through its descriptor stub with the x86/x64 patterns, so its
tables are located by structural signature and accepted because the output is identical to the other
three.

## Validate

```sh
python3 kbd2klc.py /tmp/pkg/amd64/*.dll --verify ixayawto.klc
```

The verifier re-reads the `.klc`, rebuilds its `(key, state) → character` grid and diffs it against the
binary's. It also runs the structural checks a compiler would: declared states, unique scan codes,
cells per row, known `Cap` values, dead keys that have their section. Result: 50 rows, 250 cells,
0 differences, `result: OK`.

Regenerate the published grid and model with:

```sh
python3 kbd2klc.py <binary> -o /tmp/out.klc --matrix docs/matrix.md --model docs/model.json
```

The `source` field of `docs/model.json` records the path of the binary it was dumped from, so
regenerating it from another copy changes that one field and nothing else.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

They cover the dead-key path with synthetic tables (this layout has none, so the real binary cannot
exercise it), the filtering of third-party marks out of key names, and the round trip of `.klc` cells.

## Licence

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Ixaya.

## What this is not

It carries no third-party branding, and it does not ship anyone else's software. The name describes
the intent — a layout with direct access to the accented characters — without borrowing any trademark.
