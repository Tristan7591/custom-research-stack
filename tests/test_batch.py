import os
import unittest
from unittest.mock import patch

import numpy as np

from tickerlab.batch import holm
from tickerlab.trust import windows_ca


class BatchTests(unittest.TestCase):
    def test_holm_keeps_input_order_and_monotonicity(self):
        np.testing.assert_allclose(holm([0.048, 0.01, 0.03, 0.95]), [0.096, 0.04, 0.09, 0.95])
        np.testing.assert_allclose(holm([0.011, 0.01]), [0.02, 0.02])

    def test_restore_tls_environment(self):
        with (
            patch.dict(os.environ, {"CURL_CA_BUNDLE": "existing"}),
            patch("ssl.enum_certificates", create=True, return_value=[(b"demo", "x509_asn", True)]),
        ):
            with self.assertRaises(RuntimeError), windows_ca(True):
                self.assertNotEqual(os.environ["CURL_CA_BUNDLE"], "existing")
                raise RuntimeError("request failed")
            self.assertEqual(os.environ["CURL_CA_BUNDLE"], "existing")
