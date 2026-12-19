import React, { useEffect, useState } from 'react'
import { Plus, Trash2, ExternalLink, Sparkles } from 'lucide-react'
import { api } from '../../api/client'
import { UserAccount } from '../../types'

interface Props {
  universityId: number
  user: UserAccount
  onToast: (msg: string, err?: boolean) => void
}

export default function OfficeHelperPage({ universityId, user, onToast }: Props) {
  const [tab, setTab] = useState<'meeting' | 'minute' | 'notice' | 'contact' | 'link'>('meeting')
  const [records, setRecords] = useState<any[]>([])
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [metaA, setMetaA] = useState('')
  const [metaB, setMetaB] = useState('')
  const isReadOnly = user.role === 'uni_leader'

  const load = async () => {
    try {
      const res = await api.get(`/api/uni/office/${universityId}?kind=${tab}`)
      setRecords(res.records || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    load()
    setTitle('')
    setContent('')
    setMetaA('')
    setMetaB('')
  }, [universityId, tab])

  const saveRecord = async () => {
    if (!title.trim()) return onToast('请填写标题或名称', true)
    try {
      await api.post('/api/uni/office', {
        university_id: universityId,
        kind: tab,
        title: title.trim(),
        meta: { field1: metaA.trim(), field2: metaB.trim(), url: tab === 'link' ? metaA.trim() : undefined },
        content: content.trim(),
      })
      onToast('已保存')
      setTitle('')
      setContent('')
      setMetaA('')
      setMetaB('')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const extractTodos = async (id: number) => {
    try {
      const res = await api.post(`/api/uni/office/${id}/extract-todos`)
      onToast(`已从会议纪要自动抽取 ${res.created_count} 条待办转入「工作清单」`)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const remove = async (id: number) => {
    try {
      await api.delete(`/api/uni/office/${id}`)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">办公小助手</h2>
        <p className="text-xs text-slate-500 mt-0.5">组会、纪要转待办、通知、通讯录与常用链接</p>
      </div>

      <div className="inline-flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 text-xs gap-1">
        {[
          { k: 'meeting', l: '组会安排' },
          { k: 'minute', l: '会议纪要' },
          { k: 'notice', l: '会议通知' },
          { k: 'contact', l: '通讯录' },
          { k: 'link', l: '常用链接' },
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

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {!isReadOnly && (
          <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
            <div className="font-bold text-sm text-slate-800">
              {tab === 'meeting'
                ? '新增组会安排'
                : tab === 'minute'
                  ? '录入会议纪要（每行一条决议可一键转待办）'
                  : tab === 'notice'
                    ? '生成会议通知'
                    : tab === 'contact'
                      ? '添加诚信工作联系人'
                      : '添加常用链接'}
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">
                {tab === 'contact' ? '姓名与单位 *' : tab === 'link' ? '链接名称 *' : '主题/标题 *'}
              </label>
              <input value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">
                  {tab === 'contact' ? '联系电话/邮箱' : tab === 'link' ? '网址 URL' : '时间 / 模板类型'}
                </label>
                <input value={metaA} onChange={(e) => setMetaA(e.target.value)} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">
                  {tab === 'contact' ? '职责分工' : tab === 'link' ? '分类' : '地点 / 参会范围'}
                </label>
                <input value={metaB} onChange={(e) => setMetaB(e.target.value)} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
              </div>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">
                {tab === 'minute' ? '纪要正文（按行书写待办项）' : '详细内容 / 备注'}
              </label>
              <textarea rows={4} value={content} onChange={(e) => setContent(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
            </div>
            <button
              onClick={saveRecord}
              className="w-full inline-flex items-center justify-center gap-1 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2 rounded-lg cursor-pointer"
            >
              <Plus className="w-4 h-4" /> 保存记录
            </button>
          </div>
        )}

        <div className={`${isReadOnly ? 'lg:col-span-12' : 'lg:col-span-7'} bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2.5 text-xs`}>
          <div className="font-bold text-sm text-slate-800">已有记录（{records.length}）</div>
          {records.length === 0 ? (
            <div className="py-10 text-center text-slate-400">暂无记录，可在左侧添加。</div>
          ) : (
            <div className="space-y-2.5">
              {records.map((r) => (
                <div key={r.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{r.title}</span>
                    <div className="flex items-center gap-2">
                      {tab === 'minute' && !isReadOnly && (
                        <button
                          onClick={() => extractTodos(r.id)}
                          className="inline-flex items-center gap-1 text-blue-600 hover:underline font-semibold cursor-pointer"
                        >
                          <Sparkles className="w-3.5 h-3.5" /> 抽取待办入清单
                        </button>
                      )}
                      {tab === 'link' && r.meta?.url && (
                        <a href={r.meta.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-blue-600 hover:underline">
                          访问 <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      )}
                      {!isReadOnly && (
                        <button onClick={() => remove(r.id)} className="text-slate-400 hover:text-rose-600 cursor-pointer">
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  {(r.meta?.field1 || r.meta?.field2) && (
                    <div className="text-[11px] text-slate-500">
                      {[r.meta?.field1, r.meta?.field2].filter(Boolean).join(' · ')}
                    </div>
                  )}
                  {r.content && <div className="text-slate-700 whitespace-pre-wrap leading-relaxed">{r.content}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
