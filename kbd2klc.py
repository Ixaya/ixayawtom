#!/usr/bin/env python3
"""Reconstruct a .klc (MSKLC source) from a compiled keyboard layout DLL.

Reads KBDTABLES out of a PE32/PE32+ layout DLL and writes an equivalent .klc:
the modifier map, every VK_TO_WCHARS table, dead keys, key names and the
scan-code tables.  Standard library only, no third-party modules.

    python3 kbd2klc.py layout.dll -o ixayawto.klc
    python3 kbd2klc.py layout.dll --verify ixayawto.klc
    python3 kbd2klc.py layout.dll --matrix matrix.md --model model.json

The .klc produced is a *functional* equivalent of the binary: it reproduces
every (virtual key, shift state) -> character mapping, the dead keys and the
key names.  It cannot reproduce the author's comments, the file layout or the
way the compiler grouped keys into N-modification tables.
"""

import argparse
import json
import struct
import sys
import unicodedata

# --------------------------------------------------------------------------
# kbd.h constants
# --------------------------------------------------------------------------
WCH_NONE = 0xF000
WCH_DEAD = 0xF001
WCH_LGTR = 0xF002
WCH_TERM = 0x0000
SHFT_INVALID = 0x0F

CAPLOK = 0x01
SGCAPS = 0x02
CAPLOKALTGR = 0x04
KANALOK = 0x08
GRPSELTAP = 0x80

KBDEXT = 0x0100
KBDMULTIVK = 0x0200
KBDSPECIAL = 0x0400
KBDNUMPAD = 0x0800
KBDUNICODE = 0x1000
KBDBREAK = 0x8000
VK_FLAGS = 0xFF00

VK_DEAD_ROW = 0xFF          # VK_TO_WCHARS entry holding the dead chars of the
                            # previous key (kbd.h: "VirtualKey -1")

# Project metadata written into the .klc header.  Overridable from the CLI.
# KBDID is the compiler's project name: it is limited to eight characters and
# it also names the DLL the compiler emits, so the source file follows it.
NAME = 'IxayaWtoM'
KBDID = 'ixayawto'
COPYRIGHT = '(c) 2026 Ixaya'
COMPANY = 'Ixaya'
LOCALENAME = 'en-US'
LOCALEID = '00000409'
VERSION = '1.0'
DESCRIPTION = 'IxayaWtoM'
LANGUAGENAME = 'English (United States)'
LANGID = '0409'

# .klc virtual key names, as the compiler spells them (no VK_ prefix).
VK_NAMES = {
    0x01: 'LBUTTON', 0x02: 'RBUTTON', 0x03: 'CANCEL', 0x04: 'MBUTTON',
    0x05: 'XBUTTON1', 0x06: 'XBUTTON2', 0x08: 'BACK', 0x09: 'TAB',
    0x0C: 'CLEAR', 0x0D: 'RETURN', 0x10: 'SHIFT', 0x11: 'CONTROL',
    0x12: 'MENU', 0x13: 'PAUSE', 0x14: 'CAPITAL', 0x1B: 'ESCAPE',
    0x20: 'SPACE', 0x21: 'PRIOR', 0x22: 'NEXT', 0x23: 'END', 0x24: 'HOME',
    0x25: 'LEFT', 0x26: 'UP', 0x27: 'RIGHT', 0x28: 'DOWN', 0x29: 'SELECT',
    0x2A: 'PRINT', 0x2B: 'EXECUTE', 0x2C: 'SNAPSHOT', 0x2D: 'INSERT',
    0x2E: 'DELETE', 0x2F: 'HELP', 0x5B: 'LWIN', 0x5C: 'RWIN', 0x5D: 'APPS',
    0x5F: 'SLEEP', 0x60: 'NUMPAD0', 0x61: 'NUMPAD1', 0x62: 'NUMPAD2',
    0x63: 'NUMPAD3', 0x64: 'NUMPAD4', 0x65: 'NUMPAD5', 0x66: 'NUMPAD6',
    0x67: 'NUMPAD7', 0x68: 'NUMPAD8', 0x69: 'NUMPAD9', 0x6A: 'MULTIPLY',
    0x6B: 'ADD', 0x6C: 'SEPARATOR', 0x6D: 'SUBTRACT', 0x6E: 'DECIMAL',
    0x6F: 'DIVIDE', 0x90: 'NUMLOCK', 0x91: 'SCROLL',
    0xA0: 'LSHIFT', 0xA1: 'RSHIFT', 0xA2: 'LCONTROL', 0xA3: 'RCONTROL',
    0xA4: 'LMENU', 0xA5: 'RMENU', 0xBA: 'OEM_1', 0xBB: 'OEM_PLUS',
    0xBC: 'OEM_COMMA', 0xBD: 'OEM_MINUS', 0xBE: 'OEM_PERIOD', 0xBF: 'OEM_2',
    0xC0: 'OEM_3', 0xDB: 'OEM_4', 0xDC: 'OEM_5', 0xDD: 'OEM_6',
    0xDE: 'OEM_7', 0xDF: 'OEM_8', 0xE1: 'OEM_AX', 0xE2: 'OEM_102',
}
for _c in range(0x30, 0x3A):                     # digits: VK '1'..'0'
    VK_NAMES[_c] = chr(_c)
for _c in range(0x41, 0x5B):                     # letters A..Z
    VK_NAMES[_c] = chr(_c)
