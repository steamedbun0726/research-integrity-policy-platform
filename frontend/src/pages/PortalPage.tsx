import React, { useState } from 'react'
import { Building2, Shield, ArrowRight, CheckCircle2, FileText, Cpu, Scale, FileCheck2 } from 'lucide-react'
import { ROLE_LABELS, University, UserAccount, UserRole } from '../types'

interface Props {
  universities: University[]
  users: UserAccount[]
  onEnter: (user: UserAccount, university: University | null) => void
}

export default function PortalPage({ universities, users, onEnter }: Props) {
  const [selectedUniId, setSelectedUniId] = useState<number>(universities[0]?.id || 1)
  const [selectedUniRole, setSelectedUniRole] = useState<UserRole>('uni_specialist')
  const [selectedMoeRole, setSelectedMoeRole] = useState<UserRole>('moe_officer')

  const enterUni = () => {
    const uni = universities.find((u) => u.id === selectedUniId) || universities[0]
    const matched =
      users.find((u) => u.university_id === uni?.id && u.role === selectedUniRole) ||
      users.find((u) => u.role === selectedUniRole) || {
        id: 0,
        username: 'uni_user',
        display_name: `${uni?.short_name || '高校'}·${ROLE_LABELS[selectedUniRole]}`,
        role: selectedUniRole,
        university_id: uni?.id || null,
        university_name: uni?.name,
        department: '科研院诚信办',
        email: '',
        phone: '',
        status: '正常',
      }
    onEnter(matched, uni || null)
  }

  const enterMoe = () => {
    const matched =
      users.find((u) => u.role === selectedMoeRole) || {
        id: 0,
        username: selectedMoeRole,
        display_name: ROLE_LABELS[selectedMoeRole],
        role: selectedMoeRole,
        university_id: null,
        department: '科学技术与信息化司',
        email: '',
        phone: '',
        status: '正常',
      }
    onEnter(matched, null)
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-blue-950 to-indigo-950 text-white flex flex-col">
      <header className="max-w-6xl mx-auto w-full pt-12 pb-6 px-6 text-center">
        <div className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-blue-500/20 border border-blue-400/30 text-blue-200 text-xs font-medium mb-4">
          <CheckCircle2 className="w-3.5 h-3.5" />
          V2.0 去评分化真实全栈系统 · V6.1 指标体系（166 项检查点）
        </div>
        <h1 className="text-3xl md:text-4xl font-extrabold tracking-tight">
          高校科研诚信与学风建设制度管理平台
        </h1>
        <p className="text-blue-200/90 mt-3 text-sm md:text-base max-w-3xl mx-auto leading-relaxed">
          不评分、不排名 · 面向高校的制度建设智能工作助手，面向教育部的服务式监管工作台
        </p>

        {/* 3-stage multi-LLM pipeline highlight */}
        <div className="mt-6 grid grid-cols-1 md:grid-cols-4 gap-3 text-left max-w-5xl mx-auto">
          {[
            { icon: FileText, t: '真实制度底座', d: `已导入 ${universities.length} 所高校真实制度文件并切分条款，支持持续上传` },
            { icon: Cpu, t: '多模型同规则初检', d: '自配多个大模型 Key（M1/M2/M3）并发逐项核验并引原文' },
            { icon: Scale, t: '仲裁汇总与分歧留痕', d: '仲裁模型汇总结论，记录分歧项与决策依据供人工复核' },
            { icon: FileCheck2, t: '报告成稿双格式导出', d: '报告生成模型撰写深度分析，一键导出 Word 与 PDF' },
          ].map((item, i) => (
            <div key={i} className="bg-white/8 border border-white/15 rounded-xl p-3.5 backdrop-blur-sm">
              <div className="flex items-center gap-2 text-blue-300 font-semibold text-xs">
                <item.icon className="w-4 h-4" />
                {item.t}
              </div>
              <div className="text-xs text-slate-300 mt-1.5 leading-relaxed">{item.d}</div>
            </div>
          ))}
        </div>
      </header>

      <main className="max-w-5xl mx-auto w-full px-6 py-6 grid grid-cols-1 md:grid-cols-2 gap-6 flex-1 items-start">
        {/* University Portal Card */}
        <div className="bg-white text-slate-800 rounded-2xl shadow-2xl overflow-hidden border border-slate-200">
          <div className="h-1.5 bg-gradient-to-r from-blue-600 to-cyan-500" />
          <div className="p-6">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-slate-900">高校端 · 科研诚信工作助手</h2>
                <p className="text-xs text-slate-500">租户隔离 · 数据归本校所有 · 不自动对外报送</p>
              </div>
            </div>

            <div className="mt-5 space-y-3.5">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">选择接入高校（真实文件库）</label>
                <select
                  value={selectedUniId}
                  onChange={(e) => setSelectedUniId(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-slate-50 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {universities.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}（{u.region} · 已入库 {u.doc_count ?? 0} 份制度文件）
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">选择登录角色（权限差异化）</label>
                <div className="grid grid-cols-1 gap-2">
                  {(
                    [
                      ['uni_specialist', '高校诚信专员', '制度汇编、多模型自检、报告审核定稿、修复派单、报送全权限'],
                      ['dept_liaison', '院系联络员', '二级单位制度上传报送、查看与反馈本院系整改任务'],
                      ['uni_leader', '分管校领导', '全局只读查阅工作台与推进情况 + 在线批示留痕'],
                    ] as [UserRole, string, string][]
                  ).map(([r, label, desc]) => (
                    <label
                      key={r}
                      onClick={() => setSelectedUniRole(r)}
                      className={`flex items-start gap-2.5 p-2.5 rounded-lg border cursor-pointer transition-all ${
                        selectedUniRole === r
                          ? 'border-blue-500 bg-blue-50/70'
                          : 'border-slate-200 hover:border-slate-300'
                      }`}
                    >
                      <input
                        type="radio"
                        checked={selectedUniRole === r}
                        onChange={() => setSelectedUniRole(r)}
                        className="mt-1 accent-blue-600"
                      />
                      <div>
                        <div className="text-xs font-bold text-slate-800">{label}</div>
                        <div className="text-[11px] text-slate-500 mt-0.5">{desc}</div>
                      </div>
                    </label>
                  ))}
                </div>
              </div>
            </div>

            <button
              onClick={enterUni}
              className="mt-5 w-full flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2.5 rounded-xl transition-colors cursor-pointer"
            >
              进入高校端工作台 <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* MOE Portal Card */}
        <div className="bg-white text-slate-800 rounded-2xl shadow-2xl overflow-hidden border border-slate-200">
          <div className="h-1.5 bg-gradient-to-r from-rose-600 to-amber-500" />
          <div className="p-6">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-rose-50 text-rose-600 flex items-center justify-center">
                <Shield className="w-6 h-6" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-slate-900">教育部端 · 服务式监管工作台</h2>
                <p className="text-xs text-slate-500">仅见主动报送汇编与匿名聚合数据 · 不评分不排名</p>
              </div>
            </div>

            <div className="mt-5 space-y-3.5">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">选择登录角色</label>
                <div className="grid grid-cols-1 gap-2">
                  {(
                    [
                      ['moe_officer', '教育部监管干部', '制度汇编审核（支持多模型辅助复核）、匿名监测、服务式督办、政策与案例发布'],
                      ['sys_admin', '系统管理员', '接入高校台账与账号开通、指标体系 Excel 版本升级管理、全局大模型配置'],
                    ] as [UserRole, string, string][]
                  ).map(([r, label, desc]) => (
                    <label
                      key={r}
                      onClick={() => setSelectedMoeRole(r)}
                      className={`flex items-start gap-2.5 p-2.5 rounded-lg border cursor-pointer transition-all ${
                        selectedMoeRole === r
                          ? 'border-rose-500 bg-rose-50/70'
                          : 'border-slate-200 hover:border-slate-300'
                      }`}
                    >
                      <input
                        type="radio"
                        checked={selectedMoeRole === r}
                        onChange={() => setSelectedMoeRole(r)}
                        className="mt-1 accent-rose-600"
                      />
                      <div>
                        <div className="text-xs font-bold text-slate-800">{label}</div>
                        <div className="text-[11px] text-slate-500 mt-0.5">{desc}</div>
                      </div>
                    </label>
                  ))}
                </div>
              </div>

              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs text-slate-600 leading-relaxed">
                <b>核心业务闭环：</b>教育部下发 V6.1 指标与政策包 → 高校汇编与多模型自检 → 仲裁汇总与人工复核定稿 → 导出 Word/PDF 报告与自我修复 → 报送汇编审核 → 教育部匿名聚合精准推送政策解读与案例。
              </div>
            </div>

            <button
              onClick={enterMoe}
              className="mt-5 w-full flex items-center justify-center gap-2 bg-rose-600 hover:bg-rose-700 text-white font-semibold py-2.5 rounded-xl transition-colors cursor-pointer"
            >
              进入教育部端工作台 <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </main>

      <footer className="text-center text-xs text-blue-200/60 py-5 px-4">
        高校科研诚信与学风建设制度管理平台 V2.0 · 依据《检测指标表（V6.1）最终修订版》真实运行
      </footer>
    </div>
  )
}
