import React, { useEffect, useState } from 'react'
import {
  Home,
  BookOpen,
  Search,
  Scale,
  Wrench,
  CheckSquare,
  Kanban,
  RefreshCw,
  Landmark,
  Briefcase,
  Cpu,
  Shield,
  LogOut,
  FileCheck,
  Activity,
  Megaphone,
  Building2,
  Users,
  KeyRound,
  HelpCircle,
  ClipboardList,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken, setUnauthorizedHandler } from './api/client'
import { ROLE_LABELS, UserAccount } from './types'
import LoginPage from './pages/LoginPage'
import UniDashboard from './pages/uni/UniDashboard'
import PolicyChecklistPage from './pages/uni/PolicyChecklistPage'
import CompilationPage from './pages/uni/CompilationPage'
import SelfCheckPage from './pages/uni/SelfCheckPage'
import ReportAuditPage from './pages/uni/ReportAuditPage'
import SelfFixPage from './pages/uni/SelfFixPage'
import ChecklistPushPage from './pages/uni/ChecklistPushPage'
import ImprovePage from './pages/uni/ImprovePage'
import PolicyKbPage from './pages/uni/PolicyKbPage'
import OfficeHelperPage from './pages/uni/OfficeHelperPage'
import ModelConfigPage from './pages/uni/ModelConfigPage'
import AccountManagePage from './pages/uni/AccountManagePage'
import MoeWorkspace from './pages/moe/MoeWorkspace'
import { Modal } from './components/Common'

