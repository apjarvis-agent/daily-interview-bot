import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from interviewbot.llm import LLMClient, LLMError

SEEN = {}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.update(path=self.path, auth=self.headers["Authorization"], model=body["model"])
        code = 200
        out = {"choices": [{"message": {"content": "ok"}}]}
        if body["messages"][0]["content"] == "fail":
            code, out = 401, {"error": "bad key"}
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    def log_message(self, *a):
        pass


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_openai_compatible_request(self):
        c = LLMClient(self.base + "/", "k123", "my-model")
        self.assertEqual(c.chat([{"role": "user", "content": "hi"}]), "ok")
        self.assertEqual(SEEN, {"path": "/v1/chat/completions", "auth": "Bearer k123", "model": "my-model"})

    def test_auth_error_is_not_retried(self):
        with self.assertRaises(LLMError):
            LLMClient(self.base, "k", "m").chat([{"role": "system", "content": "fail"}])

    def test_missing_key(self):
        with self.assertRaises(LLMError):
            LLMClient(self.base, "", "m").chat([])


if __name__ == "__main__":
    unittest.main()