for _i in range(24):                             # F1..F24
    VK_NAMES[0x70 + _i] = 'F%d' % (_i + 1)

# Keys the compiler always supplies from its own template: no .klc LAYOUT row
# exists for them (the compiler's own exports never contain one) and their
# characters are not layout data.
COMPILER_BUILTIN_VKS = frozenset(
    [0x03, 0x08, 0x09, 0x0C, 0x0D, 0x1B,                     # CANCEL BACK TAB
     0x6A, 0x6B, 0x6C, 0x6D, 0x6F] +                         # numpad operators
    list(range(0x60, 0x6A)))                                 # NUMPAD0..9

# The numpad Delete key doubles as the decimal separator; the .klc names its
# scan code DECIMAL, so VK_DECIMAL lives at 0x53 and not in pusVSCtoVK.
DECIMAL_SCANCODE = 0x53
SC_TO_VK_OVERRIDE = {0x6E: DECIMAL_SCANCODE}

# Words that must not appear in the published sources (third-party marks).
FORBIDDEN = ('windows', 'mac')

SHIFTSTATE_SUFFIX = {
    0: '',
    1: ' : Shft',
    2: ' :       Ctrl',
    3: ' : Shft  Ctrl',
    6: ' :       Ctrl Alt',
    7: ' : Shft  Ctrl Alt',
}


class PeError(Exception):
    pass


# --------------------------------------------------------------------------
# PE parsing (PE32 and PE32+)
# --------------------------------------------------------------------------
class PE(object):
    def __init__(self, path):
        with open(path, 'rb') as fh:
            self.data = fh.read()
        self.path = path
        d = self.data
        if len(d) < 0x40 or d[:2] != b'MZ':
            raise PeError('not a PE file (no MZ header)')
        pe = u32(d, 0x3C)
        if d[pe:pe + 4] != b'PE\0\0':
            raise PeError('not a PE file (no PE signature)')
        coff = pe + 4
        self.machine = u16(d, coff)
        nsec = u16(d, coff + 2)
        opt_size = u16(d, coff + 16)
        opt = coff + 20
        self.magic = u16(d, opt)
        if self.magic == 0x20B:
            self.is64 = True
        elif self.magic == 0x10B:
            self.is64 = False
        else:
            raise PeError('unsupported optional header magic %#x' % self.magic)
        self.ptr = 8 if self.is64 else 4
        self.base = (u64(d, opt + 24) if self.is64 else u32(d, opt + 28))
        self.export_rva = u32(d, opt + (112 if self.is64 else 96))
        self.sections = []
        table = opt + opt_size
        for i in range(nsec):
            off = table + i * 40
            name = d[off:off + 8].rstrip(b'\0').decode('ascii', 'replace')
            vsize, vaddr = struct.unpack_from('<II', d, off + 8)
            rawsize, rawptr = struct.unpack_from('<II', d, off + 16)
            self.sections.append(dict(name=name, vaddr=vaddr, vsize=vsize,
                                      rawptr=rawptr, rawsize=rawsize))

    @property
    def arch(self):
        return {0x8664: 'amd64', 0x14C: 'i386', 0x200: 'ia64',
                0xAA64: 'arm64'}.get(self.machine, 'machine %#x' % self.machine)

    def describe(self):
        return '%s %s, ImageBase %#x, %d sections' % (
            self.arch, 'PE32+' if self.is64 else 'PE32', self.base,
            len(self.sections))

    def read(self, rva, size):
        off = self.offset(rva)
        if off is None or off + size > len(self.data):
            raise PeError('RVA %#x (+%d) is outside the image' % (rva, size))
        return self.data[off:off + size]

    def offset(self, rva):
        for s in self.sections:
            if s['vaddr'] <= rva < s['vaddr'] + max(s['vsize'], s['rawsize']):
                delta = rva - s['vaddr']
                if delta < s['rawsize']:
                    return s['rawptr'] + delta
                return None
        return None

    def in_image(self, rva):
        return self.offset(rva) is not None

    def section_ranges(self):
        for s in self.sections:
            yield s['vaddr'], s['vaddr'] + max(s['vsize'], s['rawsize'])

    def exports(self):
        out = {}
        if not self.export_rva or not self.in_image(self.export_rva):
            return out
        blk = self.read(self.export_rva, 40)
        nnames = u32(blk, 24)
        funcs_rva, names_rva, ords_rva = struct.unpack_from('<III', blk, 28)
        for i in range(nnames):
            name_rva = u32(self.read(names_rva + i * 4, 4), 0)
            off = self.offset(name_rva)
            if off is None:
                continue
            end = self.data.index(b'\0', off)
            name = self.data[off:end].decode('ascii', 'replace')
            ordinal = u16(self.read(ords_rva + i * 2, 2), 0)
            out[name] = u32(self.read(funcs_rva + ordinal * 4, 4), 0)
        return out


def u16(b, o):
    return struct.unpack_from('<H', b, o)[0]


def u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def u64(b, o):
    return struct.unpack_from('<Q', b, o)[0]


def i32(b, o):
    return struct.unpack_from('<i', b, o)[0]


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def pval(pe, raw):
    """KBDTABLES fields hold absolute virtual addresses; convert to an RVA."""
    return raw - pe.base if raw >= pe.base else raw


