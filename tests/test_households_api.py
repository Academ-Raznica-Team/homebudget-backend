"""FR-03 integration tests using reversible PostgreSQL savepoints."""

from datetime import datetime, timedelta, timezone, date
from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.main import app
from app.models import Account, Category, Household, HouseholdMember, Invitation, Transaction

PASSWORD = "HomeBudget-demo-2026!"
PREFIX = "/api/v1"


class HouseholdApiTests(TestCase):
    def setUp(self):
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        self.db = Session(
            bind=connection, join_transaction_mode="create_savepoint",
            expire_on_commit=False, autoflush=False,
        )
        self.addCleanup(self.db.close)

        def override_db():
            yield self.db

        app.dependency_overrides[get_db] = override_db
        self.addCleanup(app.dependency_overrides.pop, get_db, None)

    def user(self):
        scheme = "https" if settings.cookie_secure else "http"
        client = TestClient(app, base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        email = f"hb-member-{uuid4().hex}@example.com"
        registered = client.post(PREFIX + "/auth/register", json={
            "name": "Пользователь", "email": email, "password": PASSWORD,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        logged = client.post(PREFIX + "/auth/login", json={"email": email, "password": PASSWORD})
        self.assertEqual(logged.status_code, 200, logged.text)
        token = logged.json()["csrf_token"]
        return client, email, {"X-CSRF-Token": token}, registered.json()["id"]

    def household(self, owner):
        client, _, headers, _ = owner
        response = client.post(PREFIX + "/households", json={"name": "Семья"}, headers=headers)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["role"], "OWNER")
        return response.json()["id"]

    def invite(self, owner, household_id, member):
        client, _, headers, _ = owner
        response = client.post(
            f"{PREFIX}/households/{household_id}/invitations",
            json={"email": member[1]}, headers=headers,
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def accept(self, member, invitation_id):
        response = member[0].post(
            f"{PREFIX}/invitations/{invitation_id}/accept", headers=member[2]
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["role"], "MEMBER")
        return response.json()

    def test_owner_lifecycle(self):
        owner = self.user()
        household_id = self.household(owner)
        client, _, headers, user_id = owner
        path = f"{PREFIX}/households/{household_id}"
        self.assertEqual(client.get(path).json()["role"], "OWNER")
        rows = client.get(PREFIX + "/households").json()
        self.assertEqual([row["id"] for row in rows], [household_id])

        updated = client.patch(path, json={"name": "Новое название"}, headers=headers)
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "Новое название")

        members = client.get(path + "/members").json()
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0]["user_id"], user_id)
        self.assertEqual(
            client.delete(path + "/members/me", headers=headers).status_code, 409
        )
        self.assertEqual(
            client.delete(path + f"/members/{members[0]['id']}", headers=headers).status_code,
            409,
        )
        self.assertEqual(client.delete(path, headers=headers).status_code, 204)
        self.assertEqual(client.get(path).status_code, 404)

    def test_invite_accept_member_permissions_and_rejoin(self):
        owner = self.user()
        member = self.user()
        household_id = self.household(owner)
        path = f"{PREFIX}/households/{household_id}"
        self.assertEqual(member[0].get(path).status_code, 404)
        invitation_id = self.invite(owner, household_id, member)

        incoming = member[0].get(PREFIX + "/invitations").json()
        self.assertEqual(incoming[0]["id"], invitation_id)
        self.assertEqual(incoming[0]["status"], "PENDING")
        accepted = self.accept(member, invitation_id)
        self.assertEqual(accepted["id"], household_id)

        self.assertEqual(member[0].get(path).json()["role"], "MEMBER")
        self.assertEqual(
            member[0].patch(path, json={"name": "Нет"}, headers=member[2]).status_code,
            403,
        )
        self.assertEqual(member[0].delete(path, headers=member[2]).status_code, 403)

        rows = owner[0].get(path + "/members").json()
        member_id = next(row["id"] for row in rows if row["user_id"] == member[3])
        removed = owner[0].delete(path + f"/members/{member_id}", headers=owner[2])
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertEqual(member[0].get(path).status_code, 404)
        self.assertEqual(self.db.get(HouseholdMember, member_id).status, "INACTIVE")

        self.accept(member, self.invite(owner, household_id, member))
        rows = owner[0].get(path + "/members").json()
        self.assertEqual(next(row["id"] for row in rows if row["user_id"] == member[3]), member_id)

        left = member[0].delete(path + "/members/me", headers=member[2])
        self.assertEqual(left.status_code, 204, left.text)
        self.assertEqual(member[0].get(path).status_code, 404)

    def test_duplicate_private_declined_and_expired_invitations(self):
        owner = self.user()
        member = self.user()
        household_id = self.household(owner)
        invitation_id = self.invite(owner, household_id, member)
        path = f"{PREFIX}/households/{household_id}/invitations"
        duplicate = owner[0].post(path, json={"email": member[1]}, headers=owner[2])
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        stolen = owner[0].post(
            f"{PREFIX}/invitations/{invitation_id}/accept", headers=owner[2]
        )
        self.assertEqual(stolen.status_code, 404, stolen.text)
        declined = member[0].post(
            f"{PREFIX}/invitations/{invitation_id}/decline", headers=member[2]
        )
        self.assertEqual(declined.status_code, 204, declined.text)
        self.assertEqual(member[0].get(PREFIX + "/invitations").json()[0]["status"], "DECLINED")

        expired_id = self.invite(owner, household_id, member)
        self.db.get(Invitation, expired_id).expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=10)
        )
        self.db.commit()
        self.assertEqual(member[0].get(PREFIX + "/invitations").json()[0]["status"], "EXPIRED")
        expired = member[0].post(f"{PREFIX}/invitations/{expired_id}/accept", headers=member[2])
        self.assertEqual(expired.status_code, 409, expired.text)
        self.assertEqual(expired.json()["error"]["code"], "INVITATION_EXPIRED")
        new_id = self.invite(owner, household_id, member)
        self.assertNotEqual(new_id, expired_id)

    def test_csrf_and_cross_household_member_isolation(self):
        owner = self.user()
        member = self.user()
        other = self.user()
        household_id = self.household(owner)
        other_household_id = self.household(other)
        path = f"{PREFIX}/households/{household_id}"
        self.assertEqual(
            owner[0].post(PREFIX + "/households", json={"name": "Нет CSRF"}).status_code,
            403,
        )
        other_members = other[0].get(f"{PREFIX}/households/{other_household_id}/members").json()
        foreign_id = other_members[0]["id"]
        self.assertEqual(
            owner[0].delete(path + f"/members/{foreign_id}", headers=owner[2]).status_code,
            404,
        )
        self.assertEqual(member[0].get(path + "/members").status_code, 404)
        self.assertEqual(
            member[0].delete(path, headers=member[2]).status_code, 404
        )

    def test_household_delete_cascades_recognized_financial_records(self):
        owner = self.user()
        household_id = self.household(owner)
        account = Account(
            household_id=household_id, name="Наличные", type="CASH",
            initial_balance=Decimal("100.00"),
        )
        category = Category(household_id=household_id, name="Продукты", type="EXPENSE")
        self.db.add_all([account, category])
        self.db.flush()
        entry = Transaction(
            household_id=household_id, user_id=owner[3], account_id=account.id,
            category_id=category.id, type="EXPENSE", amount=Decimal("1.00"), date=date.today(),
        )
        self.db.add(entry)
        self.db.commit()
        transaction_id = entry.id
        account_id = account.id
        deleted = owner[0].delete(f"{PREFIX}/households/{household_id}", headers=owner[2])
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertIsNone(self.db.scalar(select(Household.id).where(Household.id == household_id)))
        self.assertIsNone(self.db.scalar(select(Account.id).where(Account.id == account_id)))
        self.assertIsNone(self.db.scalar(select(Transaction.id).where(Transaction.id == transaction_id)))

    def test_create_with_starter_resources(self):
        client, _, headers, _ = self.user()
        response = client.post(PREFIX + "/households", json={"name":"Готовый бюджет","with_defaults":True},headers=headers)
        self.assertEqual(response.status_code,201,response.text)
        path = f"{PREFIX}/households/{response.json()['id']}"
        accounts = client.get(path+"/accounts").json()
        categories = client.get(path+"/categories").json()
        self.assertEqual({row["type"] for row in accounts},{"CASH","CARD","SAVINGS"})
        self.assertTrue(all(row["balance"]=="0.00" for row in accounts))
        self.assertEqual(len(categories),16)
        self.assertIn("Продукты", [row["name"] for row in categories])
        again = client.post(path+"/defaults",headers=headers)
        self.assertEqual(again.status_code,200,again.text)
        self.assertEqual(again.json(),{"accounts_added":0,"categories_added":0})

    def test_existing_household_defaults_preserve_data_and_permissions(self):
        owner = self.user()
        member = self.user()
        household_id = self.household(owner)
        client, _, headers, _ = owner
        path = f"{PREFIX}/households/{household_id}"
        custom = client.post(path+"/accounts",headers=headers,json={"name":"Моя карта","type":"CARD","initial_balance":"123.45"})
        self.assertEqual(custom.status_code,201,custom.text)
        account_id = custom.json()["id"]
        category = client.post(path+"/categories",headers=headers,json={"name":"ПРОДУКТЫ","type":"EXPENSE"})
        self.assertEqual(category.status_code,201,category.text)
        category_id = category.json()["id"]
        self.assertEqual(client.patch(path+f"/categories/{category_id}",headers=headers,json={"is_archived":True}).status_code,200)
        self.assertEqual(member[0].post(path+"/defaults",headers=member[2]).status_code,404)
        self.accept(member,self.invite(owner,household_id,member))
        self.assertEqual(member[0].post(path+"/defaults",headers=member[2]).status_code,403)
        result = client.post(path+"/defaults",headers=headers)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json(),{"accounts_added":2,"categories_added":15})
        accounts = client.get(path+"/accounts").json()
        self.assertEqual(len(accounts),3)
        self.assertEqual(client.get(path+f"/accounts/{account_id}").json()["balance"],"123.45")
        self.assertTrue(client.get(path+f"/categories/{category_id}").json()["is_archived"])
        self.assertEqual(client.post(path+"/defaults",headers=headers).json(),{"accounts_added":0,"categories_added":0})
