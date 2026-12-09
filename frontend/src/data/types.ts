/** 合同审查工作台的业务类型定义。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | object | undefined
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
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 条款登记：正文保留段落和强调，需走受限粘贴与协同撤销流程。 */
  paste?: boolean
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
  entry?: EntryRow
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 合同审查 AI 分类结果 */
export type ClassificationResult = {
  contract_id: number
  clause_text: string
  auto_classified: boolean
  suggested_label: string | null
  confidence: number
  needs_review: boolean
  matched_sample: string | null
  risks: RiskItem[]
}

export type RiskItem = {
  keyword: string
  level: number
  level_label: string
  description: string
}

/** 条款模板匹配结果 */
export type TemplateMatch = {
  category: string | null
  matched_template: string
  similarity: number
  deviation_level: string
}

/** 合同比对差异检测结果 */
export type DiffResult = {
  contract_id: number
  total_diffs: number
  summary: { added: number; removed: number; modified: number }
  diffs: DiffItem[]
}

export type DiffItem = {
  op: string
  original_span: string
  revised_span: string
  original_range: number[]
  revised_range: number[]
  context: string
}

/** 审查复核结果 */
export type ReviewSubmit = {
  contract_id: number
  clause_text: string
  reviewed_label: string
  reviewer: string
}

/** 合同风险评分 */
export type ContractRisk = {
  contract_id: number
  overall_risk: string
  max_risk_level: number
  total_risk_count: number
  weighted_score: number
  risk_distribution: Record<string, number>
}