"""课堂观摩领域服务：观摩记录登记、提交、修改、归档，含状态联动和跨模块校验。

观摩资格依据排课编排的「场次确认回执」判断，与排课确认共用同一套占用判定：

* 排课单已确认且无教师/教室占用冲突的场次 -> 可以做正式观摩登记；
* 仍在协调中（待确认/草稿/已调整）或存在冲突的场次 -> 只能先记「预约意向」，
  预约待办会实时读回场次确认结果，告诉值班员哪一场优先处理、或请课务员先协调；
* 找不到对应场次时不臆造资格，按待协调处理（仅可预约意向）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.class_schedule import CONFIRMED_STATUS, ClassScheduleService
from app.store import store

REGISTER_FORMAL = "正式登记"
REGISTER_INTENT = "预约意向"
INTENT_STATUS = "预约意向"


class ObservationService(BaseModuleService):
    MODULE = "observation"
    ENTITY = "观摩记录"
    OPERATION_TERM = "提交记录"
    LIST_FIELDS = ["教师姓名", "课程名称", "授课日期", "观摩节次", "教室编号", "观摩人员", "评分等级", "亮点摘要"]
    REQUIRED_FIELDS = ["教师姓名", "课程名称", "授课日期"]
    STATUS_ORDER = ["草稿", "待提交", "已提交", "已归档"]
    ACTION_RULES = {"提交记录": "已提交", "退回修改": "草稿", "归档记录": "已归档"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.schedule_svc = ClassScheduleService()

    # ------------------------------------------------------------------
    # 场次匹配与资格判断：全部委托排课服务，保证两处判断一致
    # ------------------------------------------------------------------
    def locate_schedule(
        self,
        teacher: str,
        course: str,
        date: str,
        slot: str = "",
        room: str = "",
        schedule_ref: str = "",
    ) -> dict[str, Any] | None:
        """按排课单号或教师/课程/日期/节次/教室信息定位对应场次。"""
        ref = str(schedule_ref or "").strip()
        if ref.isdigit():
            row = self.schedule_svc.get_entry(int(ref))
            if row is not None:
                return row

        teacher = str(teacher or "").strip()
        course = str(course or "").strip()
        date = str(date or "").strip()
        slot = str(slot or "").strip()
        room = str(room or "").strip()

        candidates: list[tuple[int, dict[str, Any]]] = []
        for row in store.rows("class_schedule"):
            score = 0
            row_teacher = str(row.get("授课教师", "") or "").strip()
            row_course = str(row.get("课程名称", "") or "").strip()
            row_time = str(row.get("上课时间", "") or "").strip()
            row_room = str(row.get("上课地点", "") or "").strip()
            if teacher and row_teacher == teacher:
                score += 4
            if course and row_course == course:
                score += 3
            if date and (date in row_time or row_time in date):
                score += 2
            if slot and slot in row_time:
                score += 1
            if room and row_room == room:
                score += 1
            if score:
                candidates.append((score, row))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def slot_eligibility(self, values: dict[str, Any]) -> dict[str, Any]:
        """返回某条观摩申请对应场次的可安排判断（与排课确认规则同源）。"""
        schedule = self.locate_schedule(
            teacher=str(values.get("教师姓名", "")),
            course=str(values.get("课程名称", "")),
            date=str(values.get("授课日期", "")),
            slot=str(values.get("观摩节次", "")),
            room=str(values.get("教室编号", "")),
            schedule_ref=str(values.get("关联排课单", "")),
        )
        if schedule is None:
            return {
                "可正式登记": False,
                "可预约意向": True,
                "状态": "未匹配场次",
                "排课单号": None,
                "冲突明细": [],
                "优先单号": None,
                "协调提示": "未匹配到排课场次，请课务员先核实并协调排课",
            }

        row_id = int(schedule.get("id", 0))
        conflicts = self.schedule_svc._confirmed_conflicts(schedule, exclude_id=row_id)
        priority = self.schedule_svc._pending_priority(schedule)
        is_confirmed = schedule.get("status") == CONFIRMED_STATUS
        can_register = is_confirmed and not conflicts
        hint = self.schedule_svc._build_hint(
            conflicts, priority.get("优先单号") if priority else None
        )
        return {
            "可正式登记": can_register,
            "可预约意向": not is_confirmed or bool(conflicts),
            "状态": schedule.get("status", ""),
            "排课单号": row_id,
            "冲突明细": conflicts,
            "优先单号": priority.get("优先单号") if priority else None,
            "协调提示": hint if not can_register else "该场次已确认且无占用冲突",
        }

    # ------------------------------------------------------------------
    # 登记：拿到资格的场次走正式登记，仍在协调的只能记预约意向
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        register_type = str(values.get("登记类型", REGISTER_FORMAL) or REGISTER_FORMAL).strip()
        eligibility = self.slot_eligibility(values)

        if register_type == REGISTER_FORMAL and not eligibility["可正式登记"]:
            raise ValueError(
                "该场次尚未取得观摩登记资格，不能正式登记，只能先记预约意向。"
                + eligibility["协调提示"]
            )
        if register_type == REGISTER_INTENT and not eligibility["可预约意向"]:
            # 已具备正式资格的场次不必再记意向，直接走正式登记。
            raise ValueError("该场次已确认且无冲突，可直接做正式观摩登记，无需记预约意向")

        entry, missing = super().create_entry(values)
        if entry is None:
            return entry, missing

        # 登记类型、关联排课单等扩展字段不在通用 LIST_FIELDS 里，登记后补写。
        entry["关联排课单"] = eligibility["排课单号"]
        entry["登记类型"] = register_type
        entry["资格判断"] = {
            "可正式登记": eligibility["可正式登记"],
            "状态": eligibility["状态"],
            "冲突明细": eligibility["冲突明细"],
            "优先单号": eligibility["优先单号"],
            "协调提示": eligibility["协调提示"],
        }

        if register_type == REGISTER_INTENT:
            entry["status"] = INTENT_STATUS
            entry["pending"] = True
            entry["abnormal"] = True
        else:
            entry["abnormal"] = False
        return entry, []

    # ------------------------------------------------------------------
    # 预约待办：实时读回场次确认结果，知道哪场优先、冲突原因是什么
    # ------------------------------------------------------------------
    def booking_todos(self) -> list[dict[str, Any]]:
        todos: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            if row.get("登记类型") != REGISTER_INTENT:
                continue
            eligibility = self.slot_eligibility({
                "教师姓名": row.get("教师姓名", ""),
                "课程名称": row.get("课程名称", ""),
                "授课日期": row.get("授课日期", ""),
                "观摩节次": row.get("观摩节次", ""),
                "教室编号": row.get("教室编号", ""),
                "关联排课单": row.get("关联排课单", "") or "",
            })
            todos.append({
                "观摩记录号": int(row.get("id", 0)),
                "教师姓名": row.get("教师姓名", ""),
                "课程名称": row.get("课程名称", ""),
                "授课日期": row.get("授课日期", ""),
                "关联排课单": eligibility["排课单号"],
                "场次状态": eligibility["状态"],
                "可转正式登记": eligibility["可正式登记"],
                "优先单号": eligibility["优先单号"],
                "冲突明细": eligibility["冲突明细"],
                "办理指引": (
                    "场次已确认无冲突，可办理正式观摩登记"
                    if eligibility["可正式登记"]
                    else eligibility["协调提示"]
                ),
            })
        return todos

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """执行动作，含状态联动约束。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        # 预约意向不能直接提交/归档，必须先确认场次资格后转为正式登记。
        if entry.get("status") == INTENT_STATUS and action in ("提交记录", "归档记录"):
            eligibility = self.slot_eligibility({
                "教师姓名": entry.get("教师姓名", ""),
                "课程名称": entry.get("课程名称", ""),
                "授课日期": entry.get("授课日期", ""),
                "观摩节次": entry.get("观摩节次", ""),
                "教室编号": entry.get("教室编号", ""),
                "关联排课单": entry.get("关联排课单", "") or "",
            })
            if not eligibility["可正式登记"]:
                return None, (
                    f"{self.ENTITY} {entry_id} 仍为预约意向，"
                    + eligibility["协调提示"]
                    + "，协调完成后先转正式登记再提交"
                )
            entry["登记类型"] = REGISTER_FORMAL
            entry["status"] = "草稿"
            entry["abnormal"] = False
            entry["资格判断"] = eligibility

        # 归档记录：必须是已提交的才能归档
        if action == "归档记录":
            if entry.get("status") not in ("已提交", "待提交"):
                return None, f"{self.ENTITY} {entry_id} 当前状态为'{entry.get('status')}'，必须先提交再归档"
            if entry.get("status") == "已归档":
                return None, f"{self.ENTITY} {entry_id} 已是已归档状态，不可重复归档"

        # 退回修改：已归档后不能退回
        if action == "退回修改":
            if entry.get("status") in ("已提交", "已归档"):
                return None, f"{self.ENTITY} {entry_id} 已经{entry.get('status')}，不可退回修改"

        return super().run_action(entry_id, action)
