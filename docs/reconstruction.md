# How `ixayawto.klc` was reconstructed

The layout shipped for years as a compiled binary. Its source file was lost, so the source in this
repository was rebuilt from the binary and is published instead of another round of undocumented
builds.

## Where it came from

Distribution package version **1.0.3.4**, whole-archive `sha256`:

```
7494c6f1277119b709ced16e690215ddb3e2d2d1a1f1a72f09c278372ca7ea17
```

Each architecture folder of the package holds exactly one layout binary. The inherited file names are
not reproduced here (the project does not republish third-party names); the hashes below identify the
binaries, and any copy of the package can be checked against them:

| Architecture | `sha256` of the binary | `KBDTABLES` found at |
|---|---|---|
| `amd64` | `0aec153cd333d11f2af96775ac6af8ed6c1f119e48456a2c2a5017054a160584` | RVA `0x1000` |
| `i386` | `a7283f83b122e59bdd7da40d9901752df855543009290280e3b6dfb2fbf44e19` | RVA `0x1718` |
| `ia64` | `dfa6ad9b0b85da59e06bb7a3862f3ecc34af6d8ec2681e6900a37cd783ef3453` | RVA `0x29d0` |
| `wow64` | `54c4d643582abe35ec512d88d7a194096e779175e2d2b52858edcf38f4decf87` | RVA `0x19a8` |

## How

`kbd2klc.py` is a reader for the layout tables of the binary format (standard library only). It
locates `KBDTABLES` — through the `KbdLayerDescriptor` export on the three architectures whose stubs
match an x86/x64 pattern, by structural signature on `ia64` — and then decodes, in this order:

`pCharModifiers` (the `VK_TO_BIT` map, `wMaxModBits`, `ModNumber[]`), `pVkToWcharTable` (the
`VK_TO_WCHARS` tables, `cbSize == 2 + 2·n`), `pDeadKey`, `pKeyNames`, `pKeyNamesExt`, `pusVSCtoVK`,
`pVSCtoVK_E0`, `pVSCtoVK_E1`, `fLocaleFlags`. Every field is an absolute virtual address inside the
image, so the parser subtracts the image base; `wow64` is PE32 with 8-byte pointers (`__ptr64`), so the
pointer width is probed rather than inferred from the optional header.

Two findings worth recording, because both contradict a reading of the header that looks obvious:

* **`pCharModifiers` is the first field.** Reading the structure from `pVkToWcharTable` shifts
  everything by one pointer and makes `pDeadKey` appear to point at the char tables. It does not.
* **This layout has no dead keys.** `pDeadKey` is `NULL` in all four binaries, and the `0xF000` that
  fills the tables is `WCH_NONE` ("no character in this state"), not `WCH_DEAD` (`0xF001`). That is
  why `ixayawto.klc` carries no `DEADKEY` section: the section is conditional, not mandatory. The
  dead-key emitting path of the extractor exists and is covered by synthetic tables in the tests.

The `.klc` header follows the product decisions: `KBD ixayawto "IxayaWtoM"`, `COMPANY "Ixaya"`,
`LOCALENAME "en-US"`, `LOCALEID "00000409"`, `DESCRIPTIONS 0409 IxayaWtoM`.

The identifier was fixed at `ixayawto` (eight characters) by the product owner on 10 December 2026.
The first reconstruction carried `ixayawtom` (nine characters), which the compiler's eight-character
project-name limit could reject. The long name, *IxayaWtoM Keyboard*, lives in the README; the
identifier also names the DLL the compiler emits (`ixayawto.dll`).

## What could not be recovered

* **The author's comments.** The comments in the generated `.klc` are computed Unicode names, not the
  ones anyone wrote.
* **The order of the rows** and any grouping the author used.
* **The internal table grouping.** The binary splits the keys into four `VK_TO_WCHARS` tables of
  1, 2, 3 and 5 states; the `.klc` declares shift states, not tables, so a recompilation decides the
  grouping again by itself.
* **Nothing about behaviour is lost.** The `(virtual key, shift state) → character` grid, the `Cap`
  attributes and the scan-code maps are all reproduced and verified cell by cell. `KEYNAME_EXT`
  carries 20 of the 22 names of the binary: the two that contain a third-party mark are deliberately
  left undeclared (REPORT.md §6.5), and the operating system names those keys instead.

## How it is verified

Not by compiling — there is no compiler in this environment — but by decoding the `.klc` back and
diffing its grid against the binary's:

```
LAYOUT rows: 50, cells compared: 250
no differences
result: OK
```

Same result for the four architectures of the package, which also produce the same `.klc` byte for
byte: `sha256 7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9` (5 878 bytes).

```
python3 kbd2klc.py <binary> --verify ixayawto.klc
```

The limits are stated in `README.md` and `REPORT.md`: the file has never been compiled and the layout
has never been typed on. Table equivalence is what this reconstruction proves; a build is still
pending.
