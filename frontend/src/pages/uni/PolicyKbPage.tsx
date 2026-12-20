import React, { useEffect, useState } from 'react'
import { ExternalLink, BookOpen, ChevronDown, ChevronUp, Copy, Sparkles, SlidersHorizontal } from 'lucide-react'
import { api } from '../../api/client'
import { Modal, StatusPill } from '../../components/Common'

export default function PolicyKbPage({ onToast }: { onToast: (msg: string, err?: boolean) => void }) {
  const [tab, setTab] = useState<'benchmarks' | 'classification' | 'policies' | 'interpretation' | 'faq'>('benchmarks')
  const [policies, setPolicies] = useState<any[]>([])
  const [articles, setArticles] = useState<any[]>([])
  const [benchmarks, setBenchmarks] = useState<any[]>([])
  const [checkpoints, setCheckpoints] = useState<any[]>([])
  const [viewingPolicy, setViewingPolicy] = useState<any>(null)
  const [viewingArticle, setViewingArticle] = useState<any>(null)
  const [openFaqId, setOpenFaqId] = useState<number | null>(null)

  // Filters
  const [benchDim, setBenchDim] = useState('')
  const [benchQ, setBenchQ] = useState('')
  const [cpDim, setCpDim] = useState('')
  const [cpImp, setCpImp] = useState('')
  const [cpDomain, setCpDomain] = useState('')
  const [cpSev, setCpSev] = useState('')
  const [savingCpId, setSavingCpId] = useState<number | null>(null)

  const loadAll = async () => {
    try {
      const [kbRes, benchRes, indRes] = await Promise.all([
        api.get('/api/uni/kb'),
        api.get('/api/indicators/benchmarks'),
        api.get('/api/indicators/active'),
      ])
      setPolicies(kbRes.policies || [])
      setArticles(kbRes.articles || [])
      setBenchmarks(benchRes.benchmarks || [])
      setCheckpoints(indRes.checkpoints || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    loadAll()
  }, [])

  const patchCheckpoint = async (id: number, patch: Record<string, any>) => {
    setSavingCpId(id)
    try {
      const res = await api.patch(`/api/indicators/checkpoints/${id}`, patch)
      setCheckpoints((prev) => prev.map((c) => (c.id === id ? res.checkpoint : c)))
      onToast('检查点分类已更新')
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setSavingCpId(null)
    }
  }

  const filteredArticles = articles.filter((a) => a.kind === tab)
  const filteredBenchmarks = benchmarks.filter((b) => {
    if (benchDim && b.dim_code !== benchDim) return false
    if (benchQ.trim()) {
      const q = benchQ.trim().toLowerCase()
      return (
        (b.topic_title || '').toLowerCase().includes(q) ||
        (b.clause_text || '').toLowerCase().includes(q) ||
        (b.source_university || '').toLowerCase().includes(q)
      )
    }
    return true
  })
  const filteredCps = checkpoints.filter((c) => {
    if (cpDim && c.dim_code !== cpDim) return false
    if (cpImp && c.importance_level !== cpImp) return false
    if (cpDomain && c.boundary_domain !== cpDomain) return false
    if (cpSev && c.severity_scope !== cpSev) return false
    return true
  })

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">上位政策、指标分类与好作业范例库</h2>
        <p className="text-xs text-slate-500 mt-0.5">借鉴兄弟高校写得好的真实条款，梳理指标必要性/重要性、程序性剥离与失信边界</p>
      </div>

      <div className="inline-flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 text-xs gap-1">
        {[
          { k: 'benchmarks', l: `好作业 · 优秀范例库（${benchmarks.length}）` },
          { k: 'classification', l: `指标必要性与分类（${checkpoints.length}）` },
          { k: 'policies', l: `上位政策汇编（${policies.length}）` },
          { k: 'interpretation', l: `政策解读（${articles.filter((a) => a.kind === 'interpretation').length}）` },
          { k: 'faq', l: `常见问题 FAQ（${articles.filter((a) => a.kind === 'faq').length}）` },
        ].map((t) => (
          <button
            key={t.k}
            onClick={() => setTab(t.k as any)}
            className={`px-3.5 py-1.5 rounded-lg font-semibold cursor-pointer ${
              tab === t.k ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-50'
            }`}
          >
            {t.l}
          </button>
        ))}
      </div>

      {tab === 'benchmarks' ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select value={benchDim} onChange={(e) => setBenchDim(e.target.value)} className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white">
              <option value="">全部类别 (A-F)</option>
              {['A', 'B', 'C', 'D', 'E', 'F'].map((d) => <option key={d} value={d}>类别 {d}</option>)}
            </select>
            <input
              value={benchQ}
              onChange={(e) => setBenchQ(e.target.value)}
              placeholder="搜索主题、条款关键词或高校名称..."
              className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white w-64"
            />
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {filteredBenchmarks.map((b) => (
              <div key={b.id} className="bg-white rounded-xl border border-slate-200 p-4 space-y-2 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusPill label={`${b.dim_code}类`} tone="blue" />
                      {b.domain_tag && <StatusPill label={b.domain_tag} tone={b.domain_tag === '交集与灰色地带' ? 'purple' : 'slate'} />}
                      <span className="text-sm font-bold text-slate-900">{b.topic_title}</span>
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      来源：<b>{b.source_university}</b> · 《{b.source_doc_title}》 {b.clause_no}
                    </div>
                  </div>
                  <button
                    onClick={() => {
                      navigator.clipboard?.writeText(b.clause_text || '')
                      onToast('已复制该范例条款原文')
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100 text-xs font-semibold shrink-0 cursor-pointer"
                  >
                    <Copy className="w-3 h-3" /> 抄作业
                  </button>
                </div>
                <div className="text-xs text-slate-700 bg-slate-50 p-3 rounded-lg border border-slate-100 leading-relaxed whitespace-pre-wrap">
                  {b.clause_text}
                </div>
                {b.highlight_note && (
                  <div className="text-[11px] text-emerald-700 flex items-center gap-1">
                    <Sparkles className="w-3.5 h-3.5 shrink-0" />
                    <span>借鉴点：{b.highlight_note}</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      ) : tab === 'classification' ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs bg-white p-3 rounded-xl border border-slate-200">
            <SlidersHorizontal className="w-3.5 h-3.5 text-slate-400" />
            <select value={cpDim} onChange={(e) => setCpDim(e.target.value)} className="px-2 py-1 rounded border border-slate-200 bg-white">
              <option value="">全类别</option>
              {['A', 'B', 'C', 'D', 'E', 'F'].map((d) => <option key={d} value={d}>类别 {d}</option>)}
            </select>
            <select value={cpImp} onChange={(e) => setCpImp(e.target.value)} className="px-2 py-1 rounded border border-slate-200 bg-white">
              <option value="">全部重要性</option>
              <option value="核心必备">核心必备</option>
              <option value="建议完善">建议完善</option>
              <option value="程序参考">程序参考（不强约束）</option>
            </select>
            <select value={cpDomain} onChange={(e) => setCpDomain(e.target.value)} className="px-2 py-1 rounded border border-slate-200 bg-white">
              <option value="">全部领域</option>
              <option value="科研诚信">科研诚信</option>
              <option value="学术不端">学术不端</option>
              <option value="交集与灰色地带">交集与灰色地带</option>
              <option value="通用基础">通用基础</option>
            </select>
            <select value={cpSev} onChange={(e) => setCpSev(e.target.value)} className="px-2 py-1 rounded border border-slate-200 bg-white">
              <option value="">全部失信层级</option>
              <option value="一般失信">一般失信</option>
              <option value="严重失信">严重失信</option>
              <option value="两者皆涉">两者皆涉</option>
              <option value="不区分">不区分</option>
            </select>
            <span className="ml-auto text-slate-500">当前筛选：{filteredCps.length} 项</span>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="py-2.5 px-3 w-20">编号</th>
                  <th className="py-2.5 px-3">要点名称与上位依据</th>
                  <th className="py-2.5 px-3 w-32">重要性分类</th>
                  <th className="py-2.5 px-3 w-36">领域归属</th>
                  <th className="py-2.5 px-3 w-28">失信层级</th>
                  <th className="py-2.5 px-3 w-28">程序性剥离</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredCps.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/70">
                    <td className="py-2.5 px-3 font-bold text-blue-700 align-top">{c.checkpoint_code}</td>
                    <td className="py-2.5 px-3 align-top">
                      <div className="font-semibold text-slate-800">{c.checkpoint_name}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5">上位政策：{c.policy_basis || '—'}</div>
                    </td>
                    <td className="py-2.5 px-3 align-top">
                      <select
                        disabled={savingCpId === c.id}
                        value={c.importance_level || '核心必备'}
                        onChange={(e) => patchCheckpoint(c.id, { importance_level: e.target.value, is_procedural: e.target.value === '程序参考' ? 1 : 0 })}
                        className="px-2 py-1 rounded border border-slate-200 bg-white text-xs"
                      >
                        <option value="核心必备">核心必备</option>
                        <option value="建议完善">建议完善</option>
                        <option value="程序参考">程序参考</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3 align-top">
                      <select
                        disabled={savingCpId === c.id}
                        value={c.boundary_domain || '通用基础'}
                        onChange={(e) => patchCheckpoint(c.id, { boundary_domain: e.target.value })}
                        className="px-2 py-1 rounded border border-slate-200 bg-white text-xs"
                      >
                        <option value="科研诚信">科研诚信</option>
                        <option value="学术不端">学术不端</option>
                        <option value="交集与灰色地带">交集与灰色地带</option>
                        <option value="通用基础">通用基础</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3 align-top">
                      <select
                        disabled={savingCpId === c.id}
                        value={c.severity_scope || '不区分'}
                        onChange={(e) => patchCheckpoint(c.id, { severity_scope: e.target.value })}
                        className="px-2 py-1 rounded border border-slate-200 bg-white text-xs"
                      >
                        <option value="不区分">不区分</option>
                        <option value="一般失信">一般失信</option>
                        <option value="严重失信">严重失信</option>
                        <option value="两者皆涉">两者皆涉</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3 align-top">
                      <label className="inline-flex items-center gap-1.5 cursor-pointer text-slate-600">
                        <input
                          type="checkbox"
                          disabled={savingCpId === c.id}
                          checked={!!c.is_procedural}
                          onChange={(e) =>
                            patchCheckpoint(c.id, {
                              is_procedural: e.target.checked ? 1 : 0,
                              importance_level: e.target.checked ? '程序参考' : '核心必备',
                            })
                          }
                        />
                        <span>仅提示</span>
                      </label>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : tab === 'policies' ? (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
              <tr>
                <th className="py-2.5 px-4 w-20">依据ID</th>
                <th className="py-2.5 px-4">政策文件名称</th>
                <th className="py-2.5 px-4 w-44">文号</th>
                <th className="py-2.5 px-4 w-28">核对日期</th>
                <th className="py-2.5 px-4 w-48">关联指标</th>
                <th className="py-2.5 px-4 w-32">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {policies.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <td className="py-3 px-4 font-bold text-blue-700">{p.policy_code}</td>
                  <td className="py-3 px-4 font-semibold text-slate-800">{p.title}</td>
                  <td className="py-3 px-4 text-slate-600">{p.doc_no}</td>
                  <td className="py-3 px-4 text-slate-500">{p.verified_date}</td>
                  <td className="py-3 px-4 text-slate-500 truncate max-w-xs">{p.related_indicators}</td>
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => setViewingPolicy(p)}
                        className="text-blue-600 hover:underline font-semibold inline-flex items-center gap-1 cursor-pointer"
                      >
                        <BookOpen className="w-3.5 h-3.5" /> 关键条文
                      </button>
                      {p.official_url && (
                        <a href={p.official_url} target="_blank" rel="noreferrer" className="text-slate-400 hover:text-blue-600" title="官方原文链接">
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : tab === 'faq' ? (
        <div className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100 shadow-sm">
          {filteredArticles.map((a) => {
            const open = openFaqId === a.id
            return (
              <div key={a.id} className="p-4">
                <button
                  onClick={() => setOpenFaqId(open ? null : a.id)}
                  className="w-full flex items-center justify-between text-left gap-3 cursor-pointer"
                >
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-blue-50 text-blue-700 font-bold text-xs">Q</span>
                    <span className="font-bold text-sm text-slate-800">{a.title}</span>
                  </div>
                  {open ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
                </button>
                {open && (
                  <div className="mt-2.5 pl-8 text-xs text-slate-600 whitespace-pre-wrap leading-relaxed">
                    {a.content}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredArticles.length === 0 ? (
            <div className="col-span-full bg-white rounded-xl border border-dashed border-slate-300 p-10 text-center text-xs text-slate-400">
              教育部端暂未发布此类内容，发布后将实时同步展示于此。
            </div>
          ) : (
            filteredArticles.map((a) => (
              <div
                key={a.id}
                onClick={() => setViewingArticle(a)}
                className="bg-white rounded-xl border border-slate-200 hover:border-blue-400 p-4 shadow-sm cursor-pointer transition flex flex-col justify-between"
              >
                <div>
                  <div className="font-bold text-sm text-slate-900">{a.title}</div>
                  <div className="text-xs text-slate-500 mt-2 line-clamp-3 leading-relaxed">{a.summary || a.content}</div>
                </div>
                <div className="flex items-center justify-between mt-3 pt-2 border-t border-slate-100">
                  <StatusPill label={a.tag || '官方发布'} tone="blue" />
                  <span className="text-[11px] text-slate-400">{a.source_label}</span>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      <Modal open={!!viewingPolicy} title={viewingPolicy ? `${viewingPolicy.policy_code} · ${viewingPolicy.title}` : ''} onClose={() => setViewingPolicy(null)} wide>
        {viewingPolicy && (
          <div className="space-y-3 text-xs">
            <div className="text-slate-500">文号：{viewingPolicy.doc_no} ｜ 核对日期：{viewingPolicy.verified_date}</div>
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 whitespace-pre-wrap leading-relaxed max-h-[60vh] overflow-y-auto text-slate-700">
              {viewingPolicy.full_text || '暂无条文摘录'}
            </div>
          </div>
        )}
      </Modal>

      <Modal open={!!viewingArticle} title={viewingArticle?.title || ''} onClose={() => setViewingArticle(null)}>
        {viewingArticle && (
          <div className="space-y-3 text-xs leading-relaxed">
            <div className="text-slate-400">来源：{viewingArticle.source_label} · {viewingArticle.created_at}</div>
            <div className="whitespace-pre-wrap text-slate-700">{viewingArticle.content}</div>
          </div>
        )}
      </Modal>
    </div>
  )
}
