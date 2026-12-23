"""Integration tests for financial directories and balance calculations."""

from datetime import date
from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.main import app
from app.models import FinancialGoal, HouseholdMember, RecurringPayment, Transaction, Budget, BudgetLimit

PASSWORD = "HomeBudget-demo-2026!"
PREFIX = "/api/v1"


class LedgerApiTests(TestCase):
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
        response = self.client.post(
            PREFIX + "/households", json={"name":"Тестовый бюджет"}, headers=self.headers
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.household_id = response.json()["id"]
        self.path = f"{PREFIX}/households/{self.household_id}"

    def user(self):
        scheme = "https" if settings.cookie_secure else "http"
        client = TestClient(app, base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        email = f"ledger-{uuid4().hex}@example.com"
        registered = client.post(PREFIX + "/auth/register", json={
            "name":"Тест", "email":email, "password":PASSWORD,
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        login = client.post(PREFIX + "/auth/login", json={"email":email,"password":PASSWORD})
        self.assertEqual(login.status_code, 200, login.text)
        return client, {"X-CSRF-Token":login.json()["csrf_token"]}, registered.json()["id"]

    def post(self, collection, data):
        response = self.client.post(self.path + "/" + collection, json=data, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def patch(self, collection, object_id, data):
        return self.client.patch(
            self.path + f"/{collection}/{object_id}", json=data, headers=self.headers
        )

    def account(self, name="Наличные", balance="100.00", type="CASH"):
        return self.post("accounts", {"name":name,"type":type,"initial_balance":balance})

    def category(self, name="Продукты", type="EXPENSE"):
        return self.post("categories", {"name":name,"type":type})

    def add_tx(self, type, account_id, amount, *, category_id=None, destination_id=None, counterparty_id=None):
        self.db.add(Transaction(
            household_id=self.household_id, user_id=self.user_id, account_id=account_id,
            category_id=category_id, destination_account_id=destination_id,
            counterparty_id=counterparty_id, type=type, amount=Decimal(amount), date=date.today(),
        ))

    def test_account_creation_update_duplicate_archive_and_restore(self):
        account = self.account(balance="1200.50")
        self.assertEqual(account["balance"], "1200.50")
        account_id = account["id"]
        duplicate = self.client.post(
            self.path+"/accounts", json={"name":"НАЛИЧНЫЕ","type":"CASH"}, headers=self.headers
        )
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        changed = self.patch("accounts", account_id, {"name":"Кошелёк", "initial_balance":"1300"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["balance"], "1300.00")
        archived = self.patch("accounts", account_id, {"is_archived":True})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertEqual(self.client.get(self.path+"/accounts").json(), [])
        self.assertEqual(len(self.client.get(self.path+"/accounts?include_archived=true").json()),1)
        self.assertEqual(self.client.get(self.path+f"/accounts/{account_id}").status_code,200)
        self.assertEqual(self.patch("accounts",account_id,{"is_archived":False}).status_code,200)

    def test_category_duplicates_types_and_archive(self):
        expense = self.category()
        income = self.category("Продукты","INCOME")
        self.assertNotEqual(expense["id"],income["id"])
        duplicate = self.client.post(
            self.path+"/categories",json={"name":"ПРОДУКТЫ","type":"EXPENSE"},headers=self.headers
        )
        self.assertEqual(duplicate.status_code,409)
        self.assertEqual(len(self.client.get(self.path+"/categories?type=INCOME").json()),1)
        self.assertEqual(self.patch("categories",expense["id"],{"is_archived":True}).status_code,200)
        self.assertEqual(self.client.get(self.path+"/categories?type=EXPENSE").json(),[])
        self.assertEqual(len(self.client.get(self.path+"/categories?include_archived=true").json()),2)

    def test_balance_income_expense_and_bidirectional_transfers(self):
        first=self.account("Наличные","1000.00")
        second=self.account("Банк","100.00","BANK")
        income=self.category("Зарплата","INCOME")
        expense=self.category()
        self.add_tx("INCOME",first["id"],"100.00",category_id=income["id"])
        self.add_tx("EXPENSE",first["id"],"30.00",category_id=expense["id"])
        self.add_tx("TRANSFER",first["id"],"200.00",destination_id=second["id"])
        self.add_tx("TRANSFER",second["id"],"10.00",destination_id=first["id"])
        self.db.commit()
        rows={row["id"]:row for row in self.client.get(self.path+"/accounts").json()}
        self.assertEqual(rows[first["id"]]["balance"],"880.00")
        self.assertEqual(rows[second["id"]]["balance"],"290.00")
        changed=self.patch("accounts",first["id"],{"initial_balance":"999.00"})
        self.assertEqual(changed.status_code,409,changed.text)
        self.assertEqual(changed.json()["error"]["code"],"ACCOUNT_HAS_HISTORY")
        changed_type=self.patch("categories",expense["id"],{"type":"INCOME"})
        self.assertEqual(changed_type.status_code,409,changed_type.text)

    def test_counterparty_update_delete_and_history_protection(self):
        record=self.post("counterparties",{"name":"Магазин","description":"Текст"})
        updated=self.patch("counterparties",record["id"],{"description":None})
        self.assertEqual(updated.status_code,200,updated.text)
        self.assertIsNone(updated.json()["description"])
        unused=self.post("counterparties",{"name":"Другой"})
        self.assertEqual(self.client.delete(
            self.path+f"/counterparties/{unused['id']}",headers=self.headers
        ).status_code,204)
        account=self.account()
        category=self.category()
        self.add_tx("EXPENSE",account["id"],"10.00",category_id=category["id"],counterparty_id=record["id"])
        self.db.commit()
        blocked=self.client.delete(self.path+f"/counterparties/{record['id']}",headers=self.headers)
        self.assertEqual(blocked.status_code,409,blocked.text)

    def test_active_dependencies_and_budget_category_protection(self):
        account=self.account("Накопления","100.00","SAVINGS")
        category=self.category()
        self.db.add(FinancialGoal(
            household_id=self.household_id,account_id=account["id"],name="Цель",
            target_amount=Decimal("1000.00"),status="ACTIVE",
        ))
        self.db.add(RecurringPayment(
            household_id=self.household_id,account_id=account["id"],category_id=category["id"],
            name="Платёж",type="EXPENSE",amount=Decimal("10.00"),frequency="MONTHLY",
            next_date=date.today(),is_active=True,
        ))
        budget=Budget(
            household_id=self.household_id,month=date.today().replace(day=1),
            total_amount=Decimal("100.00"),
        )
        self.db.add(budget)
        self.db.flush()
        self.db.add(BudgetLimit(
            household_id=self.household_id,budget_id=budget.id,category_id=category["id"],
            amount=Decimal("50.00"),
        ))
        self.db.commit()
        self.assertEqual(self.patch("accounts",account["id"],{"is_archived":True}).status_code,409)
        self.assertEqual(self.patch("accounts",account["id"],{"type":"BANK"}).status_code,409)
        self.assertEqual(self.patch("categories",category["id"],{"is_archived":True}).status_code,409)
        self.assertEqual(self.patch("categories",category["id"],{"type":"INCOME"}).status_code,409)

    def test_member_read_only_and_cross_household_resources(self):
        account=self.account()
        member,headers,user_id=self.user()
        self.assertEqual(member.get(self.path+"/accounts").status_code,404)
        self.db.add(HouseholdMember(
            household_id=self.household_id,user_id=user_id,role="MEMBER",status="ACTIVE"
        ))
        self.db.commit()
        self.assertEqual(member.get(self.path+"/accounts").status_code,200)
        response=member.post(self.path+"/accounts",json={"name":"Нет","type":"CASH"},headers=headers)
        self.assertEqual(response.status_code,403)
        other=member.post(PREFIX+"/households",json={"name":"Своя семья"},headers=headers).json()["id"]
        self.assertEqual(member.get(f"{PREFIX}/households/{other}/accounts/{account['id']}").status_code,404)

    def test_money_precision_and_patch_validation(self):
        for amount in ["0.001", "-1.00", "NaN", "1e2", "1234567890123.00", 10.25]:
            with self.subTest(amount=amount):
                response=self.client.post(
                    self.path+"/accounts",
                    json={"name":"Неверный", "type":"CASH", "initial_balance":amount},
                    headers=self.headers,
                )
                self.assertEqual(response.status_code,422,response.text)
        account=self.account()
        self.assertEqual(self.patch("accounts",account["id"],{}).status_code,422)
        self.assertEqual(self.patch("accounts",account["id"],{"name":None}).status_code,422)