# --------------------------------------------------------------------------
# KBDTABLES decoding
# --------------------------------------------------------------------------
def read_widez(pe, rva, limit=256):
    out = []
    off = pe.offset(rva)
    if off is None:
        raise PeError('string RVA %#x outside image' % rva)
    for i in range(limit):
        w = u16(pe.data, off + i * 2)
        if w == 0:
            return ''.join(out)
        out.append(chr(w))
    raise PeError('unterminated wide string at %#x' % rva)


def read_modifiers(pe, rva, ptr):
    """MODIFIERS { PVK_TO_BIT pVkToBit; WORD wMaxModBits; BYTE ModNumber[] }"""
    head = pe.read(rva, ptr + 2)
    pvktobit = pval(pe, int.from_bytes(head[:ptr], 'little'))
    maxmod = u16(head, ptr)
    if maxmod > 64:
        raise PeError('wMaxModBits %d out of range' % maxmod)
    numbers = list(pe.read(rva + ptr + 2, maxmod + 1))
    vk_to_bit = []
    if pvktobit:
        off = pe.offset(pvktobit)
        if off is None:
            raise PeError('pVkToBit %#x outside image' % pvktobit)
        for i in range(32):
            vk, bit = pe.data[off + i * 2], pe.data[off + i * 2 + 1]
            if vk == 0:
                break
            vk_to_bit.append((vk, bit))
    return dict(rva=rva, pVkToBit=pvktobit, wMaxModBits=maxmod,
                ModNumber=numbers, vk_to_bit=vk_to_bit)


def read_vk_to_wchars(pe, rva, nmod, cbsize):
    """Array of VK_TO_WCHARS<n> { BYTE VirtualKey; BYTE Attributes; WCHAR wch[n] }"""
    entries = []
    off = pe.offset(rva)
    if off is None:
        raise PeError('VK_TO_WCHARS %#x outside image' % rva)
    for i in range(512):
        base = off + i * cbsize
        vk = pe.data[base]
        attrs = pe.data[base + 1]
        if vk == 0:
            return entries
        wch = list(struct.unpack_from('<%dH' % nmod, pe.data, base + 2))
        entries.append(dict(vk=vk, attrs=attrs, wch=wch))
    raise PeError('VK_TO_WCHARS at %#x not terminated' % rva)


def read_vk_to_wchar_table(pe, rva, ptr):
    """Array of VK_TO_WCHAR_TABLE { PVK_TO_WCHARS1 pVkToWchars; BYTE nMod; BYTE cbSize }"""
    stride = align(ptr + 2, ptr)
    tables = []
    for i in range(64):
        blk = pe.read(rva + i * stride, stride)
        pvkwch = pval(pe, int.from_bytes(blk[:ptr], 'little'))
        nmod, cbsize = blk[ptr], blk[ptr + 1]
        if pvkwch == 0:
            return tables
        if not 1 <= nmod <= 10:
            raise PeError('nModifications %d at %#x' % (nmod, rva + i * stride))
        if cbsize != 2 + 2 * nmod:
            raise PeError('cbSize %d does not match nModifications %d at %#x'
                          % (cbsize, nmod, rva + i * stride))
        tables.append(dict(rva=pvkwch, nModifications=nmod, cbSize=cbsize,
                           entries=read_vk_to_wchars(pe, pvkwch, nmod, cbsize)))
    raise PeError('VK_TO_WCHAR_TABLE at %#x not terminated' % rva)


def read_deadkeys(pe, rva):
    """DEADKEY { DWORD dwBoth; WCHAR wchComposed; USHORT uFlags }, dwBoth == 0 ends."""
    out = []
    if not rva:
        return out
    for i in range(4096):
        both, composed, flags = struct.unpack('<IHH', pe.read(rva + i * 8, 8))
        if both == 0:
            return out
        out.append(dict(base=both & 0xFFFF, dead=both >> 16,
                        composed=composed, flags=flags))
    raise PeError('DEADKEY table at %#x not terminated' % rva)


def read_vsc_lpwstr(pe, rva, ptr):
    """VSC_LPWSTR { BYTE vsc; WCHAR *pwsz }; a null pointer ends the table."""
    out = []
    if not rva:
        return out
    stride = align(ptr + ptr, ptr)          # BYTE vsc + padding + pointer
    for i in range(512):
        blk = pe.read(rva + i * stride, stride)
        pwsz = pval(pe, int.from_bytes(blk[ptr:], 'little'))
        if pwsz == 0:
            return out
        out.append(dict(vsc=blk[0], name=read_widez(pe, pwsz)))
    raise PeError('VSC_LPWSTR table at %#x not terminated' % rva)


def read_vsc_to_vk(pe, rva):
    """VSC_VK { BYTE Vsc; USHORT Vk }; Vk == 0 ends the table."""
    out = []
    if not rva:
        return out
    for i in range(512):
        blk = pe.read(rva + i * 4, 4)
        vk = u16(blk, 2)
        if vk == 0:
            return out
        out.append(dict(vsc=blk[0], vk=vk))
    raise PeError('VSC_VK table at %#x not terminated' % rva)


