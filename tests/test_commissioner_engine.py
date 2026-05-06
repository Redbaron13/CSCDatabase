import unittest

from commissioner_engine import classify_vote_alignment, expand_commissioner_names


class CommissionerEngineTests(unittest.TestCase):
    def test_expand_commissioner_names_normalizes_aliases(self):
        self.assertEqual(
            expand_commissioner_names("Daniel W. O'Mullan (via telephone)"),
            ["Daniel W. O'Mullan"],
        )
        self.assertEqual(
            expand_commissioner_names("Delores Gorczyca"),
            ["Dolores Gorczyca"],
        )

    def test_expand_commissioner_names_splits_combined_name_row(self):
        self.assertEqual(
            expand_commissioner_names("Dolores Gorczyca Daniel W. O'Mullan"),
            ["Dolores Gorczyca", "Daniel W. O'Mullan"],
        )

    def test_classify_vote_alignment_for_yes_on_unfavorable_result(self):
        stats = classify_vote_alignment("yes", "unfavorable")
        self.assertEqual(stats["supports_final_result"], 1)
        self.assertEqual(stats["appellant_unfavorable_vote"], 1)
        self.assertEqual(stats["appellant_favorable_vote"], 0)

    def test_classify_vote_alignment_for_no_on_unfavorable_result(self):
        stats = classify_vote_alignment("no", "unfavorable")
        self.assertEqual(stats["dissenting_vote"], 1)
        self.assertEqual(stats["appellant_favorable_vote"], 1)
        self.assertEqual(stats["appellant_unfavorable_vote"], 0)

    def test_classify_vote_alignment_for_no_on_mixed_result(self):
        stats = classify_vote_alignment("no", "mixed")
        self.assertEqual(stats["dissenting_vote"], 1)
        self.assertEqual(stats["mixed_result_vote"], 1)


if __name__ == "__main__":
    unittest.main()
