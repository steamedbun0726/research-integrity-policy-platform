import React, { useEffect, useState } from 'react'
import { Plus, Trash2, ArrowRight, CheckSquare, LayoutGrid } from 'lucide-react'
import { api } from '../../api/client'
import { TaskItem, UserAccount } from '../../types'
import { EChartBox, Modal, StatusPill } from '../../components/Common'

interface Props {
  universityId: number
  user: UserAccount
  initialMode?: 'list' | 'kanban'
  onToast: (msg: string, err?: boolean) => void
}

const COLUMNS = ['未启动', '进行中', '已完成', '已归档']

export default function ChecklistPushPage({ universityId, user, initialMode = 'list', onToast }: Props) {
  const [mode, setMode] = useState<'list' | 'kanban'>(initialMode)
  const [tasks, setTasks] = useState<TaskItem[]>([])
  const [catFilter, setCatFilter] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState({
    title: '',
    category: '年度重点任务',
    assigned_dept: '科研院',
    due_date: '',
    priority: '中',
    notes: '',
  })
  const isReadOnly = user.role === 'uni_leader'

  useEffect(() => {
    setMode(initialMode)
  }, [initialMode])

  const load = async () => {
    try {
      const qs = new URLSearchParams()
      if (catFilter) qs.set('category', catFilter)
      if (user.role === 'dept_liaison' && user.department) qs.set('assigned_dept', user.department)
      const res = await api.get(`/api/uni/tasks/${universityId}?${qs.toString()}`)
      setTasks(res.tasks || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    load()
  }, [universityId, catFilter, user.role])

  const createTask = async () => {
    if (!form.title.trim()) return onToast('请输入任务标题', true)
    try {
      await api.post('/api/uni/tasks', { university_id: universityId, ...form })
      setModalOpen(false)
      setForm({ title: '', category: '年度重点任务', assigned_dept: '科研院', due_date: '', priority: '中', notes: '' })
      onToast('任务已入单')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const moveStatus = async (task: TaskItem, nextStatus: string) => {
    if (isReadOnly) return
    try {
      await api.patch(`/api/uni/tasks/${task.id}`, { status: nextStatus })
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const delTask = async (id: number) => {
    try {
      await api.delete(`/api/uni/tasks/${id}`)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const cats = ['检测问题转化', '年度重点任务', '日常事务', '教育部专项']
  const chartOpt = {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 95, right: 20, top: 32, bottom: 24 },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', data: cats, axisLabel: { fontSize: 11 } },
    series: [
      { name: '已完成/归档', type: 'bar', stack: 's', data: cats.map((c) => tasks.filter((t) => t.category === c && (t.status === '已完成' || t.status === '已归档')).length), itemStyle: { color: '#10b981' } },
      { name: '进行中', type: 'bar', stack: 's', data: cats.map((c) => tasks.filter((t) => t.category === c && t.status === '进行中').length), itemStyle: { color: '#f59e0b' } },
      { name: '未启动', type: 'bar', stack: 's', data: cats.map((c) => tasks.filter((t) => t.category === c && t.status === '未启动').length), itemStyle: { color: '#94a3b8' } },
    ],
  }

  const today = new Date().toISOString().slice(0, 10)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-bold text-slate-900">{mode === 'list' ? '工作清单' : '工作推进'}</h2>
          <p className="text-xs text-slate-500 mt-0.5">任务勾选销项与四列看板推进</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs">
            <button
              onClick={() => setMode('list')}
              className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-md font-medium cursor-pointer ${mode === 'list' ? 'bg-blue-600 text-white' : 'text-slate-600'}`}
            >
              <CheckSquare className="w-3.5 h-3.5" /> 清单模式
            </button>
            <button
              onClick={() => setMode('kanban')}
              className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-md font-medium cursor-pointer ${mode === 'kanban' ? 'bg-blue-600 text-white' : 'text-slate-600'}`}
            >
              <LayoutGrid className="w-3.5 h-3.5" /> 四列看板
            </button>
          </div>
          {!isReadOnly && (
            <button
              onClick={() => setModalOpen(true)}
              className="inline-flex items-center gap-1 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg cursor-pointer"
            >
              <Plus className="w-4 h-4" /> 新增任务
            </button>
          )}
        </div>
      </div>

      {mode === 'list' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-800">本周期任务清单（共 {tasks.length} 项）</div>
              <select
                value={catFilter}
                onChange={(e) => setCatFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs bg-white"
              >
                <option value="">全部分类</option>
                {cats.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div className="divide-y divide-slate-100">
              {tasks.map((t) => {
                const done = t.status === '已完成' || t.status === '已归档'
                const overdue = !done && t.due_date && t.due_date < today
                return (
                  <div key={t.id} className="py-2.5 flex items-start gap-2.5 text-xs">
                    <input
                      type="checkbox"
                      checked={done}
                      disabled={isReadOnly}
                      onChange={(e) => moveStatus(t, e.target.checked ? '已完成' : '进行中')}
                      className="mt-0.5 accent-blue-600"
                    />
                    <div className="flex-1">
                      <div className={`font-medium ${done ? 'line-through text-slate-400' : 'text-slate-800'}`}>{t.title}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5 flex flex-wrap items-center gap-2">
                        <span>{t.category}</span>
                        <span>· 责任：{t.assigned_dept}</span>
                        {t.due_date && <span className={overdue ? 'text-rose-600 font-bold' : ''}>· 时限 {t.due_date}{overdue ? '（已逾期）' : ''}</span>}
                      </div>
                    </div>
                    <StatusPill label={t.status} tone={done ? 'green' : t.status === '进行中' ? 'amber' : 'slate'} />
                    {!isReadOnly && (
                      <button onClick={() => delTask(t.id)} className="text-slate-300 hover:text-rose-600 cursor-pointer">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                )
              })}
              {tasks.length === 0 && <div className="py-10 text-center text-xs text-slate-400">暂无任务记录，可点击右上角“新增任务”或由检测问题一键转化。</div>}
            </div>
          </div>

          <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="font-bold text-sm text-slate-800 mb-2">分类完成统计（实时）</div>
            <EChartBox option={chartOpt} height={280} />
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3.5">
          {COLUMNS.map((col, colIdx) => {
            const colTasks = tasks.filter((t) => t.status === col)
            return (
              <div key={col} className="bg-slate-100/80 rounded-xl p-3 border border-slate-200 min-h-[380px] flex flex-col">
                <div className="flex items-center justify-between mb-2.5 px-1">
                  <span className="font-bold text-xs text-slate-800">{col}</span>
                  <StatusPill label={`${colTasks.length}`} tone={col === '已完成' ? 'green' : col === '进行中' ? 'amber' : col === '已归档' ? 'blue' : 'slate'} />
                </div>
                <div className="space-y-2 flex-1">
                  {colTasks.map((t) => {
                    const overdue = col !== '已完成' && col !== '已归档' && t.due_date && t.due_date < today
                    return (
                      <div key={t.id} className="bg-white rounded-lg border border-slate-200 p-3 shadow-xs text-xs space-y-1.5">
                        <div className="font-semibold text-slate-800">{t.title}</div>
                        <div className="text-[11px] text-slate-500 flex flex-wrap gap-1.5">
                          <span>{t.assigned_dept}</span>
                          {t.due_date && <span className={overdue ? 'text-rose-600 font-bold' : ''}>{t.due_date}{overdue ? ' 逾期' : ''}</span>}
                        </div>
                        {!isReadOnly && colIdx < COLUMNS.length - 1 && (
                          <button
                            onClick={() => moveStatus(t, COLUMNS[colIdx + 1])}
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline pt-1 cursor-pointer"
                          >
                            推进至「{COLUMNS[colIdx + 1]}」 <ArrowRight className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      )}

      <Modal
        open={modalOpen}
        title="新增工作清单任务"
        onClose={() => setModalOpen(false)}
        footer={
          <>
            <button onClick={() => setModalOpen(false)} className="px-3.5 py-1.5 text-xs rounded-lg border border-slate-300 cursor-pointer">取消</button>
            <button onClick={createTask} className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-blue-600 text-white cursor-pointer">保存</button>
          </>
        }
      >
        <div className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold text-slate-600 mb-1">任务标题 *</label>
            <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="block font-semibold text-slate-600 mb-1">任务类别</label>
              <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2 bg-white">
                {cats.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">责任部门</label>
              <input value={form.assigned_dept} onChange={(e) => setForm({ ...form, assigned_dept: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">时限</label>
              <input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2" />
            </div>
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">备注说明</label>
            <textarea rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
        </div>
      </Modal>
    </div>
  )
}
