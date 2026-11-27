"""测试各模块的业务约束：状态流转、幂等、冲突检测。"""
import pytest

from app.services.observation import ObservationService
from app.services.feedback import FeedbackService
from app.services.improve_plan import ImprovePlanService
from app.services.improve_task import ImproveTaskService
from app.services.progress_log import ProgressLogService
from app.services.peer_review import PeerReviewService
from app.services.review_meeting import ReviewMeetingService
from app.services.teach_record import TeachRecordService
from app.services.semester_goal import SemesterGoalService
from app.services.lesson_prep import LessonPrepService
from app.services.mentor_pair import MentorPairService
from app.services.exam_analysis import ExamAnalysisService
from app.services.quality_report import QualityReportService
from app.services.external_eval import ExternalEvalService
from app.services.class_schedule import ClassScheduleService
from app.services.resource_apply import ResourceApplyService
from app.services.teach_award import TeachAwardService
from app.services.textbook_select import TextbookSelectService
from app.services.course_group import CourseGroupService
from app.store import store


class TestObservationBusinessRules:
    """课堂观摩业务约束测试"""

    def setup_method(self):
        store.rows("observation").clear()
        store.rows("class_schedule").clear()
        self.svc = ObservationService()
        self.schedule_svc = ClassScheduleService()
        # 先准备一场已确认且无冲突的排课，观摩正式登记需要登记资格
        schedule, _ = self.schedule_svc.create_entry({
            "课程名称": "数学分析",
            "授课教师": "李老师",
            "上课时间": "2025-09-10 第1节",
            "上课地点": "教一101",
        })
        self.schedule_svc.run_action(schedule["id"], "确认排课")

    def test_archive_requires_submitted_status(self):
        entry, _ = self.svc.create_entry({"教师姓名": "李老师", "课程名称": "数学分析", "授课日期": "2025-09-10 第1节"})
        # 草稿状态不能直接归档
        result, msg = self.svc.run_action(entry["id"], "归档记录")
        assert result is None, "草稿状态不能直接归档"
        assert "先提交再归档" in msg

    def test_submit_then_archive_works(self):
        entry, _ = self.svc.create_entry({"教师姓名": "李老师", "课程名称": "数学分析", "授课日期": "2025-09-10 第1节"})
        result, _ = self.svc.run_action(entry["id"], "提交记录")
        assert result["status"] == "已提交"
        result2, _ = self.svc.run_action(entry["id"], "归档记录")
        assert result2["status"] == "已归档"

    def test_archived_cannot_return_to_draft(self):
        entry, _ = self.svc.create_entry({"教师姓名": "李老师", "课程名称": "数学分析", "授课日期": "2025-09-10 第1节"})
        self.svc.run_action(entry["id"], "提交记录")
        self.svc.run_action(entry["id"], "归档记录")
        result, msg = self.svc.run_action(entry["id"], "退回修改")
        assert result is None
        assert "不可退回修改" in msg


class TestFeedbackBusinessRules:
    """教学反馈业务约束测试"""

    def setup_method(self):
        store.rows("feedback").clear()
        self.svc = FeedbackService()

    def test_sign_feedback_is_idempotent(self):
        entry, _ = self.svc.create_entry({"反馈对象": "张老师", "反馈要点": "课堂互动不足", "改进建议": "增加提问环节"})
        result, _ = self.svc.run_action(entry["id"], "签收反馈")
        assert result["status"] == "已签收"
        # 重复签收应被拦截（幂等）
        result2, msg = self.svc.run_action(entry["id"], "签收反馈")
        assert result2 is None
        assert "无需重复签收" in msg

    def test_settled_feedback_cannot_be_signed(self):
        entry, _ = self.svc.create_entry({"反馈对象": "张老师", "反馈要点": "课堂互动不足", "改进建议": "增加提问环节"})
        self.svc.run_action(entry["id"], "签收反馈")
        self.svc.run_action(entry["id"], "确认办结")
        result, msg = self.svc.run_action(entry["id"], "签收反馈")
        assert result is None
        assert "已办结" in msg

    def test_cannot_settle_before_sign(self):
        entry, _ = self.svc.create_entry({"反馈对象": "张老师", "反馈要点": "课堂互动不足", "改进建议": "增加提问环节"})
        result, msg = self.svc.run_action(entry["id"], "确认办结")
        assert result is None
        assert "必须先签收" in msg

    def test_cannot_return_signed_feedback(self):
        entry, _ = self.svc.create_entry({"反馈对象": "张老师", "反馈要点": "课堂互动不足", "改进建议": "增加提问环节"})
        self.svc.run_action(entry["id"], "签收反馈")
        result, msg = self.svc.run_action(entry["id"], "退回重提")
        assert result is None
        assert "不可退回重提" in msg


