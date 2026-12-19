import React, { useEffect, useState } from 'react'
import { UserPlus, KeyRound, Power, Search } from 'lucide-react'
import { api } from '../../api/client'
import { ROLE_LABELS, University, UserAccount, UserRole } from '../../types'
import { StatusPill } from '../../components/Common'

interface Props {
  currentUser: UserAccount
  universities?: University[]
  onToast: (msg: string, err?: boolean) => void
}

export default function AccountManagePage({ currentUser, universities = [], onToast }: Props) {
  const isMoe = currentUser.role === 'moe_officer' || currentUser.role === 'sys_admin'
  const [users, setUsers] = useState<any[]>([])
  const [q, setQ] = useState('')
  const [form, setForm] = useState({
    username: '',
    display_name: '',
    role: isMoe ? 'uni_specialist' : 'dept_liaison',
    university_id: isMoe ? (universities[0]?.id || '') : (currentUser.university_id || ''),
    department: '',
    email: '',
    password: '',
  })

  const load = async () => {
    try {
      const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''
      const res = await api.get(`/api/auth/users${qs}`)
      setUsers(res.users || [])
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const createUser = async () => {
    if (!form.username.trim() || !form.display_name.trim()) {
      return onToast('请填写登录账号和显示姓名', true)
    }
    try {
      await api.post('/api/auth/users', {
        ...form,
        university_id: form.role === 'moe_officer' || form.role === 'sys_admin' ? null : Number(form.university_id || currentUser.university_id),
        password: form.password.trim() || 'Kycx@2026',
      })
      onToast(`已创建账号 ${form.username}（初始密码：${form.password.trim() || 'Kycx@2026'}）`)
      setForm({ ...form, username: '', display_name: '', department: '', email: '', password: '' })
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const toggleStatus = async (u: any) => {
    const next = u.status === '正常' ? '停用' : '正常'
    try {
      await api.patch(`/api/auth/users/${u.id}/status?status=${encodeURIComponent(next)}`)
      onToast(`账号 ${u.username} 已${next}`)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const resetPw = async (u: any) => {
    if (!confirm(`确认将账号 ${u.username} 的密码重置为 Kycx@2026 ？`)) return
    try {
      await api.post(`/api/auth/users/${u.id}/reset-password`)
      onToast(`账号 ${u.username} 密码已重置为 Kycx@2026，原登录会话已失效`)
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-bold text-slate-900">{isMoe ? '全平台账号与角色权限管理' : '本校账号与角色管理'}</h2>
        <p className="text-xs text-slate-500 mt-0.5">
          {isMoe
            ? '可为任意接入高校或教育部创建账号、启停状态或重置密码，严格执行租户与角色 RBAC 隔离。'
            : '高校诚信专员可自主维护本校院系联络员与分管校领导账号，无需联系教育部。'}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
          <div className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
            <UserPlus className="w-4 h-4 text-blue-600" /> 新增账号
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">登录用户名 *</label>
            <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="如 seu_cs_liaison" className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">姓名/显示名称 *</label>
            <input value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} placeholder="如 计算机学院·王老师" className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">角色权限</label>
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
              <option value="uni_specialist">高校诚信专员（本校全权限）</option>
              <option value="dept_liaison">院系联络员（本院系上传与任务）</option>
              <option value="uni_leader">分管校领导（只读 + 在线批示）</option>
              {isMoe && <option value="moe_officer">教育部监管干部</option>}
              {isMoe && <option value="sys_admin">系统管理员</option>}
            </select>
          </div>
          {isMoe && form.role !== 'moe_officer' && form.role !== 'sys_admin' && (
            <div>
              <label className="block font-semibold text-slate-600 mb-1">所属高校</label>
              <select value={form.university_id} onChange={(e) => setForm({ ...form, university_id: Number(e.target.value) })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white">
                {universities.map((u) => (
                  <option key={u.id} value={u.id}>{u.name}</option>
                ))}
              </select>
            </div>
          )}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-semibold text-slate-600 mb-1">部门/院系</label>
              <input value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">初始密码（留空默认 Kycx@2026）</label>
              <input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5" />
            </div>
          </div>
          <button onClick={createUser} className="w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2 rounded-lg cursor-pointer">
            创建账号
          </button>
        </div>

        <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="font-bold text-sm text-slate-800">账号列表（共 {users.length} 个）</div>
            <div className="flex gap-1.5">
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && load()} placeholder="搜索账号/姓名/部门..." className="rounded-lg border border-slate-300 px-2.5 py-1 w-48" />
              <button onClick={load} className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 cursor-pointer"><Search className="w-3.5 h-3.5" /></button>
            </div>
          </div>
          <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
            <table className="w-full text-left">
              <thead className="bg-slate-50 text-slate-500 border-b border-slate-200 sticky top-0">
                <tr>
                  <th className="py-2 px-3">用户名 / 姓名</th>
                  <th className="py-2 px-3">所属单位</th>
                  <th className="py-2 px-3">角色</th>
                  <th className="py-2 px-3">状态</th>
                  <th className="py-2 px-3">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-3">
                      <div className="font-bold text-slate-800">{u.username}</div>
                      <div className="text-[11px] text-slate-500">{u.display_name} · {u.department || '—'}</div>
                    </td>
                    <td className="py-2.5 px-3 text-slate-600">{u.university_name || '教育部端'}</td>
                    <td className="py-2.5 px-3"><StatusPill label={ROLE_LABELS[u.role as UserRole] || u.role} tone="blue" /></td>
                    <td className="py-2.5 px-3"><StatusPill label={u.status} tone={u.status === '正常' ? 'green' : 'red'} /></td>
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-2">
                        <button onClick={() => resetPw(u)} className="text-blue-600 hover:underline inline-flex items-center gap-0.5 cursor-pointer" title="重置密码">
                          <KeyRound className="w-3.5 h-3.5" /> 重置密码
                        </button>
                        {u.id !== currentUser.id && (
                          <button onClick={() => toggleStatus(u)} className="text-slate-500 hover:text-rose-600 inline-flex items-center gap-0.5 cursor-pointer">
                            <Power className="w-3.5 h-3.5" /> {u.status === '正常' ? '停用' : '启用'}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
