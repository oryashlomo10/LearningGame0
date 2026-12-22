import unittest

import pandas as pd

import m3_analysis


def small_dataset():
    rows = []
    for student in range(24):
        for skill in ("a", "b"):
            for opportunity in range(1, 5):
                correct = int((student + opportunity + (skill == "b")) % 3 != 0)
                rows.append({
                    "user_id": f"student-{student}",
                    "skill_id": skill,
                    "opportunity": opportunity,
                    "correct": correct,
                })
    return pd.DataFrame(rows)


class M3AnalysisTests(unittest.TestCase):
    def test_evaluation_uses_one_student_grouped_split_and_required_table(self):
        report = m3_analysis.evaluate(small_dataset())

        self.assertEqual(report["random_seed"], 42)
        self.assertEqual(report["train_rows"] + report["test_rows"], len(small_dataset()))
        self.assertEqual(report["train_students"] + report["test_students"], 24)
        self.assertEqual(
            set(report["models"]),
            {
                m3_analysis.BASELINE_NAME,
                m3_analysis.RULE_NAME,
                "Logistic Regression",
                "Decision Tree",
                "Random Forest",
            },
        )
        for result in report["results"].values():
            self.assertEqual(result["test_rows"], report["test_rows"])
            self.assertIn("missed_correct", result)
            self.assertIn("false_correct", result)
            self.assertIn("train_recall", result)

    def test_group_split_has_no_shared_students(self):
        data = m3_analysis._validate_data(small_dataset())

        train, test = m3_analysis._split_before_features(data)

        self.assertTrue(set(train["user_id"]).isdisjoint(test["user_id"]))

    def test_sample_is_reproducible_and_contains_no_student_identifiers(self):
        data = small_dataset()

        first = m3_analysis.evaluate(data)
        second = m3_analysis.evaluate(data)

        self.assertEqual(first["samples"], second["samples"])
        self.assertEqual(len(first["samples"]), 30)
        self.assertTrue(all("user_id" not in row for row in first["samples"]))

    def test_rare_class_sampling_is_balanced_before_randomization(self):
        test = pd.DataFrame({
            "prior_attempts": range(160),
            "prior_accuracy": [0.5] * 160,
            "correct": [1] * 145 + [0] * 15,
        })
        predictions = {
            name: pd.Series([1] * len(test), index=test.index)
            for name in m3_analysis.ALL_METHOD_NAMES
        }

        samples, method = m3_analysis._sample_test(
            test, predictions, m3_analysis.ALL_METHOD_NAMES
        )

        self.assertIn("15 rows from each class", method)
        self.assertEqual(len(samples), 30)
        self.assertEqual(sum(row["actual"] == 0 for row in samples), 15)

    def test_public_page_is_static_and_includes_required_sections(self):
        report = m3_analysis.evaluate(small_dataset())
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as folder:
            path = m3_analysis.build_html(report, Path(folder) / "index.html")
            page = path.read_text(encoding="utf-8")

        for expected in (
            "פספוסים (FN)",
            "התראות שווא (FP)",
            "30 דוגמאות אקראיות",
            "התאמת יתר",
            "דליפת מידע",
            "השלימו אתם לפני פרסום",
            "document",
        ):
            self.assertIn(expected, page)
        for name in report["models"]:
            self.assertIn(f'data-model="{name}"', page)
        self.assertNotIn("user_id", page)

    def test_missing_values_are_not_silently_accepted(self):
        data = small_dataset()
        data.loc[0, "skill_id"] = None

        with self.assertRaisesRegex(ValueError, "missing values"):
            m3_analysis.evaluate(data)


if __name__ == "__main__":
    unittest.main()