class TestImprovePlanBusinessRules:
    """改进方案业务约束测试"""

    def setup_method(self):
        store.rows("improve_plan").clear()
        store.rows("feedback").clear()
        self.svc = ImprovePlanService()
        self.fb_svc = FeedbackService()

    def test_create_plan_with_approved_feedback(self):
        fb, _ = self.fb_svc.create_entry({"反馈对象": "王老师", "反馈要点": "教学方法单一", "改进建议": "引入互动式教学"})
        self.fb_svc.run_action(fb["id"], "签收反馈")
        # 使用 feedback:ID 格式引用
        plan, missing = self.svc.create_entry({
            "关联反馈": f"feedback:{fb['id']}",
            "改进目标": "提升教学互动性",
            "改进措施": "每月组织一次课堂互动观摩"
        })
        assert plan is not None
        assert missing == []

    def test_plan_cannot_be_approved_from_archived(self):
        plan, _ = self.svc.create_entry({
            "关联反馈": "反馈单#1",
            "改进目标": "提升教学互动性",
            "改进措施": "每月组织一次课堂互动观摩"
        })
        self.svc.run_action(plan["id"], "审核方案")
        # 审核通过后不能再审核
        result, msg = self.svc.run_action(plan["id"], "审核方案")
        assert result is None
        assert "不可审核" in msg


class TestSemesterGoalBusinessRules:
    """学期目标业务约束测试"""

    def setup_method(self):
        store.rows("semester_goal").clear()
        self.svc = SemesterGoalService()

    def test_no_duplicate_goals_for_same_teacher_semester(self):
        self.svc.create_entry({
            "目标描述": "提升教学评价满意度至90%",
            "量化指标": "满意度>=90%",
            "责任教师": "赵老师",
            "起始学期": "2025-秋季"
        })
        store.rows("semester_goal")[-1]["status"] = "已审定"
        with pytest.raises(ValueError, match="学期目标冲突"):
            self.svc.create_entry({
                "目标描述": "另一目标",
                "量化指标": "满意度>=95%",
                "责任教师": "赵老师",
                "起始学期": "2025-秋季"
            })

    def test_approve_checks_conflict(self):
        g1, _ = self.svc.create_entry({
            "目标描述": "提升教学评价满意度至90%",
            "量化指标": "满意度>=90%",
            "责任教师": "赵老师",
            "起始学期": "2025-秋季"
        })
        g2, _ = self.svc.create_entry({
            "目标描述": "第二目标",
            "量化指标": "满意度>=95%",
            "责任教师": "赵老师",
            "起始学期": "2025-秋季"
        })
        self.svc.run_action(g1["id"], "审定目标")
        result, msg = self.svc.run_action(g2["id"], "审定目标")
        assert result is None
        assert "冲突" in msg

    def test_abolish_requires_approved(self):
        g, _ = self.svc.create_entry({
            "目标描述": "提升教学评价满意度",
            "量化指标": "满意度>=90%",
            "责任教师": "赵老师",
        })
        result, msg = self.svc.run_action(g["id"], "废止目标")
        assert result is None
        assert "必须先审定" in msg


class TestMentorPairBusinessRules:
    """师徒结对业务约束测试"""

    def setup_method(self):
        store.rows("mentor_pair").clear()
        self.svc = MentorPairService()

    def test_mentor_cannot_be_in_multiple_active_pairs_same_period(self):
        self.svc.create_entry({
            "指导教师": "王老师",
            "青年教师": "小李",
            "结对目标": "提升教学能力",
            "起止日期": "2025-09至2026-01"
        })
        store.rows("mentor_pair")[-1]["status"] = "进行中"
        with pytest.raises(ValueError, match="结对冲突"):
            self.svc.create_entry({
                "指导教师": "王老师",
                "青年教师": "小张",
                "结对目标": "指导科研能力",
                "起止日期": "2025-09至2026-01"
            })

    def test_mentor_and_teacher_cannot_be_same(self):
        with pytest.raises(ValueError, match="不能是同一个人"):
            self.svc.create_entry({
                "指导教师": "王老师",
                "青年教师": "王老师",
                "结对目标": "自我提升"
            })