def read_kbdtables(pe, rva, ptr=None):
    """KBDTABLES, laid out as in kbd.h (pCharModifiers first)."""
    ptr = ptr or pe.ptr
    if not pe.in_image(rva):
        raise PeError('KBDTABLES RVA %#x outside image' % rva)
    off_bmax = 7 * ptr
    off_e0 = align(off_bmax + 1, ptr)
    off_e1 = off_e0 + ptr
    off_flags = off_e1 + ptr
    off_lg = off_flags + 4
    head = pe.read(rva, off_lg + 2 + ptr)
    p_mod = pval(pe, int.from_bytes(head[0:ptr], 'little'))
    p_vk2wch = pval(pe, int.from_bytes(head[ptr:2 * ptr], 'little'))
    p_dead = pval(pe, int.from_bytes(head[2 * ptr:3 * ptr], 'little'))
    p_names = pval(pe, int.from_bytes(head[3 * ptr:4 * ptr], 'little'))
    p_names_ext = pval(pe, int.from_bytes(head[4 * ptr:5 * ptr], 'little'))
    p_names_dead = pval(pe, int.from_bytes(head[5 * ptr:6 * ptr], 'little'))
    p_vsc_to_vk = pval(pe, int.from_bytes(head[6 * ptr:7 * ptr], 'little'))
    bmax = head[off_bmax]
    p_e0 = pval(pe, int.from_bytes(head[off_e0:off_e1], 'little'))
    p_e1 = pval(pe, int.from_bytes(head[off_e1:off_flags], 'little'))

    model = dict(rva=rva, arch=pe.arch, ptr=ptr)
    model['fLocaleFlags'] = u32(head, off_flags)
    model['nLgMax'] = head[off_lg]
    model['cbLgEntry'] = head[off_lg + 1]
    model['pCharModifiers'] = read_modifiers(pe, p_mod, ptr)
    model['pVkToWcharTable'] = read_vk_to_wchar_table(pe, p_vk2wch, ptr)
    model['deadkeys'] = read_deadkeys(pe, p_dead)
    model['pKeyNames'] = read_vsc_lpwstr(pe, p_names, ptr)
    model['pKeyNamesExt'] = read_vsc_lpwstr(pe, p_names_ext, ptr)
    model['pKeyNamesDead'] = []
    if p_names_dead:
        for i in range(256):
            v = pval(pe, int.from_bytes(pe.read(p_names_dead + i * ptr, ptr),
                                        'little'))
            if v == 0:
                break
            model['pKeyNamesDead'].append(read_widez(pe, v))
    model['pusVSCtoVK'] = []
    if p_vsc_to_vk:
        model['pusVSCtoVK'] = list(struct.unpack_from(
            '<%dH' % (bmax + 1), pe.read(p_vsc_to_vk, (bmax + 1) * 2), 0))
    model['bMaxVSCtoVK'] = bmax
    model['pVSCtoVK_E0'] = read_vsc_to_vk(pe, p_e0)
    model['pVSCtoVK_E1'] = read_vsc_to_vk(pe, p_e1)
    return model


# --------------------------------------------------------------------------
# Locating KBDTABLES
# --------------------------------------------------------------------------
def tables_rva_from_export(pe):
    """Follow KbdLayerDescriptor -> KBDTABLES."""
    exports = pe.exports()
    if 'KbdLayerDescriptor' not in exports:
        raise PeError('export KbdLayerDescriptor not found')
    fn_rva = exports['KbdLayerDescriptor']
    code = pe.read(fn_rva, 16)
    if pe.machine == 0x8664 and code[1] == 0x8D and code[2] in (
            0x05, 0x0D, 0x15, 0x1D, 0x25, 0x2D, 0x35, 0x3D):
        # lea rax/rcx/rdx/rbx/rsp/rbp/rsi/rdi, [rip+disp32]
        return fn_rva + 7 + i32(code, 3), 'KbdLayerDescriptor lea rip+disp32'
    if pe.machine == 0x14C:
        if code[0] == 0xB8:                      # mov eax, imm32
            return u32(code, 1) - pe.base, 'KbdLayerDescriptor mov eax, imm32'
        if code[0] == 0xA1:                      # mov eax, [moffs32]
            return u32(code, 1) - pe.base, 'KbdLayerDescriptor mov eax, [addr]'
        if code[0] == 0x68:                      # push imm32
            return u32(code, 1) - pe.base, 'KbdLayerDescriptor push imm32'
    return None, None


def plausible(model):
    """Sanity gate for the scan fallback and the pointer-width probe."""
    try:
        bits = dict(model['pCharModifiers']['vk_to_bit'])
        if not (bits.get(0x10) == 1 and bits.get(0x11) == 2 and bits.get(0x12) == 4):
            return False
        if not model['pVkToWcharTable']:
            return False
        total = sum(len(t['entries']) for t in model['pVkToWcharTable'])
        return total >= 10
    except (PeError, struct.error, IndexError):
        return False


def width_candidates(pe):
    """Pointer widths worth trying.  A WOW64 layout is a PE32 file whose
    KBDTABLES uses 8-byte pointers (kbd.h: KBD_LONG_POINTER __ptr64), so the
    optional-header magic alone does not decide the width."""
    out = []
    for width in (pe.ptr, 8, 4):
        if width not in out:
            out.append(width)
    return out


def probe(pe, rva):
    """Decode KBDTABLES at rva, trying each plausible pointer width."""
    errors = []
    for width in width_candidates(pe):
        try:
            model = read_kbdtables(pe, rva, width)
        except (PeError, struct.error, IndexError) as exc:
            errors.append('%d-byte pointers: %s' % (width, exc))
            continue
        if plausible(model):
            return model
        errors.append('%d-byte pointers: implausible tables' % width)
    raise PeError('; '.join(errors))


