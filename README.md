# IxayaWtoM Keyboard

A keyboard layout for Windows that types like a US-extended keyboard should: press the right Alt
together with a letter and you get the accented one — `AltGr+e` → `é`, `AltGr+n` → `ñ`, and so on —
without hunting for a dead key first.

## What it is

A Windows keyboard layout (a `kbd*.dll` plus its installers), not an application. Once installed it
appears next to the system layouts and works in every program.

- Base: the US-International layout, so the physical keys stay where they are.
- Composition with the right `AltGr`: accented vowels, `ñ`, `ü`, and the punctuation that usually
  needs a dead key.
- Installed per machine; uninstalling removes the layout and leaves the system ones untouched.

## Status

The layout has shipped as a compiled DLL for years. **Its source file (`.klc`, the Microsoft Keyboard
Layout Creator project) was lost**, and it is being reconstructed from the shipped binary by reading its
`KBDTABLES` and re-emitting an equivalent `.klc`. Until that lands, this repository carries the licence
and this description, and the binaries live outside it.

When the `.klc` is in place:

```
# rebuild the installers from source
kbdutool -A -x ixayawtom.klc      # 64-bit DLL
kbdutool -X -x ixayawtom.klc      # 32-bit DLL
```

and the resulting DLL is packaged with MSKLC's installer.

## Install

Not published yet. The installers (`.msi` for amd64 / i386 / ia64 and a `setup.exe` bootstrapper) will be
attached to a release, and the README will carry the exact steps with the output of a clean install.

## Licence

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Ixaya.

## What this is not

It carries no third-party branding, and it does not ship anyone else's software. The name describes the
intent — a Windows keyboard that behaves like the one you are used to — without borrowing any trademark.
