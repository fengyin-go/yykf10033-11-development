import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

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
  context: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, context }),
  })
  return await response.json()
}

/** 渠道经办领取待受理申请，领取时锁定渠道归属与经办快照。 */
export async function claimApplication(
  id: number,
  handler: string,
  region: string,
): Promise<ActionResult> {
  const response = await request(`/api/application/${id}/claim`, {
    method: 'POST',
    body: JSON.stringify({ handler, region }),
  })
  return await response.json()
}

/** 主管把合作渠道在新旧片区间转交。 */
export async function transferChannel(
  channelId: number,
  targetRegion: string,
  operator: string,
  remark = '',
): Promise<ActionResult> {
  const response = await request(`/api/channel_mgmt/${channelId}/transfer`, {
    method: 'POST',
    body: JSON.stringify({ target_region: targetRegion, operator, remark }),
  })
  return await response.json()
}

/** 贷款申请待办：本区待领取队列 + 本人已领取事项。 */
export async function loadTodoBoard(
  handler: string,
  region: string,
): Promise<import('@/data/types').TodoBoardResult> {
  const query = new URLSearchParams({ handler, region }).toString()
  const response = await request(`/api/application/todo/board?${query}`)
  if (!response.ok) throw new Error('贷款申请待办读取失败')
  return await response.json()
}

/** 渠道案件总览：按渠道/片区/经办/状态过滤。 */
export async function loadChannelCases(
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/channel_case/overview?${query}`)
  if (!response.ok) throw new Error('渠道案件读取失败')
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
