<template>
  <section class="page" data-module="downtime_booking">
    <header class="page-head">
      <div>
        <h2>停机预约</h2>
        <p class="page-desc">
          值班员在设备运维发起成组预约，逐台生成停机回单；检定组按已获同意的停机时段接手现场检定。
          现场测量与保养领机互斥：测量中的仪器不可领机，已入库的仪器不可再接测量。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload" type="button" @click="reload">刷新看板</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">回单总数</span>
        <strong class="stat-value">{{ bookings.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待确认</span>
        <strong class="stat-value">{{ countByStatus('待确认') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已确认</span>
        <strong class="stat-value">{{ countByStatus('已确认') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">冲突回单</span>
        <strong class="stat-value">{{ conflictCount }}</strong>
      </article>
    </div>

    <section class="panel" data-testid="group-booking">
      <h3>成组预约（设备运维入口）</h3>
      <div class="panel-form">
        <label>
          <span>批次号</span>
          <input v-model="groupForm.批次号" data-testid="group-batch" />
        </label>
        <label>
          <span>所属站点</span>
          <select v-model="groupForm.所属站点" data-testid="group-station">
            <option>东站</option>
            <option>西站</option>
          </select>
        </label>
        <label>
          <span>负责检定组</span>
          <input v-model="groupForm.负责检定组" data-testid="group-team" />
        </label>
        <label>
          <span>停机日期</span>
          <input v-model="groupForm.停机日期" type="date" data-testid="group-date" />
        </label>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>选择</th><th>仪器名称</th><th>安装位置</th><th>负责检定组</th><th>停机时段</th><th>资格提示</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in groupForm.items" :key="item.仪器名称">
            <td><input v-model="item.selected" type="checkbox" :data-testid="`pick-${item.仪器名称}`" /></td>
            <td>{{ item.仪器名称 }}</td>
            <td>{{ item.安装位置 }}</td>
            <td>{{ item.负责检定组 }}</td>
            <td>
              <input v-model="item.停机时段" :data-testid="`slot-${item.仪器名称}`" placeholder="HH:MM-HH:MM" />
            </td>
            <td class="muted">{{ item.hint }}</td>
          </tr>
        </tbody>
      </table>
      <div class="page-actions">
        <button class="btn primary" data-testid="submit-group" type="button" :disabled="submitting" @click="submitGroup">
          {{ submitting ? '提交中…' : '发起成组预约' }}
        </button>
        <button class="btn" data-testid="retry-group" type="button" :disabled="submitting" @click="submitGroup">
          按原批次重试
        </button>
      </div>
      <ul v-if="groupResults.length" class="result-list" data-testid="group-results">
        <li v-for="item in groupResults" :key="item.仪器名称" :data-result="item.结果">
          {{ item.仪器名称 }}：{{ item.结果 }}<span v-if="item.原因">（{{ item.原因 }}）</span>
        </li>
      </ul>
    </section>

    <section class="panel" data-testid="continue-booking">
      <h3>续测预约（检定入口）</h3>
      <div class="panel-form">
        <label>
          <span>仪器</span>
          <select v-model="contForm.仪器名称" data-testid="cont-instrument">
            <option v-for="inst in eastInstruments" :key="String(inst.仪器名称)" :value="String(inst.仪器名称)">
              {{ inst.仪器名称 }}
            </option>
          </select>
        </label>
        <label>
          <span>测量日期</span>
          <input v-model="contForm.停机日期" type="date" data-testid="cont-date" />
        </label>
        <label>
          <span>测量时段</span>
          <input v-model="contForm.停机时段" data-testid="cont-slot" placeholder="HH:MM-HH:MM" />
        </label>
        <button class="btn primary" data-testid="submit-continue" type="button" :disabled="submitting" @click="submitContinue">
          提交续测
        </button>
      </div>
    </section>

    <section class="panel" data-testid="mutex-board">
      <h3>仪器互斥状态与时段占用</h3>
      <p class="chip-row">
        <span
          v-for="item in board.仪器互斥状态"
          :key="item.仪器名称"
          class="chip"
          :class="{ warn: Boolean(item.提示) }"
        >
          {{ item.仪器名称 }}：{{ item.仪器状态 }}<template v-if="item.提示">（{{ item.提示 }}）</template>
        </span>
      </p>
      <p class="chip-row">
        <span v-if="!board.时段占用.length" class="muted">暂无已确认时段</span>
        <span v-for="slot in board.时段占用" :key="slot.回单编号" class="chip">
          {{ slot.仪器名称 }} {{ slot.停机日期 }} {{ slot.停机时段 }}（{{ slot.预约类型 }}）
        </span>
      </p>
    </section>

    <section class="panel" data-testid="ops-board">
      <h3>运维办理 · 停机预约回单</h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>回单编号</th><th>仪器名称</th><th>停机日期</th><th>停机时段</th>
            <th>批次号</th><th>当前状态</th><th>可执行动作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in opsReceipts" :key="row.id" :data-testid="`booking-row-${row.id}`" :data-status="String(row.status)">
            <td>{{ row.回单编号 }}</td>
            <td>{{ row.仪器名称 }}</td>
            <td>{{ row.停机日期 }}</td>
            <td>{{ row.停机时段 }}</td>
            <td>{{ row.批次号 }}</td>
            <td>
              {{ row.status }}
              <span v-if="row.abnormal" class="conflict-tag">冲突</span>
            </td>
            <td class="row-actions">
              <button
                v-for="action in rowActions(row)"
                :key="action"
                class="link"
                type="button"
                :data-testid="`booking-action-${row.id}-${action}`"
                @click="runRowAction(action, row)"
              >
                {{ action }}
              </button>
            </td>
          </tr>
          <tr v-if="!opsReceipts.length">
            <td colspan="7" class="empty-state">暂无停机预约回单，可先在上方发起成组预约</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="panel" data-testid="cal-board">
      <h3>检定办理 · 续测预约回单</h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>回单编号</th><th>仪器名称</th><th>测量日期</th><th>测量时段</th>
            <th>当前状态</th><th>续用结论</th><th>可执行动作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in calReceipts" :key="row.id" :data-testid="`booking-row-${row.id}`" :data-status="String(row.status)">
            <td>{{ row.回单编号 }}</td>
            <td>{{ row.仪器名称 }}</td>
            <td>{{ row.停机日期 }}</td>
            <td>{{ row.停机时段 }}</td>
            <td>
              {{ row.status }}
              <span v-if="row.abnormal" class="conflict-tag">冲突</span>
            </td>
            <td>{{ continuableOf(row) }}</td>
            <td class="row-actions">
              <button
                v-for="action in rowActions(row)"
                :key="action"
                class="link"
                type="button"
                :data-testid="`booking-action-${row.id}-${action}`"
                @click="runRowAction(action, row)"
              >
                {{ action }}
              </button>
            </td>
          </tr>
          <tr v-if="!calReceipts.length">
            <td colspan="7" class="empty-state">暂无续测预约回单，可在上方提交续测</td>
          </tr>
        </tbody>
      </table>
    </section>

    <div v-if="rescheduleTarget" class="modal-backdrop" data-testid="reschedule-modal">
      <form class="modal" @submit.prevent="submitReschedule">
        <h3>改约时段 · {{ rescheduleTarget.仪器名称 }}</h3>
        <label class="create-field">
          <span>停机日期</span>
          <input v-model="rescheduleForm.停机日期" type="date" data-testid="reschedule-date" required />
        </label>
        <label class="create-field">
          <span>停机时段</span>
          <input v-model="rescheduleForm.停机时段" data-testid="reschedule-slot" placeholder="HH:MM-HH:MM" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="rescheduleTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-reschedule" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认改约' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ bookings.length }} 条预约回单</span>
      <span v-if="infoMessage" class="info-text">{{ infoMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  listBookingRows,
  listInstrumentRows,
  loadBoard,
  rescheduleBooking,
  runBookingAction,
  submitContinueMeasurement,
  submitGroupBooking,
  type BoardPayload,
  type BookingResultItem,
} from '@/api/downtime'
import type { EntryRow } from '@/data/types'

type GroupItem = {
  仪器名称: string
  安装位置: string
  负责检定组: string
  selected: boolean
  停机时段: string
  hint: string
}

const today = new Date().toISOString().slice(0, 10)
const compactDate = today.replace(/-/g, '')

const bookings = ref<EntryRow[]>([])
const board = ref<BoardPayload>({ 运维可办理: [], 检定可办理: [], 仪器互斥状态: [], 时段占用: [] })
const eastInstruments = ref<EntryRow[]>([])
const groupResults = ref<BookingResultItem[]>([])
const infoMessage = ref('')
const errorMessage = ref('')
const submitting = ref(false)

const groupForm = ref({
  批次号: `BATCH-${compactDate}-AM`,
  所属站点: '东站',
  负责检定组: '检定一组',
  停机日期: today,
  items: [] as GroupItem[],
})
const contForm = ref({
  仪器名称: '',
  所属站点: '东站',
  负责检定组: '检定一组',
  停机日期: today,
  停机时段: '09:30-10:00',
})

const rescheduleTarget = ref<EntryRow | null>(null)
const rescheduleForm = ref({ 停机日期: '', 停机时段: '' })

const opsReceipts = computed(() =>
  bookings.value.filter((row) => row.预约类型 === '停机预约' && !['已办结', '已取消'].includes(String(row.status))),
)
const calReceipts = computed(() =>
  bookings.value.filter((row) => row.预约类型 === '续测预约' && !['已办结', '已取消'].includes(String(row.status))),
)
const conflictCount = computed(() => bookings.value.filter((row) => row.abnormal).length)

function countByStatus(status: string): number {
  return bookings.value.filter((row) => row.status === status).length
}

function defaultSlot(index: number): string {
  const fmt = (minutes: number) =>
    `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
  const start = 9 * 60 + index * 30
  return `${fmt(start)}-${fmt(start + 30)}`
}

function rowActions(row: EntryRow): string[] {
  const status = String(row.status)
  if (status === '待确认') return ['确认时段', '改约时段', '取消预约']
  if (status === '已确认') return ['办结回单', '改约时段', '取消预约']
  return []
}

function continuableOf(row: EntryRow): string {
  const found = board.value.检定可办理.find((item) => Number(item.id) === Number(row.id))
  return found ? String(found.续用结论 ?? '—') : '—'
}

async function runRowAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  infoMessage.value = ''
  if (action === '改约时段') {
    rescheduleForm.value = { 停机日期: String(row.停机日期), 停机时段: String(row.停机时段) }
    rescheduleTarget.value = row
    return
  }
  try {
    const result = await runBookingAction(Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function submitGroup() {
  errorMessage.value = ''
  infoMessage.value = ''
  const items = groupForm.value.items
    .filter((item) => item.selected)
    .map((item) => ({ 仪器名称: item.仪器名称, 停机时段: item.停机时段 }))
  if (!items.length) {
    errorMessage.value = '请先勾选要预约的仪器'
    return
  }
  submitting.value = true
  try {
    const result = await submitGroupBooking({
      批次号: groupForm.value.批次号,
      所属站点: groupForm.value.所属站点,
      负责检定组: groupForm.value.负责检定组,
      停机日期: groupForm.value.停机日期,
      items,
    })
    if (!result.ok || !result.data) throw new Error(result.message)
    groupResults.value = result.data.结果列表
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '成组预约提交失败'
  } finally {
    submitting.value = false
  }
}

async function submitContinue() {
  errorMessage.value = ''
  infoMessage.value = ''
  submitting.value = true
  try {
    const result = await submitContinueMeasurement({ ...contForm.value })
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '续测预约提交失败'
  } finally {
    submitting.value = false
  }
}

async function submitReschedule() {
  if (!rescheduleTarget.value) return
  errorMessage.value = ''
  infoMessage.value = ''
  submitting.value = true
  try {
    const result = await rescheduleBooking(
      Number(rescheduleTarget.value.id),
      rescheduleForm.value.停机日期,
      rescheduleForm.value.停机时段,
    )
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    rescheduleTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '改约失败'
  } finally {
    submitting.value = false
  }
}

async function reload() {
  try {
    const [rows, boardPayload] = await Promise.all([listBookingRows(), loadBoard()])
    bookings.value = rows
    board.value = boardPayload
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '停机预约数据读取失败'
  }
}

onMounted(async () => {
  try {
    const instruments = await listInstrumentRows()
    const east = instruments.filter((row) => String(row.安装位置).includes('东站'))
    const west = instruments.filter((row) => !String(row.安装位置).includes('东站'))
    eastInstruments.value = east
    groupForm.value.items = [
      ...east.map((row, index) => ({
        仪器名称: String(row.仪器名称),
        安装位置: String(row.安装位置),
        负责检定组: String(row.负责检定组 ?? ''),
        selected: true,
        停机时段: defaultSlot(index),
        hint: '',
      })),
      ...west.map((row) => ({
        仪器名称: String(row.仪器名称),
        安装位置: String(row.安装位置),
        负责检定组: String(row.负责检定组 ?? ''),
        selected: false,
        停机时段: defaultSlot(0),
        hint: '非东站指名仪器，同型号测量点没有办理资格',
      })),
    ]
    if (east.some((row) => row.仪器名称 === '横风仪M2')) {
      contForm.value.仪器名称 = '横风仪M2'
    } else if (east.length) {
      contForm.value.仪器名称 = String(east[0].仪器名称)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '仪器清单读取失败'
  }
  await reload()
})
</script>

<style scoped>
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 14px;
}
.panel h3 {
  margin: 0 0 10px;
  font-size: 14px;
}
.panel-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
  margin-bottom: 10px;
}
.panel-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--muted);
}
.panel-form input,
.panel-form select {
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 13px;
}
.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 6px 0;
}
.chip {
  background: #eef2f8;
  border-radius: 12px;
  padding: 3px 10px;
  font-size: 12px;
}
.chip.warn {
  background: #fde8e7;
  color: #b42318;
}
.conflict-tag {
  color: #b42318;
  font-size: 12px;
  margin-left: 4px;
}
.result-list {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 13px;
}
.result-list li[data-result='拒绝'] {
  color: #b42318;
}
.result-list li[data-result='跳过'] {
  color: var(--muted);
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
.info-text {
  color: #067647;
}
</style>
