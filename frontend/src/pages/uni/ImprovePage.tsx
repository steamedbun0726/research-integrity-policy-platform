import React, { useEffect, useState } from 'react'
import { RefreshCw, CheckCircle2 } from 'lucide-react'
import { api } from '../../api/client'
import { EChartBox, StatusPill } from '../../components/Common'

export default function ImprovePage({ universityId, onToast }: { universityId: number; onToast: (msg: string, err?: boolean) => void }) {
  const [runs, setRuns] = useState<any[]>([])
  const [comps, setComps] = useState<any[]>([])
  const [fixes, setFixes] = useState<any[]>([])

  useEffect(() => {
    Promise.all([
      api.get(`/api/detections/runs?university_id=${universityId}`),
      api.get(`/api/documents/compilations/list?university_id=${universityId}`),
      api.get(`/api/uni/fixes/${universityId}`),
    ])
      .then(([r, c, f]) => {
        setRuns(r.runs || [])
        setComps(c.compilations || [])
        setFixes(f.items || [])
      })
      .catch((e) => onToast(e.message, true))
  }, [universityId])

  const finishedRuns = [...runs].filter((r) => r.status === 'awaiting_review' || r.status === 'completed').reverse()
  const trendOpt =
    finishedRuns.length > 0
      ? {
          tooltip: { trigger: 'axis' },
          legend: { top: 0, textStyle: { fontSize: 11 } },
          grid: { left: 45, right: 20, top: 32, bottom: 30 },
          xAxis: { type: 'category', data: finishedRuns.map((r) => `第#${r.id}轮`) },
          yAxis: { type: 'value' },
          series: [
            { name: '有（已覆盖）', type: 'line', smooth: true, data: finishedRuns.map((r) => r.quick_stats?.ok_cnt || 0), itemStyle: { color: '#10b981' } },
            { name: '待补充（完全没有+基本完整）', type: 'line', smooth: true, data: finishedRuns.map((r) => (r.quick_stats?.no_cnt || 0) + (r.quick_stats?.part_cnt || 0)), itemStyle: { color: '#ef4444' } },
          ],
        }
      : null

  const doneFixes = fixes.filter((f) => f.status === '已完成' || f.status === '已补证').length

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">持续优化</h2>
        <p className="text-xs text-slate-500 mt-0.5">历次自检趋势与制度版本演进</p>
      </div>

      {/* 4-Step Loop Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[
          { step: '① 多模型自检', val: `已完成 ${finishedRuns.length} 轮`, tone: finishedRuns.length > 0 ? 'green' : 'slate', note: '每学年至少 1 轮全量自检' },
          { step: '② 自我修复整改', val: `${doneFixes}/${fixes.length} 项已闭环`, tone: fixes.length > 0 ? 'amber' : 'slate', note: '条款修订与运行取证双轨并行' },
          { step: '③ 审议与合规复核', val: '学术委员会 + 教代会', tone: 'blue', note: '依据 3 号文第 35 条刚性程序' },
          { step: '④ 发布与报送汇编', val: `累计 ${comps.length} 个版本`, tone: comps.length > 0 ? 'green' : 'slate', note: '上位政策更新后 30 日内增量自检' },
        ].map((s, idx) => (
          <div key={idx} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-xs font-bold text-blue-800 flex items-center gap-1.5">
              <RefreshCw className="w-3.5 h-3.5" /> {s.step}
            </div>
            <div className="mt-2">
              <StatusPill label={s.val} tone={s.tone as any} />
            </div>
            <div className="text-[11px] text-slate-500 mt-2">{s.note}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <div className="font-bold text-sm text-slate-800 mb-2">历次真实自检落实趋势对比</div>
          {trendOpt ? (
            <EChartBox option={trendOpt} height={260} />
          ) : (
            <div className="py-12 text-center text-xs text-slate-400">完成 1 轮以上真实多模型检测后，将在此自动绘制落实数与问题数变化曲线。</div>
          )}
        </div>

        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-2.5 text-xs">
          <div className="font-bold text-sm text-slate-800">制度汇编版本记录（{comps.length}）</div>
          {comps.length === 0 ? (
            <div className="py-10 text-center text-slate-400">暂无汇编版本记录。</div>
          ) : (
            <div className="space-y-1.5">
              {comps.map((c) => (
                <div key={c.id} className="p-2.5 rounded-lg border border-slate-200 bg-slate-50 flex items-center justify-between">
                  <div>
                    <div className="font-bold text-slate-800">{c.version_label}</div>
                    <div className="text-[11px] text-slate-500">{c.created_at} · 收录 {c.document_ids.length} 件</div>
                  </div>
                  <StatusPill label={c.moe_review_status || c.status} tone="blue" />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
