import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import rates, send


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.previous = (10, SimpleNamespace(bytes_recv=100, bytes_sent=200))
        self.current = SimpleNamespace(bytes_recv=700, bytes_sent=320)

    def test_rates_use_elapsed_seconds(self):
        self.assertEqual(rates(self.previous, (22, self.current)), (50, 10))
        self.assertEqual(rates(self.previous, (11, self.previous[1])), (0, 0))

    def test_gaps_resets_and_missing_devices(self):
        reset = SimpleNamespace(bytes_recv=50, bytes_sent=100)
        for value in ((10, self.current), (45, self.current), (12, None), (12, reset)):
            self.assertEqual(rates(self.previous, value), (None, None))

    @patch("agent.http.client.HTTPConnection")
    def test_send_local_only_no_redirect(self, http):
        connection = http.return_value
        connection.getresponse.return_value.status = 307
        self.assertEqual(send(8080, 5, "dummy", {}), 307)
        http.assert_called_once_with("127.0.0.1", 8080, timeout=4)
        connection.request.assert_called_once()
        self.assertEqual(connection.request.call_args.args[1], "/api/v1/assets/5/metrics")
        connection.close.assert_called_once()
