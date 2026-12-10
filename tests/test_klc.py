#!/usr/bin/env python3
"""Unit tests for the .klc reconstruction that do not need a real DLL.

The layout in the shipped package has no dead keys (pDeadKey is NULL), so the
dead-key path of the generator is exercised here with a synthetic table set.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

import kbd2klc as K


def synthetic_model():
    """A two-key layout: '4' is dead in Shift, 'a' is plain."""
    vsc = [0] * 0x30
    vsc[0x01] = 0x001B                      # Esc
    vsc[0x05] = 0x0034                      # '4'
    vsc[0x1E] = 0x0041                      # 'A'
    return dict(
        rva=0x1000, arch='synthetic', ptr=8, found_by='test', source='<memory>',
        pe='<memory>',
        fLocaleFlags=0x00000001, nLgMax=0, cbLgEntry=0,
        pCharModifiers=dict(rva=0x1080, pVkToBit=0x1070, wMaxModBits=7,
                            ModNumber=[0, 1, 2, 15, 15, 15, 3, 4],
                            vk_to_bit=[(0x10, 1), (0x11, 2), (0x12, 4)]),
        pVkToWcharTable=[dict(
            rva=0x1100, nModifications=5, cbSize=12,
            entries=[
                dict(vk=0x34, attrs=0, wch=[0x34, K.WCH_DEAD,
                                            K.WCH_NONE, K.WCH_NONE, K.WCH_NONE]),
                dict(vk=K.VK_DEAD_ROW, attrs=0, wch=[K.WCH_NONE, 0x00B4,
                                                     K.WCH_NONE, K.WCH_NONE,
                                                     K.WCH_NONE]),
                dict(vk=0x41, attrs=1, wch=[0x61, 0x41, K.WCH_NONE,
                                            K.WCH_NONE, K.WCH_NONE]),
            ])],
        deadkeys=[dict(base=0x61, dead=0x00B4, composed=0x00E1, flags=1),
                  dict(base=0x65, dead=0x00B4, composed=0x00E9, flags=1)],
        pKeyNames=[dict(vsc=0x01, name='Esc')],
        pKeyNamesExt=[dict(vsc=0x5B, name='Left Windows'),
                      dict(vsc=0x47, name='Home')],
        pKeyNamesDead=['\u0301'],
        pusVSCtoVK=vsc, bMaxVSCtoVK=0x2F,
        pVSCtoVK_E0=[], pVSCtoVK_E1=[],
    )


META = dict(id='testid', name='Test Layout', copyright='(c) test',
            company='Test', localename='en-US', localeid='00000409',
            version='1.0', description='Test Layout',
            languagename='English (United States)', langid='0409')


class DeadKeyRoundTrip(unittest.TestCase):
    def setUp(self):
        self.model = synthetic_model()
        self.text, self.emitted, self.skipped = K.build_klc(self.model, META)

    def test_dead_cell_and_sections(self):
        self.assertIn('00b4@', self.text)
        self.assertIn('DEADKEY\t00b4', self.text)
        self.assertIn('0061\t00e1\t// LATIN SMALL LETTER A -> '
                      'LATIN SMALL LETTER A WITH ACUTE', self.text)
        self.assertIn('KEYNAME_DEAD', self.text)

    def test_round_trip_has_no_differences(self):
        parsed = K.parse_klc(self.text)
        cells, _attrs, states, dead = K.matrix(self.model)
        for key, dead_char in dead.items():
            cells[key] = (K.WCH_DEAD, dead_char)
        self.assertEqual(parsed['states'], states)
        diffs, only_dll, only_klc = K.compare(cells, parsed['cells'])
        self.assertEqual(diffs, [])
        self.assertEqual(only_klc, [])
        self.assertEqual(only_dll, [])          # 0x34 and 0x41 both emitted
        self.assertEqual(K.lint(self.model, parsed, self.emitted), [])

    def test_obligatory_sections(self):
        for section in ('KBD', 'COPYRIGHT', 'COMPANY', 'LOCALENAME',
                        'LOCALEID', 'VERSION', 'SHIFTSTATE', 'LAYOUT',
                        'DEADKEY', 'KEYNAME', 'DESCRIPTIONS', 'ENDKBD'):
            self.assertIn('\n%s' % section, '\n' + self.text)


class Naming(unittest.TestCase):
    def test_third_party_marks_never_reach_the_klc(self):
        text, _e, _s = K.build_klc(synthetic_model(), META)
        self.assertNotIn('Windows', text)
        self.assertNotIn('Left Windows', text)
        self.assertIn('47\tHome', text)         # the other names survive

    def test_cells(self):
        self.assertEqual(K.cell_literal(0x31), '1')
        self.assertEqual(K.cell_literal(0x51), 'Q')
        self.assertEqual(K.cell_literal(0x20), '0020')
        self.assertEqual(K.cell(K.WCH_NONE), '-1')
        self.assertEqual(K.parse_cell('-1'), K.WCH_NONE)
        self.assertEqual(K.parse_cell('0021'), 0x21)
        self.assertEqual(K.parse_cell('q'), ord('q'))
        self.assertEqual(K.parse_cell('00b4@'), (K.WCH_DEAD, 0xB4))


if __name__ == '__main__':
    unittest.main()
