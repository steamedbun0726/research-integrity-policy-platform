import React, { useEffect, useState } from 'react'
import {
  CheckCircle2,
  Plus,
  Upload,
  Send,
  Scale,
  Building2,
  FileCheck,
  BookOpen,
  Megaphone,
  Activity,
} from 'lucide-react'
import { api } from '../../api/client'
import { Compilation, ModelConfig, University, UserAccount } from '../../types'
import { EChartBox, EmptyState, Modal, PrincipleBanner, StatusPill } from '../../components/Common'
import ReportAuditPage from '../uni/ReportAuditPage'
import ModelConfigPage from '../uni/ModelConfigPage'
import AccountManagePage from '../uni/AccountManagePage'

interface Props {
  page: string
  user: UserAccount
  onNavigate: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function MoeWorkspace({ page, user, onNavigate, onToast }: Props) {
  const [dash, setDash] = useState<any>(null)
  const [compilations, setCompilations] = useState<Compilation[]>([])
  const [campaigns, setCampaigns] = useState<any[]>([])
  const [kbArticles, setKbArticles] = useState<any[]>([])
  const [unis, setUnis] = useState<University[]>([])
  const [versions, setVersions] = useState<any[]>([])
  const [models, setModels] = useState<ModelConfig[]>([])

  // Compilation audit modal
  const [auditingComp, setAuditingComp] = useState<Compilation | null>(null)
  const [auditStatus, setAuditStatus] = useState<'审核通过' | '完善建议' | '退回补正'>('审核通过')
  const [auditComment, setAuditComment] = useState('')

  // MOE multi-LLM assist review trigger modal
  const [assistComp, setAssistComp] = useState<Compilation | null>(null)
  const [assistEvalIds, setAssistEvalIds] = useState<number[]>([])
  const [assistArbiterId, setAssistArbiterId] = useState<number | ''>('')
  const [assistReporterId, setAssistReporterId] = useState<number | ''>('')
  const [assistScope, setAssistScope] = useState<'all' | 'rigid' | 'dimension'>('dimension')
  const [assistDims, setAssistDims] = useState<string[]>(['A'])
  const [activeAuditRunId, setActiveAuditRunId] = useState<number | null>(null)

  // Campaign form
  const [campForm, setCampForm] = useState({ title: '', target_scope: '全部接入高校', due_date: '', method: '系统提醒 + 服务指引', description: '' })
  // KB publish form
  const [kbForm, setKbForm] = useState({ kind: 'interpretation', title: '', tag: '', summary: '', content: '' })
  // New university form
  const [uniForm, setUniForm] = useState({ name: '', short_name: '', code: '', region: '', level: '普通本科高校', contact_name: '', contact_email: '' })
  // New indicator Excel upload
  const [verCode, setVerCode] = useState('V6.2')
  const [verTitle, setVerTitle] = useState('')
  const [uploadingExcel, setUploadingExcel] = useState(false)

  const loadAll = async () => {
    try {
      const [dRes, cRes, campRes, kbRes, ctxRes, verRes, mRes] = await Promise.all([
        api.get('/api/moe/dashboard'),
        api.get('/api/moe/compilations'),
        api.get('/api/moe/campaigns'),
        api.get('/api/uni/kb'),
        api.get('/api/auth/context'),
        api.get('/api/indicators/versions'),
        api.get('/api/models'),
      ])
      setDash(dRes)
      setCompilations(cRes.compilations || [])
      setCampaigns(campRes.campaigns || [])
      setKbArticles(kbRes.articles || [])
      setUnis(ctxRes.universities || [])
      setVersions(verRes.versions || [])
      const mList: ModelConfig[] = mRes.models || []
      setModels(mList)
      if (mList.length > 0 && assistEvalIds.length === 0) {
        setAssistEvalIds(mList.slice(0, Math.min(3, mList.length)).map((m) => m.id))
        setAssistArbiterId(mList[0].id)
        setAssistReporterId(mList[0].id)
      }
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    loadAll()
  }, [page])

  const submitCompAudit = async () => {
    if (!auditingComp) return
    try {
      await api.post(`/api/moe/compilations/${auditingComp.id}/audit`, {
        moe_review_status: auditStatus,
        moe_review_comment: auditComment.trim(),
        moe_reviewed_by: user.display_name,
      })
      onToast(`已出具审核意见：${auditStatus}，结果已回传高校端`)
      setAuditingComp(null)
      setAuditComment('')
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const launchMoeAssistReview = async () => {
    if (!assistComp) return
    if (!assistEvalIds.length) {
      return onToast('请先在“大模型配置”添加模型并勾选至少 1 个初检模型', true)
    }
    try {
      const res = await api.post('/api/detections/runs', {
        university_id: assistComp.university_id,
        initiated_by_side: 'moe',
        compilation_id: assistComp.id,
        title: `教育部辅助复核·${assistComp.university_name} ${assistComp.version_label}`,
        scope_type: assistScope,
        scope_value: assistScope === 'dimension' ? assistDims : [],
        matter_type: '两者均涉及',
        document_ids: assistComp.document_ids,
        evaluator_model_ids: assistEvalIds,
        arbiter_model_id: assistArbiterId || null,
        reporter_model_id: assistReporterId || null,
        auto_generate_report: true,
      })
      setAssistComp(null)
      setActiveAuditRunId(res.run_id)
      onToast(`已启动教育部端多模型辅助复核任务 #${res.run_id}`)
      onNavigate('moe_report_audit')
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const createCampaign = async () => {
    if (!campForm.title.trim()) return onToast('请填写专项推进标题', true)
    try {
      await api.post('/api/moe/campaigns', campForm)
      setCampForm({ title: '', target_scope: '全部接入高校', due_date: '', method: '系统提醒 + 服务指引', description: '' })
      onToast('服务式专项推进已下发，并同步至各高校工作清单')
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const publishKb = async () => {
    if (!kbForm.title.trim() || !kbForm.content.trim()) return onToast('请填写标题与正文', true)
    try {
      await api.post('/api/moe/kb/publish', { ...kbForm, source_label: user.display_name })
      setKbForm({ kind: 'interpretation', title: '', tag: '', summary: '', content: '' })
      onToast('已发布并实时同步推送至全部高校端“上位政策”模块')
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const addUniversity = async () => {
    if (!uniForm.name.trim() || !uniForm.short_name.trim() || !uniForm.code.trim()) {
      return onToast('请填写高校全称、简称与唯一代码', true)
    }
    try {
      await api.post('/api/auth/universities', uniForm)
      setUniForm({ name: '', short_name: '', code: '', region: '', level: '普通本科高校', contact_name: '', contact_email: '' })
      onToast('已开通新高校账号及三类校内角色')
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const uploadUniExcel = async (file: File | undefined) => {
    if (!file) return
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await api.post('/api/auth/universities/import-excel', fd)
      onToast(`批量导入完成：新增 ${res.created} 所高校（跳过重复 ${res.skipped} 所），初始密码 ${res.initial_password}`)
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const toggleUniStatus = async (u: University) => {
    const next = u.status === '正常' ? '停用' : '正常'
    try {
      await api.patch(`/api/auth/universities/${u.id}/status?status=${encodeURIComponent(next)}`)
      onToast(`高校 ${u.name} 已${next}`)
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const uploadExcel = async (file: File | undefined) => {
    if (!file) return
    setUploadingExcel(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('version_code', verCode.trim() || 'V6.2')
      fd.append('title', verTitle.trim())
      const res = await api.post('/api/indicators/versions/upload', fd)
      onToast(`已导入新指标版本 ${res.version_code}（${res.checkpoints} 项检查点）`)
      loadAll()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setUploadingExcel(false)
    }
  }

  if (page === 'moe_report_audit') {
    return (
      <ReportAuditPage
        initialRunId={activeAuditRunId}
        user={user}
        side="moe"
        onToast={onToast}
      />
    )
  }

  if (page === 'moe_models') {
    return <ModelConfigPage onToast={onToast} />
  }

  if (page === 'moe_accounts') {
    return <AccountManagePage currentUser={user} universities={unis} onToast={onToast} />
  }

  if (!dash) return <div className="py-12 text-center text-sm text-slate-500">加载教育部工作台实时数据...</div>

  const topOpt =
    dash.top_issues?.length > 0
      ? {
          tooltip: { trigger: 'axis' },
          grid: { left: 190, right: 40, top: 16, bottom: 24 },
          xAxis: { type: 'value', minInterval: 1, axisLabel: { formatter: '{value} 校' } },
          yAxis: {
            type: 'category',
            data: [...dash.top_issues].reverse().map((x: any) => `${x.checkpoint_code} ${x.checkpoint_name.slice(0, 10)}`),
            axisLabel: { fontSize: 11 },
          },
          series: [
            {
              type: 'bar',
              data: [...dash.top_issues].reverse().map((x: any) => x.uni_count),
              itemStyle: { color: '#e11d48', borderRadius: [0, 4, 4, 0] },
            },
          ],
        }
      : null

  const covPieOpt = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    series: [
      {
        type: 'pie',
        radius: ['48%', '72%'],
        data: [
          {
            name: '已完成≥1轮自检',
            value: dash.kpis.selfchecked_universities,
            itemStyle: { color: '#10b981' },
          },
          {
            name: '尚未开展自检',
            value: Math.max(0, dash.kpis.total_universities - dash.kpis.selfchecked_universities),
            itemStyle: { color: '#cbd5e1' },
          },
        ],
      },
    ],
  }

  // ==================== 1. HOME ====================
  if (page === 'home') {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900">教育部工作台</h2>
          <p className="text-xs text-slate-500 mt-0.5">真实接入统计与匿名高发问题总览</p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div onClick={() => onNavigate('unis')} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm cursor-pointer hover:border-rose-300">
            <div className="text-xs text-slate-500">已接入高校</div>
            <div className="text-2xl font-extrabold text-blue-700 mt-1">{dash.kpis.total_universities} <span className="text-xs font-normal text-slate-400">所</span></div>
            <div className="text-[11px] text-slate-500 mt-1">真实高校文件库与账号已就绪</div>
          </div>
          <div onClick={() => onNavigate('audit')} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm cursor-pointer hover:border-rose-300">
            <div className="text-xs text-slate-500">制度汇编报送</div>
            <div className="text-2xl font-extrabold text-emerald-700 mt-1">{dash.kpis.submitted_universities} <span className="text-xs font-normal text-slate-400">所 ({dash.kpis.submit_rate}%)</span></div>
            <div className="text-[11px] text-slate-500 mt-1">待审核报送单：{dash.kpis.pending_audits} 份</div>
          </div>
          <div onClick={() => onNavigate('monitor')} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm cursor-pointer hover:border-rose-300">
            <div className="text-xs text-slate-500">自检开展率</div>
            <div className="text-2xl font-extrabold text-amber-600 mt-1">{dash.kpis.selfcheck_rate}%</div>
            <div className="text-[11px] text-slate-500 mt-1">已完成 ≥1 轮真实自检：{dash.kpis.selfchecked_universities} 所</div>
          </div>
          <div onClick={() => onNavigate('push')} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm cursor-pointer hover:border-rose-300">
            <div className="text-xs text-slate-500">进行中服务专项</div>
            <div className="text-2xl font-extrabold text-rose-600 mt-1">{dash.kpis.active_campaigns} <span className="text-xs font-normal text-slate-400">项</span></div>
            <div className="text-[11px] text-slate-500 mt-1">服务式推进，不挂钩考核排名</div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="font-bold text-sm text-slate-800 mb-2">全国高发问题检查点 TOP8（完全匿名聚合 · 用于精准投放政策解读）</div>
            {topOpt ? (
              <EChartBox option={topOpt} height={260} />
            ) : (
              <EmptyState
                title="暂无已完成的高校自检聚合数据"
                description="当高校完成真实多模型自检后，系统将自动在此匿名统计各检查点的共性发生高校数（严禁展示高校名、分数或排名）。"
              />
            )}
          </div>
          <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2.5">
            <div className="font-bold text-sm text-slate-800">服务快捷入口</div>
            <div className="grid grid-cols-1 gap-2">
              {[
                { p: 'audit', icon: FileCheck, t: '制度汇编审核', d: '受理报送汇编，可一键发起多模型辅助复核' },
                { p: 'moe_report_audit', icon: Scale, t: '多模型检测报告审核台', d: '查看与审核教育部辅助复核报告并导出 Word/PDF' },
                { p: 'monitor', icon: Activity, t: '自检情况匿名监测', d: '脱敏掌握各校覆盖率，精准开展服务介入' },
                { p: 'publish', icon: BookOpen, t: '政策解读与案例发布', d: '一键同步推送至全部高校端上位政策库' },
              ].map((q) => (
                <button
                  key={q.p}
                  onClick={() => onNavigate(q.p)}
                  className="flex items-center gap-3 p-3 rounded-lg border border-slate-200 hover:border-rose-300 hover:bg-rose-50/30 text-left cursor-pointer"
                >
                  <q.icon className="w-5 h-5 text-rose-600 shrink-0" />
                  <div>
                    <div className="text-xs font-bold text-slate-800">{q.t}</div>
                    <div className="text-[11px] text-slate-500">{q.d}</div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    )
  }

  // ==================== 2. COMPILATION AUDIT (with Multi-LLM Assist Review!) ====================
  if (page === 'audit') {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900">制度汇编审核</h2>
          <p className="text-xs text-slate-500 mt-0.5">审核高校报送汇编，支持多模型辅助复核</p>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          {compilations.length === 0 ? (
            <div className="p-10">
              <EmptyState
                title="当前暂无高校报送的制度汇编"
                description="请先切换至任一高校端（如东南大学、华中科技大学），在「制度汇编」生成汇编并点击“报送教育部审核”，即可实时出现在此队列中。"
              />
            </div>
          ) : (
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="py-2.5 px-4">高校 / 汇编版本</th>
                  <th className="py-2.5 px-4">收录制度清单</th>
                  <th className="py-2.5 px-4 w-36">报送时间</th>
                  <th className="py-2.5 px-4 w-28">审核状态</th>
                  <th className="py-2.5 px-4 w-56">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {compilations.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="py-3 px-4">
                      <div className="font-bold text-slate-900">{c.university_name} · {c.version_label}</div>
                      <div className="text-[11px] text-slate-500">{c.title}</div>
                      {c.revision_note && <div className="text-[11px] text-slate-400 mt-0.5">说明：{c.revision_note}</div>}
                    </td>
                    <td className="py-3 px-4">
                      <div className="space-y-0.5">
                        {(c.documents || []).map((d) => (
                          <div key={d.id} className="text-[11px] text-slate-700">
                            • {d.title} <span className="text-slate-400">({d.effective_status})</span>
                          </div>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-slate-500">{c.submitted_at}</td>
                    <td className="py-3 px-4">
                      <StatusPill
                        label={c.moe_review_status || '待审核'}
                        tone={c.moe_review_status === '审核通过' ? 'green' : c.moe_review_status === '退回补正' ? 'red' : 'amber'}
                      />
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1.5">
                        <button
                          onClick={() => {
                            setAuditingComp(c)
                            setAuditStatus('审核通过')
                            setAuditComment(c.moe_review_comment || '')
                          }}
                          className="px-2.5 py-1 rounded bg-rose-600 hover:bg-rose-700 text-white font-semibold cursor-pointer"
                        >
                          出具审核意见
                        </button>
                        <button
                          onClick={() => setAssistComp(c)}
                          className="px-2.5 py-1 rounded border border-purple-300 bg-purple-50 hover:bg-purple-100 text-purple-800 font-semibold cursor-pointer"
                        >
                          多模型辅助复核
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {/* Manual Audit Modal */}
        <Modal
          open={!!auditingComp}
          title={auditingComp ? `审核汇编：${auditingComp.university_name}（${auditingComp.version_label}）` : ''}
          onClose={() => setAuditingComp(null)}
          footer={
            <>
              <button onClick={() => setAuditingComp(null)} className="px-3.5 py-1.5 text-xs rounded-lg border border-slate-300 cursor-pointer">取消</button>
              <button onClick={submitCompAudit} className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-rose-600 text-white cursor-pointer">确认回传高校</button>
            </>
          }
        >
          <div className="space-y-3 text-xs">
            <div>
              <label className="block font-semibold text-slate-600 mb-1">审核结论</label>
              <select value={auditStatus} onChange={(e) => setAuditStatus(e.target.value as any)} className="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">
                <option value="审核通过">审核通过</option>
                <option value="完善建议">完善建议（保留备案并建议下轮优化）</option>
                <option value="退回补正">退回补正（需完善后重新报送）</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">形式审核与服务改进意见</label>
              <textarea
                rows={4}
                value={auditComment}
                onChange={(e) => setAuditComment(e.target.value)}
                placeholder="例如：效力状态标注齐全，建议在下一版本中进一步补齐院系实施细则与 AI 使用规范条款..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
          </div>
        </Modal>

        {/* MOE Multi-LLM Assist Review Modal */}
        <Modal
          open={!!assistComp}
          title={assistComp ? `多模型辅助复核：${assistComp.university_name}（${assistComp.version_label}）` : ''}
          onClose={() => setAssistComp(null)}
          footer={
            <>
              <button onClick={() => setAssistComp(null)} className="px-3.5 py-1.5 text-xs rounded-lg border border-slate-300 cursor-pointer">取消</button>
              <button onClick={launchMoeAssistReview} className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-purple-600 text-white cursor-pointer">启动多模型并行复核</button>
            </>
          }
        >
          <div className="space-y-3 text-xs">
            {models.length === 0 ? (
              <div className="text-rose-600">
                尚未配置大模型 Key，请先进入左侧“大模型配置中心”添加至少 1 个模型。
              </div>
            ) : (
              <>
                <div>
                  <label className="block font-semibold text-slate-600 mb-1">选择初检模型组（M1/M2/M3…）</label>
                  <div className="border border-slate-200 rounded-lg p-2 space-y-1">
                    {models.map((m) => (
                      <label key={m.id} className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={assistEvalIds.includes(m.id)}
                          onChange={(e) =>
                            setAssistEvalIds((prev) => (e.target.checked ? [...prev, m.id] : prev.filter((id) => id !== m.id)))
                          }
                        />
                        <span>{m.name} ({m.model_id})</span>
                      </label>
                    ))}
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block font-semibold text-slate-600 mb-1">仲裁模型</label>
                    <select value={assistArbiterId} onChange={(e) => setAssistArbiterId(e.target.value ? Number(e.target.value) : '')} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
                      <option value="">多数投票</option>
                      {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-600 mb-1">报告生成模型</label>
                    <select value={assistReporterId} onChange={(e) => setAssistReporterId(e.target.value ? Number(e.target.value) : '')} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
                      <option value="">复用仲裁</option>
                      {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block font-semibold text-slate-600 mb-1">复核范围</label>
                  <select value={assistScope} onChange={(e) => setAssistScope(e.target.value as any)} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
                    <option value="dimension">按维度抽检（快）</option>
                    <option value="rigid">仅刚性检查点</option>
                    <option value="all">全量 166 项检查点</option>
                  </select>
                </div>
                {assistScope === 'dimension' && (
                  <div className="flex flex-wrap gap-1.5">
                    {['A', 'B', 'C', 'D', 'E', 'F'].map((d) => (
                      <button
                        key={d}
                        type="button"
                        onClick={() => setAssistDims((prev) => (prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d]))}
                        className={`px-2.5 py-1 rounded border text-xs cursor-pointer ${
                          assistDims.includes(d) ? 'bg-purple-600 text-white border-purple-600' : 'bg-white text-slate-600 border-slate-300'
                        }`}
                      >
                        维度 {d}
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </Modal>
      </div>
    )
  }

  // ==================== 3. ANONYMOUS MONITOR ====================
  if (page === 'monitor') {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900">自检情况监测</h2>
          <p className="text-xs text-slate-500 mt-0.5">脱敏查看各校自检覆盖度与整改进度</p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="font-bold text-sm text-slate-800 mb-2">自检开展分布（真实统计）</div>
            <EChartBox option={covPieOpt} height={260} />
          </div>
          <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="font-bold text-sm text-slate-800 mb-3">接入高校脱敏推进表（不披露校名）</div>
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="py-2 px-3">脱敏代号</th>
                  <th className="py-2 px-3">有效制度数</th>
                  <th className="py-2 px-3">汇编版本</th>
                  <th className="py-2 px-3">自检完成度</th>
                  <th className="py-2 px-3">问题修复</th>
                  <th className="py-2 px-3">服务状态</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {dash.anon_progress.map((r: any, idx: number) => (
                  <tr key={idx}>
                    <td className="py-2.5 px-3 font-bold text-slate-800">{r.anon_label}</td>
                    <td className="py-2.5 px-3">{r.active_doc_count} 件</td>
                    <td className="py-2.5 px-3">{r.compilation_version}</td>
                    <td className="py-2.5 px-3">{r.coverage_pct}%</td>
                    <td className="py-2.5 px-3">{r.fix_progress}</td>
                    <td className="py-2.5 px-3">
                      <StatusPill label={r.service_tag} tone={r.coverage_pct >= 100 ? 'green' : r.coverage_pct > 0 ? 'blue' : 'amber'} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    )
  }

  // ==================== 4. SUPERVISION PUSH ====================
  if (page === 'push') {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900">督办与推进</h2>
          <p className="text-xs text-slate-500 mt-0.5">向高校下发服务式提醒与专项任务</p>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
            <div className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
              <Megaphone className="w-4 h-4 text-rose-600" /> 发起服务式专项推进
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">专项名称 *</label>
              <input value={campForm.title} onChange={(e) => setCampForm({ ...campForm, title: e.target.value })} placeholder="如：AI 使用规范条款专项完善指引" className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">覆盖范围</label>
                <input value={campForm.target_scope} onChange={(e) => setCampForm({ ...campForm, target_scope: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">建议完成节点</label>
                <input type="date" value={campForm.due_date} onChange={(e) => setCampForm({ ...campForm, due_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
              </div>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">推进方式</label>
              <input value={campForm.method} onChange={(e) => setCampForm({ ...campForm, method: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">服务指引内容</label>
              <textarea rows={3} value={campForm.description} onChange={(e) => setCampForm({ ...campForm, description: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <button onClick={createCampaign} className="w-full inline-flex items-center justify-center gap-1 bg-rose-600 hover:bg-rose-700 text-white font-semibold py-2 rounded-lg cursor-pointer">
              <Send className="w-3.5 h-3.5" /> 发布并同步至全部高校
            </button>
          </div>

          <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2.5 text-xs">
            <div className="font-bold text-sm text-slate-800">已下发专项推进记录（{campaigns.length}）</div>
            {campaigns.length === 0 ? (
              <div className="py-10 text-center text-slate-400">暂无专项推进记录。</div>
            ) : (
              campaigns.map((c) => (
                <div key={c.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900">{c.title}</span>
                    <StatusPill label={c.status} tone="blue" />
                  </div>
                  <div className="text-[11px] text-slate-500">{c.target_scope} · {c.method} {c.due_date ? `· 节点 ${c.due_date}` : ''}</div>
                  {c.description && <div className="text-slate-700">{c.description}</div>}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    )
  }

  // ==================== 5. POLICY & CASE PUBLISH ====================
  if (page === 'publish') {
    return (
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900">政策与案例发布</h2>
          <p className="text-xs text-slate-500 mt-0.5">发布解读、脱敏案例与 FAQ 并同步高校端</p>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
            <div className="font-bold text-sm text-slate-800">发布新内容</div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">栏目类别</label>
                <select value={kbForm.kind} onChange={(e) => setKbForm({ ...kbForm, kind: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
                  <option value="interpretation">政策解读</option>
                  <option value="case">先进案例（脱敏）</option>
                  <option value="faq">常见问题 FAQ</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">标签</label>
                <input value={kbForm.tag} onChange={(e) => setKbForm({ ...kbForm, tag: e.target.value })} placeholder="如 教科信〔2024〕3号" className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
              </div>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">标题 *</label>
              <input value={kbForm.title} onChange={(e) => setKbForm({ ...kbForm, title: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">摘要</label>
              <input value={kbForm.summary} onChange={(e) => setKbForm({ ...kbForm, summary: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">正文内容 *</label>
              <textarea rows={5} value={kbForm.content} onChange={(e) => setKbForm({ ...kbForm, content: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <button onClick={publishKb} className="w-full inline-flex items-center justify-center gap-1 bg-rose-600 hover:bg-rose-700 text-white font-semibold py-2 rounded-lg cursor-pointer">
              <CheckCircle2 className="w-4 h-4" /> 发布并推送高校端
            </button>
          </div>

          <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2 text-xs">
            <div className="font-bold text-sm text-slate-800">已发布内容库（{kbArticles.length}）</div>
            <div className="space-y-2 max-h-[520px] overflow-y-auto">
              {kbArticles.map((a) => (
                <div key={a.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{a.title}</span>
                    <StatusPill label={a.kind === 'interpretation' ? '解读' : a.kind === 'case' ? '案例' : 'FAQ'} tone="blue" />
                  </div>
                  <div className="text-slate-600 mt-1 line-clamp-2">{a.summary || a.content}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    )
  }

  // ==================== 6. UNIVERSITIES & INDICATOR VERSION ADMIN ====================
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">高校与指标管理</h2>
        <p className="text-xs text-slate-500 mt-0.5">开通新高校（含 Excel 批量导入）及升级指标表版本</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
          <div className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
            <Building2 className="w-4 h-4 text-blue-600" /> 已接入高校台账（共 {unis.length} 所）
          </div>
          <table className="w-full text-left">
            <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
              <tr>
                <th className="py-2 px-3">高校名称</th>
                <th className="py-2 px-3">代码/地区</th>
                <th className="py-2 px-3">入库制度</th>
                <th className="py-2 px-3">自检轮次</th>
                <th className="py-2 px-3">状态</th>
                <th className="py-2 px-3">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {unis.map((u) => (
                <tr key={u.id}>
                  <td className="py-2.5 px-3 font-bold text-slate-800">{u.name}</td>
                  <td className="py-2.5 px-3 text-slate-500">{u.code} · {u.region}</td>
                  <td className="py-2.5 px-3">{u.active_doc_count}/{u.doc_count} 件</td>
                  <td className="py-2.5 px-3">{u.run_count} 轮</td>
                  <td className="py-2.5 px-3"><StatusPill label={u.status} tone={u.status === '正常' ? 'green' : 'red'} /></td>
                  <td className="py-2.5 px-3">
                    <button onClick={() => toggleUniStatus(u)} className="text-blue-600 hover:underline cursor-pointer">
                      {u.status === '正常' ? '停用' : '启用'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="pt-3 border-t border-slate-100 space-y-2">
            <div className="flex items-center justify-between">
              <div className="font-bold text-slate-800">开通新接入高校（单校 / Excel 批量导入）</div>
              <label className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-blue-200 bg-blue-50 text-blue-700 font-semibold cursor-pointer hover:bg-blue-100">
                <Upload className="w-3.5 h-3.5" /> Excel 批量导入高校
                <input type="file" accept=".xlsx" className="hidden" onChange={(e) => uploadUniExcel(e.target.files?.[0])} />
              </label>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <input value={uniForm.name} onChange={(e) => setUniForm({ ...uniForm, name: e.target.value })} placeholder="高校全称 *" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
              <input value={uniForm.short_name} onChange={(e) => setUniForm({ ...uniForm, short_name: e.target.value })} placeholder="简称 *" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
              <input value={uniForm.code} onChange={(e) => setUniForm({ ...uniForm, code: e.target.value })} placeholder="英文代码 * (如 THU)" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <input value={uniForm.region} onChange={(e) => setUniForm({ ...uniForm, region: e.target.value })} placeholder="省市地区" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
              <input value={uniForm.contact_name} onChange={(e) => setUniForm({ ...uniForm, contact_name: e.target.value })} placeholder="联系人" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
              <button onClick={addUniversity} className="inline-flex items-center justify-center gap-1 bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded-lg py-1.5 cursor-pointer">
                <Plus className="w-3.5 h-3.5" /> 开通接入
              </button>
            </div>
          </div>
        </div>

        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
          <div className="font-bold text-sm text-slate-800">指标体系版本管理（Excel 热更新）</div>
          <div className="space-y-2">
            {versions.map((v) => (
              <div key={v.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50 flex items-center justify-between">
                <div>
                  <div className="font-bold text-slate-900">{v.version_code} · {v.title}</div>
                  <div className="text-[11px] text-slate-500">指标 {v.total_indicators} 项 · 检查点 {v.total_checkpoints} 项 · {v.source_file}</div>
                </div>
                {v.is_active ? <StatusPill label="当前生效" tone="green" /> : <StatusPill label="历史版本" tone="slate" />}
              </div>
            ))}
          </div>

          <div className="pt-3 border-t border-slate-100 space-y-2">
            <div className="font-bold text-slate-800">上传新版检测指标表（.xlsx）</div>
            <div className="grid grid-cols-2 gap-2">
              <input value={verCode} onChange={(e) => setVerCode(e.target.value)} placeholder="版本号如 V6.2" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
              <input value={verTitle} onChange={(e) => setVerTitle(e.target.value)} placeholder="版本标题（选填）" className="rounded-lg border border-slate-300 px-2.5 py-1.5" />
            </div>
            <label className="w-full inline-flex items-center justify-center gap-1.5 bg-slate-800 hover:bg-slate-900 text-white font-semibold py-2 rounded-lg cursor-pointer">
              <Upload className="w-4 h-4" /> {uploadingExcel ? '解析导入中...' : '选择新版 .xlsx 指标表上传升级'}
              <input type="file" accept=".xlsx" className="hidden" disabled={uploadingExcel} onChange={(e) => uploadExcel(e.target.files?.[0])} />
            </label>
          </div>
        </div>
      </div>
    </div>
  )
}
