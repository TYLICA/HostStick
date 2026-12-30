"""Public address checks: no internet port probe, no public IP leakage on remote/LAN."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch, MagicMock

from http.server import ThreadingHTTPServer
from core.api import HostStickAPI, PublicIPv4Cache


class PublicIPv4Tests(unittest.TestCase):
    def test_https_fixed_endpoint_and_global_ipv4(self):
        for value, expected in [(b"8.8.8.8\n", "8.8.8.8"),
                                (b"127.0.0.1", None),
                                (b"10.30.20.13", None),
                                (b"100.64.0.1", None),
                                (b"224.0.0.1", None),
                                (b"2001:4860:4860::8888", None),
                                (b"<html>not an IP", None)]:
            with self.subTest(value=value), patch("core.api.urlopen") as ctor:
                response = ctor.return_value.__enter__.return_value
                response.status = 200
                response.read.return_value = value
                if expected:
                    self.assertEqual(PublicIPv4Cache._lookup(), expected)
                else:
                    with self.assertRaises(ValueError):
                        PublicIPv4Cache._lookup()
                ctor.assert_called_once_with("https://api.ipify.org", timeout=4)
                response.read.assert_called_once_with(64)
                ctor.return_value.__exit__.assert_called_once()

    def test_http_failure(self):
        with patch("core.api.urlopen") as ctor:
            ctor.return_value.__enter__.return_value.status = 503
            self.assertEqual(PublicIPv4Cache().get()["status"], "unavailable")

    def test_cache_and_retry(self):
        cache = PublicIPv4Cache()
        with patch.object(cache, "_lookup", return_value="8.8.8.8") as lookup:
            first = cache.get()
            self.assertEqual(first["ipv4"], "8.8.8.8")
            self.assertFalse(first["reachability_verified"])
            first["ipv4"] = "modified"
            self.assertEqual(cache.get()["ipv4"], "8.8.8.8")
            self.assertEqual(lookup.call_count, 1)
            cache._expires = 0
            self.assertEqual(cache.get()["status"], "ok")
            self.assertEqual(lookup.call_count, 2)

    def test_failure_does_not_repeat_immediately(self):
        cache = PublicIPv4Cache()
        with patch.object(cache, "_lookup", side_effect=[OSError("offline"), "8.8.8.8"]) as lookup:
            self.assertEqual(cache.get()["status"], "unavailable")
            self.assertIsNone(cache.get()["ipv4"])
            self.assertEqual(lookup.call_count, 1)
            cache._expires = 0
            self.assertEqual(cache.get()["ipv4"], "8.8.8.8")

    def test_actual_http_handler_local_and_other_client(self):
        api = HostStickAPI()
        with patch.object(api.public_ipv4, "_lookup", return_value="8.8.8.8") as lookup:
            srv = ThreadingHTTPServer(("127.0.0.1", 0), api.create_handler())
            worker = threading.Thread(target=srv.serve_forever, daemon=True)
            worker.start()
            try:
                for source, expected in [("127.0.0.2", "local_only"), ("127.0.0.1", "ok")]:
                    conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3,
                                                      source_address=(source, 0))
                    conn.request("GET", "/api/public-address")
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    data = json.loads(response.read())
                    self.assertEqual(data["status"], expected)
                    self.assertFalse(data["reachability_verified"])
                    conn.close()
                self.assertEqual(lookup.call_count, 1)
            finally:
                srv.shutdown()
                srv.server_close()
                worker.join()


if __name__ == "__main__":
    unittest.main()