def scan_for_tables(pe):
    """Last resort: find KBDTABLES by its shape.  Needed for architectures
    whose KbdLayerDescriptor thunk this tool does not decode (ia64)."""
    hits = []
    widths = width_candidates(pe)
    granularity = min(widths)
    for start, end in pe.section_ranges():
        for rva in range(start, end - max(widths), granularity):
            for width in widths:
                try:
                    candidate = read_kbdtables(pe, rva, width)
                except (PeError, struct.error, IndexError):
                    continue
                if plausible(candidate):
                    hits.append((sum(len(t['entries'])
                                     for t in candidate['pVkToWcharTable']),
                                 rva, width))
                    break
    if not hits:
        raise PeError('KBDTABLES not found by signature scan')
    hits.sort(reverse=True)
    if len(hits) > 1 and hits[0][0] == hits[1][0]:
        raise PeError('ambiguous KBDTABLES scan: %s'
                      % ', '.join('%#x (%d keys)' % (r, n) for n, r, _w in hits))
    return hits[0][1], hits[0][2], 'signature scan'


def load_model(path):
    pe = PE(path)
    rva, how = tables_rva_from_export(pe)
    note = how
    if rva is not None:
        try:
            model = probe(pe, rva)
        except PeError:
            rva = None
    if rva is None:
        rva, width, note = scan_for_tables(pe)
        model = read_kbdtables(pe, rva, width)
    model['found_by'] = note
    model['source'] = path
    model['pe'] = pe.describe()
    return pe, model


# --------------------------------------------------------------------------
# Model -> keys
# --------------------------------------------------------------------------
def key_table(model):
    """{vk: dict(attrs, wch, dead_wch)}.

    A VK_TO_WCHARS row whose VirtualKey is 0xFF carries the dead characters of
    the previous row (kbd.h: "VirtualKey -1"), one per shift state.
    """
    keys = {}
    previous = None
    for table in model['pVkToWcharTable']:
        for entry in table['entries']:
            if entry['vk'] == VK_DEAD_ROW:
                if previous is None:
                    raise PeError('dead-char row without a previous key')
                keys[previous]['dead_wch'] = entry['wch']
                continue
            keys[entry['vk']] = dict(attrs=entry['attrs'], wch=entry['wch'],
                                     dead_wch=None, table=table['rva'])
            previous = entry['vk']
    return keys


def shift_states(model):
    """Modifier bits that carry a real shift state, ordered by column.

    ModNumber[bits] is the wch[] column used for that shift state; SHFT_INVALID
    (0x0F) means "no character in this state".  The result maps bits -> column.
    """
    numbers = model['pCharModifiers']['ModNumber']
    valid = [(numbers[bits], bits) for bits in range(len(numbers))
             if numbers[bits] != SHFT_INVALID]
    valid.sort()
    for position, (column, _bits) in enumerate(valid):
        if column != position:
            raise PeError('ModNumber is not a dense ranking: %r' % (numbers,))
    return {bits: column for column, bits in valid}, [bits for _c, bits in valid]


def matrix(model):
    """{(vk, shiftstate): wch}, plus the key attributes and the dead keys.

    Cells of a table with fewer modifications than the layout has shift states
    are WCH_NONE, which is exactly what the keyboard layer does at run time.
    """
    keys = key_table(model)
    column_of, states = shift_states(model)
    cells = {}
    dead = {}
    for vk, key in keys.items():
        for bits, column in column_of.items():
            if column < len(key['wch']):
                wch = key['wch'][column]
            else:
                wch = WCH_NONE
            cells[(vk, bits)] = wch
            if wch == WCH_DEAD:
                if not key['dead_wch'] or column >= len(key['dead_wch']):
                    raise PeError('VK %02X is dead in state %d but has no '
                                  'dead-char row' % (vk, bits))
                dead[(vk, bits)] = key['dead_wch'][column]
    return cells, {vk: k['attrs'] for vk, k in keys.items()}, states, dead


def vk_scancode(model):
    """VK -> scan code, inverted from pusVSCtoVK with the flags stripped.

    Only distinct, plain entries are used: several keys share a scan code
    (Home/numpad 7) and the .klc LAYOUT row belongs to the key the table maps
    without flags.
    """
    out = {}
    for sc, raw in enumerate(model['pusVSCtoVK']):
        vk = raw & ~VK_FLAGS & 0xFF
        if vk in (0, 0xFF):
            continue
        out.setdefault(vk, sc)
    out.update(SC_TO_VK_OVERRIDE)
    return out


# --------------------------------------------------------------------------
# Model -> .klc
# --------------------------------------------------------------------------
def cell(value):
    return '-1' if value in (WCH_TERM, WCH_NONE) else '%04x' % value


def cell_literal(value):
    """Printed characters are written literally, everything else as hex."""
    if 0x30 <= value <= 0x39 or 0x41 <= value <= 0x5A or 0x61 <= value <= 0x7A:
        return chr(value)
    return cell(value)


def char_name(value):
    if value in (WCH_TERM, WCH_NONE):
        return '<none>'
    if value == WCH_DEAD:
        return '<dead key>'
    if value == WCH_LGTR:
        return '<ligature>'
    try:
        return unicodedata.name(chr(value))
    except (ValueError, KeyError):
        return '<U+%04X>' % value


