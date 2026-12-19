import React, { useEffect, useState } from 'react'
import { CheckCircle2, Upload, FileDiff, Send, ChevronDown, ChevronUp } from 'lucide-react'
import { api } from '../../api/client'
import { FixItem, UserAccount } from '../../types'
import { EmptyState, StatusPill, VerdictBadge } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  onNavigate: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function SelfFixPage({ universityId, user, onNavigate, onToast }: Props) {
  const [items, setItems] = useState<FixItem[]>([])
  const [selected, setSelected] = useState<FixItem | null>(null)
  const [draftVersion, setDraftVersion] = useState('V2026.2（修订草案）')
  const [editForm, setEditForm] = useState({
    suggested_clause: '',
    target_position: '',
    assigned_dept: '科研院',
    due_date: '',
  })
  const [uploadingEv, setUploadingEv] = useState(false)
  const [showDraftBox, setShowDraftBox] = useState(false)
  const isReadOnly = user.role === 'uni_leader'

  const load = async () => {
    try {
      const deptParam = user.role === 'dept_liaison' && user.department ? `?department=${encodeURIComponent(user.department)}` : ''
      const res = await api.get(`/api/uni/fixes/${universityId}${deptParam}`)
      const list: FixItem[] = res.items || []
      setItems(list)
      if (list.length > 0) {
        const cur = selected ? list.find((x) => x.id === selected.id) : null
        pick(cur || list[0])
      } else {
        setSelected(null)
      }
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const pick = (it: FixItem) => {
    setSelected(it)
    setEditForm({
      suggested_clause: it.suggested_clause || '',
      target_position: it.target_position || '',
      assigned_dept: it.assigned_dept || '科研院',
      due_date: it.due_date || '',
    })
  }

  useEffect(() => {
    load()
  }, [universityId, user.role])

  const updateFix = async (patch: Record<string, any>, msg: string) => {
    if (!selected) return
    try {
      await api.patch(`/api/uni/fixes/${selected.id}`, patch)
      onToast(msg)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const uploadEvidence = async (file: File | undefined) => {
    if (!selected || !file) return
    setUploadingEv(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('note', `${selected.checkpoint_code} 运行佐证材料`)
      await api.post(`/api/uni/fixes/${selected.id}/evidence`, fd)
      onToast('运行佐证材料已上传并归档留痕')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setUploadingEv(false)
    }
  }

  const adoptedDraftItems = items.filter((x) => x.status === '已采纳入草案' || x.status === '已完成')

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-slate-900">自我修复</h2>
        <p className="text-xs text-slate-500 mt-0.5">对照修订条款、派发整改任务及上传运行佐证</p>
      </div>

      {items.length === 0 ? (
        <EmptyState
          title="当前暂无待修复问题项"
          description="请先完成多模型检测与报告审核，在「检测报告审核」中点击“问题转入自我修复”即可自动导入全部未落实、部分落实与待验证检查点。"
          action={
            <button onClick={() => onNavigate('audit')} className="bg-blue-600 text-white text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer">
              前往检测报告审核
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-4 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden max-h-[620px] flex flex-col">
            <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 text-xs font-bold text-slate-700">
              待修复问题清单（共 {items.length} 项）
            </div>
            <div className="divide-y divide-slate-100 overflow-y-auto flex-1">
              {items.map((it) => (
                <div
                  key={it.id}
                  onClick={() => pick(it)}
                  className={`p-3 cursor-pointer text-xs ${
                    selected?.id === it.id ? 'bg-blue-50 border-l-4 border-l-blue-600' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-bold text-blue-800">{it.checkpoint_code}</span>
                    <div className="flex items-center gap-1">
                      <VerdictBadge verdict={it.verdict} />
                      <StatusPill
                        label={it.status}
                        tone={it.status === '已完成' || it.status === '已补证' ? 'green' : it.status === '已采纳入草案' ? 'blue' : 'amber'}
                      />
                    </div>
                  </div>
                  <div className="font-medium text-slate-800 mt-1 line-clamp-2">{it.checkpoint_name}</div>
                  <div className="text-[11px] text-slate-400 mt-1">责任：{it.assigned_dept} {it.due_date ? `· 时限 ${it.due_date}` : ''}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="xl:col-span-8 space-y-4">
            {selected && (
              <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                  <div className="font-bold text-sm text-slate-900 flex items-center gap-2">
                    <FileDiff className="w-4 h-4 text-blue-600" />
                    {selected.checkpoint_code} · {selected.checkpoint_name}
                  </div>
                  <VerdictBadge verdict={selected.verdict} />
                </div>

                <div className="bg-slate-50 rounded-lg p-3 border border-slate-200 space-y-1.5">
                  <div><b>问题剖析：</b>{selected.issue_analysis || '—'}</div>
                  <div><b>上位政策依据：</b>{selected.policy_basis || '—'}</div>
                </div>

                {/* Diff Comparison View */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="rounded-lg border border-rose-200 bg-rose-50/40 p-3">
                    <div className="font-bold text-rose-800 mb-1">原制度条款对照（缺口/原表述）</div>
                    <div className="text-slate-700 leading-relaxed whitespace-pre-wrap">{selected.original_clause}</div>
                  </div>
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3">
                    <div className="font-bold text-emerald-800 mb-1">建议修订条款（可编辑后直接采用）</div>
                    <textarea
                      rows={4}
                      disabled={isReadOnly}
                      value={editForm.suggested_clause}
                      onChange={(e) => setEditForm({ ...editForm, suggested_clause: e.target.value })}
                      className="w-full rounded border border-emerald-300 bg-white p-2 text-xs text-slate-800"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div>
                    <label className="block font-semibold text-slate-600 mb-1">拟插入/修订位置</label>
                    <input
                      disabled={isReadOnly}
                      value={editForm.target_position}
                      onChange={(e) => setEditForm({ ...editForm, target_position: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-600 mb-1">责任部门/院系</label>
                    <input
                      disabled={isReadOnly}
                      value={editForm.assigned_dept}
                      onChange={(e) => setEditForm({ ...editForm, assigned_dept: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-600 mb-1">整改时限</label>
                    <input
                      type="date"
                      disabled={isReadOnly}
                      value={editForm.due_date}
                      onChange={(e) => setEditForm({ ...editForm, due_date: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                    />
                  </div>
                </div>

                {!isReadOnly && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                    <button
                      onClick={() =>
                        updateFix(
                          { ...editForm, status: '已采纳入草案', draft_version: draftVersion },
                          `已采纳并并入 ${draftVersion}`,
                        )
                      }
                      className="inline-flex items-center gap-1 bg-blue-600 hover:bg-blue-700 text-white font-semibold px-3.5 py-1.5 rounded-lg cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> 采用并并入修订草案
                    </button>
                    <button
                      onClick={() => updateFix({ ...editForm, status: '整改中' }, '已派发整改任务至责任部门')}
                      className="inline-flex items-center gap-1 bg-amber-500 hover:bg-amber-600 text-white font-semibold px-3.5 py-1.5 rounded-lg cursor-pointer"
                    >
                      <Send className="w-3.5 h-3.5" /> 派发整改任务
                    </button>
                    <button
                      onClick={() => updateFix({ ...editForm, status: '已完成' }, '已标记该问题整改完成')}
                      className="inline-flex items-center gap-1 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold px-3.5 py-1.5 rounded-lg cursor-pointer"
                    >
                      标记整改完成
                    </button>

                    <label className="inline-flex items-center gap-1 border border-slate-300 hover:bg-slate-50 text-slate-700 font-medium px-3 py-1.5 rounded-lg ml-auto cursor-pointer">
                      <Upload className="w-3.5 h-3.5" /> {uploadingEv ? '上传中...' : '上传运行佐证（截图/台账）'}
                      <input type="file" className="hidden" onChange={(e) => uploadEvidence(e.target.files?.[0])} />
                    </label>
                  </div>
                )}

                {selected.evidence_files?.length > 0 && (
                  <div className="pt-2 border-t border-slate-100">
                    <div className="font-semibold text-slate-700 mb-1">已归档运行佐证材料（{selected.evidence_files.length}）</div>
                    <div className="flex flex-wrap gap-2">
                      {selected.evidence_files.map((ef, idx) => (
                        <span key={idx} className="px-2.5 py-1 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px]">
                          📎 {ef.filename} ({ef.uploaded_at})
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Collapsible Aggregated Revision Draft Summary */}
            <div className="bg-white rounded-xl border border-slate-200 px-4 py-3 shadow-xs text-xs">
              <button
                type="button"
                onClick={() => setShowDraftBox(!showDraftBox)}
                className="w-full flex items-center justify-between font-bold text-slate-800 cursor-pointer"
              >
                <span>修订草案汇总（已采用 {adoptedDraftItems.length} 条）</span>
                {showDraftBox ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
              </button>
              {showDraftBox && (
                <div className="mt-3 space-y-2">
                  <input
                    value={draftVersion}
                    onChange={(e) => setDraftVersion(e.target.value)}
                    className="rounded border border-slate-200 px-2 py-1 text-xs w-48"
                  />
                  {adoptedDraftItems.length === 0 ? (
                    <div className="text-slate-400">暂无已采纳条款。</div>
                  ) : (
                    <div className="space-y-1.5">
                      {adoptedDraftItems.map((it) => (
                        <div key={it.id} className="p-2.5 rounded-lg bg-blue-50/50 border border-blue-100">
                          <b>[{it.checkpoint_code}] {it.checkpoint_name}</b>
                          <div className="text-slate-700 mt-1">{it.suggested_clause}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
