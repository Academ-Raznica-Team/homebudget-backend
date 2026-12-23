"""Integration scenarios against the existing local PostgreSQL test transaction."""
from datetime import date, timedelta
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.domain.recurring import next_occurrence
from app.main import app
from app.models import HouseholdMember


class RecurringApiTests(TestCase):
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
        self.client, self.headers, self.user_id = self.user()
        hh = self.client.post("/api/v1/households", json={"name":"Платежи"}, headers=self.headers)
        self.assertEqual(hh.status_code, 201, hh.text)
        self.household_id = hh.json()["id"]
        self.path = f"/api/v1/households/{self.household_id}"
        self.payments = self.path+"/recurring-payments"
        self.cash = self.post("accounts", {"name":"Наличные","type":"CASH","initial_balance":"100.00"})["id"]
        self.expense = self.post("categories", {"name":"Подписки","type":"EXPENSE"})["id"]
        self.income = self.post("categories", {"name":"Зарплата","type":"INCOME"})["id"]
        self.today = date.today()

    def user(self):
        scheme = "https" if settings.cookie_secure else "http"
        client = TestClient(app, base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        password = "HomeBudget-demo-2026!"
        email = f"rec-{uuid4().hex}@example.com"
        register = client.post("/api/v1/auth/register", json={"name":"Тест","email":email,"password":password})
        self.assertEqual(register.status_code, 201, register.text)
        login = client.post("/api/v1/auth/login", json={"email":email,"password":password})
        self.assertEqual(login.status_code, 200, login.text)
        return client, {"X-CSRF-Token":login.json()["csrf_token"]}, register.json()["id"]

    def post(self, collection, data):
        response = self.client.post(self.path+"/"+collection, headers=self.headers, json=data)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def payload(self, **fields):
        return {
            "name":"Подписка","type":"EXPENSE","account_id":self.cash,"category_id":self.expense,
            "amount":"10.00","frequency":"MONTHLY","next_date":self.today.isoformat(),
        } | fields

    def payment(self, **fields):
        return self.post("recurring-payments", self.payload(**fields))

    def confirm(self, payment_id, planned):
        return self.client.post(
            self.payments+f"/{payment_id}/confirm", headers=self.headers,
            json={"planned_date":planned},
        )

    def balance(self):
        result = self.client.get(self.path+f"/accounts/{self.cash}")
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["balance"]

    def get(self, payment_id):
        response = self.client.get(self.payments+f"/{payment_id}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def patch(self, payment_id, **changes):
        return self.client.patch(self.payments+f"/{payment_id}", json=changes, headers=self.headers)

    def test_confirm_expense_once_and_advance(self):
        payment = self.payment()
        self.assertTrue(payment["is_due"])
        self.assertEqual(self.balance(), "100.00")
        self.assertEqual(self.client.get(self.path+"/transactions").json()["total"], 0)
        first = self.confirm(payment["id"], payment["next_date"])
        self.assertEqual(first.status_code, 201, first.text)
        transaction = first.json()
        self.assertEqual(transaction["recurring_payment_id"], payment["id"])
        self.assertEqual(transaction["planned_date"], self.today.isoformat())
        self.assertEqual(transaction["type"], "EXPENSE")
        self.assertEqual(transaction["amount"], "10.00")
        next_date = next_occurrence(self.today, "MONTHLY").isoformat()
        self.assertEqual(self.get(payment["id"])["next_date"], next_date)
        self.assertEqual(self.balance(), "90.00")
        again = self.confirm(payment["id"], payment["next_date"])
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["error"]["code"], "PAYMENT_ALREADY_CONFIRMED")
        self.assertEqual(self.client.get(self.path+"/transactions").json()["total"], 1)
        self.assertEqual(self.get(payment["id"])["next_date"], next_date)
        self.assertEqual(self.patch(payment["id"],next_date=payment["next_date"]).status_code, 409)

    def test_overdue_income_uses_actual_confirmation_date(self):
        past = self.today-timedelta(days=3)
        payment = self.payment(type="INCOME",category_id=self.income,amount="25.00",
                               frequency="WEEKLY",next_date=past.isoformat())
        response = self.confirm(payment["id"], past.isoformat())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["date"], self.today.isoformat())
        self.assertEqual(response.json()["planned_date"], past.isoformat())
        self.assertEqual(self.balance(), "125.00")
        self.assertEqual(self.get(payment["id"])["next_date"], (past+timedelta(days=7)).isoformat())

    def test_insufficient_funds_does_not_change_schedule(self):
        payment = self.payment(amount="101.00")
        response = self.confirm(payment["id"], payment["next_date"])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "INSUFFICIENT_FUNDS")
        self.assertEqual(self.get(payment["id"])["next_date"], payment["next_date"])
        self.assertEqual(self.balance(), "100.00")
        self.assertEqual(self.client.get(self.path+"/transactions").json()["total"], 0)
        self.assertEqual(self.patch(payment["id"],amount="20.00").status_code, 200)
        self.assertEqual(self.confirm(payment["id"],payment["next_date"]).status_code, 201)
        self.assertEqual(self.balance(), "80.00")

    def test_future_wrong_date_and_filter(self):
        future = (self.today+timedelta(days=1)).isoformat()
        active = self.payment(next_date=future)
        due = self.payment()
        inactive = self.payment(is_active=False)
        self.assertEqual(self.confirm(active["id"],due["next_date"]).status_code, 409)
        self.assertEqual(self.confirm(active["id"],future).status_code, 400)
        self.assertEqual(self.confirm(inactive["id"],inactive["next_date"]).status_code, 409)
        self.assertEqual({p["id"] for p in self.client.get(self.payments).json()}, {active["id"],due["id"]})
        self.assertEqual({p["id"] for p in self.client.get(self.payments+"?due_only=true").json()}, {due["id"]})
        self.assertEqual(len(self.client.get(self.payments+"?include_inactive=true").json()), 3)

    def test_delete_unused_and_pause_history(self):
        unused = self.payment()
        self.assertEqual(self.client.delete(self.payments+f"/{unused['id']}",headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(self.payments+f"/{unused['id']}").status_code, 404)
        payment = self.payment()
        self.assertEqual(self.confirm(payment["id"],payment["next_date"]).status_code, 201)
        self.assertEqual(self.client.delete(self.payments+f"/{payment['id']}",headers=self.headers).status_code, 409)
        self.assertEqual(self.patch(payment["id"],is_active=False).status_code, 200)
        archived = self.client.patch(self.path+f"/accounts/{self.cash}",headers=self.headers,json={"is_archived":True})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertEqual(self.patch(payment["id"],is_active=True).status_code, 409)

    def test_permissions_and_reference_validation(self):
        member, headers, member_id = self.user()
        self.db.add(HouseholdMember(household_id=self.household_id,user_id=member_id,role="MEMBER",status="ACTIVE"))
        self.db.commit()
        payment = self.payment()
        self.assertEqual(member.get(self.payments).status_code, 200)
        self.assertEqual(member.post(self.payments,headers=headers,json=self.payload()).status_code, 403)
        self.assertEqual(member.post(self.payments+f"/{payment['id']}/confirm",headers=headers,json={"planned_date":payment["next_date"]}).status_code, 403)
        wrong = self.client.post(self.payments,headers=self.headers,json=self.payload(category_id=self.income))
        self.assertEqual(wrong.status_code, 400)
        other = member.post("/api/v1/households",headers=headers,json={"name":"Другое"}).json()["id"]
        foreign_path = f"/api/v1/households/{other}"
        account = member.post(foreign_path+"/accounts",headers=headers,json={"name":"Другой","type":"CASH","initial_balance":"10.00"})
        self.assertEqual(account.status_code, 201, account.text)
        wrong = self.client.post(self.payments,headers=self.headers,json=self.payload(account_id=account.json()["id"]))
        self.assertEqual(wrong.status_code, 404)
        self.assertEqual(member.get(foreign_path+f"/recurring-payments/{payment['id']}").status_code, 404)