def quoted(text):
    return text if ' ' not in text else '"%s"' % text


def forbidden(text):
    low = text.lower()
    return any(word in low for word in FORBIDDEN)


def build_klc(model, meta):
    """Render the decoded tables as .klc text.

    Only keys that a .klc LAYOUT row can carry are emitted; the compiler fills
    in the rest (see COMPILER_BUILTIN_VKS).  Returns (text, emitted, skipped).
    """
    cells, attrs, states, dead = matrix(model)
    codes = vk_scancode(model)
    dead_tables = {}
    for entry in model['deadkeys']:
        dead_tables.setdefault(entry['dead'], []).append(entry)

    lines = []
    out = lines.append
    out('KBD\t%s\t"%s"' % (meta['id'], meta['name']))
    out('')
    out('COPYRIGHT\t"%s"' % meta['copyright'])
    out('')
    out('COMPANY\t"%s"' % meta['company'])
    out('')
    out('LOCALENAME\t"%s"' % meta['localename'])
    out('')
    out('LOCALEID\t"%s"' % meta['localeid'])
    out('')
    out('VERSION\t%s' % meta['version'])
    out('')
    out('SHIFTSTATE')
    out('')
    for position, bits in enumerate(states):
        out('%d\t//Column %d%s' % (bits, 4 + position,
                                   SHIFTSTATE_SUFFIX.get(bits, '')))
    out('')
    out("LAYOUT\t\t;an extra '@' at the end is a dead key")
    out('')
    out('//SC\tVK_\t\tCap\t' + '\t'.join(str(b) for b in states))
    out('//--\t----\t\t----\t' + '\t'.join('----' for _ in states))
    out('')

    rows = []
    emitted = []
    skipped = []
    for vk in sorted({k[0] for k in cells}):
        if vk in COMPILER_BUILTIN_VKS:
            skipped.append((vk, 'built in by the compiler'))
            continue
        if vk not in codes:
            skipped.append((vk, 'no base scan code (extended key only)'))
            continue
        sc = codes[vk]
        if attrs[vk] & SGCAPS:
            raise PeError('VK %02X uses SGCAPS: the two-row .klc form is not '
                          'implemented' % vk)
        body = []
        comments = []
        for bits in states:
            wch = cells[(vk, bits)]
            if wch == WCH_DEAD:
                dead_char = dead[(vk, bits)]
                body.append('%04x@' % dead_char)
                comments.append('%s (dead)' % char_name(dead_char))
            else:
                body.append(cell_literal(wch))
                comments.append(char_name(wch))
        rows.append((sc, '%02x\t%s\t%d\t%s\t\t// %s' % (
            sc, VK_NAMES.get(vk, 'VK_%02X' % vk), attrs[vk],
            '\t'.join(body), ', '.join(comments))))
        emitted.append((vk, sc))
    rows.sort()
    for _sc, line in rows:
        out(line)
    out('')

    for dead_char in sorted(dead_tables):
        out('DEADKEY\t%04x' % dead_char)
        out('')
        for entry in sorted(dead_tables[dead_char],
                            key=lambda e: e['base']):
            out('%04x\t%04x\t// %s -> %s' % (
                entry['base'], entry['composed'],
                char_name(entry['base']), char_name(entry['composed'])))
        out('')

    for header, victims in (('KEYNAME', model['pKeyNames']),
                            ('KEYNAME_EXT', model['pKeyNamesExt'])):
        if not victims:
            continue
        out(header)
        out('')
        for entry in victims:
            if forbidden(entry['name']):
                continue              # third-party mark: leave the name unset
            out('%02x\t%s' % (entry['vsc'], quoted(entry['name'])))
        out('')

    if dead_tables:
        out('KEYNAME_DEAD')
        out('')
        names = {}
        for entry in model['pKeyNamesDead']:
            names[ord(entry[0])] = entry
        for dead_char in sorted(dead_tables):
            label = names.get(dead_char, char_name(dead_char))
            out('%04x\t"%s"' % (dead_char, label))
        out('')

    out('DESCRIPTIONS')
    out('')
    out('%s\t%s' % (meta['langid'], meta['description']))
    out('LANGUAGENAMES')
    out('')
    out('%s\t%s' % (meta['langid'], meta['languagename']))
    out('ENDKBD')
    out('')
    return '\n'.join(lines), emitted, skipped


# --------------------------------------------------------------------------
# .klc -> matrix (validation without a compiler)
# --------------------------------------------------------------------------
def parse_klc(text):
    """Re-read a .klc and rebuild its (vk, shift state) -> character grid."""
    states = []
    cells = {}
    attrs = {}
    deadkeys = {}
    section = None
    current_dead = None
    for raw in text.splitlines():
        line = raw.split(';')[0].rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith('//'):
            continue
        fields = stripped.split()
        head = fields[0].upper()
        if head == 'DEADKEY':
            section = 'DEADKEY'
            current_dead = int(fields[1], 16)
            deadkeys.setdefault(current_dead, {})
            continue
        if head in ('KBD', 'COPYRIGHT', 'COMPANY', 'LOCALENAME', 'LOCALEID',
                    'VERSION', 'SHIFTSTATE', 'LAYOUT', 'KEYNAME',
                    'KEYNAME_EXT', 'KEYNAME_DEAD', 'DESCRIPTIONS',
                    'LANGUAGENAMES', 'LIGATURE', 'ENDKBD'):
            section = head
            continue
        if head == '-1':                     # SGCAPS continuation row
            continue
        if section == 'SHIFTSTATE':
            states.append(int(fields[0], 0))
        elif section == 'LAYOUT':
            vk = vk_from_name(fields[1])
            attrs[vk] = int(fields[2], 0)
            for bits, value in zip(states, fields[3:3 + len(states)]):
                cells[(vk, bits)] = parse_cell(value)
        elif section == 'DEADKEY':
            deadkeys[current_dead][int(fields[0], 16)] = parse_cell(fields[1])
    return dict(states=states, cells=cells, attrs=attrs, deadkeys=deadkeys)


