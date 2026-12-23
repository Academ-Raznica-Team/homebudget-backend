"""Integration tests against local PostgreSQL with transaction rollback."""
from datetime import date, timedelta
from unittest import TestCase
from uuid import uuid4
import csv
import io

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import engine, get_db
from app.main import app
from app.models import HouseholdMember


class ReportingApiTests(TestCase):
    def setUp(self):
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        self.db = Session(bind=connection,join_transaction_mode="create_savepoint",expire_on_commit=False,autoflush=False)
        self.addCleanup(self.db.close)

        def override_db():
            yield self.db

        app.dependency_overrides[get_db] = override_db
        self.addCleanup(app.dependency_overrides.pop,get_db,None)
        self.client,self.headers,self.user_id = self.user()
        hh = self.client.post("/api/v1/households",json={"name":"Отчёты"},headers=self.headers)
        self.assertEqual(hh.status_code,201,hh.text)
        self.household_id = hh.json()["id"]
        self.path=f"/api/v1/households/{self.household_id}"
        self.cash=self.post("accounts",{"name":"Наличные","type":"CASH","initial_balance":"100.00"})["id"]
        self.card=self.post("accounts",{"name":"Карта","type":"CARD","initial_balance":"50.00"})["id"]
        self.food=self.post("categories",{"name":"Продукты","type":"EXPENSE"})["id"]
        self.income=self.post("categories",{"name":"Зарплата","type":"INCOME"})["id"]
        self.today=date.today()
        self.start=self.today-timedelta(days=1)
        self.period={"date_from":self.start.isoformat(),"date_to":self.today.isoformat()}

    def user(self):
        scheme="https" if settings.cookie_secure else "http"
        client=TestClient(app,base_url=f"{scheme}://testserver")
        self.addCleanup(client.close)
        password="HomeBudget-demo-2026!"
        email=f"rep-{uuid4().hex}@example.com"
        register=client.post("/api/v1/auth/register",json={"name":"Тест","email":email,"password":password})
        self.assertEqual(register.status_code,201,register.text)
        login=client.post("/api/v1/auth/login",json={"email":email,"password":password})
        self.assertEqual(login.status_code,200,login.text)
        return client,{"X-CSRF-Token":login.json()["csrf_token"]},register.json()["id"]

    def post(self, collection, data):
        response=self.client.post(self.path+"/"+collection,headers=self.headers,json=data)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def tx(self,kind,amount,day=None,**fields):
        data={"type":kind,"account_id":self.cash,"amount":amount,"date":(day or self.today).isoformat()}
        if kind=="INCOME": data["category_id"]=self.income
        elif kind=="EXPENSE": data["category_id"]=self.food
        else: data["destination_account_id"]=self.card
        return self.post("transactions",data|fields)

    def refresh(self):
        response=self.client.post(self.path+"/notifications/refresh",headers=self.headers)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()["created"]

    def test_analytics_opening_daily_category_totals(self):
        self.tx("INCOME","20.00",self.start-timedelta(days=1))
        self.tx("INCOME","30.00",self.start)
        self.tx("EXPENSE","12.50")
        self.tx("TRANSFER","10.00")
        response=self.client.get(self.path+"/analytics",params=self.period)
        self.assertEqual(response.status_code,200,response.text)
        data=response.json()
        self.assertEqual(data["balance_start"],"170.00")
        self.assertEqual(data["income"],"30.00")
        self.assertEqual(data["expense"],"12.50")
        self.assertEqual(data["net"],"17.50")
        self.assertEqual(data["balance_end"],"187.50")
        self.assertEqual([row["balance"] for row in data["daily"]],["200.00","187.50"])
        self.assertEqual({row["category_id"]:row["amount"] for row in data["categories"]},{self.food:"12.50",self.income:"30.00"})

    def test_empty_analytics_and_bad_period(self):
        response=self.client.get(self.path+"/analytics",params=self.period)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["categories"],[])
        self.assertEqual(response.json()["balance_end"],"150.00")
        params={"date_from":self.today.isoformat(),"date_to":self.start.isoformat()}
        for route in ("/analytics","/reports/export"):
            self.assertEqual(self.client.get(self.path+route,params=params).status_code,400)

    def test_export_period_transfer_and_formula_protection(self):
        self.tx("INCOME","20.00",self.start-timedelta(days=1))
        expense=self.tx("EXPENSE","10.25",comment="=1+1")
        transfer=self.tx("TRANSFER","3.00",comment="Перевод; карта")
        response=self.client.get(self.path+"/reports/export",params=self.period)
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn("text/csv",response.headers["content-type"])
        self.assertIn("attachment;",response.headers["content-disposition"])
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        rows=list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")),delimiter=";"))
        self.assertEqual([int(row["ID"]) for row in rows],[expense["id"],transfer["id"]])
        self.assertEqual(rows[0]["Комментарий"],"'=1+1")
        self.assertEqual(rows[0]["Категория"],"Продукты")
        self.assertEqual(rows[1]["Счёт назначения"],"Карта")

    def test_notification_thresholds_dedup_and_read_state(self):
        budget=self.client.put(self.path+f"/budgets/{self.today:%Y-%m}",headers=self.headers,json={
            "total_amount":"10.00","limits":[{"category_id":self.food,"amount":"5.00"}],
        })
        self.assertEqual(budget.status_code,200,budget.text)
        self.tx("EXPENSE","11.00")
        self.post("recurring-payments",{
            "name":"Интернет","type":"EXPENSE","account_id":self.cash,"category_id":self.food,
            "amount":"10.00","frequency":"MONTHLY","next_date":(self.today+timedelta(days=7)).isoformat(),
        })
        self.post("recurring-payments",{
            "name":"Позднее","type":"EXPENSE","account_id":self.cash,"category_id":self.food,
            "amount":"10.00","frequency":"MONTHLY","next_date":(self.today+timedelta(days=8)).isoformat(),
        })
        self.assertEqual(self.client.get(self.path+"/notifications").json()["total"],0)
        self.assertEqual(self.refresh(),3)
        self.assertEqual(self.refresh(),0)
        page=self.client.get(self.path+"/notifications").json()
        self.assertEqual(page["total"],3)
        self.assertEqual(page["unread_count"],3)
        self.assertEqual({row["type"] for row in page["items"]},{"BUDGET_EXCEEDED","LIMIT_EXCEEDED","PAYMENT_DUE"})
        nid=page["items"][0]["id"]
        updated=self.client.patch(self.path+f"/notifications/{nid}",headers=self.headers,json={"is_read":True})
        self.assertEqual(updated.status_code,200,updated.text)
        self.assertTrue(updated.json()["is_read"])
        self.assertEqual(self.refresh(),0)
        unread=self.client.get(self.path+"/notifications?unread_only=true&limit=1").json()
        self.assertEqual(unread["total"],2)
        self.assertEqual(unread["unread_count"],2)
        self.assertEqual(len(unread["items"]),1)

    def test_overdue_payment_new_occurrence_notification(self):
        payment=self.post("recurring-payments",{
            "name":"Ежедневный","type":"EXPENSE","account_id":self.cash,"category_id":self.food,
            "amount":"1.00","frequency":"DAILY","next_date":self.start.isoformat(),
        })
        self.assertEqual(self.refresh(),1)
        confirm=self.client.post(self.path+f"/recurring-payments/{payment['id']}/confirm",headers=self.headers,json={"planned_date":self.start.isoformat()})
        self.assertEqual(confirm.status_code,201,confirm.text)
        self.assertEqual(self.refresh(),1)
        self.assertEqual(self.refresh(),0)
        self.assertEqual(self.client.get(self.path+"/notifications").json()["total"],2)

    def test_member_notifications_private_and_foreign_household_denied(self):
        self.post("recurring-payments",{
            "name":"Интернет","type":"EXPENSE","account_id":self.cash,"category_id":self.food,
            "amount":"10.00","frequency":"MONTHLY","next_date":self.today.isoformat(),
        })
        self.assertEqual(self.refresh(),1)
        private=self.client.get(self.path+"/notifications").json()["items"][0]["id"]
        member,headers,member_id=self.user()
        self.db.add(HouseholdMember(household_id=self.household_id,user_id=member_id,role="MEMBER",status="ACTIVE"))
        self.db.commit()
        self.assertEqual(member.get(self.path+"/notifications").json()["total"],0)
        result=member.post(self.path+"/notifications/refresh",headers=headers)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["created"],1)
        self.assertEqual(member.patch(self.path+f"/notifications/{private}",headers=headers,json={"is_read":True}).status_code,404)
        self.assertEqual(member.get(self.path+"/analytics").status_code,200)
        self.assertEqual(member.get(self.path+"/reports/export").status_code,200)
        stranger,_,_=self.user()
        for route in ("/notifications","/analytics","/reports/export"):
            self.assertEqual(stranger.get(self.path+route).status_code,404)
