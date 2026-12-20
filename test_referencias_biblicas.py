"""Regression fixtures are synthetic references, never fabricated production data."""
import unittest
from referencias_biblicas import parse_reference, canonical_reference


class ReferenceGrammar(unittest.TestCase):
    def test_cross_chapter_does_not_read_42_in_chapter_18(self):
        ref = parse_reference('Jn 18, 1-19, 42')
        self.assertEqual(ref.chapters, (18, 19))
        self.assertTrue(ref.contains_whole(18, 40))
        self.assertTrue(ref.contains_whole(19, 42))
        self.assertFalse(ref.contains_whole(19, 43))
        self.assertFalse(ref.contains_whole(17, 26))

    def test_discontinuous_segments(self):
        ref = parse_reference('Jn 1, 6-8.19-28')
        self.assertTrue(ref.contains_whole(1, 7))
        self.assertTrue(ref.contains_whole(1, 25))
        self.assertFalse(ref.contains_whole(1, 15))

    def test_comma_separated_verses_keep_cross_chapter_semantics(self):
        self.assertEqual(canonical_reference('Mt 21,33-43,45-46'), 'Mt 21, 33-43.45-46')
        self.assertEqual(canonical_reference('Mt 10,34-11,1'), 'Mt 10, 34-11,1')
        self.assertEqual(canonical_reference('Lc 1,1,2'), 'Lc 1, 1.2')

    def test_semicolon_chapters_and_unicode_dash(self):
        ref = parse_reference('Lc 1, 26–38; 2, 1–14')
        self.assertEqual(ref.chapters, (1, 2))
        self.assertTrue(ref.contains_whole(2, 10))
        self.assertFalse(ref.contains_whole(1, 39))

    def test_whole_verses_only_at_partial_bounds(self):
        ref = parse_reference('Lc 1, 26b-28ab.30.35-38c')
        self.assertFalse(ref.contains_whole(1, 26))
        self.assertTrue(ref.contains_whole(1, 27))
        self.assertFalse(ref.contains_whole(1, 28))
        self.assertTrue(ref.contains_whole(1, 30))
        self.assertTrue(ref.contains_whole(1, 37))
        self.assertFalse(ref.contains_whole(1, 38))

    def test_cross_chapter_partial_edges(self):
        ref = parse_reference('Mt 26, 14b-27, 66a')
        self.assertFalse(ref.contains_whole(26, 14))
        self.assertTrue(ref.contains_whole(26, 15))
        self.assertTrue(ref.contains_whole(27, 1))
        self.assertFalse(ref.contains_whole(27, 66))

    def test_suffix_and_first_segment_after_cross_chapter(self):
        ref = parse_reference('Lc 1, 78-2, 3.8-12')
        self.assertTrue(ref.contains_whole(2, 10))
        self.assertFalse(ref.contains_whole(1, 10))
        self.assertFalse(ref.contains_whole(2, 6))

    def test_reject_ambiguous_malformed_or_reversed(self):
        for value in ('Mt 0, 1', 'Jn 22, 1', 'Lc 1, 0-5', 'Mc 2, 8-1',
                      'Jn 19, 1-18, 42', 'Lc 1, 1,,2', 'Lc 1, 1 y 2',
                      'Lc 1, 1bb', 'Lc 1, 2c-2a', 'Mt 1,', 'Lc 1, 1..2',
                      'Jn 1, 3 OR 1=1', '', None, 'Sal 1, 1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_reference(value)


if __name__ == '__main__':
    unittest.main()
