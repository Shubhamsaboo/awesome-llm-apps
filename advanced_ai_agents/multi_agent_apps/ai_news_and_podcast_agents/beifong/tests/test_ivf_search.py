import unittest

import faiss
import numpy as np

from processors.faiss_indexing_processor import initialize_faiss_index


class IVFSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = faiss.omp_get_max_threads()
        faiss.omp_set_num_threads(1)

    @classmethod
    def tearDownClass(cls):
        faiss.omp_set_num_threads(cls.threads)

    def test_small_ivf_indexes_can_search_inserted_vectors(self):
        vector = np.full((1, 16), 0.5, dtype=np.float32)
        for index_type, clusters in [("ivfflat", 1), ("ivfflat", 9), ("ivfpq", 1), ("unknown", 1)]:
            with self.subTest(index_type=index_type, clusters=clusters):
                index = initialize_faiss_index(dimension=16, index_type=index_type, n_list=clusters)
                index.add(vector)
                distances, ids = index.search(vector, 1)
                self.assertEqual(int(ids[0, 0]), 0)
                self.assertTrue(np.isfinite(distances[0, 0]))

    def test_default_ivf_probe_budget_is_preserved(self):
        index = initialize_faiss_index(dimension=16, index_type="ivfflat")
        self.assertEqual(index.nprobe, 10)


if __name__ == "__main__":
    unittest.main()
