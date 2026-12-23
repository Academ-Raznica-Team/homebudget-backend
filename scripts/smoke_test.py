"""HTTP smoke test for the disposable GitHub Actions Docker installation.

This creates a test user. Run only against the isolated CI database.
All requests go through Nginx, including the cookie-based session.
"""

from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

BASE = "http://127.0.0.1:8080"
API = "/api/v1"


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            src = dict(attrs).get("src", "")
            if src.startswith("/assets/") and src.endswith(".js"):
                self.assets.append(src)


class Client:
    def __init__(self):
        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))
        self.csrf = ""

    def request(self, path, *, method="GET", data=None, expected=200, csrf=True):
        headers = {}
        if method not in {"GET", "HEAD"}:
            headers["Origin"] = BASE
            if csrf and self.csrf:
                headers["X-CSRF-Token"] = self.csrf
        payload = None
        if data is not None:
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(BASE + path, method=method, data=payload, headers=headers)
        try:
            response = self.opener.open(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            content_type = response.headers.get("Content-Type", "")
            body = response.read()
        if status != expected:
            # Do not log request data, cookies or passwords.
            raise AssertionError(f"{method} {path}: expected HTTP {expected}, got {status}")
        return body, content_type

    def json(self, path, **kwargs):
        body, content_type = self.request(path, **kwargs)
        assert "application/json" in content_type, (path, content_type)
        return json.loads(body)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Run this smoke test only in the isolated GitHub Actions database.")

    client = Client()
    html, content_type = client.request("/")
    assert "text/html" in content_type and b"HomeBudget" in html
    parser = Scripts()
    parser.feed(html.decode("utf-8"))
    assert parser.assets, "Production JavaScript bundle is missing"
    for asset in parser.assets:
        bundle, mime = client.request(asset)
        assert bundle and "javascript" in mime, (asset, mime)
    print("OK: production frontend and JavaScript bundle")

    assert client.json(API + "/health") == {"status": "ok"}
    assert client.json("/openapi.json")["info"]["title"] == "HomeBudget API"
    client.request("/docs")
    print("OK: health and OpenAPI through reverse proxy")

    client.request(API + "/users/me", expected=401)
    email = f"smoke-{uuid4().hex}@example.com"
    password = f"CI-Smoke-{uuid4().hex}!"
    user = client.json(API + "/auth/register", method="POST", expected=201,
                       data={"name": "CI проверка", "email": email, "password": password})
    login = client.json(API + "/auth/login", method="POST",
                        data={"email": email, "password": password})
    client.csrf = login["csrf_token"]
    assert client.csrf and client.json(API + "/users/me")["id"] == user["id"]
    client.request(API + "/households", method="POST", csrf=False, expected=403,
                   data={"name": "Не должно создаться"})

    household = client.json(API + "/households", method="POST", expected=201,
                            data={"name": "CI бюджет", "with_defaults": True})
    path = API + f"/households/{household['id']}"
    accounts = client.json(path + "/accounts")
    categories = client.json(path + "/categories")
    assert {a["type"] for a in accounts} == {"CARD", "CASH", "SAVINGS"}
    assert len(categories) >= 16
    assert client.json(path + "/defaults", method="POST") == {
        "accounts_added": 0, "categories_added": 0,
    }
    print("OK: authentication, CSRF, household and starter resources")

    account = next(a for a in accounts if a["type"] == "CASH")
    today = date.today().isoformat()
    for kind, amount in [("INCOME", "1250.50"), ("EXPENSE", "250.25")]:
        category = next(c for c in categories if c["type"] == kind)
        client.json(path + "/transactions", method="POST", expected=201, data={
            "type": kind, "account_id": account["id"], "category_id": category["id"],
            "date": today, "amount": amount,
        })
    balance = client.json(path + f"/accounts/{account['id']}")["balance"]
    assert Decimal(balance) == Decimal("1000.25")
    period = "?" + urlencode({"date_from": today, "date_to": today})
    analytics = client.json(path + "/analytics" + period)
    assert Decimal(analytics["income"]) == Decimal("1250.50")
    assert Decimal(analytics["expense"]) == Decimal("250.25")
    assert Decimal(analytics["balance_end"]) == Decimal("1000.25")
    csv, mime = client.request(path + "/reports/export" + period)
    assert "text/csv" in mime and csv.startswith(b"\xef\xbb\xbf") and len(csv.splitlines()) >= 3
    print("OK: real database transactions, balance, analytics and CSV")

    client.request(path, method="DELETE", expected=204)
    client.request(API + "/auth/logout", method="POST", expected=204)
    client.request(API + "/users/me", expected=401)
    print("PASS: HomeBudget Docker installation smoke test")


if __name__ == "__main__":
    main()
