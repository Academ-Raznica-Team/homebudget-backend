"""Integration tests against the local, migrated PostgreSQL database.

Each test uses savepoints inside an outer transaction that is rolled back.
Use the development database, not a production or shared database.
"""

from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AUTH_COOKIE, CSRF_COOKIE, verify_password
from app.database.session import engine, get_db
from app.main import app
from app.repositories.users import UserRepository

PASSWORD = "HomeBudget-demo-2026!"


class AuthApiTests(TestCase):
    def setUp(self):
        self.connection = engine.connect()
        self.addCleanup(self.connection.close)
        self.transaction = self.connection.begin()
        self.addCleanup(self.transaction.rollback)
        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        self.addCleanup(self.db.close)

        def override_db():
            yield self.db

        app.dependency_overrides[get_db] = override_db
        self.addCleanup(app.dependency_overrides.pop, get_db, None)
        scheme = "https" if settings.cookie_secure else "http"
        self.client = TestClient(app, base_url=f"{scheme}://testserver")
        self.addCleanup(self.client.close)
        self.email = f"hb-test-{uuid4().hex}@example.com"

    def register(self):
        return self.client.post(
            "/api/v1/auth/register",
            json={"name": "Тест", "email": self.email, "password": PASSWORD},
        )

    def login(self, password=PASSWORD):
        return self.client.post(
            "/api/v1/auth/login",
            json={"email": self.email, "password": password},
        )

    @staticmethod
    def csrf(login_response):
        return {"X-CSRF-Token": login_response.json()["csrf_token"]}

    def test_registration_login_profile_and_logout(self):
        registered = self.register()
        self.assertEqual(registered.status_code, 201, registered.text)
        self.assertNotIn("password_hash", registered.json())
        self.assertNotIn("password", registered.json())

        user = UserRepository(self.db).get_by_email(self.email)
        self.assertIsNotNone(user)
        self.assertNotEqual(user.password_hash, PASSWORD)
        self.assertTrue(verify_password(PASSWORD, user.password_hash))

        login = self.login()
        self.assertEqual(login.status_code, 200, login.text)
        self.assertNotIn("access_token", login.json())
        self.assertTrue(self.client.cookies.get(AUTH_COOKIE))
        self.assertTrue(self.client.cookies.get(CSRF_COOKIE))
        auth_headers = [
            value for value in login.headers.get_list("set-cookie")
            if value.startswith(f"{AUTH_COOKIE}=")
        ]
        self.assertTrue(any("httponly" in value.lower() for value in auth_headers))

        profile = self.client.get("/api/v1/users/me")
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["email"], self.email)

        blocked = self.client.patch("/api/v1/users/me", json={"name": "Новое имя"})
        self.assertEqual(blocked.status_code, 403, blocked.text)

        updated = self.client.patch(
            "/api/v1/users/me",
            json={"name": "Новое имя"},
            headers=self.csrf(login),
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "Новое имя")

        logged_out = self.client.post("/api/v1/auth/logout", headers=self.csrf(login))
        self.assertEqual(logged_out.status_code, 204, logged_out.text)
        self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)

    def test_duplicate_email_and_wrong_credentials(self):
        self.assertEqual(self.register().status_code, 201)
        duplicate = self.client.post(
            "/api/v1/auth/register",
            json={"name": "Другой", "email": self.email.upper(), "password": PASSWORD},
        )
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        self.assertEqual(duplicate.json()["error"]["code"], "EMAIL_ALREADY_EXISTS")
        invalid = self.login("wrong-password")
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.json()["error"]["code"], "INVALID_CREDENTIALS")

    def test_change_email_requires_current_password(self):
        self.assertEqual(self.register().status_code, 201)
        login = self.login()
        self.assertEqual(login.status_code, 200)
        new_email = f"hb-test-{uuid4().hex}@example.com"
        denied = self.client.patch(
            "/api/v1/users/me", json={"email": new_email}, headers=self.csrf(login)
        )
        self.assertEqual(denied.status_code, 403)
        accepted = self.client.patch(
            "/api/v1/users/me",
            json={"email": new_email, "current_password": PASSWORD},
            headers=self.csrf(login),
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["email"], new_email)
        self.assertNotIn("current_password", accepted.json())

    def test_invalid_session_and_untrusted_origin(self):
        self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)
        self.client.cookies.set(AUTH_COOKIE, "invalid.jwt.token", path="/api/v1")
        self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)
        blocked = self.client.post(
            "/api/v1/auth/register",
            json={"name": "Тест", "email": self.email, "password": PASSWORD},
            headers={"Origin": "https://untrusted.example.com"},
        )
        self.assertEqual(blocked.status_code, 403, blocked.text)
        self.assertIsNone(UserRepository(self.db).get_by_email(self.email))

    def test_validation_does_not_echo_password(self):
        invalid_password = "tiny-secret"
        response = self.client.post(
            "/api/v1/auth/register",
            json={"name": "Тест", "email": self.email, "password": invalid_password},
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertNotIn(invalid_password, response.text)
        self.assertEqual(response.json()["error"]["code"], "VALIDATION_ERROR")
