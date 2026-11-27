/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | null | object
}

export type ConflictDetail = {
  冲突原因: string
  占用维度: string
  冲突单号: number
  说明: string
}

export type ScheduleSlot = {
  排课单号: number
  课程名称: string
  授课教师: string
  上课时间: string
  上课地点: string
  状态: string
  可观摩登记: boolean
  可预约意向: boolean
  冲突明细: ConflictDetail[]
  优先单号: number | null
  协调提示: string
  确认回执: Record<string, unknown> | null
}

export type BookingTodo = {
  观摩记录号: number
  教师姓名: string
  课程名称: string
  授课日期: string
  关联排课单: number | null
  场次状态: string
  可转正式登记: boolean
  优先单号: number | null
  冲突明细: ConflictDetail[]
  办理指引: string
}

export type Eligibility = {
  可正式登记: boolean
  可预约意向: boolean
  状态: string
  排课单号: number | null
  冲突明细: ConflictDetail[]
  优先单号: number | null
  协调提示: string
}

export type ConfirmationReceipt = {
  排课单号: number
  状态: string
  确认回执: {
    排课单号: number
    动作: string
    结果: string
    处理时间: string
    冲突明细: ConflictDetail[]
    优先单号: number | null
  } | null
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
