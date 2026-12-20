import React, { useEffect, useState } from 'react'
import { ClipboardList, FileSpreadsheet, FileText, ChevronDown, ChevronRight, ArrowRight, CheckCircle2 } from 'lucide-react'
import { api, withToken } from '../../api/client'
import { PolicyDocument, UserAccount } from '../../types'
import { StatusPill } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  onNavigate: (page: string) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function PolicyChecklistPage({ universityId, user, onNavigate, onToast }: Props) {
  const [data, setData] = useState<any>(null)
  const [docs, setDocs] = useState<PolicyDocument[]>([])
  const [includeProcedural, setIncludeProcedural] = useState(false)
  const [openDims, setOpenDims] = useState<Record<string, boolean>>({ A: true })
  const [domainFilter, setDomainFilter] = useState('')
  const [impFilter, setImpFilter] = useState('')
  const [savingCode, setSavingCode] = useState<string | null>(null)

  const isReadOnly = user.role === 'uni_leader'

  const loadData = async () => {
    try {
      const [chkRes, dRes] = await Promise.all([
        api.get(`/api/indicators/checklist?university_id=${universityId}&include_procedural=${includeProcedural}`),
        api.get(`/api/documents?university_id=${universityId}`),
      ])
      setData(chkRes)
      setDocs(dRes.documents || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    loadData()
  }, [universityId, includeProcedural])

  const updateMapping = async (indicatorCode: string, status: string, documentIds: number[], note: string) => {
    setSavingCode(indicatorCode)
    try {
      await api.put(`/api/indicators/checklist-mappings/${indicatorCode}`, {
        university_id: universityId,
        status,
        document_ids: documentIds,
        note,
      })
      onToast(`${indicatorCode} 收集状态已更新为「${status}」`)
      loadData()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setSavingCode(null)
    }
  }

  const totalInd = data?.total_indicators || 0
  const collectedInd = data?.collected_indicators || 0
  const pct = totalInd > 0 ? Math.round((collectedInd / totalInd) * 100) : 0

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
            <ClipboardList className="w-5 h-5 text-blue-600" />
            制度要点收集清单
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            先按清单向校内各部门收集散落在不同文件中的现行制度，再上传「制度汇编」并生成修订前查漏补缺参考建议
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={withToken(`/api/indicators/checklist/export?format=xlsx&include_procedural=${includeProcedural}`)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-700 text-xs font-semibold hover:bg-emerald-100"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> 导出 Excel 清单
          </a>
          <a
            href={withToken(`/api/indicators/checklist/export?format=docx&include_procedural=${includeProcedural}`)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-blue-200 bg-blue-50 text-blue-700 text-xs font-semibold hover:bg-blue-100"
          >
            <FileText className="w-3.5 h-3.5" /> 导出 Word 清单
          </a>
          <button
            onClick={() => onNavigate('selfcheck')}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 cursor-pointer"
          >
            去查漏补缺 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Progress & Compact Filters */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div>
            <div className="text-xs text-slate-500">要点收集进度</div>
            <div className="text-base font-bold text-slate-900 mt-0.5">
              {collectedInd} / {totalInd} 项要点组 <span className="text-xs font-semibold text-blue-600 ml-1">({pct}%)</span>
            </div>
          </div>
          <div className="w-40 h-2 bg-slate-100 rounded-full overflow-hidden">
            <div className="h-full bg-blue-600 rounded-full transition-all" style={{ width: `${pct}%` }} />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={impFilter}
            onChange={(e) => setImpFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700"
          >
            <option value="">全部重要性</option>
            <option value="核心必备">核心必备</option>
            <option value="建议完善">建议完善</option>
            {includeProcedural && <option value="程序参考">程序参考</option>}
          </select>

          <select
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700"
          >
            <option value="">全部领域归属</option>
            <option value="科研诚信">科研诚信</option>
            <option value="学术不端">学术不端</option>
            <option value="交集与灰色地带">交集与灰色地带</option>
            <option value="通用基础">通用基础</option>
          </select>

          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-slate-600 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeProcedural}
              onChange={(e) => setIncludeProcedural(e.target.checked)}
              className="rounded border-slate-300"
            />
            显示程序性参考项
          </label>
        </div>
      </div>

      {/* Dimensions Accordion */}
      <div className="space-y-2.5">
        {(data?.dimensions || []).map((dim: any) => {
          const items = (dim.items || []).filter((it: any) => {
            if (impFilter && it.importance_level !== impFilter) return false
            if (domainFilter && !(it.boundary_domains || []).includes(domainFilter)) return false
            return true
          })
          if (items.length === 0) return null
          const isOpen = !!openDims[dim.dim_code]
          const dimDone = items.filter((x: any) => x.mapping?.status === '已收集' || x.mapping?.status === '不适用').length

          return (
            <div key={dim.dim_code} className="bg-white rounded-xl border border-slate-200 overflow-hidden">
              <button
                onClick={() => setOpenDims((prev) => ({ ...prev, [dim.dim_code]: !prev[dim.dim_code] }))}
                className="w-full px-4 py-3 flex items-center justify-between bg-slate-50/70 hover:bg-slate-50 cursor-pointer text-left"
              >
                <div className="flex items-center gap-2">
                  {isOpen ? <ChevronDown className="w-4 h-4 text-slate-400" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
                  <span className="text-sm font-bold text-slate-800">{dim.dim_name}</span>
                  <span className="text-xs text-slate-500">共 {items.length} 项要点组</span>
                </div>
                <div className="flex items-center gap-2">
                  <StatusPill
                    label={`已收集 ${dimDone}/${items.length}`}
                    tone={dimDone === items.length ? 'green' : dimDone > 0 ? 'blue' : 'slate'}
                  />
                </div>
              </button>

              {isOpen && (
                <div className="divide-y divide-slate-100">
                  {items.map((it: any) => {
                    const mp = it.mapping || { status: '待收集', document_ids: [], note: '' }
                    return (
                      <div key={it.indicator_code} className="px-4 py-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                        <div className="space-y-1 min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-bold text-blue-700">{it.indicator_code}</span>
                            <span className="text-sm font-semibold text-slate-800">{it.indicator_name}</span>
                            <StatusPill
                              label={it.importance_level}
                              tone={it.importance_level === '核心必备' ? 'red' : it.importance_level === '建议完善' ? 'amber' : 'slate'}
                            />
                            {(it.boundary_domains || []).slice(0, 2).map((d: string) => (
                              <StatusPill
                                key={d}
                                label={d}
                                tone={d === '交集与灰色地带' ? 'purple' : d === '学术不端' ? 'blue' : 'slate'}
                              />
                            ))}
                            {(it.severity_scopes || []).map((s: string) => (
                              <StatusPill key={s} label={s} tone={s === '严重失信' ? 'red' : 'amber'} />
                            ))}
                          </div>
                          <div className="text-xs text-slate-500">
                            包含要点：{it.checkpoints.map((c: any) => c.checkpoint_name).join('；')}
                          </div>
                          {it.policy_basis && (
                            <div className="text-[11px] text-slate-400">上位依据：{it.policy_basis}</div>
                          )}
                        </div>

                        {!isReadOnly && (
                          <div className="flex items-center gap-2 shrink-0">
                            <select
                              disabled={savingCode === it.indicator_code}
                              value={mp.status}
                              onChange={(e) => updateMapping(it.indicator_code, e.target.value, mp.document_ids || [], mp.note || '')}
                              className={`text-xs font-semibold px-2.5 py-1.5 rounded-lg border cursor-pointer ${
                                mp.status === '已收集'
                                  ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
                                  : mp.status === '不适用'
                                  ? 'bg-slate-100 border-slate-200 text-slate-600'
                                  : 'bg-white border-slate-200 text-slate-700'
                              }`}
                            >
                              <option value="待收集">待收集</option>
                              <option value="已收集">已收集</option>
                              <option value="不适用">不适用</option>
                            </select>

                            {docs.length > 0 && (
                              <select
                                disabled={savingCode === it.indicator_code}
                                value={(mp.document_ids || [])[0] || ''}
                                onChange={(e) => {
                                  const val = e.target.value ? [Number(e.target.value)] : []
                                  updateMapping(it.indicator_code, val.length ? '已收集' : mp.status, val, mp.note || '')
                                }}
                                className="text-xs px-2 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700 max-w-[180px]"
                              >
                                <option value="">关联本校文件...</option>
                                {docs.map((d) => (
                                  <option key={d.id} value={d.id}>
                                    {d.title}
                                  </option>
                                ))}
                              </select>
                            )}
                            {mp.status === '已收集' && <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