def parse_cell(value):
    if value == '-1':
        return WCH_NONE
    dead = value.endswith('@')
    if dead:
        value = value[:-1]
    if len(value) == 1 and value.isalnum():
        number = ord(value)
    else:
        number = int(value, 16)
    return (WCH_DEAD, number) if dead else number


def vk_from_name(name):
    for vk, known in VK_NAMES.items():
        if known.lower() == name.lower():
            return vk
    raise PeError('unknown VK name %r in .klc' % name)


def compare(cells_dll, cells_klc):
    diffs = []
    for key in sorted(set(cells_dll) & set(cells_klc)):
        if cells_dll[key] != cells_klc[key]:
            diffs.append((key, cells_dll[key], cells_klc[key]))
    only_dll = sorted({k[0] for k in cells_dll} - {k[0] for k in cells_klc})
    only_klc = sorted({k[0] for k in cells_klc} - {k[0] for k in cells_dll})
    return diffs, only_dll, only_klc


def lint(model, parsed, emitted):
    """Structural checks a compiler would perform on the .klc."""
    problems = []
    codes = vk_scancode(model)
    seen = {}
    for vk, _sc in emitted:
        sc = codes[vk]
        if sc in seen:
            problems.append('scan code %02x used by %02X and %02X'
                            % (sc, seen[sc], vk))
        seen[sc] = vk
    _column_of, states = shift_states(model)
    if parsed['states'] != states:
        problems.append('SHIFTSTATE %s differs from the binary %s'
                        % (parsed['states'], states))
    for vk, bits in parsed['cells']:
        if bits not in parsed['states']:
            problems.append('VK %02X has a cell for undeclared state %d'
                            % (vk, bits))
    for vk, cap in parsed['attrs'].items():
        if cap not in (0, 1, 2, 4, 5):
            problems.append('VK %02X has an unknown Cap value %d' % (vk, cap))
    declared = {d for d in parsed['deadkeys']}
    used = {c[1] for c in parsed['cells'].values()
            if isinstance(c, tuple) and c[0] == WCH_DEAD}
    for missing in sorted(used - declared):
        problems.append('dead char %04X used in LAYOUT but has no DEADKEY '
                        'section' % missing)
    return problems


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def md_value(wch, is_dead_char=None):
    if is_dead_char is not None:
        return '%04X@ (dead)' % is_dead_char
    if wch == WCH_NONE:
        return '—'
    if wch < 0x20 or wch == 0x7F:
        return 'U+%04X' % wch
    if wch == 0x7C:
        # A bare '|' ends the markdown cell and breaks the whole table.
        return '\\| (U+007C)'
    return '%s (U+%04X)' % (chr(wch), wch)


def matrix_markdown(model):
    cells, attrs, states, dead = matrix(model)
    codes = vk_scancode(model)
    head = ['| VK | name | SC | Cap | ' + ' | '.join('state %d' % s for s in states) + ' |',
            '|---|---|---|---|' + '---|' * len(states)]
    lines = list(head)
    for vk in sorted({k[0] for k in cells}):
        values = []
        for bits in states:
            values.append(md_value(cells[(vk, bits)], dead.get((vk, bits))))
        sc = codes.get(vk)
        lines.append('| %02X | %s | %s | %d | %s |' % (
            vk, VK_NAMES.get(vk, '?'), '%02x' % sc if sc is not None else '—',
            attrs.get(vk, 0), ' | '.join(values)))
    return '\n'.join(lines)


def summarize(pe, model):
    mod = model['pCharModifiers']
    bits = ', '.join('%02x->%d' % pair for pair in mod['vk_to_bit'])
    lines = [
        'file        %s' % model['source'],
        'pe          %s' % model['pe'],
        'tables      %#x via %s (%d-byte pointers)' % (
            model['rva'], model['found_by'], model['ptr']),
        'modifiers   wMaxModBits %d  ModNumber %s' % (
            mod['wMaxModBits'], mod['ModNumber']),
        'vk_to_bit   %s' % bits,
        'char tables %s' % ', '.join(
            '%d keys x %d states (cbSize %d) at %#x' % (
                len(t['entries']), t['nModifications'], t['cbSize'], t['rva'])
            for t in model['pVkToWcharTable']),
        'dead keys   %d' % len(model['deadkeys']),
        'key names   %d base, %d ext, %d dead' % (
            len(model['pKeyNames']), len(model['pKeyNamesExt']),
            len(model['pKeyNamesDead'])),
        'scancodes   %d base entries (bMaxVSCtoVK %d), %d E0, %d E1' % (
            len(model['pusVSCtoVK']), model['bMaxVSCtoVK'],
            len(model['pVSCtoVK_E0']), len(model['pVSCtoVK_E1'])),
        'locale      fLocaleFlags %#06x  nLgMax %d  cbLgEntry %d' % (
            model['fLocaleFlags'], model['nLgMax'], model['cbLgEntry']),
    ]
    return '\n'.join(lines)