class TestClassScheduleBusinessRules:
    """排课编排业务约束测试"""

    def setup_method(self):
        store.rows("class_schedule").clear()
        self.svc = ClassScheduleService()

    def _make(self, teacher, slot, room, course="课程", status="待确认"):
        entry, _ = self.svc.create_entry({
            "课程名称": course,
            "授课教师": teacher,
            "上课时间": slot,
            "上课地点": room,
        })
        if status != entry["status"]:
            store.find("class_schedule", entry["id"])["status"] = status
        return entry

    def test_teacher_conflict_detection(self):
        self._make("周老师", "周一1-2节", "教101")
        store.rows("class_schedule")[-1]["status"] = "已确认"
        with pytest.raises(ValueError, match="排课冲突"):
            self.svc.create_entry({
                "课程名称": "线性代数",
                "授课教师": "周老师",
                "上课时间": "周一1-2节",
                "上课地点": "教202",
            })

    def test_room_conflict_detection_at_registration(self):
        self._make("周老师", "周一1-2节", "教101")
        store.rows("class_schedule")[-1]["status"] = "已确认"
        # 不同教师抢同一间已被占用的教室，登记时就要按教室冲突拦截
        with pytest.raises(ValueError, match="教室冲突"):
            self.svc.create_entry({
                "课程名称": "线性代数",
                "授课教师": "吴老师",
                "上课时间": "周一1-2节",
                "上课地点": "教101",
            })

    def test_two_pending_teacher_conflicts_cannot_both_confirm(self):
        """郑思周二9点两份待确认：只能确认登记最早的一张，第二张被排课冲突拦截。"""
        first = self._make("郑思", "周二9:00-9:45", "教A-201", "离散数学")
        second = self._make("郑思", "周二9:00-9:45", "教A-305", "算法设计")

        ok1, msg1 = self.svc.run_action(first["id"], "确认排课")
        assert ok1 is not None and ok1["status"] == "已确认"

        ok2, msg2 = self.svc.run_action(second["id"], "确认排课")
        assert ok2 is None
        assert "排课冲突" in msg2
        assert "授课教师" in msg2
        assert store.find("class_schedule", second["id"])["status"] == "待确认"
        # 被拦截的单子异常标记置位，并留下确认回执
        assert store.find("class_schedule", second["id"])["abnormal"] is True
        assert store.find("class_schedule", second["id"])["确认回执"]["结果"] == "冲突拦截"

    def test_two_teachers_same_room_cannot_both_confirm(self):
        """两个不同老师抢同一间教室：第二张按教室冲突拦截，与教师冲突原因分清。"""
        first = self._make("周敏", "周三10:00-10:45", "实验楼-402", "大学物理")
        second = self._make("陈岩", "周三10:00-10:45", "实验楼-402", "电路分析")

        ok1, _ = self.svc.run_action(first["id"], "确认排课")
        assert ok1 is not None and ok1["status"] == "已确认"

        ok2, msg2 = self.svc.run_action(second["id"], "确认排课")
        assert ok2 is None
        assert "教室冲突" in msg2
        assert "上课地点" in msg2
        assert "排课冲突" not in msg2

    def test_pending_priority_blocks_later_order(self):
        """待确认冲突按登记先后排队：后面的单子在优先单未协调前不能抢先确认。"""
        first = self._make("郑思", "周二9:00-9:45", "教A-201")
        second = self._make("郑思", "周二9:00-9:45", "教A-305")

        ok2, msg2 = self.svc.run_action(second["id"], "确认排课")
        assert ok2 is None
        assert f"#{first['id']}" in msg2
        assert "优先" in msg2
        # 优先单确认后，后单仍因已确认占用被拦，原因转为排课冲突
        self.svc.run_action(first["id"], "确认排课")
        ok2b, msg2b = self.svc.run_action(second["id"], "确认排课")
        assert ok2b is None
        assert "排课冲突" in msg2b

    def test_teacher_and_room_conflict_reasons_are_distinct(self):
        """同教师又同教室时，两条占用原因都要能分清。"""
        first = self._make("王老师", "周五3-4节", "教303")
        second = self._make("王老师", "周五3-4节", "教303", "另一门课")
        self.svc.run_action(first["id"], "确认排课")
        ok, msg = self.svc.run_action(second["id"], "确认排课")
        assert ok is None
        assert "排课冲突" in msg and "教室冲突" in msg
        assert "授课教师" in msg and "上课地点" in msg

    def test_confirmation_is_idempotent_and_receipt_recoverable(self):
        """重复确认幂等返回；确认回执可从原排课单取回，模拟断线重连。"""
        entry = self._make("林岚", "周一8:00-8:45", "教B-108")
        ok, _ = self.svc.run_action(entry["id"], "确认排课")
        assert ok["status"] == "已确认"

        again, msg = self.svc.run_action(entry["id"], "确认排课")
        assert again is not None and again["status"] == "已确认"
        assert "确认回执已取回" in msg

        receipt = self.svc.get_confirmation_receipt(entry["id"])
        assert receipt["排课单号"] == entry["id"]
        assert receipt["状态"] == "已确认"
        assert receipt["确认回执"]["结果"] == "已确认"

    def test_blocked_receipt_persists_for_reconnect(self):
        first = self._make("郑思", "周二9:00-9:45", "教A-201")
        second = self._make("郑思", "周二9:00-9:45", "教A-305")
        self.svc.run_action(first["id"], "确认排课")
        self.svc.run_action(second["id"], "确认排课")

        receipt = self.svc.get_confirmation_receipt(second["id"])
        assert receipt["状态"] == "待确认"
        assert receipt["确认回执"]["结果"] == "冲突拦截"
        assert receipt["确认回执"]["冲突明细"]

    def test_no_conflict_schedule_confirms_normally(self):
        entry = self._make("孙老师", "周四5-6节", "教405")
        ok, _ = self.svc.run_action(entry["id"], "确认排课")
        assert ok is not None and ok["status"] == "已确认"
        assert ok["abnormal"] is False