export default function App() {
  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null)
  const [booting, setBooting] = useState(true)
  const [page, setPage] = useState<string>('home')
  const [auditRunId, setAuditRunId] = useState<number | null>(null)
  const [toast, setToast] = useState<{ msg: string; err?: boolean } | null>(null)

  // Change password modal & Quick Guide modal
  const [pwOpen, setPwOpen] = useState(false)
  const [guideOpen, setGuideOpen] = useState(false)
  const [pwForm, setPwForm] = useState({ old_password: '', new_password: '', confirm: '' })

  const showToast = (msg: string, err = false) => {
    setToast({ msg, err })
    setTimeout(() => setToast(null), 3800)
  }

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setCurrentUser(null)
      showToast('登录已过期，请重新登录', true)
    })
    const tok = getAuthToken()
    if (!tok) {
      setBooting(false)
      return
    }
    api
      .get('/api/auth/me')
      .then((res) => setCurrentUser(res.user))
      .catch(() => setAuthToken(''))
      .finally(() => setBooting(false))
  }, [])

  const handleLogout = async () => {
    try {
      await api.post('/api/auth/logout')
    } catch {
      // ignore
    }
    setAuthToken('')
    setCurrentUser(null)
    setPage('home')
  }

  const handleChangePw = async () => {
    if (!pwForm.old_password || !pwForm.new_password) {
      return showToast('请填写原密码与新密码', true)
    }
    if (pwForm.new_password !== pwForm.confirm) {
      return showToast('两次输入的新密码不一致', true)
    }
    try {
      await api.post('/api/auth/change-password', {
        old_password: pwForm.old_password,
        new_password: pwForm.new_password,
      })
      showToast('密码已修改成功')
      setPwOpen(false)
      setPwForm({ old_password: '', new_password: '', confirm: '' })
    } catch (e: any) {
      showToast(e.message, true)
    }
  }

  if (booting) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">正在加载系统...</div>
  }

  if (!currentUser) {
    return (
      <>
        <LoginPage
          onLoginSuccess={(u) => {
            setCurrentUser(u)
            setPage('home')
          }}
          onToast={showToast}
        />
        {toast && (
          <div className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl shadow-lg text-xs font-semibold text-white ${toast.err ? 'bg-rose-600' : 'bg-slate-900'}`}>
            {toast.msg}
          </div>
        )}
      </>
    )
  }

  const isMoe = currentUser.role === 'moe_officer' || currentUser.role === 'sys_admin'

  const uniMenu = [
    { group: '助手工作台', items: [{ id: 'home', label: '工作台', icon: Home }] },
    {
      group: '制度与查漏补缺',
      items: [
        { id: 'collect', label: '要点收集清单', icon: ClipboardList },
        { id: 'compile', label: '制度汇编', icon: BookOpen },
        { id: 'selfcheck', label: '自我检测', icon: Search },
        { id: 'audit', label: '参考建议与审核', icon: Scale },
      ],
    },
    {
      group: '整改与持续推进',
      items: [
        { id: 'selffix', label: '自我修复', icon: Wrench },
        { id: 'checklist', label: '工作清单', icon: CheckSquare },
        { id: 'push', label: '工作推进', icon: Kanban },
        { id: 'improve', label: '持续优化', icon: RefreshCw },
      ],
    },
    {
      group: '知识与范例管理',
      items: [
        { id: 'policy', label: '政策与好作业范例', icon: Landmark },
        { id: 'office', label: '办公小助手', icon: Briefcase },
        ...(currentUser.role === 'uni_specialist' ? [{ id: 'accounts', label: '本校账号管理', icon: Users }] : []),
        { id: 'models', label: '大模型配置 (Key)', icon: Cpu },
      ],
    },
  ]

  const moeMenu = [
    { group: '宏观服务台', items: [{ id: 'home', label: '工作台', icon: Home }] },
    {
      group: '审核与监测',
      items: [
        { id: 'audit', label: '制度汇编审核', icon: FileCheck },
        { id: 'moe_report_audit', label: '多模型报告审核', icon: Scale },
        { id: 'monitor', label: '自检情况监测', icon: Activity },
      ],
    },
    {
      group: '协同与平台治理',
      items: [
        { id: 'push', label: '督办与推进', icon: Megaphone },
        { id: 'publish', label: '政策与案例发布', icon: Landmark },
        { id: 'unis', label: '高校与指标管理', icon: Building2 },
        { id: 'moe_accounts', label: '全平台账号管理', icon: Users },
        { id: 'moe_models', label: '公共/兜底模型', icon: Cpu },
      ],
    },
  ]

  const activeMenu = isMoe ? moeMenu : uniMenu

  return (
    <div className="h-screen w-screen overflow-hidden flex bg-slate-50">
      {/* Fixed Left Sidebar (Never Scrolls With Main Content) */}
      <aside className={`w-56 shrink-0 h-full flex flex-col text-white select-none ${isMoe ? 'bg-slate-900' : 'bg-[#0f2557]'}`}>
        <div className="px-4 h-14 shrink-0 border-b border-white/10 flex items-center gap-2.5">
          <div className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${isMoe ? 'bg-rose-600' : 'bg-blue-600'}`}>
            <Shield className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="font-bold text-sm truncate">诚信制度助手</div>
            <div className="text-[11px] text-blue-200/80 truncate">
              {isMoe ? '教育部端' : `${currentUser.university_short_name || currentUser.university_name || '高校端'}`}
            </div>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-3.5">
          {activeMenu.map((grp) => (
            <div key={grp.group}>
              <div className="px-2.5 mb-1 text-[10px] font-semibold tracking-wider text-slate-400">
                {grp.group}
              </div>
              <div className="space-y-0.5">
                {grp.items.map((item) => {
                  const active = page === item.id
                  return (
                    <button
                      key={item.id}
                      onClick={() => setPage(item.id)}
                      className={`w-full flex items-center gap-2.5 px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                        active
                          ? isMoe
                            ? 'bg-rose-600 text-white shadow-sm'
                            : 'bg-blue-600 text-white shadow-sm'
                          : 'text-slate-300 hover:bg-white/10 hover:text-white'
                      }`}
                    >
                      <item.icon className="w-4 h-4 shrink-0" />
                      <span className="truncate">{item.label}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="px-3.5 py-2.5 shrink-0 border-t border-white/10 text-xs">
          <div className="font-semibold text-white truncate">{currentUser.display_name}</div>
          <div className="text-[11px] text-slate-400 truncate">{ROLE_LABELS[currentUser.role]}</div>
        </div>
      </aside>

      {/* Right Workspace (Fixed Topbar + Independently Scrollable Main Area) */}
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden">
        <header className="h-12 shrink-0 bg-white border-b border-slate-200 px-5 flex items-center justify-between gap-3 z-20">
          <div className="flex items-center gap-2 min-w-0">
            <div className="text-sm font-bold text-slate-800 truncate">
              {isMoe ? '教育部端工作台' : `${currentUser.university_name || '高校端'}`}
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() => setGuideOpen(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg hover:bg-slate-100 text-xs text-slate-600 cursor-pointer"
            >
              <HelpCircle className="w-3.5 h-3.5 text-blue-600" /> 功能说明
            </button>
            <button
              onClick={() => setPwOpen(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg hover:bg-slate-100 text-xs text-slate-600 cursor-pointer"
            >
              <KeyRound className="w-3.5 h-3.5" /> 改密
            </button>
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg hover:bg-rose-50 hover:text-rose-700 text-xs text-slate-600 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" /> 退出
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto scroll-stable p-4">
          <div className="max-w-[1440px] w-full mx-auto">
          {isMoe ? (
            <MoeWorkspace page={page} user={currentUser} onNavigate={setPage} onToast={showToast} />
          ) : currentUser.university_id ? (
            <>
              {page === 'home' && <UniDashboard universityId={currentUser.university_id} user={currentUser} onNavigate={setPage} onToast={showToast} />}
              {page === 'collect' && <PolicyChecklistPage universityId={currentUser.university_id} user={currentUser} onNavigate={setPage} onToast={showToast} />}
              {page === 'compile' && <CompilationPage universityId={currentUser.university_id} user={currentUser} onToast={showToast} />}
              {page === 'selfcheck' && (
                <SelfCheckPage
                  universityId={currentUser.university_id}
                  user={currentUser}
                  onOpenAudit={(rid) => {
                    setAuditRunId(rid)
                    setPage('audit')
                  }}
                  onNavigate={setPage}
                  onToast={showToast}
                />
              )}
              {page === 'audit' && (
                <ReportAuditPage
                  universityId={currentUser.university_id}
                  initialRunId={auditRunId}
                  user={currentUser}
                  side="university"
                  onNavigate={setPage}
                  onToast={showToast}
                />
              )}
              {page === 'models' && <ModelConfigPage onToast={showToast} />}
              {page === 'selffix' && <SelfFixPage universityId={currentUser.university_id} user={currentUser} onNavigate={setPage} onToast={showToast} />}
              {page === 'checklist' && <ChecklistPushPage universityId={currentUser.university_id} user={currentUser} initialMode="list" onToast={showToast} />}
              {page === 'push' && <ChecklistPushPage universityId={currentUser.university_id} user={currentUser} initialMode="kanban" onToast={showToast} />}
              {page === 'improve' && <ImprovePage universityId={currentUser.university_id} onToast={showToast} />}
              {page === 'policy' && <PolicyKbPage onToast={showToast} />}
              {page === 'office' && <OfficeHelperPage universityId={currentUser.university_id} user={currentUser} onToast={showToast} />}
              {page === 'accounts' && <AccountManagePage currentUser={currentUser} onToast={showToast} />}
            </>
          ) : null}
          </div>
        </main>
      </div>

      {/* Quick Guide Modal */}
      <Modal open={guideOpen} title="系统功能一句话说明" onClose={() => setGuideOpen(false)}>
        <div className="space-y-2 text-xs">
          {(isMoe
            ? [
                ['home', '工作台', '看全国接入高校总数、报送率、匿名高发问题 TOP8'],
                ['audit', '制度汇编审核', '审批高校报送的制度汇编，也可一键用多模型辅助复核'],
                ['moe_report_audit', '多模型报告审核', '查看辅助复核分歧并导出 Word / PDF 报告'],
                ['monitor', '自检情况监测', '匿名查看各校自检进度（不显示校名和分数）'],
                ['push', '督办与推进', '向高校群发服务提醒或专项任务'],
                ['publish', '政策与案例发布', '发布政策解读、案例与 FAQ，同步到高校端'],
                ['unis', '高校与指标管理', '开通新高校（支持 Excel 导入）或上传新版指标表'],
                ['moe_accounts', '全平台账号管理', '新增、启停账号或重置密码'],
                ['moe_models', '公共/兜底模型', '维护私有化 GLM 兜底模型供各校调用'],
              ]
            : [
                ['home', '工作台', '看本校制度数量、最新检测结果与待办总览'],
                ['compile', '制度汇编', '上传 PDF/DOCX 制度文件、查条款、编成汇编并报送教育部'],
                ['models', '大模型配置', '添加您自己的模型 API Key 并测试连通性'],
                ['selfcheck', '自我检测', '选制度和多个模型，自动跑“初检 → 仲裁 → 生成报告”'],
                ['audit', '检测报告审核', '看各模型分歧与仲裁理由，人工定论并导出 Word / PDF'],
                ['selffix', '自我修复', '按问题修改制度条款、上传待验证截图佐证'],
                ['checklist', '工作清单', '勾选待办任务销项'],
                ['push', '工作推进', '四列看板追踪任务进度'],
                ['improve', '持续优化', '看历次自检问题数变化趋势'],
                ['policy', '上位政策', '查五件上位法规原文、解读和常见问题'],
                ['office', '办公小助手', '记组会、会议纪要转待办、通讯录与常用链接'],
              ]
          ).map(([pid, name, desc]) => (
            <div key={pid} className="flex items-center justify-between gap-3 p-2.5 rounded-lg bg-slate-50 border border-slate-200">
              <div>
                <span className="font-bold text-slate-900 mr-2">{name}</span>
                <span className="text-slate-600">{desc}</span>
              </div>
              <button
                onClick={() => {
                  setPage(pid)
                  setGuideOpen(false)
                }}
                className="text-blue-600 hover:underline font-semibold shrink-0 cursor-pointer"
              >
                前往 →
              </button>
            </div>
          ))}
        </div>
      </Modal>

      <Modal
        open={pwOpen}
        title="修改登录密码"
        onClose={() => setPwOpen(false)}
        footer={
          <>
            <button onClick={() => setPwOpen(false)} className="px-3.5 py-1.5 text-xs rounded-lg border border-slate-300 cursor-pointer">取消</button>
            <button onClick={handleChangePw} className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-blue-600 text-white cursor-pointer">确认修改</button>
          </>
        }
      >
        <div className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold text-slate-600 mb-1">原密码</label>
            <input type="password" value={pwForm.old_password} onChange={(e) => setPwForm({ ...pwForm, old_password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">新密码（至少 6 位）</label>
            <input type="password" value={pwForm.new_password} onChange={(e) => setPwForm({ ...pwForm, new_password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">确认新密码</label>
            <input type="password" value={pwForm.confirm} onChange={(e) => setPwForm({ ...pwForm, confirm: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
        </div>
      </Modal>

      {toast && (
        <div className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl shadow-xl text-xs font-semibold text-white max-w-md ${toast.err ? 'bg-rose-600' : 'bg-slate-900'}`}>
          {toast.msg}
        </div>
      )}
    </div>
  )
}
