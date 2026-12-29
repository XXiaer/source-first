import unittest
from scripts._review import next_action


class Review(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(next_action(True, 0), 'repair')
        self.assertEqual(next_action(True, 1), 'repair')
        self.assertEqual(next_action(True, 2), 'qualify')
        self.assertEqual(next_action(False, 2), 'deliver')
        self.assertEqual(next_action(True, 1, changed=False), 'qualify')
        self.assertEqual(next_action(False, 0, cancelled=True), 'stop')
        with self.assertRaises(ValueError):
            next_action(True, -1)
