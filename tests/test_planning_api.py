"""Integration scenarios against the existing local PostgreSQL test transaction."""
from datetime import date, timedelta
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.main import app
from app.models import HouseholdMember


class PlanningApiTests(TestCase):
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
        hh = self.client.post("/api/v1/households", json={"name":"Планирование"}, headers=self.headers)
        self.assertEqual(hh.status_code, 201, hh.text)
        self.household_id = hh.json()["id"]
        self.path = f"/api/v1/households/{self.household_id}"
        self.cash = self.post("accounts", {"name":"Наличные","type":"CASH","initial_balance":"1000.00"})["id"]
        self.savings = self.post("accounts", {"name":"Накопления","type":"SAVINGS","initial_balance":"25.00"})["id"]
        self.food = self.post("categories", {"name":"Продукты","type":"EXPENSE"})["id"]
        self.other = self.post("categories", {"name":"Прочее","type":"EXPENSE"})["id"]
        self.income = self.post("categories", {"name":"Зарплата","type":"INCOME"})["id"]
        self.today = date.today()
        self.month = self.today.strftime("%Y-%m")
        self.budget_path = self.path+"/budgets/"+self.month

    def user(self):
        scheme = "https" if settings.cookie_secure else "http"
        client = TestClient(app, base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        password = "HomeBudget-demo-2026!"
        email = f"plan-{uuid4().hex}@example.com"
        register = client.post("/api/v1/auth/register", json={"name":"Тест","email":email,"password":password})
        self.assertEqual(register.status_code, 201, register.text)
        login = client.post("/api/v1/auth/login", json={"email":email,"password":password})
        self.assertEqual(login.status_code, 200, login.text)
        return client, {"X-CSRF-Token":login.json()["csrf_token"]}, register.json()["id"]

    def post(self, collection, data):
        response = self.client.post(self.path+"/"+collection, headers=self.headers, json=data)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def put(self, total="100.00", limits=None):
        if limits is None:
            limits = [{"category_id":self.food,"amount":"40.00"}]
        return self.client.put(self.budget_path, headers=self.headers, json={"total_amount":total,"limits":limits})

    def expense(self, category, amount, day=None):
        return self.post("transactions", {
            "type":"EXPENSE","account_id":self.cash,"category_id":category,
            "amount":amount,"date":(day or self.today).isoformat(),
        })

    def goal(self, **fields):
        data = {"name":"Поездка","account_id":self.savings,"target_amount":"100.00"}
        return self.post("goals", data | fields)

    def test_budget_put_replace_and_month_validation(self):
        self.assertEqual(self.client.get(self.budget_path).status_code, 404)
        first = self.put()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["limits"][0]["amount"], "40.00")
        second = self.put("200.00", [{"category_id":self.other,"amount":"50.00"}])
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["id"], first.json()["id"])
        self.assertEqual([x["category_id"] for x in second.json()["limits"]], [self.other])
        third = self.put("200.00", [{"category_id":self.other,"amount":"80.00"}])
        self.assertEqual(third.status_code, 200, third.text)
        self.assertEqual(third.json()["limits"][0]["id"], second.json()["limits"][0]["id"])
        self.assertEqual(third.json()["limits"][0]["amount"], "80.00")
        self.assertEqual(len(self.client.get(self.path+"/budgets").json()), 1)
        self.assertEqual(self.client.get(self.path+"/budgets/2026-13").status_code, 400)

    def test_expenses_month_limit_and_transfer_exclusion(self):
        self.assertEqual(self.put().status_code, 200)
        expense = self.expense(self.food, "45.00")
        self.expense(self.other, "60.00")
        self.expense(self.food, "20.00", self.today.replace(day=1)-timedelta(days=1))
        self.post("transactions", {
            "type":"TRANSFER","account_id":self.cash,"destination_account_id":self.savings,
            "amount":"10.00","date":self.today.isoformat(),
        })
        b = self.client.get(self.budget_path).json()
        self.assertEqual(b["spent"], "105.00")
        self.assertEqual(b["remaining"], "-5.00")
        self.assertTrue(b["exceeded"])
        self.assertEqual(b["limits"][0]["spent"], "45.00")
        self.assertTrue(b["limits"][0]["exceeded"])
        edited = self.client.patch(self.path+f"/transactions/{expense['id']}", headers=self.headers, json={"amount":"20.00"})
        self.assertEqual(edited.status_code, 200, edited.text)
        b = self.client.get(self.budget_path).json()
        self.assertEqual(b["spent"], "80.00")
        self.assertFalse(b["exceeded"])
        self.assertFalse(b["limits"][0]["exceeded"])

    def test_invalid_budget_is_atomic(self):
        self.assertEqual(self.put().status_code, 200)
        for limits in (
            [{"category_id":self.food,"amount":"101.00"}],
            [{"category_id":self.food,"amount":"1.00"}]*2,
            [{"category_id":self.income,"amount":"10.00"}],
        ):
            response = self.put(limits=limits)
            self.assertEqual(response.status_code, 400, response.text)
        response = self.put(total="-1.00")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get(self.budget_path).json()["limits"][0]["amount"], "40.00")

    def test_goal_progress_updates_and_completion(self):
        goal = self.goal()
        self.assertEqual(goal["progress_percent"], "25.00")
        self.assertEqual(goal["remaining"], "75.00")
        path = self.path+f"/goals/{goal['id']}"
        premature = self.client.patch(path, headers=self.headers, json={"status":"COMPLETED"})
        self.assertEqual(premature.status_code, 409)
        self.post("transactions", {
            "type":"TRANSFER","account_id":self.cash,"destination_account_id":self.savings,
            "amount":"75.00","date":self.today.isoformat(),
        })
        data = self.client.get(path).json()
        self.assertTrue(data["reached"])
        self.assertEqual(data["current_amount"], "100.00")
        self.assertEqual(data["progress_percent"], "100.00")
        self.assertEqual(data["status"], "ACTIVE")
        complete = self.client.patch(path, headers=self.headers, json={"status":"COMPLETED"})
        self.assertEqual(complete.status_code, 200, complete.text)
        self.assertEqual(complete.json()["status"], "COMPLETED")
        self.assertEqual(len(self.client.get(self.path+"/goals?status=COMPLETED").json()), 1)

    def test_goal_account_validation_and_archive(self):
        data = {"name":"Новая цель","account_id":self.cash,"target_amount":"100.00"}
        response = self.client.post(self.path+"/goals", json=data, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        goal = self.goal()
        response = self.client.post(self.path+"/goals", json=data | {"account_id":self.savings}, headers=self.headers)
        self.assertEqual(response.status_code, 409)
        account_path = self.path+f"/accounts/{self.savings}"
        response = self.client.patch(account_path, json={"is_archived":True}, headers=self.headers)
        self.assertEqual(response.status_code, 409)
        path = self.path+f"/goals/{goal['id']}"
        archived = self.client.patch(path, headers=self.headers, json={"status":"ARCHIVED"})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertEqual(self.client.patch(account_path, json={"is_archived":True}, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.patch(path, headers=self.headers, json={"status":"ACTIVE"}).status_code, 409)

    def test_owner_member_and_foreign_resource(self):
        self.assertEqual(self.put().status_code, 200)
        goal = self.goal()
        member, headers, member_id = self.user()
        self.db.add(HouseholdMember(household_id=self.household_id,user_id=member_id,role="MEMBER",status="ACTIVE"))
        self.db.commit()
        self.assertEqual(member.get(self.budget_path).status_code, 200)
        path = self.path+f"/goals/{goal['id']}"
        self.assertEqual(member.get(path).status_code, 200)
        self.assertEqual(member.put(self.budget_path, headers=headers, json={"total_amount":"10.00","limits":[]}).status_code, 403)
        self.assertEqual(member.patch(path, headers=headers, json={"name":"Нет"}).status_code, 403)
        other = member.post("/api/v1/households", headers=headers, json={"name":"Другое"}).json()["id"]
        self.assertEqual(member.get(f"/api/v1/households/{other}/goals/{goal['id']}").status_code, 404)
        stranger, _, _ = self.user()
        self.assertEqual(stranger.get(self.budget_path).status_code, 404)