def model_json(model):
    keep = dict(model)
    keep.pop('pKeyNamesDead', None)
    keep['pusVSCtoVK'] = ['%04x' % v for v in model['pusVSCtoVK']]
    return json.dumps(keep, indent=1, sort_keys=True, ensure_ascii=False)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description='Reconstruct a .klc source from a compiled keyboard '
                    'layout DLL (PE32 / PE32+).')
    ap.add_argument('dll', help='layout DLL (PE32 or PE32+)')
    ap.add_argument('-o', '--output', help='write the reconstructed .klc here')
    ap.add_argument('--verify', metavar='KLC',
                    help='re-read this .klc and diff its grid against the DLL')
    ap.add_argument('--model', metavar='JSON', help='dump decoded tables as JSON')
    ap.add_argument('--matrix', metavar='MD',
                    help='write the (VK, shift state) grid as markdown')
    ap.add_argument('--name', default=NAME)
    ap.add_argument('--id', default=KBDID)
    ap.add_argument('--copyright', default=COPYRIGHT)
    ap.add_argument('--company', default=COMPANY)
    ap.add_argument('--localename', default=LOCALENAME)
    ap.add_argument('--localeid', default=LOCALEID)
    ap.add_argument('--version', default=VERSION)
    ap.add_argument('--description', default=DESCRIPTION)
    ap.add_argument('--languagename', default=LANGUAGENAME)
    ap.add_argument('--langid', default=LANGID)
    ap.add_argument('-q', '--quiet', action='store_true')
    args = ap.parse_args(argv)

    try:
        pe, model = load_model(args.dll)
    except (PeError, OSError) as exc:
        sys.stderr.write('error: %s\n' % exc)
        return 2

    if not args.quiet:
        print(summarize(pe, model))

    if args.model:
        with open(args.model, 'w', encoding='utf-8') as fh:
            fh.write(model_json(model) + '\n')
        if not args.quiet:
            print('model       -> %s' % args.model)

    if args.matrix:
        with open(args.matrix, 'w', encoding='utf-8') as fh:
            fh.write(matrix_markdown(model) + '\n')
        if not args.quiet:
            print('matrix      -> %s' % args.matrix)

    meta = dict(id=args.id, name=args.name, copyright=args.copyright,
                company=args.company, localename=args.localename,
                localeid=args.localeid, version=args.version,
                description=args.description, languagename=args.languagename,
                langid=args.langid)
    if len(meta['id']) > 8:
        sys.stderr.write('warning: KBD id %r has %d characters; the compiler '
                         'limits the project name to 8\n'
                         % (meta['id'], len(meta['id'])))

    emitted = []
    if args.output:
        try:
            text, emitted, skipped = build_klc(model, meta)
        except PeError as exc:
            sys.stderr.write('error: %s\n' % exc)
            return 2
        with open(args.output, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)
        if not args.quiet:
            print('klc         -> %s (%d bytes, %d LAYOUT rows)' % (
                args.output, len(text.encode()), len(emitted)))
            for vk, why in skipped:
                print('not in LAYOUT: %s (%02X) - %s'
                      % (VK_NAMES.get(vk, '?'), vk, why))

    if args.verify:
        cells_dll, _attrs, states, dead = matrix(model)
        with open(args.verify, encoding='utf-8') as fh:
            parsed = parse_klc(fh.read())
        for (vk, bits), dead_char in dead.items():
            cells_dll[(vk, bits)] = (WCH_DEAD, dead_char)
        diffs, only_dll, only_klc = compare(cells_dll, parsed['cells'])
        print('verify      %s' % args.verify)
        print('            shift states: binary %s / .klc %s'
              % (states, parsed['states']))
        print('            LAYOUT rows: %d, cells compared: %d'
              % (len(parsed['attrs']),
                 len(set(cells_dll) & set(parsed['cells']))))
        if diffs:
            print('            %d DIFFERENCE(S)' % len(diffs))
            for (vk, bits), left, right in diffs:
                print('            %s state %d: binary %s vs .klc %s'
                      % (VK_NAMES.get(vk, '%02X' % vk), bits, left, right))
        else:
            print('            no differences')
        if only_dll:
            print('            absent from .klc (expected: compiler built-ins):')
            for vk in only_dll:
                values = ', '.join(
                    char_name(cells_dll[(vk, b)]) for b in states)
                print('            %02X %-10s %s' % (
                    vk, VK_NAMES.get(vk, '?'), values))
        if only_klc:
            print('            only in .klc: %s'
                  % ', '.join('%s (%02X)' % (VK_NAMES.get(vk, '?'), vk)
                              for vk in only_klc))
        problems = lint(model, parsed, emitted or [(vk, 0) for vk in parsed['attrs']])
        for problem in problems:
            print('            LINT %s' % problem)
        ok = not diffs and not only_klc and not problems
        print('            result: %s' % ('OK' if ok else 'FAILED'))
        return 0 if ok else 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