class TestObservationEligibilityRules:
    """课堂观摩依据场次确认回执判断登记资格"""

    def setup_method(self):
        store.rows("class_schedule").clear()
        store.rows("observation").clear()
        self.schedule_svc = ClassScheduleService()
        self.svc = ObservationService()

    def _schedule(self, teacher, slot, room, course="软件工程导论"):
        entry, _ = self.schedule_svc.create_entry({
            "课程名称": course, "授课教师": teacher,
            "上课时间": slot, "上课地点": room,
        })
        return entry

    def test_formal_registration_requires_confirmed_slot(self):
        schedule = self._schedule("林岚", "周一8:00-8:45", "教B-108")
        # 未确认前不能正式登记
        with pytest.raises(ValueError, match="预约意向"):
            self.svc.create_entry({
                "教师姓名": "林岚", "课程名称": "软件工程导论",
                "授课日期": "周一8:00-8:45",
            })
        # 待协调场次可以先记预约意向
        intent, _ = self.svc.create_entry({
            "教师姓名": "林岚", "课程名称": "软件工程导论",
            "授课日期": "周一8:00-8:45", "登记类型": "预约意向",
        })
        assert intent["status"] == "预约意向" and intent["abnormal"] is True

        # 场次确认无冲突后，新的申请可以正式登记
        self.schedule_svc.run_action(schedule["id"], "确认排课")
        formal, _ = self.svc.create_entry({
            "教师姓名": "林岚", "课程名称": "软件工程导论",
            "授课日期": "周一8:00-8:45",
        })
        assert formal["登记类型"] == "正式登记"
        assert formal["关联排课单"] == schedule["id"]

    def test_conflicting_slot_only_accepts_intent(self):
        first = self._schedule("郑思", "周二9:00-9:45", "教A-201", "离散数学")
        second = self._schedule("郑思", "周二9:00-9:45", "教A-305", "算法设计")

        # 两张都待确认时，预约待办能读到场次优先次序（#1 优先）
        eligibility_pending = self.svc.slot_eligibility({
            "教师姓名": "郑思", "课程名称": "算法设计",
            "授课日期": "周二9:00-9:45", "上课地点": "教A-305",
        })
        assert eligibility_pending["可正式登记"] is False
        assert eligibility_pending["优先单号"] == first["id"]

        self.schedule_svc.run_action(first["id"], "确认排课")
        # 第二张确认被拦，对应场次仍是待确认，只能预约意向
        blocked, _ = self.schedule_svc.run_action(second["id"], "确认排课")
        assert blocked is None

        eligibility = self.svc.slot_eligibility({
            "教师姓名": "郑思", "课程名称": "算法设计",
            "授课日期": "周二9:00-9:45", "上课地点": "教A-305",
        })
        assert eligibility["可正式登记"] is False
        assert eligibility["可预约意向"] is True
        assert any(item["冲突原因"] == "排课冲突" for item in eligibility["冲突明细"])

        intent, _ = self.svc.create_entry({
            "教师姓名": "郑思", "课程名称": "算法设计",
            "授课日期": "周二9:00-9:45", "登记类型": "预约意向",
        })
        todos = self.svc.booking_todos()
        todo = next(item for item in todos if item["观摩记录号"] == intent["id"])
        assert todo["可转正式登记"] is False
        assert "排课冲突" in todo["办理指引"]

    def test_booking_todo_reflects_latest_confirmation(self):
        """预约待办读实时确认结果：场次协调确认后可转正式登记。"""
        schedule = self._schedule("林岚", "周一8:00-8:45", "教B-108")
        intent, _ = self.svc.create_entry({
            "教师姓名": "林岚", "课程名称": "软件工程导论",
            "授课日期": "周一8:00-8:45", "登记类型": "预约意向",
        })
        todo_before = self.svc.booking_todos()[0]
        assert todo_before["可转正式登记"] is False

        self.schedule_svc.run_action(schedule["id"], "确认排课")
        todo_after = self.svc.booking_todos()[0]
        assert todo_after["可转正式登记"] is True
        assert "正式观摩登记" in todo_after["办理指引"]

        # 此时提交预约意向会自动转正式登记再流转
        result, _ = self.svc.run_action(intent["id"], "提交记录")
        assert result is not None and result["status"] == "已提交"
        assert result["登记类型"] == "正式登记"

    def test_intent_cannot_be_submitted_before_coordination(self):
        self._schedule("郑思", "周二9:00-9:45", "教A-201")
        intent, _ = self.svc.create_entry({
            "教师姓名": "郑思", "课程名称": "离散数学",
            "授课日期": "周二9:00-9:45", "登记类型": "预约意向",
        })
        result, msg = self.svc.run_action(intent["id"], "提交记录")
        assert result is None
        assert "预约意向" in msg and "协调" in msg

    def test_eligibility_matches_schedule_slot_analysis(self):
        """观摩端与排课端对可安排场次的判断一致。"""
        schedule = self._schedule("林岚", "周一8:00-8:45", "教B-108")
        self.schedule_svc.run_action(schedule["id"], "确认排课")
        options = {item["排课单号"]: item for item in self.schedule_svc.schedule_options()}
        eligibility = self.svc.slot_eligibility({
            "教师姓名": "林岚", "课程名称": "软件工程导论",
            "授课日期": "周一8:00-8:45",
        })
        assert options[schedule["id"]]["可观摩登记"] == eligibility["可正式登记"] is True

    def test_room_conflict_visible_to_observation(self):
        first = self._schedule("周敏", "周三10:00-10:45", "实验楼-402", "大学物理")
        second = self._schedule("陈岩", "周三10:00-10:45", "实验楼-402", "电路分析")
        self.schedule_svc.run_action(first["id"], "确认排课")
        self.schedule_svc.run_action(second["id"], "确认排课")
        eligibility = self.svc.slot_eligibility({
            "教师姓名": "陈岩", "课程名称": "电路分析",
            "授课日期": "周三10:00-10:45", "教室编号": "实验楼-402",
        })
        assert eligibility["可正式登记"] is False
        assert any(item["冲突原因"] == "教室冲突" for item in eligibility["冲突明细"])


