"""The server shows a camera and moves the mouse: only its own page may reach it. No Kinect needed."""
import http.client, sys, threading, unittest
import server


class Access(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.Server(("127.0.0.1", 0), server.Handler)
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
        self.assertEqual(self.ask("GET", "/vendor/../index.html"), 404)
        self.assertEqual(self.ask("GET", "/vendor/../../kinestro/server.py"), 404)
        self.assertEqual(self.ask("GET", "/vendor/LICENSE"), 200)

    def test_bad_numbers_never_reach_the_kinect(self):
        for path in ("/tilt?deg=nan", "/tilt?deg=90", "/tilt", "/led?mode=99", "/led?mode=x", "/hand?mouse=2", "/hand?speed=0"):
            self.assertEqual(self.ask("POST", path), 400, path)
        self.assertEqual(self.ask("GET", "/rgb?after=x"), 400)

    def test_commands_without_a_kinect(self):
        self.assertEqual(self.ask("POST", "/tilt?deg=5"), 503)


class Helpers(unittest.TestCase):
    def test_stop_lets_a_helper_finish(self):
        p = server.start(sys.executable, "-c", "import sys; sys.stdin.read(); print('done')")
        server.stop(p, 10)
        self.assertEqual((p.returncode, p.stdout.read().strip()), (0, b"done"))
        p.stdout.close()

    def test_stop_kills_a_hung_helper(self):
        p = server.start(sys.executable, "-c", "import time; time.sleep(60)")
        server.stop(p, 0.2)
        self.assertLess(p.returncode, 0)
        p.stdout.close()


if __name__ == "__main__":
    unittest.main()
