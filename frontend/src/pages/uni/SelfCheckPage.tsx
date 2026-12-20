import React, { useEffect, useState } from 'react'
import { Play, Pause, RotateCcw, ArrowRight, Cpu, Info, Trash2, ChevronDown, ChevronUp, SlidersHorizontal } from 'lucide-react'
import { api } from '../../api/client'
import { Checkpoint, DetectionRun, ModelConfig, PolicyDocument, UserAccount } from '../../types'
import { Modal, StatusPill, VerdictBadge, EmptyState } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  onOpenAudit: (runId: number) => void
  onNavigate: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

const DIM_LIST = [
  { code: 'A', name: 'A 依据' },
  { code: 'B', name: 'B 组织' },
  { code: 'C', name: 'C 体系' },
  { code: 'D', name: 'D 全流程' },
  { code: 'E', name: 'E 查处' },
  { code: 'F', name: 'F 教育' },
]

export default function SelfCheckPage({ universityId, user, onOpenAudit, onNavigate, onToast }: Props) {
  const [docs, setDocs] = useState<PolicyDocument[]>([])
  const [models, setModels] = useState<ModelConfig[]>([])
  const [runs, setRuns] = useState<DetectionRun[]>([])
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([])

  // Launch form state (defaults clean: All 166 checkpoints)
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([])
  const [selectedEvalIds, setSelectedEvalIds] = useState<number[]>([])
  const [arbiterId, setArbiterId] = useState<number | ''>('')
  const [reporterId, setReporterId] = useState<number | ''>('')
  const [scopeType, setScopeType] = useState<'all' | 'core' | 'rigid' | 'dimension' | 'custom'>('all')
  const [selectedDims, setSelectedDims] = useState<string[]>(['A'])
  const [customCodes, setCustomCodes] = useState<string>('')
  const [matterType, setMatterType] = useState('两者均涉及')
  const [skipProcedural, setSkipProcedural] = useState(true)
  const [autoReport, setAutoReport] = useState(true)
  const [launching, setLaunching] = useState(false)

  // Collapsible sections (collapsed by default to keep screen ultra-clean!)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [showRules, setShowRules] = useState(false)
  const [expandedRunIds, setExpandedRunIds] = useState<number[]>([])

  // Rule inspector
  const [viewingCp, setViewingCp] = useState<Checkpoint | null>(null)
  const [ruleFilterDim, setRuleFilterDim] = useState('')
  const [ruleSearch, setRuleSearch] = useState('')

  const isReadOnly = user.role === 'uni_leader'

  const loadAll = async () => {
    try {
      const [dRes, mRes, rRes, indRes] = await Promise.all([
        api.get(`/api/documents?university_id=${universityId}`),
        api.get('/api/models'),
        api.get(`/api/detections/runs?university_id=${universityId}`),
        api.get('/api/indicators/active'),
      ])
      const docList: PolicyDocument[] = dRes.documents || []
      setDocs(docList)
      setSelectedDocIds((prev) =>
        prev.length ? prev : docList.filter((d) => d.effective_status !== '已废止').map((d) => d.id),
      )
      const mList: ModelConfig[] = (mRes.models || []).filter(
        (m: ModelConfig) => m.is_active && (m.base_url.startsWith('http://') || m.base_url.startsWith('https://')),
      )
      setModels(mList)
      if (mList.length > 0 && selectedEvalIds.length === 0) {
        setSelectedEvalIds(mList.slice(0, Math.min(3, mList.length)).map((m) => m.id))
        setArbiterId(mList.find((m) => m.role_hint === 'arbiter')?.id || mList[0].id)
        setReporterId(mList.find((m) => m.role_hint === 'reporter')?.id || mList[0].id)
      }
      setRuns(rRes.runs || [])
      setCheckpoints(indRes.checkpoints || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    loadAll()
  }, [universityId])

  useEffect(() => {
    const hasRunning = runs.some((r) => ['pending', 'stage1_evaluating', 'stage2_arbitrating', 'stage3_reporting'].includes(r.status))
    if (!hasRunning) return
    const timer = setInterval(async () => {
      try {
        const rRes = await api.get(`/api/detections/runs?university_id=${universityId}`)
        setRuns(rRes.runs || [])
      } catch {}
    }, 2500)
    return () => clearInterval(timer)
  }, [runs, universityId])

  const launchRun = async () => {
    if (!selectedDocIds.length) return onToast('请至少勾选 1 份制度文件', true)
    if (!selectedEvalIds.length) return onToast('请至少勾选 1 个初检模型', true)
    let scopeValue: string[] = []
    if (scopeType === 'dimension') {
      if (!selectedDims.length) return onToast('请至少选择 1 个维度', true)
      scopeValue = selectedDims
    } else if (scopeType === 'custom') {
      scopeValue = customCodes.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean)
      if (!scopeValue.length) return onToast('请输入检查点编号', true)
    }

    setLaunching(true)
    try {
      const res = await api.post('/api/detections/runs', {
        university_id: universityId,
        initiated_by_side: 'university',
        scope_type: scopeType,
        scope_value: scopeValue,
        matter_type: matterType,
        document_ids: selectedDocIds,
        evaluator_model_ids: selectedEvalIds,
        arbiter_model_id: arbiterId || null,
        reporter_model_id: reporterId || null,
        auto_generate_report: autoReport,
        skip_procedural: skipProcedural,
      })
      onToast(`已启动检测任务 #${res.run_id}（${res.total_checkpoints} 项检查点）`)
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setLaunching(false)
    }
  }

  const controlRun = async (runId: number, action: 'pause' | 'resume' | 'delete') => {
    try {
      if (action === 'delete') {
        if (!confirm('确认删除该检测记录？')) return
        await api.delete(`/api/detections/runs/${runId}`)
      } else {
        await api.post(`/api/detections/runs/${runId}/${action}`)
      }
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const filteredRules = checkpoints.filter((c) => {
    if (ruleFilterDim && c.dim_code !== ruleFilterDim) return false
    if (ruleSearch && !(c.checkpoint_code.toLowerCase().includes(ruleSearch.toLowerCase()) || c.checkpoint_name.includes(ruleSearch))) return false
    return true
  })

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base font-bold text-slate-900">自我检测</h2>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowRules(!showRules)}
            className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 cursor-pointer"
          >
            {showRules ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            检测指标库（{checkpoints.length}项）
          </button>
          <button
            onClick={() => onNavigate('models')}
            className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1.5 rounded-lg border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100 cursor-pointer"
          >
            <Cpu className="w-3.5 h-3.5" /> 模型配置（{models.length}）
          </button>
        </div>
      </div>

      {/* Main 1-Screen Split Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left: Compact Launcher */}
        <div className="xl:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3 text-xs">
          <div className="font-bold text-slate-800">新建检测</div>

          {models.length === 0 ? (
            <EmptyState
              title="尚未配置可用模型"
              description="请先前往“大模型配置”添加模型 Key。"
              action={
                <button onClick={() => onNavigate('models')} className="bg-blue-600 text-white text-xs font-semibold px-3.5 py-1.5 rounded-lg cursor-pointer">
                  去配置模型
                </button>
              }
            />
          ) : (
            <div className="space-y-3">
              <div>
                <div className="font-semibold text-slate-600 mb-1">1. 受检文件（已选 {selectedDocIds.length}/{docs.length}）</div>
                <div className="max-h-28 overflow-y-auto border border-slate-200 rounded-lg p-2 space-y-1 bg-slate-50/60">
                  {docs.map((d) => (
                    <label key={d.id} className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedDocIds.includes(d.id)}
                        onChange={(e) =>
                          setSelectedDocIds((prev) => (e.target.checked ? [...prev, d.id] : prev.filter((id) => id !== d.id)))
                        }
                        className="accent-blue-600"
                      />
                      <span className="truncate flex-1 text-slate-700">{d.title}</span>
                      <span className="text-[10px] text-slate-400 shrink-0">{d.effective_status}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <div className="font-semibold text-slate-600 mb-1">2. 初检模型（可多选并行）</div>
                <div className="max-h-24 overflow-y-auto space-y-1 border border-slate-200 rounded-lg p-2 bg-slate-50/60">
                  {models.map((m) => (
                    <label key={m.id} className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedEvalIds.includes(m.id)}
                        onChange={(e) =>
                          setSelectedEvalIds((prev) => (e.target.checked ? [...prev, m.id] : prev.filter((id) => id !== m.id)))
                        }
                        className="accent-blue-600"
                      />
                      <span className="font-medium text-slate-800 truncate">{m.name}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="block font-semibold text-slate-600 mb-1">3. 仲裁模型</label>
                  <select value={arbiterId} onChange={(e) => setArbiterId(e.target.value ? Number(e.target.value) : '')} className="w-full rounded-lg border border-slate-300 px-2 py-1.5 bg-white">
                    <option value="">多数投票</option>
                    {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-600 mb-1">4. 报告模型</label>
                  <select value={reporterId} onChange={(e) => setReporterId(e.target.value ? Number(e.target.value) : '')} className="w-full rounded-lg border border-slate-300 px-2 py-1.5 bg-white">
                    <option value="">复用仲裁</option>
                    {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                </div>
              </div>

              {/* Collapsible Advanced Options (Scope & Matter Type) */}
              <div className="pt-1 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowAdvanced(!showAdvanced)}
                  className="inline-flex items-center gap-1.5 text-slate-500 hover:text-blue-600 font-medium cursor-pointer"
                >
                  <SlidersHorizontal className="w-3.5 h-3.5" />
                  高级设置（{scopeType === 'all' ? (skipProcedural ? '全部实体要点' : '全量166项') : scopeType === 'core' ? '核心必备' : scopeType === 'rigid' ? '仅刚性' : scopeType === 'dimension' ? `维度 ${selectedDims.join('/')}` : '自定义'} · {skipProcedural ? '跳过纯程序项' : '含程序项'}）
                  {showAdvanced ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                </button>

                {showAdvanced && (
                  <div className="mt-2.5 p-2.5 rounded-lg bg-slate-50 border border-slate-200 space-y-2.5">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-slate-600 mb-1">对照范围</label>
                        <select value={scopeType} onChange={(e) => setScopeType(e.target.value as any)} className="w-full rounded border border-slate-300 px-2 py-1 bg-white">
                          <option value="all">全部要点（推荐）</option>
                          <option value="core">仅核心必备要点</option>
                          <option value="rigid">仅刚性项</option>
                          <option value="dimension">按类别抽检/试跑</option>
                          <option value="custom">指定检查点编号</option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-slate-600 mb-1">适用口径</label>
                        <select value={matterType} onChange={(e) => setMatterType(e.target.value)} className="w-full rounded border border-slate-300 px-2 py-1 bg-white">
                          <option value="两者均涉及">两者均涉及（默认）</option>
                          <option value="学术不端">仅学术不端</option>
                          <option value="科研失信">仅科研失信</option>
                        </select>
                      </div>
                    </div>

                    <label className="flex items-center gap-2 text-slate-700 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={skipProcedural}
                        onChange={(e) => setSkipProcedural(e.target.checked)}
                        className="accent-blue-600"
                      />
                      <span>剥离纯程序性/形式报审项（仅作提示，不作为制度缺失项约束）</span>
                    </label>

                    {scopeType === 'dimension' && (
                      <div className="flex flex-wrap gap-1.5">
                        {DIM_LIST.map((d) => {
                          const active = selectedDims.includes(d.code)
                          return (
                            <button
                              key={d.code}
                              type="button"
                              onClick={() => setSelectedDims((prev) => (active ? prev.filter((x) => x !== d.code) : [...prev, d.code]))}
                              className={`px-2 py-1 rounded border text-[11px] cursor-pointer ${
                                active ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-slate-600 border-slate-300'
                              }`}
                            >
                              {d.name}
                            </button>
                          )
                        })}
                      </div>
                    )}

                    {scopeType === 'custom' && (
                      <input
                        value={customCodes}
                        onChange={(e) => setCustomCodes(e.target.value)}
                        placeholder="如 A1.01, B1.01, D10.01"
                        className="w-full rounded border border-slate-300 px-2.5 py-1 bg-white"
                      />
                    )}

                    <label className="flex items-center gap-1.5 text-slate-600 cursor-pointer">
                      <input type="checkbox" checked={autoReport} onChange={(e) => setAutoReport(e.target.checked)} className="accent-blue-600" />
                      完成后自动生成初版报告
                    </label>
                  </div>
                )}
              </div>

              {!isReadOnly && (
                <button
                  onClick={launchRun}
                  disabled={launching}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2 rounded-lg cursor-pointer disabled:opacity-50"
                >
                  <Play className="w-4 h-4" /> {launching ? '启动中...' : '开始检测'}
                </button>
              )}
            </div>
          )}
        </div>

        {/* Right: Run Queue (Completed items auto-collapse cleanly!) */}
        <div className="xl:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-xs flex flex-col max-h-[calc(100vh-140px)]">
          <div className="font-bold text-xs text-slate-800 mb-2.5 shrink-0">检测任务（{runs.length}）</div>
          {runs.length === 0 ? (
            <EmptyState title="暂无检测任务" description="在左侧选好模型后点击“开始检测”。" />
          ) : (
            <div className="space-y-2 overflow-y-auto scroll-stable pr-1 flex-1">
              {runs.map((r) => {
                const running = ['pending', 'stage1_evaluating', 'stage2_arbitrating', 'stage3_reporting'].includes(r.status)
                const expanded = running || expandedRunIds.includes(r.id)
                const s1Pct = r.stage1_total ? Math.round((r.stage1_done / r.stage1_total) * 100) : 0
                const s2Pct = r.stage2_total ? Math.round((r.stage2_done / r.stage2_total) * 100) : 0
                return (
                  <div key={r.id} className="rounded-lg border border-slate-200 bg-slate-50/60 text-xs overflow-hidden">
                    <div
                      onClick={() =>
                        setExpandedRunIds((prev) => (prev.includes(r.id) ? prev.filter((x) => x !== r.id) : [...prev, r.id]))
                      }
                      className="px-3 py-2.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-100/70"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-bold text-slate-800 truncate">#{r.id} {r.title}</span>
                        <StatusPill
                          label={running ? r.current_stage : r.status === 'completed' ? '已定稿' : r.status === 'awaiting_review' ? '待审核' : r.status}
                          tone={r.status === 'completed' ? 'green' : r.status === 'awaiting_review' ? 'purple' : r.status === 'failed' ? 'red' : 'blue'}
                        />
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          onClick={(e) => {
                            e.stopPropagation()
                            onOpenAudit(r.id)
                          }}
                          className="inline-flex items-center gap-0.5 px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-700 text-white font-semibold cursor-pointer"
                        >
                          审核报告 <ArrowRight className="w-3 h-3" />
                        </button>
                        {expanded ? <ChevronUp className="w-3.5 h-3.5 text-slate-400" /> : <ChevronDown className="w-3.5 h-3.5 text-slate-400" />}
                      </div>
                    </div>

                    {expanded && (
                      <div className="px-3 pb-3 pt-1 border-t border-slate-200/70 space-y-2 bg-white">
                        <div className="grid grid-cols-2 gap-3 pt-1">
                          <div>
                            <div className="flex justify-between text-[11px] text-slate-500 mb-0.5">
                              <span>初检进度</span>
                              <span>{r.stage1_done}/{r.stage1_total} ({s1Pct}%)</span>
                            </div>
                            <div className="h-1.5 bg-slate-200 rounded-full overflow-hidden">
                              <div className="h-full bg-blue-600 transition-all" style={{ width: `${s1Pct}%` }} />
                            </div>
                          </div>
                          <div>
                            <div className="flex justify-between text-[11px] text-slate-500 mb-0.5">
                              <span>仲裁进度</span>
                              <span>{r.stage2_done}/{r.stage2_total} ({s2Pct}%)</span>
                            </div>
                            <div className="h-1.5 bg-slate-200 rounded-full overflow-hidden">
                              <div className="h-full bg-purple-600 transition-all" style={{ width: `${s2Pct}%` }} />
                            </div>
                          </div>
                        </div>

                        {r.quick_stats && (r.quick_stats.ok_cnt || r.quick_stats.part_cnt || r.quick_stats.no_cnt || r.quick_stats.todo_cnt) ? (
                          <div className="flex flex-wrap items-center gap-2 text-[11px]">
                            <VerdictBadge verdict="已落实" /> {r.quick_stats.ok_cnt || 0}
                            <VerdictBadge verdict="部分落实" /> {r.quick_stats.part_cnt || 0}
                            <VerdictBadge verdict="未落实" /> {r.quick_stats.no_cnt || 0}
                            <VerdictBadge verdict="待验证" /> {r.quick_stats.todo_cnt || 0}
                            <span className="text-purple-700 font-semibold">分歧 {r.quick_stats.div_cnt || 0}</span>
                          </div>
                        ) : null}

                        {r.error_message && <div className="text-rose-600 bg-rose-50 rounded p-2">{r.error_message}</div>}

                        <div className="flex items-center justify-between pt-1 text-[11px] text-slate-400">
                          <span>{r.created_at} · {r.total_tokens.toLocaleString()} tokens</span>
                          <div className="flex items-center gap-1.5">
                            {running && !isReadOnly && (
                              <button onClick={() => controlRun(r.id, 'pause')} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-amber-300 bg-amber-50 text-amber-800 cursor-pointer">
                                <Pause className="w-3 h-3" /> 暂停
                              </button>
                            )}
                            {!running && (r.status === 'paused' || r.status === 'failed' || r.stage2_done < r.stage2_total) && !isReadOnly && (
                              <button onClick={() => controlRun(r.id, 'resume')} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-blue-300 bg-blue-50 text-blue-700 cursor-pointer">
                                <RotateCcw className="w-3 h-3" /> 续跑
                              </button>
                            )}
                            {!isReadOnly && (
                              <button onClick={() => controlRun(r.id, 'delete')} className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer">
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {/* Collapsible 166 Checkpoints Reference Drawer */}
      {showRules && (
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-bold text-xs text-slate-800">V6.1 检测指标规则库（{filteredRules.length}/{checkpoints.length}）</div>
            <div className="flex gap-2">
              <select value={ruleFilterDim} onChange={(e) => setRuleFilterDim(e.target.value)} className="rounded-lg border border-slate-200 px-2 py-1 text-xs bg-white">
                <option value="">全部维度</option>
                {DIM_LIST.map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
              </select>
              <input value={ruleSearch} onChange={(e) => setRuleSearch(e.target.value)} placeholder="搜索编号或名称..." className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs w-48" />
            </div>
          </div>
          <div className="overflow-y-auto max-h-64 border border-slate-200 rounded-lg">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 sticky top-0 border-b border-slate-200">
                <tr>
                  <th className="py-2 px-3 w-20">编号</th>
                  <th className="py-2 px-3 w-52">名称</th>
                  <th className="py-2 px-3 w-20">性质</th>
                  <th className="py-2 px-3">满足条件</th>
                  <th className="py-2 px-3 w-14">详情</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredRules.map((cp) => (
                  <tr key={cp.id} className="hover:bg-slate-50">
                    <td className="py-1.5 px-3 font-bold text-blue-700">{cp.checkpoint_code}</td>
                    <td className="py-1.5 px-3 text-slate-800">{cp.checkpoint_name}</td>
                    <td className="py-1.5 px-3"><StatusPill label={cp.requirement_type} tone={cp.requirement_type === '明令禁止' ? 'red' : 'slate'} /></td>
                    <td className="py-1.5 px-3 text-slate-500 truncate max-w-md">{cp.fulfill_condition}</td>
                    <td className="py-1.5 px-3">
                      <button onClick={() => setViewingCp(cp)} className="text-blue-600 hover:underline cursor-pointer"><Info className="w-3.5 h-3.5" /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <Modal open={!!viewingCp} title={viewingCp ? `${viewingCp.checkpoint_code} · ${viewingCp.checkpoint_name}` : ''} onClose={() => setViewingCp(null)}>
        {viewingCp && (
          <div className="space-y-2.5 text-xs leading-relaxed">
            <div><b>满足条件：</b>{viewingCp.fulfill_condition}</div>
            <div><b>证据要求：</b>{viewingCp.evidence_requirement}</div>
            <div><b>上位政策依据：</b>{viewingCp.policy_basis}</div>
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg whitespace-pre-wrap max-h-60 overflow-y-auto">
              {viewingCp.policy_original_text || '无'}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
