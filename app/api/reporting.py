"""Notification, analytics and CSV routes."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.reporting import AnalyticsResponse, NotificationPage, NotificationPatch, NotificationRefresh, NotificationResponse
from app.services.reporting import AnalyticsService, NotificationService, ReportService

notifications_router = APIRouter(prefix="/households/{household_id}/notifications",tags=["Уведомления"])
analytics_router = APIRouter(prefix="/households/{household_id}",tags=["Аналитика и отчёты"])


@notifications_router.get("",response_model=NotificationPage)
def list_notifications(
    household_id: int, user: CurrentUser, db: DbSession, unread_only: bool = False,
    limit: Annotated[int, Query(ge=1,le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
):
    return NotificationService(db).list(household_id,user.id,unread_only,limit,offset)


@notifications_router.post("/refresh",response_model=NotificationRefresh)
def refresh_notifications(household_id: int,user: WriteUser,db: DbSession):
    return NotificationService(db).refresh(household_id,user.id)


@notifications_router.patch("/{notification_id}",response_model=NotificationResponse)
def update_notification(household_id: int,notification_id: int,data: NotificationPatch,user: WriteUser,db: DbSession):
    return NotificationService(db).update(household_id,user.id,notification_id,data.is_read)


@analytics_router.get("/analytics",response_model=AnalyticsResponse)
def analytics(
    household_id: int,user: CurrentUser,db: DbSession,
    date_from: date | None = None,date_to: date | None = None,
):
    return AnalyticsService(db).get(household_id,user.id,date_from,date_to)


@analytics_router.get("/reports/export",response_class=Response,responses={200:{"content":{"text/csv":{}}}})
def export_report(
    household_id: int,user: CurrentUser,db: DbSession,
    date_from: date | None = None,date_to: date | None = None,
):
    filename,content = ReportService(db).export(household_id,user.id,date_from,date_to)
    return Response(content,media_type="text/csv",headers={"Content-Disposition":f'attachment; filename="{filename}"'})
