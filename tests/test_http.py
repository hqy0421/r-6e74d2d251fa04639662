from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from leafprofile.catalog import Store
from leafprofile.desk import Desk
from leafprofile.web import handler_for


class HTTPTests(unittest.TestCase):
    def test_static_and_case_workflow(self):
        with tempfile.TemporaryDirectory() as temp:
            desk = Desk(Store(Path(temp) / "test.sqlite3"))
            with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(desk)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    self.run_workflow(origin)
                finally:
                    server.shutdown()
                    thread.join()

    def run_workflow(self, origin):
        def request(path, data=None):
            payload = None if data is None else json.dumps(data).encode()
            headers = {} if data is None else {"Content-Type": "application/json"}
            return urlopen(Request(origin + path, data=payload, headers=headers), timeout=5)

        with request("/") as html:
            self.assertIn("叶形辨识台", html.read().decode())
        with request("/api/bootstrap") as response:
            bootstrap = json.load(response)
        with self.assertRaises(HTTPError) as invalid:
            request("/api/cases", {"sketch": {}})
        with invalid.exception as error:
            self.assertEqual(error.code, 422)
        with request("/api/cases", {"sketch": bootstrap["trials"][3]["sketch"]}) as response:
            self.assertEqual(response.status, 201)
            case = json.load(response)
        path = "/api/cases/" + case["id"]
        with request(path + "/enroll", {"taxon": "fan"}) as response:
            self.assertTrue(json.load(response)["added"])
        with request(path + "/rerun", {}) as response:
            self.assertEqual(len(json.load(response)["verdicts"]), 2)
        with request(path) as response:
            self.assertEqual(json.load(response)["enrolled"]["taxon"], "fan")
