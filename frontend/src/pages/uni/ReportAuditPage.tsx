import React, { useEffect, useState } from 'react'
import {
  CheckCircle2,
  FileDown,
  FileText,
  Scale,
  Wrench,
  Eye,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  Sparkles,
  Copy,
} from 'lucide-react'
import { api, withToken } from '../../api/client'
import { CheckpointArbitration, DetectionRun, UserAccount } from '../../types'
import { EmptyState, Modal, StatusPill, VerdictBadge } from '../../components/Common'

interface Props {
  universityId?: number
  initialRunId?: number | null
  user: UserAccount
  side?: 'university' | 'moe'
  onNavigate?: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function ReportAuditPage({
  universityId,
  initialRunId,
  user,
  side = 'university',
  onNavigate,
  onToast,
}: Props) {
  const [runs, setRuns] = useState<DetectionRun[]>([])
  const [selectedRunId, setSelectedRunId] = useState<number | null>(initialRunId || null)
  const [runDetail, setRunDetail] = useState<any>(null)
  const [items, setItems] = useState<CheckpointArbitration[]>([])
  const [selectedItem, setSelectedItem] = useState<CheckpointArbitration | null>(null)

  const [filterMode, setFilterMode] = useState<string>('all')
  const [dimCode, setDimCode] = useState<string>('')
  const [searchQ, setSearchQ] = useState<string>('')
  const [includeAuditTrail, setIncludeAuditTrail] = useState(true)
  const [exportMode, setExportMode] = useState<'compact' | 'full'>('compact')
  const [showRuleDetail, setShowRuleDetail] = useState(false)

  const [reviewForm, setReviewForm] = useState({
    final_verdict: '已落实',
    final_evidence_doc: '',
    final_evidence_clause: '',
    final_evidence_quote: '',
    final_fix_suggestion: '',
    human_note: '',
  })
  const [savingReview, setSavingReview] = useState(false)
  const [generatingReport, setGeneratingReport] = useState(false)
  const [previewReportId, setPreviewReportId] = useState<number | null>(null)
  const [showAdviceModal, setShowAdviceModal] = useState(false)

  const isReadOnly = user.role === 'uni_leader'

  const loadRuns = async () => {
    try {
      const qs = universityId ? `?university_id=${universityId}` : ''
      const res = await api.get(`/api/detections/runs${qs}`)
      const list: DetectionRun[] = res.runs || []
      setRuns(list)
      if (!selectedRunId && list.length > 0) setSelectedRunId(initialRunId || list[0].id)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const loadRunData = async (rid: number) => {
    try {
      const params = new URLSearchParams()
      if (filterMode && filterMode !== 'all') params.set('filter_mode', filterMode)
      if (dimCode) params.set('dim_code', dimCode)
      if (searchQ.trim()) params.set('q', searchQ.trim())

      const [det, itRes] = await Promise.all([
        api.get(`/api/detections/runs/${rid}`),
        api.get(`/api/detections/runs/${rid}/items?${params.toString()}`),
      ])
      setRunDetail(det)
      const list: CheckpointArbitration[] = itRes.items || []
      setItems(list)
      if (list.length > 0) {
        const current = selectedItem ? list.find((x) => x.checkpoint_code === selectedItem.checkpoint_code) : null
        selectItem(current || list[0])
      } else {
        setSelectedItem(null)
      }
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const selectItem = (item: CheckpointArbitration) => {
    setSelectedItem(item)
    setShowRuleDetail(false)
    setReviewForm({
      final_verdict: item.final_verdict || item.arbiter_verdict || '待验证',
      final_evidence_doc: item.final_evidence_doc || item.evidence_doc || '',
      final_evidence_clause: item.final_evidence_clause || item.evidence_clause || '',
      final_evidence_quote: item.final_evidence_quote || item.evidence_quote || '',
      final_fix_suggestion: item.final_fix_suggestion || item.fix_suggestion || '',
      human_note: item.human_note || '',
    })
  }

  useEffect(() => {
    loadRuns()
  }, [universityId])

  useEffect(() => {
    if (initialRunId) setSelectedRunId(initialRunId)
  }, [initialRunId])

  useEffect(() => {
    if (selectedRunId) loadRunData(selectedRunId)
  }, [selectedRunId, filterMode, dimCode])

  const adoptEvaluator = (ev: any) => {
    setReviewForm((f) => ({
      ...f,
      final_verdict: ev.verdict || f.final_verdict,
      final_evidence_doc: ev.evidence_doc || '',
      final_evidence_clause: ev.evidence_clause || '',
      final_evidence_quote: ev.evidence_quote || '',
      final_fix_suggestion: ev.suggestion || f.final_fix_suggestion,
      human_note: `采纳 ${ev.model_name}`,
    }))
  }

  const saveReview = async (status: '已确认' | '已修改') => {
    if (!selectedRunId || !selectedItem) return
    setSavingReview(true)
    try {
      await api.patch(`/api/detections/runs/${selectedRunId}/items/${selectedItem.checkpoint_code}/review`, {
        human_review_status: status,
        ...reviewForm,
        reviewed_by: user.display_name,
      })
      onToast(`${selectedItem.checkpoint_code} 已保存（${status}）`)
      loadRunData(selectedRunId)
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setSavingReview(false)
    }
  }

  const batchConfirmConsistent = async () => {
    if (!selectedRunId) return
    try {
      const res = await api.post(
        `/api/detections/runs/${selectedRunId}/items/batch-confirm-consistent?reviewed_by=${encodeURIComponent(user.display_name)}`,
      )
      onToast(`已批量确认 ${res.confirmed_count} 项一致项`)
      loadRunData(selectedRunId)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const triggerGenerateReport = async (reportStatus: '待审核初稿' | '已审核定稿') => {
    if (!selectedRunId) return
    setGeneratingReport(true)
    try {
      const res = await api.post(`/api/detections/runs/${selectedRunId}/reports/generate`, {
        report_status: reportStatus,
        approved_by: reportStatus === '已审核定稿' ? user.display_name : '',
      })
      onToast(`已生成第 ${res.report.report_version} 版报告（${reportStatus}）`)
      loadRunData(selectedRunId)
      loadRuns()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setGeneratingReport(false)
    }
  }

  const convertToFixes = async () => {
    if (!selectedRunId) return
    try {
      const res = await api.post(`/api/detections/runs/${selectedRunId}/convert-to-fixes`)
      onToast(`已将 ${res.created_count} 项问题转入自我修复`)
      if (onNavigate) onNavigate('selffix')
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  if (runs.length === 0) {
    return (
      <div className="space-y-4">
        <h2 className="text-base font-bold text-slate-900">检测报告审核</h2>
        <EmptyState
          title="尚无可审核的检测任务"
          description="请先在“自我检测”启动检测任务。"
          action={
            onNavigate && (
              <button onClick={() => onNavigate('selfcheck')} className="bg-blue-600 text-white text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer">
                去自我检测
              </button>
            )
          }
        />
      </div>
    )
  }

  const summary = runDetail?.summary
  const latestReport = (runDetail?.reports || [])[0]

  return (
    <div className="flex flex-col h-[calc(100vh-80px)] gap-2.5 overflow-hidden">
      {/* Compact Header + Actions Bar */}
      <div className="shrink-0 bg-white rounded-xl border border-slate-200 px-3.5 py-2.5 shadow-xs space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h2 className="text-sm font-bold text-slate-900 shrink-0">报告审核</h2>
            <select
              value={selectedRunId || ''}
              onChange={(e) => setSelectedRunId(Number(e.target.value))}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 max-w-xs truncate"
            >
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  #{r.id} {r.title}
                </option>
              ))}
            </select>
            {summary && (
              <div className="hidden lg:flex items-center gap-2 text-[11px] text-slate-600 pl-2 border-l border-slate-200">
                <VerdictBadge verdict={summary.overall_completeness_grade || '基本完整'} />
                <span>有 <b className="text-emerald-600">{summary.verdict_counts['已落实'] || 0}</b></span>
                <span>基本完整 <b className="text-amber-600">{summary.verdict_counts['部分落实'] || 0}</b></span>
                <span>完全没有 <b className="text-rose-600">{summary.verdict_counts['未落实'] || 0}</b></span>
                <span>程序提示 <b>{summary.verdict_counts['待验证'] || 0}</b></span>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {summary && (
              <button
                onClick={() => setShowAdviceModal(true)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 font-semibold cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5" /> 完整性与好作业范例
              </button>
            )}
            {!isReadOnly && (
              <>
                <button onClick={batchConfirmConsistent} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 hover:bg-slate-50 text-slate-700 cursor-pointer">
                  <CheckCheck className="w-3.5 h-3.5 text-emerald-600" /> 确认一致项
                </button>
                <button
                  onClick={() => triggerGenerateReport('已审核定稿')}
                  disabled={generatingReport}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold cursor-pointer disabled:opacity-50"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" /> {generatingReport ? '生成中...' : '定稿出报告'}
                </button>
                {side === 'university' && (
                  <button onClick={convertToFixes} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-amber-200 bg-amber-50 text-amber-800 cursor-pointer">
                    <Wrench className="w-3.5 h-3.5" /> 转修复
                  </button>
                )}
              </>
            )}
            {latestReport && (
              <>
                <select
                  value={exportMode}
                  onChange={(e) => setExportMode(e.target.value as 'compact' | 'full')}
                  className="px-2 py-1 rounded-lg border border-slate-200 bg-slate-50 text-slate-700 text-xs font-medium"
                  title="精简版约5页聚焦核心缺口；完整底稿含全量逐条溯源表"
                >
                  <option value="compact">精简版(推荐)</option>
                  <option value="full">完整底稿版</option>
                </select>
                <button onClick={() => setPreviewReportId(latestReport.id)} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 hover:bg-slate-50 text-slate-700 cursor-pointer">
                  <Eye className="w-3.5 h-3.5" /> 预览
                </button>
                <a href={withToken(`/api/detections/reports/${latestReport.id}/export-docx?include_audit_trail=${includeAuditTrail}&mode=${exportMode}`)} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold">
                  <FileDown className="w-3.5 h-3.5" /> Word
                </a>
                <a href={withToken(`/api/detections/reports/${latestReport.id}/export-pdf?include_audit_trail=${includeAuditTrail}&mode=${exportMode}`)} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold">
                  <FileText className="w-3.5 h-3.5" /> PDF
                </a>
              </>
            )}
          </div>
        </div>

        {/* Compact Filter Row */}
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] pt-1 border-t border-slate-100">
          {[
            { k: 'all', label: '全部' },
            { k: 'issue_divergence', label: `问题分歧 (${summary?.issue_divergence_count || 0})` },
            { k: 'issues', label: '全部问题' },
            { k: 'passed_divergence', label: `已有项分歧 (${summary?.passed_divergence_count || 0})` },
            { k: 'high_risk', label: `高风险 (${summary?.high_risk_count || 0})` },
          ].map((f) => (
            <button
              key={f.k}
              onClick={() => setFilterMode(f.k)}
              className={`px-2.5 py-1 rounded-md border font-medium cursor-pointer ${
                filterMode === f.k ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-slate-600 border-slate-200 hover:border-blue-300'
              }`}
            >
              {f.label}
            </button>
          ))}
          <select value={dimCode} onChange={(e) => setDimCode(e.target.value)} className="rounded-md border border-slate-200 bg-white px-2 py-1 ml-auto">
            <option value="">全维度</option>
            {['A', 'B', 'C', 'D', 'E', 'F'].map((d) => <option key={d} value={d}>维度 {d}</option>)}
          </select>
          <input
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && selectedRunId && loadRunData(selectedRunId)}
            placeholder="搜索..."
            className="rounded-md border border-slate-200 bg-white px-2.5 py-1 w-36"
          />
        </div>
      </div>

      {/* Fixed-Height Independent-Scroll Split Workbench (Zero Outer Jitter!) */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-3">
        {/* Left Checkpoints List */}
        <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 shadow-xs flex flex-col min-h-0 overflow-hidden">
          <div className="px-3 py-2 border-b border-slate-100 bg-slate-50 text-[11px] font-bold text-slate-600 shrink-0">
            检查点列表（{items.length}）
          </div>
          <div className="divide-y divide-slate-100 overflow-y-auto scroll-stable flex-1">
            {items.map((it) => {
              const active = selectedItem?.checkpoint_code === it.checkpoint_code
              const fv = it.final_verdict || it.arbiter_verdict
              return (
                <div
                  key={it.checkpoint_code}
                  onClick={() => selectItem(it)}
                  className={`px-3 py-2.5 cursor-pointer text-xs ${
                    active ? 'bg-blue-50 border-l-3 border-l-blue-600' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-bold text-blue-800">{it.checkpoint_code}</span>
                    <div className="flex items-center gap-1">
                      {!it.is_consistent && <StatusPill label="分歧" tone="purple" />}
                      <VerdictBadge verdict={fv} />
                    </div>
                  </div>
                  <div className="text-slate-700 mt-0.5 truncate">{it.checkpoint_name}</div>
                </div>
              )
            })}
            {items.length === 0 && <div className="py-10 text-center text-xs text-slate-400">无匹配项</div>}
          </div>
        </div>

        {/* Right Review Detail Pane (Independently Scrollable) */}
        <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 shadow-xs overflow-y-auto scroll-stable p-4 space-y-3 min-h-0">
          {selectedItem ? (
            <>
              {/* Title + Collapsible Rule Reference */}
              <div className="pb-2.5 border-b border-slate-100">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm font-bold text-slate-900">
                    <span className="text-blue-700 mr-1.5">{selectedItem.checkpoint_code}</span>
                    {selectedItem.checkpoint_name}
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowRuleDetail(!showRuleDetail)}
                    className="inline-flex items-center gap-0.5 text-[11px] text-blue-600 hover:underline cursor-pointer"
                  >
                    {showRuleDetail ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                    {showRuleDetail ? '收起规则' : '查看规则依据'}
                  </button>
                </div>
                {showRuleDetail && (
                  <div className="mt-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-600 space-y-1">
                    <div><b>满足条件：</b>{selectedItem.fulfill_condition}</div>
                    <div><b>上位依据：</b>{selectedItem.policy_basis || '—'}</div>
                  </div>
                )}
              </div>

              {/* Equal-Height Multi-Model Comparison Cards */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 items-start">
                {selectedItem.evaluations.map((ev, idx) => (
                  <div key={ev.id} className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 flex flex-col h-44 text-xs">
                    <div className="flex items-center justify-between gap-1 shrink-0 pb-1.5 border-b border-slate-200/70">
                      <span className="font-bold text-slate-800 truncate">M{idx + 1} · {ev.model_name}</span>
                      <VerdictBadge verdict={ev.verdict} />
                    </div>
                    <div className="flex-1 overflow-y-auto py-1.5 text-[11px] text-slate-700 space-y-1">
                      {ev.status === 'failed' ? (
                        <div className="text-rose-600">{ev.error_msg}</div>
                      ) : (
                        <>
                          {ev.evidence_doc && (
                            <div className="text-blue-700 font-medium">《{ev.evidence_doc}》{ev.evidence_clause}</div>
                          )}
                          <div className="leading-relaxed">{ev.analysis || '—'}</div>
                        </>
                      )}
                    </div>
                    {!isReadOnly && ev.status === 'done' && (
                      <button
                        onClick={() => adoptEvaluator(ev)}
                        className="shrink-0 w-full text-[11px] font-semibold text-blue-700 bg-blue-50 hover:bg-blue-100 py-1 rounded cursor-pointer"
                      >
                        采纳 M{idx + 1}
                      </button>
                    )}
                  </div>
                ))}
              </div>

              {/* Arbiter Decision Rationale */}
              <div className={`rounded-lg border p-3 text-xs space-y-1 ${!selectedItem.is_consistent ? 'bg-purple-50/60 border-purple-200' : 'bg-slate-50 border-slate-200'}`}>
                <div className="flex items-center justify-between">
                  <span className="font-bold text-purple-900 flex items-center gap-1">
                    <Scale className="w-3.5 h-3.5 text-purple-600" /> 仲裁结论与决策依据
                  </span>
                  <div className="flex items-center gap-1.5">
                    {!selectedItem.is_consistent && <StatusPill label={selectedItem.divergence_type} tone="purple" />}
                    <VerdictBadge verdict={selectedItem.arbiter_verdict} />
                  </div>
                </div>
                <div className="text-slate-700 leading-relaxed">{selectedItem.decision_rationale || '—'}</div>
              </div>

              {/* Compact Human Review Form */}
              <div className="rounded-lg border border-slate-200 p-3 space-y-2.5 text-xs">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-0.5">最终判定</label>
                    <select disabled={isReadOnly} value={reviewForm.final_verdict} onChange={(e) => setReviewForm({ ...reviewForm, final_verdict: e.target.value })} className="w-full rounded border border-slate-300 px-2 py-1 bg-white">
                      <option value="已落实">有（已有条款覆盖）</option>
                      <option value="部分落实">基本完整（原则覆盖可细化）</option>
                      <option value="未落实">完全没有（建议补充）</option>
                      <option value="待验证">程序提示（非实体缺失）</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-0.5">依据文件</label>
                    <input disabled={isReadOnly} value={reviewForm.final_evidence_doc} onChange={(e) => setReviewForm({ ...reviewForm, final_evidence_doc: e.target.value })} className="w-full rounded border border-slate-300 px-2 py-1" />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-0.5">条款号</label>
                    <input disabled={isReadOnly} value={reviewForm.final_evidence_clause} onChange={(e) => setReviewForm({ ...reviewForm, final_evidence_clause: e.target.value })} className="w-full rounded border border-slate-300 px-2 py-1" />
                  </div>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  <textarea rows={2} disabled={isReadOnly} value={reviewForm.final_fix_suggestion} onChange={(e) => setReviewForm({ ...reviewForm, final_fix_suggestion: e.target.value })} placeholder="整改/取证建议..." className="w-full rounded border border-slate-300 px-2 py-1" />
                  <textarea rows={2} disabled={isReadOnly} value={reviewForm.human_note} onChange={(e) => setReviewForm({ ...reviewForm, human_note: e.target.value })} placeholder="人工复核备注（选填）..." className="w-full rounded border border-slate-300 px-2 py-1" />
                </div>
                {!isReadOnly && (
                  <div className="flex items-center justify-between pt-1">
                    <label className="inline-flex items-center gap-1 text-[11px] text-slate-500 cursor-pointer">
                      <input type="checkbox" checked={includeAuditTrail} onChange={(e) => setIncludeAuditTrail(e.target.checked)} className="accent-blue-600" />
                      导出报告附分歧留痕表
                    </label>
                    <div className="flex gap-2">
                      <button onClick={() => saveReview('已确认')} disabled={savingReview} className="px-3 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold cursor-pointer">
                        确认结论
                      </button>
                      <button onClick={() => saveReview('已修改')} disabled={savingReview} className="px-3 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold cursor-pointer">
                        保存修改
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </>
          ) : (
            <EmptyState title="请选择左侧检查点" description="点击左侧任意项查看对比与复核。" />
          )}
        </div>
      </div>

      {/* Report Online Print Preview Modal */}
      <Modal
        open={previewReportId !== null}
        title="检测报告预览"
        onClose={() => setPreviewReportId(null)}
        wide
        footer={
          previewReportId && (
            <>
              <a href={withToken(`/api/detections/reports/${previewReportId}/export-docx?include_audit_trail=${includeAuditTrail}&mode=${exportMode}`)} className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold">
                <FileDown className="w-3.5 h-3.5" /> 下载 Word
              </a>
              <a href={withToken(`/api/detections/reports/${previewReportId}/export-pdf?include_audit_trail=${includeAuditTrail}&mode=${exportMode}`)} className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold">
                <FileText className="w-3.5 h-3.5" /> 下载 PDF
              </a>
            </>
          )
        }
      >
        {previewReportId && (
          <iframe
            src={withToken(`/api/detections/reports/${previewReportId}/preview-html?include_audit_trail=${includeAuditTrail}&mode=${exportMode}`)}
            className="w-full h-[72vh] border border-slate-200 rounded-lg bg-white"
            title="检测报告预览"
          />
        )}
      </Modal>

      {/* Category Completeness + Grey Zone + Good Homework Benchmarks Modal */}
      <Modal open={showAdviceModal} title="按类别完整性、边界灰色地带建议与兄弟高校好作业范例" onClose={() => setShowAdviceModal(false)} wide>
        {summary && (
          <div className="space-y-4 text-xs">
            <div>
              <div className="font-bold text-slate-800 mb-2">一、六大制度类别完整性（全覆盖 / 有 / 基本完整 / 完全没有）</div>
              <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
                {(summary.dimensions || []).map((d: any) => (
                  <div key={d.dim_code} className="p-2.5 rounded-lg border border-slate-200 bg-slate-50/70 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-800 truncate">{d.dim_name}</div>
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        有 {d['已落实'] || 0} · 基本完整 {d['部分落实'] || 0} · 无 {d['未落实'] || 0}
                      </div>
                    </div>
                    <VerdictBadge verdict={d.completeness_grade || '基本完整'} />
                  </div>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="p-3 rounded-lg border border-purple-200 bg-purple-50/50 space-y-1">
                <div className="font-bold text-purple-900">二、科研诚信 vs 学术不端（交集与灰色地带建议）</div>
                <p className="text-slate-700 leading-relaxed">
                  {latestReport?.narrative?.boundary_and_grey_zone_advice ||
                    '建议在修订制度时明晰学术不端（40号令/3号文）与科研失信（221号文）的程序衔接，并对署名争议、原始数据归属、跨单位合作、AI辅助科研等灰色地带补充兜底条款。'}
                </p>
              </div>
              <div className="p-3 rounded-lg border border-amber-200 bg-amber-50/50 space-y-1">
                <div className="font-bold text-amber-900">三、一般失信 vs 严重失信分层处理建议</div>
                <p className="text-slate-700 leading-relaxed">
                  {latestReport?.narrative?.severity_tier_advice ||
                    '建议清晰区分一般失信（谈话提醒、批评教育、责令改正）与严重失信（记入严重失信数据库、10个工作日报送、年限限制与联合惩戒），做到宽严相济。'}
                </p>
              </div>
            </div>

            <div>
              <div className="font-bold text-slate-800 mb-2">四、兄弟高校优秀条款参考范例（好作业借鉴 · 一键复制）</div>
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {Object.values(summary.benchmarks_by_dim || {})
                  .flat()
                  .slice(0, 12)
                  .map((b: any) => (
                    <div key={b.id} className="p-3 rounded-lg border border-slate-200 bg-white space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <div className="font-semibold text-slate-900">
                          [{b.dim_code}] {b.topic_title}
                        </div>
                        <button
                          onClick={() => {
                            navigator.clipboard?.writeText(b.clause_text || '')
                            onToast('已复制优秀条款原文到剪贴板')
                          }}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100 cursor-pointer shrink-0"
                        >
                          <Copy className="w-3 h-3" /> 复制参考
                        </button>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        来源：{b.source_university} · 《{b.source_doc_title}》 {b.clause_no}
                      </div>
                      <div className="text-slate-700 bg-slate-50 p-2 rounded border border-slate-100 leading-relaxed">{b.clause_text}</div>
                      {b.highlight_note && <div className="text-[11px] text-emerald-700">借鉴点：{b.highlight_note}</div>}
                    </div>
                  ))}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
