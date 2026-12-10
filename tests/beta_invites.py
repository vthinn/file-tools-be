"""Check invitation redemption and revocation against an isolated invite-required stack."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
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


def request(base, path, body=None, cookie="", token="", method=None, retry_key=None):
    headers = {"Cookie": cookie, "X-Job-Token": token, "X-File-Name": "test.mp4" if path.startswith("/api/video") else "test.docx"}
    if retry_key:
        headers["Idempotency-Key"] = retry_key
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
    sql(f"UPDATE beta_invites SET expires_at = CURRENT_TIMESTAMP - interval '1 second' WHERE id = '{expiring['id']}'")
    assert request(base, "/", cookie=expiring_cookie)[0] == 307
    assert request(base, "/api/invite", expiring["code"].encode())[0] == 403

    retry = json.loads(cli("create", "1", "1"))
    nonce = secrets.token_hex(32)
    first = request(base, "/api/invite", retry["code"].encode(), retry_key=nonce)
    assert first[0] == 200
    cookie = first[1]["Set-Cookie"].split(";", 1)[0]
    redis("DEL", "sessions:" + cookie.split("=", 1)[1])
    assert request(base, "/api/session", cookie=cookie)[0] == 401
    second = request(base, "/api/invite", retry["code"].encode(), retry_key=nonce)
    assert second[0] == 200 and second[1]["Set-Cookie"].split(";", 1)[0] == cookie
    assert json.loads(cli("status", retry["id"]))["remaining"] == 0

    legacy_id = secrets.token_hex(8)
    legacy_code = legacy_id + "." + secrets.token_urlsafe(24)
    legacy_key = "beta:invite:" + legacy_id
    legacy_session = secrets.token_hex(32)
    redis("HSET", legacy_key, "digest", sha256(legacy_code.encode()).hexdigest(), "remaining", "1")
    redis("EXPIRE", legacy_key, "180")
    redis("SET", "sessions:" + legacy_session, "invite:" + legacy_id, "EX", "180")
    assert request(base, "/api/session", cookie="xuong_tep_session=" + legacy_session)[0] == 401
    assert import_invites()["inserted"] == 1
    status = json.loads(cli("status", legacy_id))
    redis_ttl = int(redis("TTL", legacy_key))
    assert status["remaining"] == 1 and abs(status["ttlSeconds"] - redis_ttl) <= 2
    assert request(base, "/api/session", cookie="xuong_tep_session=" + legacy_session)[0] == 200
    assert request(base, "/api/invite", legacy_code.encode())[0] == 200
    assert import_invites()["inserted"] == 0
    assert json.loads(cli("status", legacy_id))["remaining"] == 0
    cli("revoke", legacy_id)
    assert import_invites()["inserted"] == 0
    assert request(base, "/api/session", cookie="xuong_tep_session=" + legacy_session)[0] == 401
    redis("DEL", legacy_key)
    print("PASS: concurrent redemption, expiry, revocation, Redis session retry, and repeatable legacy import.")


def redis(*args):
    return subprocess.check_output(["docker", "compose", "exec", "-T", "redis", "redis-cli", *args],
                                   text=True, timeout=15).strip()


def sql(statement):
    subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "filetools_admin", "-d",
                    "filetools", "-v", "ON_ERROR_STOP=1", "-c", statement], check=True, timeout=15)


def import_invites():
    return json.loads(subprocess.check_output(["docker", "compose", "exec", "-T", "api", "npm", "run", "-s",
                                               "beta:import", "--", "--apply"], text=True, timeout=15))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3173")