class TestScheduleConcurrentConfirmation:
    """两个窗口并发确认同一批冲突排课：加锁后只能有一张成功。"""

    def setup_method(self):
        store.rows("class_schedule").clear()
        self.svc = ClassScheduleService()

    def test_concurrent_teacher_conflict_only_one_confirmed(self):
        import threading

        entries = [
            self.svc.create_entry({
                "课程名称": f"课程{i}", "授课教师": "郑思",
                "上课时间": "周二9:00-9:45", "上课地点": f"教A-{200 + i}",
            })[0]
            for i in range(2)
        ]
        outcomes: list[tuple[int, bool]] = []

        def worker(entry):
            result, _ = self.svc.run_action(entry["id"], "确认排课")
            outcomes.append((entry["id"], result is not None))

        threads = [threading.Thread(target=worker, args=(entry,)) for entry in entries]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert sum(1 for _, ok in outcomes if ok) == 1
        confirmed = [row for row in store.rows("class_schedule") if row["status"] == "已确认"]
        assert len(confirmed) == 1



class TestResourceApplyBusinessRules:
    """教学资源申请业务约束测试"""

    def setup_method(self):
        store.rows("resource_apply").clear()
        self.svc = ResourceApplyService()

    def test_resource_conflict_detection(self):
        self.svc.create_entry({
            "申请资源": "多媒体教室A",
            "用途说明": "上公开课",
            "使用时间": "2025-10-15上午"
        })
        store.rows("resource_apply")[-1]["status"] = "已批准"
        with pytest.raises(ValueError, match="资源冲突"):
            self.svc.create_entry({
                "申请资源": "多媒体教室A",
                "用途说明": "上公开课",
                "使用时间": "2025-10-15上午"
            })


