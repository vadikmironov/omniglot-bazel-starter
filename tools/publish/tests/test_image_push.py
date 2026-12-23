"""Pushes the image of an image_publish target to a registry in this process."""

import base64
import hashlib
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

_AUTH = "Basic " + base64.b64encode(b"user:secret").decode()


class _Registry(BaseHTTPRequestHandler):
    """The part of the OCI distribution API that a push uses, behind basic auth."""

    protocol_version = "HTTP/1.1"
    content: dict[str, bytes]

    def _body(self) -> bytes:
        if self.headers.get("Transfer-Encoding") != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length", 0)))
        chunks = []
        while size := int(self.rfile.readline(), 16):
            chunks.append(self.rfile.read(size))
            self.rfile.readline()
        self.rfile.readline()
        return b"".join(chunks)

    def _reply(self, status: int, body: bytes = b"", **headers: str) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self) -> None:
        body = self._body()
        url = urlsplit(self.path)
        if self.headers.get("Authorization") != _AUTH:
            self._reply(401, WWW_Authenticate='Basic realm="test"')
        elif url.path == "/v2/":
            self._reply(200)
        elif self.command in ("GET", "HEAD"):
            found = self.content.get(url.path)
            if found is None:
                self._reply(404)
            else:
                media_type = "application/vnd.oci.image.manifest.v1+json"
                self._reply(200, found, Content_Type=media_type, Docker_Content_Digest=_digest(found))
        elif self.command == "POST":
            self._reply(202, Location=f"{url.path}{len(self.content)}-{threading.get_ident()}")
        elif self.command == "PATCH":
            self.content[url.path] = body
            self._reply(202, Location=url.path)
        elif "/blobs/uploads/" in url.path:
            digest = parse_qs(url.query)["digest"][0]
            blob = self.content.pop(url.path, b"") + body
            self.content[f"{url.path.split('/uploads/')[0]}/{digest}"] = blob
            self._reply(201 if _digest(blob) == digest else 400)
        else:
            self.content[url.path] = body
            self._reply(201, Docker_Content_Digest=_digest(body))

    do_GET = do_HEAD = do_POST = do_PATCH = do_PUT = _handle  # noqa: N815

    def log_message(self, *_args: object) -> None:
        pass


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class TestImagePush(unittest.TestCase):
    def setUp(self) -> None:
        self.content: dict[str, bytes] = {}
        handler = type("Handler", (_Registry,), {"content": self.content})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host = f"127.0.0.1:{self.server.server_port}"

        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / ".netrc").write_text(f"machine {self.host} login user password secret\n")

    def test_push(self) -> None:
        # The files as `bazel run` lays them out: only the target that runs has
        # a runfiles tree, and no variable points to it.
        runfiles = Path(os.environ["TEST_SRCDIR"])
        launcher = self.tmp / "publish_image"
        launcher.symlink_to(runfiles / "_main/tools/publish/tests/test_image_publish")
        (self.tmp / "publish_image.runfiles").symlink_to(runfiles)

        result = subprocess.run(  # noqa: S603
            [launcher],
            env={
                "HOME": str(self.tmp),
                "PATH": os.environ["PATH"],
                "PUBLISH_DOCKER_REPO": "team",
                "PUBLISH_DOCKER_URL": f"http://{self.host}",
                "PUBLISH_VERSION": "1.2.3",
            },
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("/v2/team/test-image/manifests/1.2.3", self.content)


if __name__ == "__main__":
    unittest.main()
