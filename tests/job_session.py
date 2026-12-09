"""HTTP session helper for local integration tests."""

from urllib.error import HTTPError
from urllib.request import Request, urlopen


class JobSession:
    def __init__(self, base):
        self.base = base
        with urlopen(Request(base + "/api/session", method="POST"), timeout=10) as response:
            self.cookie = response.headers["Set-Cookie"].split(";", 1)[0]

    def send(self, path, token, payload=None, name=None, method=None):
        headers = {"Cookie": self.cookie, "X-Job-Token": token}
        if payload is not None:
            headers.update({"Content-Type": "application/octet-stream", "X-File-Name": name})
        request = Request(self.base + path, payload, headers, method=method)
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()
