import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult, ContractRisk, ClassificationResult,
  DiffResult, EntryRow, OverviewResult, PageResult, ReviewSubmit,
  TemplateMatch,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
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

// ---------------------------------------------------------------------------
// 合同审查 AI API
// ---------------------------------------------------------------------------

/** AI 条款分类 */
export async function classifyClause(
  contractId: number, clauseText: string,
): Promise<ClassificationResult> {
  const response = await request('/api/contract-ai/classify', {
    method: 'POST',
    body: JSON.stringify({ contract_id: contractId, clause_text: clauseText }),
  })
  if (!response.ok) throw new Error('AI条款分类失败')
  return await response.json()
}

/** 批量 AI 条款分类 */
export async function batchClassifyClauses(
  contractId: number, clauses: string[],
): Promise<{ contract_id: number; total: number; items: ClassificationResult[] }> {
  const query = new URLSearchParams({ contract_id: String(contractId), clauses: JSON.stringify(clauses) })
  const response = await request(`/api/contract-ai/batch-classify?${query}`)
  if (!response.ok) throw new Error('批量AI分类失败')
  return await response.json()
}

/** 人工复核提交 */
export async function submitReview(item: ReviewSubmit): Promise<Record<string, unknown>> {
  const response = await request('/api/contract-ai/review', {
    method: 'POST',
    body: JSON.stringify(item),
  })
  if (!response.ok) throw new Error('提交复核失败')
  return await response.json()
}

/** 获取待人工复核列表 */
export async function getPendingReviews(): Promise<{ total: number; items: Record<string, unknown>[] }> {
  const response = await request('/api/contract-ai/pending-reviews')
  if (!response.ok) throw new Error('获取待复核列表失败')
  return await response.json()
}

/** 合同文本比对 */
export async function compareContracts(
  contractId: number, original: string, revised: string,
): Promise<DiffResult> {
  const response = await request('/api/contract-ai/diff', {
    method: 'POST',
    body: JSON.stringify({ contract_id: contractId, original, revised }),
  })
  if (!response.ok) throw new Error('合同比对失败')
  return await response.json()
}

/** 查询AI模型状态 */
export async function getModelStatus(): Promise<{
  labels: string[]; builtin_samples: number; vote_pool: Record<string, unknown>[]
}> {
  const response = await request('/api/contract-ai/model-status')
  if (!response.ok) throw new Error('获取模型状态失败')
  return await response.json()
}

/** 合同风险评分 */
export async function computeContractRisk(
  contractId: number, clauses: string[],
): Promise<ContractRisk> {
  const response = await request(`/api/risk-label/compute/${contractId}`, {
    method: 'POST',
    body: JSON.stringify({ clauses }),
  })
  if (!response.ok) throw new Error('风险计算失败')
  return await response.json()
}

/** 条款模板匹配 */
export async function matchTemplate(clauseText: string): Promise<TemplateMatch> {
  const q = encodeURIComponent(clauseText)
  const response = await request(`/api/clause-dict/match?text=${q}`)
  if (!response.ok) throw new Error('模板匹配失败')
  return await response.json()
}

// ---------------------------------------------------------------------------
// 条款登记：受限粘贴、段落原文与协同撤销
// ---------------------------------------------------------------------------

export type PreviewParagraph = { pid: string; html: string; text: string }

export type PastePreview = {
  paragraphs: PreviewParagraph[]
  html: string
  plain: string
  source_plain: string
  allowed_tags: string[]
  dropped_elements: string[]
  external_requests: string[]
}

export type RegisterParagraph = {
  pid: string
  html: string
  text: string
  source: string
  last_editor: string
  claim: { actor: string; version: number; standalone?: boolean } | null
  origin: string
}

export type RegisterReceipt = {
  id: string
  actor: string
  kind: string
  state: string
  state_label: string
  policy: string
  held_pids: string[]
  modified_pids: string[]
  migrated_pids: string[]
  pending_pids: string[]
  preserved_pids: string[]
  source_plain: string
  originals: Record<string, { text: string; html: string }>
  dropped_elements: string[]
  version: number
  revision: number
}

export type ClauseRegister = {
  id: number
  title: string
  owner: string
  code: string
  status: string
  revision: number
  version: number
  source_note: string
  paragraphs: RegisterParagraph[]
  html: string
  plain: string
  receipts: RegisterReceipt[]
  events: { action: string; actor: string; pids: string[]; revision: number; version: number }[]
  allowed_tags: string[]
  external_requests: string[]
  source_plain: string
  dropped_elements: string[]
}

export type ClauseRegisterSummary = {
  id: number
  '条款标题': string
  '登记人': string
  '登记编号': string
  '条款状态': string
  '生效版本': string
  '来源说明': string
  '段落数': number
  version: number
}

async function clauseRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(`/api/clause-register${path}`, init)
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : `请求失败（${response.status}）`)
  }
  return body as T
}

export function previewClipboard(html: string | null, plain: string | null): Promise<PastePreview> {
  return clauseRequest('/preview', {
    method: 'POST', body: JSON.stringify({ html, plain }),
  })
}

export function listClauseRegisters(): Promise<{ items: ClauseRegisterSummary[]; total: number }> {
  return clauseRequest('/registers')
}

export function createClauseRegister(values: {
  title: string; owner: string; html: string | null; plain: string | null
}): Promise<ClauseRegister> {
  return clauseRequest('/registers', { method: 'POST', body: JSON.stringify(values) })
}

export function getClauseRegister(id: number): Promise<ClauseRegister> {
  return clauseRequest(`/${id}`)
}

export function editRegisterParagraph(
  id: number, pid: string,
  values: { actor: string; html: string | null; plain: string | null; base_version?: number },
): Promise<ClauseRegister> {
  return clauseRequest(`/${id}/paragraphs/${pid}`, {
    method: 'PATCH', body: JSON.stringify(values),
  })
}

export function undoClausePaste(
  id: number, receiptId: string,
  values: { actor: string; base_version?: number },
): Promise<ClauseRegister & { undo?: { removed: string[]; preserved: string[] } }> {
  return clauseRequest(`/${id}/receipts/${receiptId}/undo`, {
    method: 'POST', body: JSON.stringify(values),
  })
}

export function preserveRegisterParagraph(
  id: number, pid: string, values: { actor: string; base_version?: number },
): Promise<ClauseRegister> {
  return clauseRequest(`/${id}/paragraphs/${pid}/preserve`, {
    method: 'POST', body: JSON.stringify(values),
  })
}

export function migrateRegisterParagraph(
  id: number, pid: string, values: { actor: string; base_version?: number },
): Promise<ClauseRegister & { migrated?: { from: string; to: string } }> {
  return clauseRequest(`/${id}/paragraphs/${pid}/migrate`, {
    method: 'POST', body: JSON.stringify(values),
  })
}

export function releaseClauseUndo(
  id: number, receiptId: string,
  values: { actor: string; base_version?: number },
): Promise<ClauseRegister & { undo?: { removed: string[]; preserved: string[] } }> {
  return clauseRequest(`/${id}/receipts/${receiptId}/release-undo`, {
    method: 'POST', body: JSON.stringify(values),
  })
}

export function suspendClauseUndo(
  id: number, receiptId: string,
  values: { actor: string; base_version?: number },
): Promise<ClauseRegister> {
  return clauseRequest(`/${id}/receipts/${receiptId}/suspend`, {
    method: 'POST', body: JSON.stringify(values),
  })
}
