import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  BookingTodo,
  ConfirmationReceipt,
  Eligibility,
  EntryRow,
  OverviewResult,
  PageResult,
  ScheduleSlot,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 课堂观摩预约 / 场次确认（排课确认与观摩登记共用同一套后端判断）----

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('接口返回异常，场次信息未更新')
  return (await response.json()) as T
}

export async function loadScheduleSlots(): Promise<{ items: ScheduleSlot[]; total: number }> {
  return getJson('/api/booking/slots')
}

export async function checkObservationEligibility(
  values: Record<string, string>,
): Promise<Eligibility> {
  const query = new URLSearchParams(
    Object.entries(values).filter(([, value]) => value && value.trim() !== ''),
  ).toString()
  return getJson(`/api/booking/observation/eligibility?${query}`)
}

export async function loadBookingTodos(): Promise<{ items: BookingTodo[]; total: number }> {
  return getJson('/api/booking/observation/todos')
}

export async function loadScheduleReceipt(id: number): Promise<ConfirmationReceipt> {
  return getJson(`/api/booking/class-schedule/${id}/receipt`)
}
