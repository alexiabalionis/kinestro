"""The server shows a camera and moves the mouse: only its own page may reach it. No Kinect needed."""
import http.client, threading, unittest
import server


class Access(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        server.PORT = cls.srv.server_port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def ask(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.PORT, timeout=5)
        c.request(method, path, headers=headers)
        status = c.getresponse().status
        c.close()
        return status

    def test_own_page(self):
        self.assertEqual(self.ask("GET", "/"), 200)
        self.assertEqual(self.ask("GET", "/state", Host=f"localhost:{server.PORT}"), 200)

    def test_dns_rebinding_is_refused(self):
        for path in ("/", "/state", "/rgb", "/depth", "/hand"):
            self.assertEqual(self.ask("GET", path, Host=f"evil.example:{server.PORT}"), 403)
        self.assertEqual(self.ask("POST", "/hand?mouse=1", Host="evil.example"), 403)

    def test_other_origins_are_refused(self):
        self.assertEqual(self.ask("POST", "/hand?mouse=1", Origin="https://evil.example"), 403)

    def test_no_files_outside_vendor(self):
        self.assertEqual(self.ask("GET", "/vendor/../server.py"), 404)


if __name__ == "__main__":
    unittest.main()
