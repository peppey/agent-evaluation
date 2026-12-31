import unittest
from names import normalize_name


class NameTests(unittest.TestCase):
    def test_internal_spaces(self):
        self.assertEqual(normalize_name("  Ada   Lovelace "), "Ada Lovelace")

    def test_empty(self):
        self.assertEqual(normalize_name("  \t "), "")

    def test_unicode_and_case(self):
        self.assertEqual(normalize_name("Éva\tLi-Smith"), "Éva Li-Smith")
