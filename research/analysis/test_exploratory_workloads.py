"""Section 16 of EXPLORATORY_RERUNS.md against numbers worked out by hand."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import exploratory_workloads as demand  # noqa: E402


class BatchJobs(unittest.TestCase):
    def test_share_of_requests_and_of_replica_work(self):
        # bursty: 1.5 of 37.5 requests; 12 of 28 + 16 + 12 work units
        requests, work = demand.batch_share("crud_bursty")
        self.assertAlmostEqual(requests, 1.5 / 37.5)
        self.assertAlmostEqual(work, 12.0 / 56.0)
        # steady: 0.8 of 28.8 requests; 6.4 of 22 + 12 + 6.4 work units
        requests, work = demand.batch_share("crud_steady")
        self.assertAlmostEqual(requests, 0.8 / 28.8)
        self.assertAlmostEqual(work, 6.4 / 40.4)

    def test_no_other_class_of_the_main_matrix_has_batch_jobs(self):
        self.assertEqual(demand.batch_classes(), ["crud_bursty", "crud_steady"])


class TraceTenants(unittest.TestCase):
    def test_mean_pairwise_correlation(self):
        rising = np.arange(6.0)
        self.assertAlmostEqual(demand.mean_pair_correlation(np.column_stack([rising, 2 * rising])), 1.0)
        self.assertAlmostEqual(demand.mean_pair_correlation(np.column_stack([rising, -rising])), -1.0)

    def test_a_window_with_a_silent_tenant_has_no_correlation(self):
        self.assertIsNone(demand.mean_pair_correlation(np.column_stack([np.arange(6.0), np.zeros(6)])))

    def test_the_committed_windows(self):
        windows = demand.trace_windows()
        self.assertEqual(len(windows), 96)
        for w in windows:
            self.assertEqual(w.rates.shape, (36, 8))     # six hours of ten minutes, eight tenants
            counts = w.rates * 600 / w.scale
            np.testing.assert_allclose(counts, np.round(counts), atol=1e-6)   # whole requests of the trace


class Section(unittest.TestCase):
    def test_it_states_the_numbers_the_papers_quote(self):
        text = "\n".join(demand.section())
        self.assertIn("## 16.", text)
        for quoted in ("4.0%", "21.4%", "2.8%", "15.8%", "0.90", "75.1"):
            self.assertIn(quoted, text)


if __name__ == "__main__":
    unittest.main()
