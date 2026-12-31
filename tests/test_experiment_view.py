"""A purely local view must reproduce the numeric comparisons."""
from unittest import TestCase

from evals import experiment_view as view


class ReportChart(TestCase):
    def test_static_figure_shows_counts_and_full_interval(self):
        tab = view.host_panel()
        self.assertEqual(tab["groups"]["A"]["n"], 192)
        self.assertEqual(tab["groups"]["T"]["O"], 187)
        self.assertEqual(tab["differences"]["A"]["H"], [-5.21, -2.08, 0.52])
        self.assertEqual(tab["differences"]["A"]["O"], [-1.04, 1.56, 4.69])
        html = view.render([tab])
        self.assertIn("184", html)
        self.assertIn("187", html)
        self.assertIn("−2.08", html)
        self.assertIn('data-picture', html)
        self.assertNotIn("https://", html)
        self.assertNotIn("fetch(", html)
        self.assertNotIn("localStorage", html)

    def test_plain_text_cannot_terminate_rendered_markup(self):
        tab = view.host_panel()
        tab["note"] = "x</script><p>forged</p>"
        result = view.render([tab])
        self.assertNotIn("<p>forged</p>", result)
        self.assertEqual(result.count("</script>"), 1)
        self.assertLess(len(result.encode()), 60000)
