"""排课编排领域服务：排课单登记、确认、调整。

占用冲突判定规则（教师与教室分别核对，登记与确认共用同一套规则）：

* ``排课冲突``：同一授课教师在同一上课时间已有别的「已确认」排课单；
* ``教室冲突``：同一上课地点在同一上课时间已被别的「已确认」排课单占用。

登记入口只拦截与「已确认」场次的冲突；两张都还在待确认的单子可以先登记，
但在审批页面确认时必须再次核对，保证不会有两张冲突排课单同时拿到正式课次。
待确认单子按登记先后（id 从小到大）排优先次序，冲突未协调前后面的单子不能抢先确认。
每次确认处理（成功或拦截）都会在原排课单上留下「确认回执」，连接中断重开后可原样取回。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

CONFIRMED_STATUS = "已确认"
# 这些状态都属于尚未拿到正式课次、仍可能参与冲突协调的排课单。
PENDING_STATUSES = ("草稿", "待确认", "已调整")


class ClassScheduleService(BaseModuleService):
    MODULE = "class_schedule"
    ENTITY = "排课单"
    OPERATION_TERM = "确认排课"
    LIST_FIELDS = ["课程名称", "授课教师", "上课时间", "上课地点", "授课班级", "起止周次", "课时数量", "备注说明"]
    REQUIRED_FIELDS = ["课程名称", "授课教师", "上课时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已调整"]
    ACTION_RULES = {"确认排课": "已确认", "申请调整": "已调整", "执行调整": "已确认"}
    NEGATIVE_ACTIONS = []

    # 值班员可能在两个窗口同时点确认，确认全程加锁，保证同一时段只有一张单能确认成功。
    _confirm_lock = threading.Lock()

    # ------------------------------------------------------------------
    # 占用核对：教师、教室两个维度分别判断，冲突原因互不混淆
    # ------------------------------------------------------------------
    def _confirmed_conflicts(
        self, entry: dict[str, Any], exclude_id: int | None = None
    ) -> list[dict[str, Any]]:
        """返回 entry 与现有「已确认」排课单的全部占用冲突，教师、教室各算一条。"""
        teacher = str(entry.get("授课教师", "") or "").strip()
        room = str(entry.get("上课地点", "") or "").strip()
        time_slot = str(entry.get("上课时间", "") or "").strip()

        conflicts: list[dict[str, Any]] = []
        if not time_slot:
            return conflicts

        for row in store.rows(self.MODULE):
            row_id = int(row.get("id", 0))
            if exclude_id is not None and row_id == exclude_id:
                continue
            if row.get("status") != CONFIRMED_STATUS:
                continue
            if str(row.get("上课时间", "") or "").strip() != time_slot:
                continue

            if teacher and str(row.get("授课教师", "") or "").strip() == teacher:
                conflicts.append({
                    "冲突原因": "排课冲突",
                    "占用维度": "授课教师",
                    "冲突单号": row_id,
                    "说明": (
                        f"排课冲突（占用维度：授课教师）：教师 {teacher} 在 {time_slot} "
                        f"时段已有已确认排课单 #{row_id}"
                    ),
                })
            if room and str(row.get("上课地点", "") or "").strip() == room:
                conflicts.append({
                    "冲突原因": "教室冲突",
                    "占用维度": "上课地点",
                    "冲突单号": row_id,
                    "说明": (
                        f"教室冲突（占用维度：上课地点）：教室 {room} 在 {time_slot} "
                        f"时段已被已确认排课单 #{row_id} 占用"
                    ),
                })
        return conflicts

    def _pending_peers(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """同时间、同教师或同教室的其它待处理排课单，按登记先后（id）排序。"""
        teacher = str(entry.get("授课教师", "") or "").strip()
        room = str(entry.get("上课地点", "") or "").strip()
        time_slot = str(entry.get("上课时间", "") or "").strip()
        entry_id = int(entry.get("id", -1))
        if not time_slot:
            return []

        peers: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            if int(row.get("id", 0)) == entry_id:
                continue
            if row.get("status") not in PENDING_STATUSES:
                continue
            if str(row.get("上课时间", "") or "").strip() != time_slot:
                continue
            same_teacher = bool(
                teacher and str(row.get("授课教师", "") or "").strip() == teacher
            )
            same_room = bool(
                room and str(row.get("上课地点", "") or "").strip() == room
            )
            if same_teacher or same_room:
                peers.append(row)
        return sorted(peers, key=lambda row: int(row.get("id", 0)))

    def _pending_priority(
        self, entry: dict[str, Any]
    ) -> dict[str, Any] | None:
        """待确认冲突组里登记最早的单子优先；若优先的是别的单子则返回提示。"""
        peers = self._pending_peers(entry)
        if not peers:
            return None
        head = peers[0]
        if int(head.get("id", 0)) < int(entry.get("id", 0)):
            reasons = []
            if str(head.get("授课教师", "")).strip() == str(entry.get("授课教师", "")).strip():
                reasons.append("共用教师（占用维度：授课教师）")
            if str(head.get("上课地点", "")).strip() == str(entry.get("上课地点", "")).strip():
                reasons.append("共用教室（占用维度：上课地点）")
            return {
                "优先单号": int(head.get("id", 0)),
                "冲突原因": "、".join(reasons) or "同时段占用",
                "说明": (
                    f"同时段还有更早登记的待确认排课单 #{head.get('id')}（{ '、'.join(reasons) or '同时段占用' }），"
                    f"该单优先处理，请课务员先协调"
                ),
            }
        return None

    # ------------------------------------------------------------------
    # 确认回执：无论成功还是被冲突拦截都留痕，支持断线重连取回
    # ------------------------------------------------------------------
    def _save_receipt(
        self,
        entry: dict[str, Any],
        result: str,
        conflicts: list[dict[str, Any]] | None = None,
        priority: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        receipt = {
            "排课单号": int(entry.get("id", 0)),
            "动作": "确认排课",
            "结果": result,
            "处理时间": datetime.now().isoformat(timespec="seconds"),
            "冲突明细": conflicts or [],
            "优先单号": priority.get("优先单号") if priority else None,
        }
        entry["确认回执"] = receipt
        return receipt

    # ------------------------------------------------------------------
    # 登记：与确认共用同一套已确认占用判定，保证前后端判断一致
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """创建排课单：检测教师和教室在同一时段与已确认场次的冲突。"""
        probe = {
            "授课教师": values.get("授课教师", ""),
            "上课地点": values.get("上课地点", ""),
            "上课时间": values.get("上课时间", ""),
        }
        conflicts = self._confirmed_conflicts(probe)
        if conflicts:
            labels = "、".join(dict.fromkeys(item["冲突原因"] for item in conflicts))
            raise ValueError(
                f"排课登记被拦截（{labels}）：" + "；".join(item["说明"] for item in conflicts)
            )
        return super().create_entry(values)

    # ------------------------------------------------------------------
    # 动作
    # ------------------------------------------------------------------
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """执行动作。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action in ("确认排课", "执行调整"):
            return self._confirm(entry, action)

        return super().run_action(entry_id, action)

    def _confirm(
        self, entry: dict[str, Any], action: str
    ) -> tuple[dict[str, Any] | None, str]:
        entry_id = int(entry.get("id", 0))

        if action == "确认排课":
            allowed = ("待确认", "草稿", "已调整")
        else:  # 执行调整：调整后的单子重新确认，走同一套占用判定
            allowed = ("已调整",)
        if entry.get("status") not in allowed:
            if entry.get("status") == CONFIRMED_STATUS:
                # 幂等：已确认的单子重复确认不改变结果，直接取回上次处理回执。
                receipt = entry.get("确认回执") or self._save_receipt(entry, CONFIRMED_STATUS)
                return entry, (
                    f"排课单 {entry_id} 已是已确认状态，确认回执已取回："
                    f"{receipt['结果']}（{receipt['处理时间']}）"
                )
            return None, f"{self.ENTITY} {entry_id} 当前状态为'{entry.get('status')}'，不可确认"

        with self._confirm_lock:
            # 锁内重新取数，避免两个窗口并发确认时两边都读到旧状态。
            latest = self.get_entry(entry_id)
            assert latest is not None
            conflicts = self._confirmed_conflicts(latest, exclude_id=entry_id)
            priority = self._pending_priority(latest)

            if conflicts or priority:
                receipt = self._save_receipt(latest, "冲突拦截", conflicts, priority)
                latest["abnormal"] = True
                reasons = [item["说明"] for item in conflicts]
                if priority:
                    reasons.append(priority["说明"])
                labels = "、".join(
                    dict.fromkeys(item["冲突原因"] for item in conflicts)
                ) or "场次协调中"
                return None, (
                    f"确认被拦截（{labels}）：" + "；".join(reasons)
                    + f"。处理结果已写入排课单 {entry_id} 的确认回执，可随时取回"
                )

            result, message = super().run_action(entry_id, action)
            if result is not None:
                self._save_receipt(result, CONFIRMED_STATUS)
                result["abnormal"] = False
            return result, message

    # ------------------------------------------------------------------
    # 供课堂观摩等模块读取的场次可安排判断（两处判断必须一致，统一走这里）
    # ------------------------------------------------------------------
    def slot_analysis(
        self,
        teacher: str = "",
        room: str = "",
        time_slot: str = "",
    ) -> dict[str, Any]:
        """分析某个教师/教室/时段当前的确认结果与待确认优先次序。"""
        probe = {"授课教师": teacher, "上课地点": room, "上课时间": time_slot}
        conflicts = self._confirmed_conflicts(probe)
        pending = self._pending_peers(probe)
        priority_id = int(pending[0]["id"]) if pending else None
        can_confirm = not conflicts
        return {
            "授课教师": teacher,
            "上课地点": room,
            "上课时间": time_slot,
            "可确认": can_confirm,
            "冲突明细": conflicts,
            "待确认排课单": [int(row.get("id", 0)) for row in pending],
            "优先单号": priority_id,
            "协调提示": self._build_hint(conflicts, priority_id),
        }

    @staticmethod
    def _build_hint(conflicts: list[dict[str, Any]], priority_id: int | None) -> str:
        if conflicts:
            return "存在已确认占用冲突：" + "；".join(item["说明"] for item in conflicts)
        if priority_id is not None:
            return f"该时段仍有待确认排课单，登记最早的 #{priority_id} 优先处理，请课务员先协调"
        return "该时段无占用冲突"

    def schedule_options(self) -> list[dict[str, Any]]:
        """全部场次的观摩安排判断：已确认且无冲突才能正式登记，其余只能记预约意向。"""
        options: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            row_id = int(row.get("id", 0))
            conflicts = self._confirmed_conflicts(row, exclude_id=row_id)
            priority = self._pending_priority(row)
            is_confirmed = row.get("status") == CONFIRMED_STATUS
            can_register = is_confirmed and not conflicts
            options.append({
                "排课单号": row_id,
                "课程名称": row.get("课程名称", ""),
                "授课教师": row.get("授课教师", ""),
                "上课时间": row.get("上课时间", ""),
                "上课地点": row.get("上课地点", ""),
                "状态": row.get("status", ""),
                "可观摩登记": can_register,
                "可预约意向": not is_confirmed,
                "冲突明细": conflicts,
                "优先单号": priority.get("优先单号") if priority else None,
                "协调提示": self._build_hint(conflicts, priority.get("优先单号") if priority else None),
                "确认回执": row.get("确认回执"),
            })
        return options

    def get_confirmation_receipt(self, entry_id: int) -> dict[str, Any] | None:
        """连接中断重开后，从原排课单取回这次确认处理结果。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return None
        receipt = entry.get("确认回执")
        return {
            "排课单号": entry_id,
            "状态": entry.get("status"),
            "确认回执": receipt,
        }
