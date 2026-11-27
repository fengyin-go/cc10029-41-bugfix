<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <!-- 排课编排：确认回执面板，支持连接中断后取回本次处理结果 -->
    <section v-if="isSchedule" class="booking-panel" data-testid="schedule-receipt-panel">
      <h3>场次确认回执</h3>
      <p class="panel-hint">
        教师与教室占用分别核对；同一时段两张待确认单按登记先后排队，冲突未协调前后面的单子不能抢先确认。
      </p>
      <table v-if="slots.length" class="data-table compact">
        <thead>
          <tr>
            <th>排课单</th><th>教师</th><th>时间</th><th>教室</th><th>状态</th>
            <th>冲突原因</th><th>优先单号</th><th>确认回执</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="slot in slots" :key="slot.排课单号" :data-testid="`slot-${slot.排课单号}`">
            <td>#{{ slot.排课单号 }}</td>
            <td>{{ slot.授课教师 }}</td>
            <td>{{ slot.上课时间 }}</td>
            <td>{{ slot.上课地点 }}</td>
            <td>{{ slot.状态 }}</td>
            <td>
              <span v-if="slot.冲突明细.length" class="conflict-text">
                {{ slot.冲突明细.map((item) => item.冲突原因).join('、') }}
              </span>
              <span v-else>—</span>
            </td>
            <td>{{ slot.优先单号 ? `#${slot.优先单号}` : '—' }}</td>
            <td>
              <span v-if="slot.确认回执" :data-testid="`receipt-${slot.排课单号}`">
                {{ slot.确认回执.结果 }}（{{ slot.确认回执.处理时间 }}）
              </span>
              <span v-else>暂无</span>
            </td>
            <td>
              <button
                class="link"
                type="button"
                :data-testid="`fetch-receipt-${slot.排课单号}`"
                @click="fetchReceipt(slot.排课单号)"
              >
                取回处理结果
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="receiptMessage" class="receipt-text" data-testid="receipt-message">{{ receiptMessage }}</p>
    </section>

    <!-- 课堂观摩：预约待办读回场次确认结果 -->
    <section v-if="isObservation" class="booking-panel" data-testid="booking-todo-panel">
      <h3>观摩预约待办</h3>
      <p class="panel-hint">
        待办实时读取场次确认回执：已确认无冲突的场次可转正式登记；仍在协调的场次标注优先处理单或请课务员先协调。
      </p>
      <table v-if="todos.length" class="data-table compact">
        <thead>
          <tr>
            <th>预约记录</th><th>教师</th><th>课程</th><th>场次状态</th>
            <th>优先单号</th><th>冲突原因</th><th>办理指引</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="todo in todos" :key="todo.观摩记录号" :data-testid="`todo-${todo.观摩记录号}`">
            <td>#{{ todo.观摩记录号 }}</td>
            <td>{{ todo.教师姓名 }}</td>
            <td>{{ todo.课程名称 }}</td>
            <td>{{ todo.场次状态 }}</td>
            <td>{{ todo.优先单号 ? `#${todo.优先单号}` : '—' }}</td>
            <td>
              <span v-if="todo.冲突明细.length" class="conflict-text">
                {{ todo.冲突明细.map((item) => item.冲突原因).join('、') }}
              </span>
              <span v-else>—</span>
            </td>
            <td :class="todo.可转正式登记 ? 'ok-text' : 'warn-text'">{{ todo.办理指引 }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="empty-inline">暂无预约意向，所有观摩均为正式登记。</p>
    </section>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th v-if="isSchedule">确认回执</th>
          <th v-if="isObservation">登记类型 / 场次资格</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td v-if="isSchedule">
            <span v-if="receiptOf(row)" class="receipt-text">{{ receiptOf(row)?.结果 }}</span>
            <span v-else>—</span>
          </td>
          <td v-if="isObservation">
            <div>{{ String(row.登记类型 ?? '正式登记') }}</div>
            <small v-if="eligibilityOf(row)" :class="canFormal(row) ? 'ok-text' : 'warn-text'">
              {{ canFormal(row) ? '场次已确认无冲突' : eligibilityOf(row)?.协调提示 }}
            </small>
          </td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="tableColspan" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>

        <!-- 课堂观摩：先选登记类型，并可核对场次确认资格 -->
        <template v-if="isObservation">
          <label class="create-field">
            <span>登记类型</span>
            <select v-model="registerType" data-testid="create-登记类型">
              <option value="正式登记">正式登记（场次已确认且无冲突）</option>
              <option value="预约意向">预约意向（场次仍在协调）</option>
            </select>
          </label>
          <label class="create-field">
            <span>关联排课单号（可选）</span>
            <input v-model="createValues.关联排课单" data-testid="create-关联排课单" placeholder="如 8" />
          </label>
          <button class="btn ghost" type="button" data-testid="check-eligibility" @click="checkEligibility">
            核对场次确认资格
          </button>
          <p v-if="eligibility" class="eligibility-text" :class="eligibility.可正式登记 ? 'ok-text' : 'warn-text'">
            场次状态：{{ eligibility.状态 }}；{{ eligibility.协调提示 }}
          </p>
        </template>

        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  checkObservationEligibility,
  createEntry,
  downloadEntries,
  listEntries,
  loadBookingTodos,
  loadScheduleReceipt,
  loadScheduleSlots,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type {
  BookingTodo,
  ConfirmationReceipt,
  Eligibility,
  EntryRow,
  ScheduleSlot,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const isSchedule = meta.key === 'class_schedule'
const isObservation = meta.key === 'observation'

const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const registerType = ref('正式登记')
const eligibility = ref<Eligibility | null>(null)

const slots = ref<ScheduleSlot[]>([])
const todos = ref<BookingTodo[]>([])
const receiptMessage = ref('')

const tableColspan = computed(
  () => meta.fields.length + 1 + (isSchedule || isObservation ? 2 : 1),
)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => String(row.status) === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function receiptOf(row: EntryRow) {
  const value = row.确认回执
  return value && typeof value === 'object' ? (value as ScheduleSlot['确认回执']) : null
}

function eligibilityOf(row: EntryRow): Eligibility | null {
  const value = row.资格判断
  return value && typeof value === 'object' ? (value as Eligibility) : null
}

function canFormal(row: EntryRow): boolean {
  return eligibilityOf(row)?.可正式登记 ?? false
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  createValues.value.关联排课单 = ''
  registerType.value = '正式登记'
  eligibility.value = null
  errorMessage.value = ''
  showCreate.value = true
}

async function checkEligibility() {
  errorMessage.value = ''
  try {
    eligibility.value = await checkObservationEligibility(createValues.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '资格核对失败'
  }
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const values = { ...createValues.value }
    if (isObservation) values.登记类型 = registerType.value
    const result = await createEntry(meta.key, values)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function fetchReceipt(id: number) {
  errorMessage.value = ''
  receiptMessage.value = ''
  try {
    const receipt: ConfirmationReceipt = await loadScheduleReceipt(id)
    if (!receipt.确认回执) {
      receiptMessage.value = `排课单 #${id}（${receipt.状态}）暂无确认回执`
      return
    }
    const detail = receipt.确认回执.冲突明细
      .map((item) => `${item.冲突原因}（#${item.冲突单号}）`)
      .join('、') || '无占用冲突'
    receiptMessage.value =
      `排课单 #${id} 处理结果：${receipt.确认回执.结果}；状态：${receipt.状态}；` +
      `冲突：${detail}；处理时间：${receipt.确认回执.处理时间}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执取回失败'
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
    if (isSchedule) {
      const slotPayload = await loadScheduleSlots()
      slots.value = slotPayload.items
    }
    if (isObservation) {
      const todoPayload = await loadBookingTodos()
      todos.value = todoPayload.items
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