class TestTextbookSelectBusinessRules:
    """教材选用业务约束测试"""

    def setup_method(self):
        store.rows("textbook_select").clear()
        self.svc = TextbookSelectService()

    def test_same_course_semester_cannot_have_duplicate(self):
        self.svc.create_entry({
            "教材名称": "高等数学第七版",
            "主编": "同济大学",
            "出版社": "高等教育出版社",
            "适用课程": "高等数学A",
            "选用学期": "2025-秋季"
        })
        store.rows("textbook_select")[-1]["status"] = "审核通过"
        with pytest.raises(ValueError, match="教材冲突"):
            self.svc.create_entry({
                "教材名称": "高等数学第八版",
                "主编": "同济大学",
                "出版社": "高等教育出版社",
                "适用课程": "高等数学A",
                "选用学期": "2025-秋季"
            })

    def test_order_requires_approved(self):
        entry, _ = self.svc.create_entry({
            "教材名称": "高等数学第七版",
            "主编": "同济大学",
            "出版社": "高等教育出版社",
        })
        result, msg = self.svc.run_action(entry["id"], "确认订购")
        assert result is None
        assert "先审核通过" in msg


class TestTeachAwardBusinessRules:
    """教学成果申报业务约束测试"""

    def setup_method(self):
        store.rows("teach_award").clear()
        self.svc = TeachAwardService()

    def test_submit_requires_approved(self):
        entry, _ = self.svc.create_entry({
            "成果名称": "智慧课堂研究",
            "完成团队": "教学改革组",
            "成果概要": "基于数据分析的教学方法改进",
        })
        result, msg = self.svc.run_action(entry["id"], "上报评审")
        assert result is None
        assert "先初审通过" in msg


class TestProgressLogBusinessRules:
    """进展记录业务约束测试"""

    def setup_method(self):
        store.rows("progress_log").clear()
        self.svc = ProgressLogService()

    def test_confirm_is_idempotent(self):
        entry, _ = self.svc.create_entry({
            "关联方案": "plan:1",
            "当前阶段": "第一阶段",
            "完成情况": "已完成80%"
        })
        result, _ = self.svc.run_action(entry["id"], "确认进展")
        assert result["status"] == "已确认"
        result2, msg = self.svc.run_action(entry["id"], "确认进展")
        assert result2 is None
        assert "无需重复确认" in msg

    def test_cannot_extend_confirmed_log(self):
        entry, _ = self.svc.create_entry({
            "关联方案": "plan:1",
            "当前阶段": "第一阶段",
            "完成情况": "已完成80%"
        })
        self.svc.run_action(entry["id"], "确认进展")
        result, msg = self.svc.run_action(entry["id"], "申请延期")
        assert result is None
        assert "不可再申请延期" in msg


class TestExternalEvalBusinessRules:
    """外部评估业务约束测试"""

    def setup_method(self):
        store.rows("external_eval").clear()
        self.svc = ExternalEvalService()

    def test_transfer_requires_received(self):
        entry, _ = self.svc.create_entry({
            "评估机构": "教育部评估中心",
            "评估指标": "教学质量综合评估",
            "评估结论": "良好"
        })
        result, msg = self.svc.run_action(entry["id"], "转办整改")
        assert result is None
        assert "先接收报告" in msg


class TestCrossModuleBusinessSnapshot:
    """跨模块业务快照测试"""

    def test_cross_module_snapshot_consistency(self):
        """测试跨模块数据快照的一致性"""
        from app.services.cross_module import module_snapshot
        snap = module_snapshot("feedback")
        assert "module" in snap
        assert "count" in snap
        assert "pending" in snap
        assert "abnormal" in snap