"""Check invitation redemption and revocation against an isolated invite-required stack."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import secrets
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from word_to_pdf import make_fixture


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(base, path, body=None, cookie="", token="", method=None):
    headers = {"Cookie": cookie, "X-Job-Token": token, "X-File-Name": "test.mp4" if path.startswith("/api/video") else "test.docx"}
    try:
        with build_opener(NoRedirect).open(Request(base + path, body, headers, method=method), timeout=10) as reply:
            return reply.status, reply.headers, reply.read()
    except HTTPError as error:
        return error.code, error.headers, error.read()


def cli(*args):
    return subprocess.check_output(
        ["docker", "compose", "exec", "-T", "api", "npm", "run", "-s", "beta:invite", "--", *args],
        text=True, timeout=15,
    )


def main(base):
    assert os.environ.get("COMPOSE_PROJECT_NAME", "").startswith(("xuong-tep-invite-qa", "xuong-tep-split-qa")), "Use the QA project."
    pages = ("/", "/pdf/merge", "/pdf/split", "/word-to-pdf", "/video/trim", "/video/compress")
    for page in pages:
        code, headers, _ = request(base, page)
        assert code == 307 and "/invite?next=" in headers["Location"], (page, code)
    assert request(base, "/api/session", b"")[0] == 401
    key = secrets.token_hex(32)
    assert request(base, "/api/word", b"unused", token=key)[0] == 401
    assert request(base, "/api/video?tool=compress&preset=small", b"unused", token=key)[0] == 401
    assert request(base, "/api/invite", b"fake")[0] == 403

    invite = json.loads(cli("create", "1", "24"))
    code = invite["code"].encode()
    with ThreadPoolExecutor(2) as pool:
        redemptions = list(pool.map(lambda _: request(base, "/api/invite", code), range(2)))
    assert sorted(item[0] for item in redemptions) == [200, 403]
    headers = next(headers for status, headers, _ in redemptions if status == 200)
    raw_cookie = headers["Set-Cookie"]
    assert "HttpOnly" in raw_cookie and "SameSite=Lax" in raw_cookie
    cookie = raw_cookie.split(";", 1)[0]
    assert json.loads(cli("status", invite["id"]))["remaining"] == 0
    assert request(base, "/api/invite", code, cookie)[0] == 200
    assert request(base, "/api/session", b"", cookie)[0] == 200
    for page in pages:
        assert request(base, page, cookie=cookie)[0] == 200, page

    assert request(base, "/api/word", make_fixture(), cookie, key)[0] == 202
    for _ in range(50):
        code, _, body = request(base, "/api/word", cookie=cookie, token=key)
        assert code == 200, body
        if json.loads(body)["state"] == "ready":
            break
        time.sleep(0.2)
    else:
        raise AssertionError("Word did not complete")
    assert request(base, "/api/word/result", cookie=cookie, token=key)[0] == 200

    cli("revoke", invite["id"])
    assert request(base, "/pdf/merge", cookie=cookie)[0] == 307
    assert request(base, "/api/word/result", cookie=cookie, token=key)[0] == 404
    assert request(base, "/api/word", cookie=cookie, token=key)[0] == 404
    assert request(base, "/api/invite", invite["code"].encode())[0] == 403

    expiring = json.loads(cli("create", "2", "1"))
    success, headers, _ = request(base, "/api/invite", expiring["code"].encode())
    assert success == 200
    expiring_cookie = headers["Set-Cookie"].split(";", 1)[0]
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "redis-cli", "PEXPIRE",
                    "beta:invite:" + expiring["id"], "50"], check=True, stdout=subprocess.DEVNULL, timeout=10)
    time.sleep(0.1)
    assert request(base, "/", cookie=expiring_cookie)[0] == 307
    assert request(base, "/api/invite", expiring["code"].encode())[0] == 403
    print("PASS: five page gates, API gate, one-use race, existing session, revoke with known job token and expiry.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3173")
