"""Integration tests for transaction atomicity, authorization and history."""

from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.main import app
from app.models import HouseholdMember, RecurringPayment, Transaction

PASSWORD = "HomeBudget-demo-2026!"
PREFIX = "/api/v1"


class TransactionApiTests(TestCase):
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
        self.client,self.headers,self.user_id=self.user()
        household=self.client.post(
            PREFIX+"/households",json={"name":"Бюджет"},headers=self.headers
        )
        self.assertEqual(household.status_code,201,household.text)
        self.household_id=household.json()["id"]
        self.path=f"{PREFIX}/households/{self.household_id}"
        self.first=self.post("accounts",{"name":"Наличные","type":"CASH","initial_balance":"100.00"})["id"]
        self.second=self.post("accounts",{"name":"Карта","type":"CARD","initial_balance":"50.00"})["id"]
        self.income=self.post("categories",{"name":"Зарплата","type":"INCOME"})["id"]
        self.expense=self.post("categories",{"name":"Продукты","type":"EXPENSE"})["id"]

    def user(self):
        scheme="https" if settings.cookie_secure else "http"
        client=TestClient(app,base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        email=f"tx-{uuid4().hex}@example.com"
        registered=client.post(PREFIX+"/auth/register",json={
            "name":"Тест","email":email,"password":PASSWORD,
        })
        self.assertEqual(registered.status_code,201,registered.text)
        login=client.post(PREFIX+"/auth/login",json={"email":email,"password":PASSWORD})
        self.assertEqual(login.status_code,200,login.text)
        return client,{"X-CSRF-Token":login.json()["csrf_token"]},registered.json()["id"]

    def post(self, collection, data):
        response=self.client.post(self.path+"/"+collection,json=data,headers=self.headers)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def operation(self,type="EXPENSE",**changes):
        data={"type":type,"account_id":self.first,"amount":"10.00","date":date.today().isoformat()}
        if type=="EXPENSE":data["category_id"]=self.expense
        if type=="INCOME":data["category_id"]=self.income
        if type=="TRANSFER":data["destination_account_id"]=self.second
        data.update(changes)
        return data

    def tx(self,type="EXPENSE",**changes):
        return self.post("transactions",self.operation(type,**changes))

    def balance(self,account_id):
        response=self.client.get(self.path+f"/accounts/{account_id}")
        self.assertEqual(response.status_code,200,response.text)
        return response.json()["balance"]

    def patch(self,transaction_id,data):
        return self.client.patch(self.path+f"/transactions/{transaction_id}",json=data,headers=self.headers)

    def test_income_expense_transfer_and_exact_balance(self):
        self.tx("INCOME",amount="30.50")
        self.tx("EXPENSE",amount="0.10")
        transfer=self.tx("TRANSFER",amount="20.40")
        self.assertEqual(self.balance(self.first),"110.00")
        self.assertEqual(self.balance(self.second),"70.40")
        self.assertEqual(transfer["category_id"],None)
        self.assertEqual(transfer["destination_account_id"],self.second)
        detail=self.client.get(self.path+f"/transactions/{transfer['id']}")
        self.assertEqual(detail.status_code,200)
        self.assertEqual(detail.json()["amount"],"20.40")

    def test_invalid_operation_and_overdraft_rejected_atomically(self):
        for data,code in [
            (self.operation("TRANSFER",destination_account_id=self.first),400),
            (self.operation("EXPENSE",category_id=self.income),400),
            (self.operation("EXPENSE",amount="101.00"),409),
            (self.operation("TRANSFER",amount="101.00"),409),
            (self.operation("EXPENSE",date=(date.today()+timedelta(days=1)).isoformat()),400),
            (self.operation("EXPENSE",amount="1.001"),422),
        ]:
            with self.subTest(data=data):
                response=self.client.post(self.path+"/transactions",json=data,headers=self.headers)
                self.assertEqual(response.status_code,code,response.text)
        self.assertEqual(self.balance(self.first),"100.00")
        self.assertEqual(self.balance(self.second),"50.00")
        self.assertEqual(self.client.get(self.path+"/transactions").json()["total"],0)

    def test_update_delete_reverses_prior_deltas(self):
        expense=self.tx("EXPENSE",amount="40.00")
        changed=self.patch(expense["id"],{"account_id":self.second,"amount":"25.00"})
        self.assertEqual(changed.status_code,200,changed.text)
        self.assertEqual(self.balance(self.first),"100.00")
        self.assertEqual(self.balance(self.second),"25.00")
        bad=self.patch(expense["id"],{"amount":"51.00"})
        self.assertEqual(bad.status_code,409,bad.text)
        self.assertEqual(self.balance(self.second),"25.00")
        removed=self.client.delete(self.path+f"/transactions/{expense['id']}",headers=self.headers)
        self.assertEqual(removed.status_code,204,removed.text)
        self.assertEqual(self.balance(self.second),"50.00")
        income=self.tx("INCOME",amount="50.00")
        self.tx("EXPENSE",amount="140.00")
        bad_delete=self.client.delete(self.path+f"/transactions/{income['id']}",headers=self.headers)
        self.assertEqual(bad_delete.status_code,409,bad_delete.text)
        self.assertEqual(self.balance(self.first),"10.00")

    def test_permissions_resource_scope_and_member_author(self):
        member,headers,user_id=self.user()
        self.db.add(HouseholdMember(
            household_id=self.household_id,user_id=user_id,role="MEMBER",status="ACTIVE"
        ))
        self.db.commit()
        own=self.tx()
        rejected=member.patch(self.path+f"/transactions/{own['id']}",json={"comment":"Нет"},headers=headers)
        self.assertEqual(rejected.status_code,403)
        member_tx=member.post(self.path+"/transactions",json=self.operation(),headers=headers)
        self.assertEqual(member_tx.status_code,201,member_tx.text)
        member_id=member_tx.json()["id"]
        self.assertEqual(member_tx.json()["user_id"],user_id)
        self.assertEqual(member.patch(
            self.path+f"/transactions/{member_id}",json={"comment":"Моя"},headers=headers,
        ).status_code,200)
        self.assertEqual(self.patch(member_id,{"comment":"Владелец"}).status_code,200)
        foreign=member.post(PREFIX+"/households",json={"name":"Другая семья"},headers=headers)
        other=f"{PREFIX}/households/{foreign.json()['id']}"
        foreign_account=member.post(other+"/accounts",json={
            "name":"Другой","type":"CASH","initial_balance":"200.00",
        },headers=headers).json()["id"]
        self.assertEqual(member.get(other+f"/transactions/{member_id}").status_code,404)
        wrong=self.client.post(
            self.path+"/transactions",json=self.operation(account_id=foreign_account),headers=self.headers
        )
        self.assertEqual(wrong.status_code,404,wrong.text)

    def test_archived_resources_and_confirmed_recurring_record_protection(self):
        entry=self.tx("EXPENSE",comment="Старая")
        archived=self.client.patch(self.path+f"/accounts/{self.first}",json={"is_archived":True},headers=self.headers)
        self.assertEqual(archived.status_code,200,archived.text)
        response=self.client.post(self.path+"/transactions",json=self.operation(),headers=self.headers)
        self.assertEqual(response.status_code,409,response.text)
        self.assertEqual(self.patch(entry["id"],{"comment":"Исправленная"}).status_code,200)
        recurring=RecurringPayment(
            household_id=self.household_id,account_id=self.second,category_id=self.expense,
            name="Платёж",type="EXPENSE",amount=Decimal("10.00"),frequency="MONTHLY",
            next_date=date.today()+timedelta(days=30),is_active=True,
        )
        self.db.add(recurring)
        self.db.flush()
        tx=Transaction(
            household_id=self.household_id,user_id=self.user_id,account_id=self.second,
            category_id=self.expense,type="EXPENSE",amount=Decimal("10.00"),date=date.today(),
            recurring_payment_id=recurring.id,planned_date=date.today(),
        )
        self.db.add(tx)
        self.db.commit()
        response=self.client.delete(self.path+f"/transactions/{tx.id}",headers=self.headers)
        self.assertEqual(response.status_code,409,response.text)
        self.assertEqual(response.json()["error"]["code"],"RECURRING_OPERATION")

    def test_history_filters_search_sort_and_pagination(self):
        yesterday=(date.today()-timedelta(days=1)).isoformat()
        expense=self.tx("EXPENSE",amount="5.00",date=yesterday,comment="Покупка %")
        transfer=self.tx("TRANSFER",amount="10.00",comment="Перевод")
        self.tx("INCOME",amount="25.00",comment="Зарплата")
        path=self.path+"/transactions"
        page=self.client.get(path,params={"limit":1,"sort_by":"amount","sort_order":"asc"}).json()
        self.assertEqual(page["total"],3)
        self.assertEqual(page["items"][0]["id"],expense["id"])
        next_page=self.client.get(path,params={"limit":1,"offset":1,"sort_by":"amount","sort_order":"asc"}).json()
        self.assertEqual(next_page["items"][0]["id"],transfer["id"])
        self.assertEqual(self.client.get(path,params={"account_id":self.second}).json()["total"],1)
        self.assertEqual(self.client.get(path,params={"category_id":self.expense}).json()["total"],1)
        self.assertEqual(self.client.get(path,params={"search":"%"}).json()["total"],1)
        self.assertEqual(self.client.get(path,params={"search":"ПРОДУКТЫ"}).json()["total"],1)
        self.assertEqual(self.client.get(path,params={"date_to":yesterday}).json()["total"],1)
        self.assertEqual(self.client.get(path,params={"date_from":date.today().isoformat(),"date_to":yesterday}).status_code,400)
