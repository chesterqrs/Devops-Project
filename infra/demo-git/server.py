"""Serve the demo repository over read-only Git Smart HTTP inside kind."""

import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class GitHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        request = urlsplit(self.path)
        if (request.path, request.query) != (
            "/repo.git/info/refs",
            "service=git-upload-pack",
        ):
            self.send_error(404)
            return
        self.git_backend(request.path, request.query, b"")

    def do_POST(self):
        path = urlsplit(self.path).path
        if path != "/repo.git/git-upload-pack":
            self.send_error(404)
            return
        content_length = self.headers.get("Content-Length", "0")
        if (
            len(content_length) > 8
            or not content_length.isascii()
            or not content_length.isdecimal()
        ):
            self.send_error(400)
            return
        size = int(content_length)
        if not 0 < size <= 1024 * 1024:
            self.send_error(413)
            return
        self.git_backend(path, "", self.rfile.read(size))

    def git_backend(self, path, query, body):
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": "/git",
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "REQUEST_METHOD": self.command,
            "REMOTE_ADDR": self.client_address[0],
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
        }
        result = subprocess.run(
            ["/usr/bin/git", "http-backend"],
            env=env,
            input=body,
            stdout=subprocess.PIPE,
            check=False,
            timeout=30,
        )
        headers, separator, payload = result.stdout.partition(b"\r\n\r\n")
        if not separator or result.returncode:
            self.send_error(502)
            return
        status = 200
        fields = []
        for line in headers.decode("latin-1").split("\r\n"):
            name, value = line.split(":", 1)
            if name.lower() == "status":
                status = int(value.split()[0])
            else:
                fields.append((name, value.strip()))
        self.send_response(status)
        for name, value in fields:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), GitHandler).serve_forever()
