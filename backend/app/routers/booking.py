"""课堂观摩预约相关接口。

排课确认与观摩登记对「可安排场次」的判断必须一致，因此两处统一读取
``ClassScheduleService`` / ``ObservationService`` 暴露的同一套判断，
路由层不重复写业务规则。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services.class_schedule import ClassScheduleService
from app.services.observation import ObservationService

router = APIRouter(prefix="/api/booking", tags=["课堂观摩预约"])

schedule_svc = ClassScheduleService()
observation_svc = ObservationService()


@router.get("/slots")
def available_slots() -> dict[str, object]:
    """全部场次的可安排判断：可正式登记 / 仅可预约意向 / 冲突与优先处理提示。"""
    options = schedule_svc.schedule_options()
    return {
        "items": options,
        "total": len(options),
        "可登记场次": [item["排课单号"] for item in options if item["可观摩登记"]],
        "仅可预约场次": [item["排课单号"] for item in options if item["可预约意向"]],
    }


@router.get("/slot-check")
def check_slot(
    授课教师: str = Query(default=""),
    上课地点: str = Query(default=""),
    上课时间: str = Query(default=""),
) -> dict[str, object]:
    """按教师/教室/时段核对占用：教师与教室冲突分开列出，并给待确认优先次序。"""
    return schedule_svc.slot_analysis(
        teacher=授课教师, room=上课地点, time_slot=上课时间
    )


@router.get("/observation/eligibility")
def observation_eligibility(
    教师姓名: str = Query(default=""),
    课程名称: str = Query(default=""),
    授课日期: str = Query(default=""),
    观摩节次: str = Query(default=""),
    教室编号: str = Query(default=""),
    关联排课单: str = Query(default=""),
) -> dict[str, object]:
    """观摩登记前查资格：与登记接口内部使用的是同一个判断函数。"""
    return observation_svc.slot_eligibility({
        "教师姓名": 教师姓名,
        "课程名称": 课程名称,
        "授课日期": 授课日期,
        "观摩节次": 观摩节次,
        "教室编号": 教室编号,
        "关联排课单": 关联排课单,
    })


@router.get("/observation/todos")
def booking_todos() -> dict[str, object]:
    """预约待办：实时读回场次确认结果，标注优先处理场次或请课务员协调。"""
    items = observation_svc.booking_todos()
    return {"items": items, "total": len(items)}


@router.get("/class-schedule/{entry_id}/receipt")
def schedule_receipt(entry_id: int) -> dict[str, object]:
    """连接中断重开后，从原排课单取回这次确认处理结果（确认回执）。"""
    receipt = schedule_svc.get_confirmation_receipt(entry_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"排课单 {entry_id} 不存在或已归档")
    return receipt
