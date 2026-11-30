/** 停机预约专用接口：成组预约、续测登记、改约与双边看板。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export type BookingResultItem = {
  仪器名称: string
  结果: string
  原因: string
  回单?: EntryRow
}

export type GroupBookingResult = {
  批次号: string
  停机日期: string
  新增回单: number
  结果列表: BookingResultItem[]
}

export type GroupBookingItem = { 仪器名称: string; 停机时段: string }

export type MutexState = { 仪器名称: string; 仪器状态: string; 提示: string }

export type OccupiedSlot = {
  仪器名称: string
  停机日期: string
  停机时段: string
  预约类型: string
  回单编号: string
}

export type BoardPayload = {
  运维可办理: EntryRow[]
  检定可办理: EntryRow[]
  仪器互斥状态: MutexState[]
  时段占用: OccupiedSlot[]
}

export type SimpleResult = { ok: boolean; message: string; entry?: EntryRow | null }

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

export function submitGroupBooking(payload: {
  批次号: string
  所属站点: string
  负责检定组: string
  停机日期: string
  items: GroupBookingItem[]
}): Promise<{ ok: boolean; message: string; data: GroupBookingResult | null }> {
  return postJson('/api/downtime/group-booking', payload)
}

export function submitContinueMeasurement(payload: {
  仪器名称: string
  所属站点: string
  负责检定组: string
  停机日期: string
  停机时段: string
}): Promise<SimpleResult> {
  return postJson('/api/downtime/continue-measurement', payload)
}

export function rescheduleBooking(id: number, 停机日期: string, 停机时段: string): Promise<SimpleResult> {
  return postJson(`/api/downtime/${id}/reschedule`, { 停机日期, 停机时段 })
}

export async function runBookingAction(id: number, action: string): Promise<SimpleResult> {
  return await postJson(`/api/downtime_booking/${id}/actions`, { action })
}

export async function loadBoard(): Promise<BoardPayload> {
  const response = await request('/api/downtime/board')
  const payload = (await response.json()) as { ok: boolean; board: BoardPayload }
  return payload.board
}

export async function listBookingRows(): Promise<EntryRow[]> {
  const response = await request('/api/downtime_booking?size=200')
  const payload = (await response.json()) as { items: EntryRow[] }
  return payload.items
}

export async function listInstrumentRows(): Promise<EntryRow[]> {
  const response = await request('/api/instrument?size=200')
  const payload = (await response.json()) as { items: EntryRow[] }
  return payload.items
}
