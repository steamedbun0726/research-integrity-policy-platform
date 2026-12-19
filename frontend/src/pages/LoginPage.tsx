import React, { useEffect, useState } from 'react'
import { Lock, User, Shield, ArrowRight, ChevronDown, ChevronUp } from 'lucide-react'
import { api, setAuthToken } from '../api/client'
import { UserAccount } from '../types'

interface Props {
  onLoginSuccess: (user: UserAccount) => void
  onToast: (msg: string, err?: boolean) => void
}

export default function LoginPage({ onLoginSuccess, onToast }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [showQuick, setShowQuick] = useState(false)
  const [demoData, setDemoData] = useState<{ universities: any[]; users: any[]; initial_password_hint: string } | null>(null)
  const [selectedUniId, setSelectedUniId] = useState<number>(1)

  useEffect(() => {
    api
      .get('/api/auth/demo-accounts')
      .then((res) => {
        setDemoData(res)
        if (res.universities?.length) setSelectedUniId(res.universities[0].id)
      })
      .catch(() => {})
  }, [])

  const handleLogin = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    if (!username.trim() || !password) {
      return onToast('请输入用户名和密码', true)
    }
    setLoading(true)
    try {
      const res = await api.post('/api/auth/login', { username: username.trim(), password })
      setAuthToken(res.token)
      onToast(`欢迎登录：${res.user.display_name}`)
      onLoginSuccess(res.user)
    } catch (err: any) {
      onToast(err.message, true)
    } finally {
      setLoading(false)
    }
  }

  const quickFill = (uname: string) => {
    setUsername(uname)
    setPassword(demoData?.initial_password_hint || 'Kycx@2026')
  }

  const selectedUniUser = (demoData?.users || []).find(
    (u) => u.university_id === selectedUniId && u.role === 'uni_specialist',
  )

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-blue-950 to-slate-900 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl p-7">
        {/* Clean Minimal Header */}
        <div className="text-center mb-6">
          <div className="w-12 h-12 rounded-2xl bg-blue-600 text-white flex items-center justify-center mx-auto shadow-md">
            <Shield className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-extrabold text-slate-900 mt-3.5 tracking-tight">
            科研诚信制度管理平台
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            高校科研诚信与学风建设工作助手（不评分 · 不排名）
          </p>
        </div>

        {/* Login Form */}
        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">账号</label>
            <div className="relative">
              <User className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入高校或教育部账号"
                className="w-full rounded-xl border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">密码</label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="请输入登录密码"
                className="w-full rounded-xl border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2.5 rounded-xl transition cursor-pointer disabled:opacity-50"
          >
            {loading ? '登录中...' : '登录'} <ArrowRight className="w-4 h-4" />
          </button>
        </form>

        {/* Minimal Collapsible Test Account Helper */}
        {demoData && (
          <div className="mt-5 pt-4 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowQuick(!showQuick)}
              className="w-full flex items-center justify-center gap-1 text-xs text-slate-400 hover:text-blue-600 cursor-pointer"
            >
              <span>测试账号快捷填入</span>
              {showQuick ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>

            {showQuick && (
              <div className="mt-3 p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5 text-xs">
                <div className="flex items-center gap-2">
                  <select
                    value={selectedUniId}
                    onChange={(e) => setSelectedUniId(Number(e.target.value))}
                    className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  >
                    {demoData.universities.map((u) => (
                      <option key={u.id} value={u.id}>{u.name}</option>
                    ))}
                  </select>
                  {selectedUniUser && (
                    <button
                      type="button"
                      onClick={() => quickFill(selectedUniUser.username)}
                      className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold shrink-0 cursor-pointer"
                    >
                      填入高校端
                    </button>
                  )}
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => quickFill('moe_officer')}
                    className="flex-1 py-1.5 rounded-lg border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 font-semibold cursor-pointer"
                  >
                    填入教育部端 (moe_officer)
                  </button>
                  <button
                    type="button"
                    onClick={() => quickFill('sys_admin')}
                    className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-slate-600 font-medium cursor-pointer"
                  >
                    系统管理员
                  </button>
                </div>

                <div className="text-[11px] text-slate-400 text-center">
                  默认初始密码：{demoData.initial_password_hint}（登录后可随时修改）
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
