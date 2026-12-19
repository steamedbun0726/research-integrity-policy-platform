import React, { useEffect, useState } from 'react'
import { ExternalLink, BookOpen, ChevronDown, ChevronUp } from 'lucide-react'
import { api } from '../../api/client'
import { Modal, StatusPill } from '../../components/Common'

export default function PolicyKbPage({ onToast }: { onToast: (msg: string, err?: boolean) => void }) {
  const [tab, setTab] = useState<'policies' | 'interpretation' | 'case' | 'faq'>('policies')
  const [policies, setPolicies] = useState<any[]>([])
  const [articles, setArticles] = useState<any[]>([])
  const [viewingPolicy, setViewingPolicy] = useState<any>(null)
  const [viewingArticle, setViewingArticle] = useState<any>(null)
  const [openFaqId, setOpenFaqId] = useState<number | null>(null)

  useEffect(() => {
    api
      .get('/api/uni/kb')
      .then((res) => {
        setPolicies(res.policies || [])
        setArticles(res.articles || [])
      })
      .catch((e) => onToast(e.message, true))
  }, [])

  const filteredArticles = articles.filter((a) => a.kind === tab)

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">上位政策</h2>
        <p className="text-xs text-slate-500 mt-0.5">五件上位基准政策条文、解读、案例与常见问题</p>
      </div>

      <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 text-xs gap-1">
        {[
          { k: 'policies', l: `政策汇编（${policies.length}）` },
          { k: 'interpretation', l: `政策解读（${articles.filter((a) => a.kind === 'interpretation').length}）` },
          { k: 'case', l: `先进案例（${articles.filter((a) => a.kind === 'case').length}）` },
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

      {tab === 'policies' ? (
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
                  <StatusPill label={a.tag || '官方发布'} tone={tab === 'case' ? 'green' : 'blue'} />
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
