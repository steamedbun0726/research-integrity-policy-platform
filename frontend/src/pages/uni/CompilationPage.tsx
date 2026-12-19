import React, { useEffect, useState } from 'react'
import { Upload, BookOpen, Send, Download, Search, Eye, Trash2, CheckSquare, Plus } from 'lucide-react'
import { api, withToken } from '../../api/client'
import { Compilation, PolicyDocument, UserAccount } from '../../types'
import { Modal, StatusPill } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  onToast: (msg: string, err?: boolean) => void
}

const EFF_TONES: Record<string, 'green' | 'amber' | 'red' | 'blue' | 'slate'> = {
  现行有效: 'green',
  待发布: 'blue',
  征求意见稿: 'amber',
  已废止: 'red',
}

export default function CompilationPage({ universityId, user, onToast }: Props) {
  const [docs, setDocs] = useState<PolicyDocument[]>([])
  const [compilations, setCompilations] = useState<Compilation[]>([])
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [verLabel, setVerLabel] = useState('V2026.1')
  const [revNote, setRevNote] = useState('')
  const [uploading, setUploading] = useState(false)
  const [clauseQuery, setClauseQuery] = useState('')
  const [clauseResults, setClauseResults] = useState<any[]>([])
  const [viewingDoc, setViewingDoc] = useState<any>(null)
  const [tab, setTab] = useState<'manage' | 'clauses'>('manage')
  const isReadOnly = user.role === 'uni_leader'

  const load = async () => {
    try {
      const [dRes, cRes] = await Promise.all([
        api.get(`/api/documents?university_id=${universityId}`),
        api.get(`/api/documents/compilations/list?university_id=${universityId}`),
      ])
      const list: PolicyDocument[] = dRes.documents || []
      setDocs(list)
      setCompilations(cRes.compilations || [])
      setSelectedIds(list.filter((d) => d.effective_status === '现行有效' || d.effective_status === '待发布').map((d) => d.id))
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    load()
  }, [universityId])

  const handleUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setUploading(true)
    try {
      for (let i = 0; i < files.length; i++) {
        const fd = new FormData()
        fd.append('university_id', String(universityId))
        fd.append('source_channel', user.role === 'dept_liaison' ? '院系报送' : '本地上传')
        fd.append('department', user.department || '校级')
        fd.append('file', files[i])
        await api.post('/api/documents/upload', fd)
      }
      onToast(`成功上传并解析 ${files.length} 份制度文件`)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setUploading(false)
    }
  }

  const updateDocField = async (docId: number, patch: Record<string, string>) => {
    try {
      await api.patch(`/api/documents/${docId}`, patch)
      onToast('制度元数据已更新')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const removeDoc = async (docId: number) => {
    if (!confirm('确认删除该制度文件及其解析条款？')) return
    try {
      await api.delete(`/api/documents/${docId}`)
      onToast('已删除文件')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const openDocDetail = async (docId: number) => {
    try {
      const res = await api.get(`/api/documents/${docId}`)
      setViewingDoc(res)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const searchClauses = async () => {
    try {
      const res = await api.get(`/api/documents/university/${universityId}/clauses?q=${encodeURIComponent(clauseQuery)}`)
      setClauseResults(res.clauses || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    if (tab === 'clauses') searchClauses()
  }, [tab, universityId])

  const createCompilation = async () => {
    if (!selectedIds.length) {
      onToast('请至少勾选 1 份有效制度文件入编', true)
      return
    }
    try {
      await api.post('/api/documents/compilations', {
        university_id: universityId,
        version_label: verLabel.trim() || 'V1.0',
        document_ids: selectedIds,
        revision_note: revNote.trim(),
      })
      onToast('已生成本校制度汇编并可导出 Word / 报送教育部')
      setRevNote('')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const submitToMoe = async (compId: number) => {
    try {
      await api.post(`/api/documents/compilations/${compId}/submit`)
      onToast('已正式报送至教育部端审核队列')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">制度汇编</h2>
          <p className="text-xs text-slate-500 mt-0.5">上传制度文件、检索条款、编印汇编并报送教育部</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs">
            <button
              onClick={() => setTab('manage')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer ${tab === 'manage' ? 'bg-blue-600 text-white' : 'text-slate-600'}`}
            >
              制度清单与汇编
            </button>
            <button
              onClick={() => setTab('clauses')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer ${tab === 'clauses' ? 'bg-blue-600 text-white' : 'text-slate-600'}`}
            >
              结构化条款检索
            </button>
          </div>
          {!isReadOnly && (
            <label className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg cursor-pointer">
              <Upload className="w-4 h-4" /> {uploading ? '解析上传中...' : '批量上传 PDF/DOCX'}
              <input
                type="file"
                multiple
                accept=".pdf,.docx,.txt,.md"
                className="hidden"
                disabled={uploading}
                onChange={(e) => handleUpload(e.target.files)}
              />
            </label>
          )}
        </div>
      </div>

      {tab === 'manage' ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left: Document Repository */}
          <div className="xl:col-span-8 bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden flex flex-col max-h-[calc(100vh-140px)]">
            <div className="px-4 py-2.5 border-b border-slate-200 flex items-center justify-between shrink-0">
              <div className="font-bold text-xs text-slate-800">制度台账（共 {docs.length} 件 · 已选 {selectedIds.length} 件）</div>
              <button
                onClick={() => setSelectedIds(docs.filter((d) => d.effective_status !== '已废止').map((d) => d.id))}
                className="text-xs text-blue-600 hover:underline flex items-center gap-1 cursor-pointer"
              >
                <CheckSquare className="w-3.5 h-3.5" /> 仅选有效文件
              </button>
            </div>
            <div className="overflow-y-auto scroll-stable flex-1">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="py-2.5 px-3 w-8">选</th>
                    <th className="py-2.5 px-3">制度文件名称 / 文号</th>
                    <th className="py-2.5 px-3 w-28">效力状态</th>
                    <th className="py-2.5 px-3 w-28">汇编归类</th>
                    <th className="py-2.5 px-3 w-24">解析规模</th>
                    <th className="py-2.5 px-3 w-24">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {docs.map((d) => {
                    const checked = selectedIds.includes(d.id)
                    return (
                      <tr key={d.id} className="hover:bg-slate-50/70">
                        <td className="py-2.5 px-3">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={d.effective_status === '已废止'}
                            onChange={(e) =>
                              setSelectedIds((prev) =>
                                e.target.checked ? [...prev, d.id] : prev.filter((id) => id !== d.id),
                              )
                            }
                            className="accent-blue-600"
                          />
                        </td>
                        <td className="py-2.5 px-3">
                          <div className="font-semibold text-slate-800">{d.title}</div>
                          <div className="text-[11px] text-slate-400 mt-0.5">
                            {d.doc_no || '未识别文号'} · {d.issue_date || '未标注日期'} · {d.source_channel} ({d.file_type.toUpperCase()})
                            {d.replaced_by && <span className="text-rose-500 ml-1">({d.replaced_by})</span>}
                          </div>
                        </td>
                        <td className="py-2.5 px-3">
                          {isReadOnly ? (
                            <StatusPill label={d.effective_status} tone={EFF_TONES[d.effective_status] || 'slate'} />
                          ) : (
                            <select
                              value={d.effective_status}
                              onChange={(e) => updateDocField(d.id, { effective_status: e.target.value })}
                              className="rounded border border-slate-200 px-1.5 py-1 text-[11px] bg-white"
                            >
                              <option value="现行有效">现行有效</option>
                              <option value="待发布">待发布</option>
                              <option value="征求意见稿">征求意见稿</option>
                              <option value="已废止">已废止</option>
                            </select>
                          )}
                        </td>
                        <td className="py-2.5 px-3">
                          {isReadOnly ? (
                            <span className="text-slate-600">{d.category}</span>
                          ) : (
                            <select
                              value={d.category}
                              onChange={(e) => updateDocField(d.id, { category: e.target.value })}
                              className="rounded border border-slate-200 px-1.5 py-1 text-[11px] bg-white"
                            >
                              <option value="组织与规划">组织与规划</option>
                              <option value="查处程序">查处程序</option>
                              <option value="全过程管理">全过程管理</option>
                              <option value="教育与学风">教育与学风</option>
                              <option value="综合汇编">综合汇编</option>
                            </select>
                          )}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600">
                          <div>{d.clause_count} 条条款</div>
                          <div className="text-[11px] text-slate-400">{d.char_count} 字</div>
                        </td>
                        <td className="py-2.5 px-3">
                          <div className="flex items-center gap-1">
                            <button
                              onClick={() => openDocDetail(d.id)}
                              className="p-1 text-blue-600 hover:bg-blue-50 rounded cursor-pointer"
                              title="查看原文与解析条款"
                            >
                              <Eye className="w-4 h-4" />
                            </button>
                            {!isReadOnly && (
                              <button
                                onClick={() => removeDoc(d.id)}
                                className="p-1 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded cursor-pointer"
                                title="删除"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right: Compilation Builder & History */}
          <div className="xl:col-span-4 space-y-4">
            {!isReadOnly && user.role !== 'dept_liaison' && (
              <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
                <div className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
                  <BookOpen className="w-4 h-4 text-blue-600" /> 生成制度汇编
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">汇编版本号</label>
                  <input
                    value={verLabel}
                    onChange={(e) => setVerLabel(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">修订与编印说明</label>
                  <textarea
                    rows={3}
                    value={revNote}
                    onChange={(e) => setRevNote(e.target.value)}
                    placeholder="简述本次汇编新增、修订或废止替代情况..."
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <button
                  onClick={createCompilation}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold py-2 rounded-lg cursor-pointer"
                >
                  <Plus className="w-4 h-4" /> 生成制度汇编（已选 {selectedIds.length} 件）
                </button>
              </div>
            )}

            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="font-bold text-sm text-slate-800 mb-3">汇编版本与报送记录（{compilations.length}）</div>
              {compilations.length === 0 ? (
                <div className="text-xs text-slate-400 py-6 text-center">尚未生成制度汇编，请在上方勾选有效制度后一键生成。</div>
              ) : (
                <div className="space-y-2.5">
                  {compilations.map((c) => (
                    <div key={c.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 text-xs space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-800">{c.version_label}</span>
                        <StatusPill
                          label={c.moe_review_status || c.status}
                          tone={
                            c.moe_review_status === '审核通过'
                              ? 'green'
                              : c.moe_review_status === '退回补正'
                                ? 'red'
                                : c.moe_review_status === '待审核'
                                  ? 'amber'
                                  : 'blue'
                          }
                        />
                      </div>
                      <div className="text-slate-600">{c.title}</div>
                      <div className="text-[11px] text-slate-400">收录 {c.document_ids.length} 件 · 创建于 {c.created_at}</div>
                      {c.moe_review_comment && (
                        <div className="text-[11px] bg-white border border-amber-200 text-amber-900 rounded p-2">
                          <b>教育部审核意见（{c.moe_reviewed_by}）：</b>{c.moe_review_comment}
                        </div>
                      )}
                      <div className="flex items-center gap-2 pt-1">
                        <a
                          href={withToken(`/api/documents/compilations/${c.id}/export-docx`)}
                          className="inline-flex items-center gap-1 text-blue-600 hover:underline font-medium"
                        >
                          <Download className="w-3.5 h-3.5" /> 导出 Word
                        </a>
                        {!isReadOnly && user.role !== 'dept_liaison' && (!c.submitted_at || c.moe_review_status === '退回补正') && (
                          <button
                            onClick={() => submitToMoe(c.id)}
                            className="inline-flex items-center gap-1 text-emerald-700 hover:underline font-semibold ml-auto cursor-pointer"
                          >
                            <Send className="w-3.5 h-3.5" /> 报送教育部审核
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
          <div className="flex gap-2">
            <input
              value={clauseQuery}
              onChange={(e) => setClauseQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && searchClauses()}
              placeholder="输入关键词全文检索本校所有制度条款（如：回避、申诉、原始数据、AI、15个工作日、教代会）..."
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <button
              onClick={searchClauses}
              className="inline-flex items-center gap-1 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer"
            >
              <Search className="w-4 h-4" /> 检索条款
            </button>
          </div>
          <div className="text-xs text-slate-500">共匹配 {clauseResults.length} 条结构化条款</div>
          <div className="space-y-2 max-h-[60vh] overflow-y-auto">
            {clauseResults.map((cl) => (
              <div key={cl.id} className="p-3 rounded-lg border border-slate-200 bg-slate-50/50 text-xs">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="font-bold text-blue-800">
                    《{cl.doc_title}》 {cl.chapter} · {cl.clause_no}
                  </span>
                  <StatusPill label={cl.effective_status} tone={EFF_TONES[cl.effective_status] || 'slate'} />
                </div>
                <div className="text-slate-700 whitespace-pre-wrap leading-relaxed">{cl.content}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      <Modal
        open={!!viewingDoc}
        title={viewingDoc ? `《${viewingDoc.document.title}》条款与全文` : ''}
        onClose={() => setViewingDoc(null)}
        wide
      >
        {viewingDoc && (
          <div className="space-y-3 text-xs">
            <div className="flex flex-wrap gap-2 text-slate-500 pb-2 border-b border-slate-200">
              <span>文号：{viewingDoc.document.doc_no || '未标注'}</span>
              <span>· 施行日期：{viewingDoc.document.issue_date || '未标注'}</span>
              <span>· 效力：{viewingDoc.document.effective_status}</span>
              <span>· 共切分 {viewingDoc.clauses.length} 条条款 / {viewingDoc.document.char_count} 字</span>
            </div>
            <div className="space-y-2 max-h-[62vh] overflow-y-auto pr-1">
              {viewingDoc.clauses.map((c: any) => (
                <div key={c.id} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="font-bold text-blue-700 mb-1">
                    {c.chapter} · {c.clause_no}
                  </div>
                  <div className="text-slate-700 whitespace-pre-wrap leading-relaxed">{c.content}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
