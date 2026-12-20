import React, { useEffect, useState } from 'react'
import { FileText, Search, Wrench, BookOpen, Send, MessageSquarePlus, ArrowRight, ChevronDown, ChevronUp } from 'lucide-react'
import { api } from '../../api/client'
import { UserAccount } from '../../types'
import { EChartBox, StatusPill, EmptyState } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  onNavigate: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function UniDashboard({ universityId, user, onNavigate, onToast }: Props) {
  const [data, setData] = useState<any>(null)
  const [noteText, setNoteText] = useState('')
  const isLeader = user.role === 'uni_leader'
  const [showLeaderBox, setShowLeaderBox] = useState(isLeader)

  const load = async () => {
    try {
      const res = await api.get(`/api/uni/dashboard/${universityId}`)
      setData(res)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    load()
  }, [universityId])

  const submitAnnotation = async () => {
    if (!noteText.trim()) return
    try {
      await api.post('/api/uni/annotations', {
        university_id: universityId,
        target_type: 'dashboard',
        author_name: user.display_name,
        content: noteText.trim(),
      })
      setNoteText('')
      onToast('领导批示已记录留痕')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  if (!data) return <div className="py-12 text-center text-sm text-slate-500">加载工作台实时数据...</div>

  const summary = data.latest_summary
  const vc = summary?.verdict_counts || {}
  const issueCount = (vc['未落实'] || 0) + (vc['部分落实'] || 0) + (vc['待验证'] || 0)

  const domainOption = summary
    ? {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
        legend: { top: 0, textStyle: { fontSize: 11 } },
        grid: { left: 120, right: 24, top: 34, bottom: 24 },
        xAxis: { type: 'value', axisLabel: { formatter: '{value} 项' } },
        yAxis: {
          type: 'category',
          data: summary.dimensions.map((d: any) => d.dim_name),
          axisLabel: { fontSize: 11 },
        },
        series: [
          { name: '有', type: 'bar', stack: 's', data: summary.dimensions.map((d: any) => d['已落实']), itemStyle: { color: '#10b981' } },
          { name: '基本完整', type: 'bar', stack: 's', data: summary.dimensions.map((d: any) => d['部分落实']), itemStyle: { color: '#f59e0b' } },
          { name: '完全没有', type: 'bar', stack: 's', data: summary.dimensions.map((d: any) => d['未落实']), itemStyle: { color: '#ef4444' } },
          { name: '程序提示', type: 'bar', stack: 's', data: summary.dimensions.map((d: any) => d['待验证']), itemStyle: { color: '#94a3b8' } },
        ],
      }
    : null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-slate-900">工作台</h2>
        {isLeader && <StatusPill label="分管校领导（只读 + 批示）" tone="purple" />}
      </div>

      {/* KPI Row - 100% Real Data */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div
          onClick={() => onNavigate('compile')}
          className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm hover:border-blue-400 transition cursor-pointer"
        >
          <div className="text-xs text-slate-500 font-medium">现行有效制度文件</div>
          <div className="text-2xl font-extrabold text-blue-700 mt-1">
            {data.doc_stats.active} <span className="text-xs font-normal text-slate-400">/ 共 {data.doc_stats.total} 件</span>
          </div>
          <div className="text-[11px] text-slate-500 mt-1.5">已全部结构化解析条款入库</div>
        </div>

        <div
          onClick={() => onNavigate('compile')}
          className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm hover:border-blue-400 transition cursor-pointer"
        >
          <div className="text-xs text-slate-500 font-medium">本校制度汇编状态</div>
          <div className="text-2xl font-extrabold text-emerald-700 mt-1">
            {data.latest_compilation ? data.latest_compilation.version_label : '尚未编印'}
          </div>
          <div className="text-[11px] text-slate-500 mt-1.5">
            {data.latest_compilation
              ? `状态：${data.latest_compilation.moe_review_status || data.latest_compilation.status}`
              : '点击前往“制度汇编”一键编排生成'}
          </div>
        </div>

        <div
          onClick={() => onNavigate('selfcheck')}
          className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm hover:border-blue-400 transition cursor-pointer"
        >
          <div className="text-xs text-slate-500 font-medium">最新制度覆盖完整性</div>
          <div className="text-2xl font-extrabold text-blue-700 mt-1">
            {summary ? (summary.overall_completeness_grade || '基本完整') : '未开展'}
            {summary && (
              <span className="text-xs font-normal text-slate-500 ml-1">
                (已有 {vc['已落实'] || 0}/{summary.total_checkpoints})
              </span>
            )}
          </div>
          <div className="text-[11px] text-slate-500 mt-1.5">
            {summary ? `多模型一致率 ${summary.consistency_rate}% · 重点衔接提示 ${summary.high_risk_count} 项` : '配置模型 Key 后即可启动查漏补缺'}
          </div>
        </div>

        <div
          onClick={() => onNavigate('audit')}
          className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm hover:border-blue-400 transition cursor-pointer"
        >
          <div className="text-xs text-slate-500 font-medium">待补漏要点 / 修订推进</div>
          <div className="text-2xl font-extrabold text-rose-600 mt-1">
            {summary ? `${issueCount} 项` : '0 项'}
          </div>
          <div className="text-[11px] text-slate-500 mt-1.5">
            {summary
              ? `完全没有 ${vc['未落实'] || 0} · 基本完整 ${vc['部分落实'] || 0} · 程序提示 ${vc['待验证'] || 0}`
              : `已建修订任务 ${data.fix_counts?.total || 0} 项`}
          </div>
        </div>
      </div>

      {/* Middle 2 Columns */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center justify-between mb-2">
            <h3 className="font-bold text-slate-800 text-sm">六大领域四态落实概览（真实检测结果）</h3>
            <button onClick={() => onNavigate('selfcheck')} className="text-xs text-blue-600 hover:underline flex items-center gap-0.5 cursor-pointer">
              启动/查看检测 <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
          {domainOption ? (
            <EChartBox option={domainOption} height={270} />
          ) : (
            <EmptyState
              title="尚未开展合规检测"
              description="先配置模型 Key，再启动自我检测，此处将自动展示六维度落实图。"
              action={
                <div className="flex gap-2">
                  <button onClick={() => onNavigate('models')} className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-blue-600 text-blue-600 hover:bg-blue-50 cursor-pointer">
                    ① 配置大模型 Key
                  </button>
                  <button onClick={() => onNavigate('selfcheck')} className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-blue-600 text-white hover:bg-blue-700 cursor-pointer">
                    ② 启动多模型检测
                  </button>
                </div>
              }
            />
          )}
        </div>

        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-bold text-slate-800 text-sm">近期工作待办与动态</h3>
            <button onClick={() => onNavigate('checklist')} className="text-xs text-blue-600 hover:underline cursor-pointer">
              全部清单 →
            </button>
          </div>
          {data.open_tasks?.length > 0 ? (
            <div className="space-y-2 flex-1 overflow-y-auto max-h-64">
              {data.open_tasks.slice(0, 6).map((t: any) => (
                <div key={t.id} className="p-2.5 rounded-lg bg-slate-50 border border-slate-100 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800 truncate">{t.title}</span>
                    <StatusPill label={t.status} tone={t.status === '进行中' ? 'amber' : t.status === '已完成' ? 'green' : 'blue'} />
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    {t.category} · 责任：{t.assigned_dept} {t.due_date ? `· 时限 ${t.due_date}` : ''}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-8 text-center">
              暂无待办任务。完成自检后可一键将问题清单转为工作任务，或在“工作清单”新建任务。
            </div>
          )}

          {data.moe_campaigns?.length > 0 && (
            <div className="mt-3 pt-3 border-t border-slate-100">
              <div className="text-xs font-semibold text-rose-700 mb-1.5">教育部服务式专项通知</div>
              {data.moe_campaigns.map((c: any) => (
                <div key={c.id} className="text-xs text-slate-600 bg-rose-50/60 border border-rose-100 rounded-md px-2.5 py-1.5 mb-1">
                  <b>{c.title}</b>（{c.method}{c.due_date ? ` · 截止 ${c.due_date}` : ''}）
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Quick Actions */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { p: 'compile', icon: FileText, t: '制度汇编管理', d: '上传 PDF/DOCX、识别效力、编印报送' },
          { p: 'selfcheck', icon: Search, t: '多模型并行自检', d: 'M1/M2/M3 同规则逐项初检 + 仲裁' },
          { p: 'audit', icon: Wrench, t: '检测报告审核与导出', d: '分歧对比复核、生成终稿、Word/PDF' },
          { p: 'policy', icon: BookOpen, t: '上位政策速查', d: 'P01–P05 原文检索、解读与 FAQ' },
        ].map((q) => (
          <button
            key={q.p}
            onClick={() => onNavigate(q.p)}
            className="text-left bg-white hover:bg-blue-50/40 rounded-xl border border-slate-200 hover:border-blue-300 p-3.5 transition cursor-pointer"
          >
            <q.icon className="w-5 h-5 text-blue-600 mb-1.5" />
            <div className="font-bold text-slate-800 text-xs">{q.t}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">{q.d}</div>
          </button>
        ))}
      </div>

      {/* Leader Read-Only + Annotation Panel (Collapsed by default for non-leaders) */}
      <div className="bg-white rounded-xl border border-slate-200 px-4 py-3 shadow-xs">
        <button
          type="button"
          onClick={() => setShowLeaderBox(!showLeaderBox)}
          className="w-full flex items-center justify-between text-xs font-bold text-slate-700 cursor-pointer"
        >
          <span className="flex items-center gap-1.5">
            <MessageSquarePlus className="w-4 h-4 text-purple-600" />
            校领导批示栏（{data.annotations?.length || 0}）
          </span>
          {showLeaderBox ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
        </button>
        {showLeaderBox && (
          <div className="mt-3">
            {(isLeader || user.role === 'uni_specialist') && (
              <div className="flex gap-2 mb-3">
                <input
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  placeholder="输入批示意见..."
                  className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
                <button
                  onClick={submitAnnotation}
                  className="inline-flex items-center gap-1 bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold px-3 py-1.5 rounded-lg cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" /> 提交
                </button>
              </div>
            )}
            {data.annotations?.length > 0 ? (
              <div className="space-y-1.5">
                {data.annotations.map((a: any) => (
                  <div key={a.id} className="text-xs bg-purple-50/50 border border-purple-100 rounded-lg px-3 py-2 flex justify-between gap-2">
                    <span className="text-slate-700"><b>{a.author_name}：</b>{a.content}</span>
                    <span className="text-[11px] text-slate-400 shrink-0">{a.created_at}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-slate-400">暂无批示。</div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
