import React, { useEffect, useState } from 'react'
import { Plus, Trash2, CheckCircle2, AlertCircle, Zap, KeyRound, Edit3, ChevronDown, ChevronUp } from 'lucide-react'
import { api } from '../../api/client'
import { ModelConfig } from '../../types'
import { Modal, StatusPill, EmptyState } from '../../components/Common'

const PRESETS = [
  { label: 'Kimi (Moonshot)', provider: 'Moonshot Kimi', base_url: 'https://api.moonshot.cn/v1', model_id: 'kimi-k3.1-pro', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
  { label: 'DeepSeek', provider: 'DeepSeek', base_url: 'https://api.deepseek.com/v1', model_id: 'deepseek-chat', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
  { label: '火山方舟 / 豆包', provider: 'Volcengine Ark', base_url: 'https://ark.cn-beijing.volces.com/api/v3', model_id: 'doubao-1-5-pro-32k-250115', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
  { label: '通义千问', provider: 'Aliyun Qwen', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model_id: 'qwen-max', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
  { label: '智谱 GLM', provider: 'Zhipu AI', base_url: 'https://open.bigmodel.cn/api/paas/v4', model_id: 'glm-4-plus', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
  { label: 'OpenAI / 兼容代理', provider: 'OpenAI', base_url: 'https://api.openai.com/v1', model_id: 'gpt-4o', verify_ssl: 1, bypass_proxy: 0, extra_params_json: '{}' },
]

const ROLE_HINT_LABEL: Record<string, string> = {
  any: '通用',
  evaluator: '初检模型',
  arbiter: '仲裁模型',
  reporter: '报告模型',
}

export default function ModelConfigPage({ onToast }: { onToast: (msg: string, err?: boolean) => void }) {
  const [models, setModels] = useState<ModelConfig[]>([])
  const [loading, setLoading] = useState(true)
  const [modalOpen, setModalOpen] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [editing, setEditing] = useState<ModelConfig | null>(null)
  const [testingId, setTestingId] = useState<number | null>(null)
  const [form, setForm] = useState({
    name: '',
    provider: 'Moonshot Kimi',
    base_url: 'https://api.moonshot.cn/v1',
    api_key: '',
    model_id: 'moonshot-v1-128k',
    role_hint: 'any',
    temperature: 0.1,
    max_tokens: 4096,
    max_concurrency: 4,
    context_limit_chars: 120000,
    verify_ssl: 1,
    bypass_proxy: 0,
    extra_params_json: '{}',
    is_fallback: 0,
    is_active: 1,
  })

  const load = async () => {
    setLoading(true)
    try {
      const res = await api.get('/api/models')
      setModels(res.models || [])
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const openCreate = () => {
    setEditing(null)
    setShowAdvanced(false)
    setForm({
      name: '',
      provider: 'Moonshot Kimi',
      base_url: 'https://api.moonshot.cn/v1',
      api_key: '',
      model_id: 'moonshot-v1-128k',
      role_hint: 'any',
      temperature: 0.1,
      max_tokens: 4096,
      max_concurrency: 4,
      context_limit_chars: 120000,
      verify_ssl: 1,
      bypass_proxy: 0,
      extra_params_json: '{}',
      is_fallback: 0,
      is_active: 1,
    })
    setModalOpen(true)
  }

  const openEdit = (m: ModelConfig) => {
    setEditing(m)
    setShowAdvanced(false)
    setForm({
      name: m.name,
      provider: m.provider,
      base_url: m.base_url,
      api_key: '',
      model_id: m.model_id,
      role_hint: m.role_hint,
      temperature: m.temperature,
      max_tokens: m.max_tokens,
      max_concurrency: m.max_concurrency,
      context_limit_chars: m.context_limit_chars,
      verify_ssl: m.verify_ssl ?? 1,
      bypass_proxy: m.bypass_proxy ?? 0,
      extra_params_json: m.extra_params_json || '{}',
      is_fallback: m.is_fallback ?? 0,
      is_active: m.is_active ?? 1,
    })
    setModalOpen(true)
  }

  const handleSave = async () => {
    if (!form.name.trim() || !form.base_url.trim() || !form.model_id.trim()) {
      onToast('请填写名称、接口地址与 Model ID', true)
      return
    }
    if (!editing && !form.api_key.trim()) {
      onToast('请输入 API Key', true)
      return
    }
    try {
      if (editing) {
        await api.patch(`/api/models/${editing.id}`, form)
        onToast('模型配置已更新')
      } else {
        await api.post('/api/models', form)
        onToast('已添加模型配置')
      }
      setModalOpen(false)
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  const handleTest = async (id: number) => {
    setTestingId(id)
    try {
      const res = await api.post(`/api/models/${id}/test`)
      if (res.ok) {
        onToast(`连通正常（${res.latency_ms}ms）`)
      } else {
        onToast(`连通失败：${res.error}`, true)
      }
      load()
    } catch (e: any) {
      onToast(e.message, true)
    } finally {
      setTestingId(null)
    }
  }

  const handleDelete = async (id: number) => {
    if (!confirm('确认删除该模型配置？')) return
    try {
      await api.delete(`/api/models/${id}`)
      onToast('已删除')
      load()
    } catch (e: any) {
      onToast(e.message, true)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-bold text-slate-900">大模型配置</h2>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg cursor-pointer"
        >
          <Plus className="w-4 h-4" /> 添加模型
        </button>
      </div>

      {loading ? (
        <div className="text-xs text-slate-400 py-10 text-center">加载中...</div>
      ) : models.length === 0 ? (
        <EmptyState
          title="尚未配置模型"
          description="点击右上角“添加模型”填入您的 API Key。"
          action={
            <button onClick={openCreate} className="bg-blue-600 text-white text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer">
              添加模型
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5 items-start">
          {models.map((m) => (
            <div
              key={m.id}
              className={`bg-white rounded-xl border p-4 shadow-xs flex flex-col justify-between h-[184px] ${
                m.is_fallback ? 'border-blue-300' : 'border-slate-200'
              }`}
            >
              <div className="min-w-0">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-bold text-slate-900 text-sm flex items-center gap-1.5 truncate">
                      <KeyRound className="w-3.5 h-3.5 text-blue-600 shrink-0" />
                      <span className="truncate">{m.name}</span>
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                      {m.model_id} · {ROLE_HINT_LABEL[m.role_hint] || '通用'}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {m.is_fallback ? <StatusPill label="兜底" tone="blue" /> : null}
                    <StatusPill
                      label={m.last_test_status || '未测'}
                      tone={m.last_test_status === '正常' ? 'green' : m.last_test_status === '失败' ? 'red' : 'slate'}
                    />
                  </div>
                </div>

                <div className="mt-2.5 text-[11px] text-slate-500 space-y-1 bg-slate-50 rounded-lg px-2.5 py-2 border border-slate-100">
                  <div className="truncate" title={m.base_url}>{m.base_url}</div>
                  <div className="flex items-center justify-between">
                    <code className="text-[10px] text-slate-400">{m.api_key_masked}</code>
                    <span className="text-[10px] text-slate-400">{m.scope === 'global' ? '平台共享' : '本校私有'}</span>
                  </div>
                </div>

                {m.last_test_msg && (
                  <div
                    title={m.last_test_msg}
                    className={`mt-2 text-[11px] flex items-center gap-1 truncate ${
                      m.last_test_status === '正常' ? 'text-emerald-700' : m.last_test_status === '失败' ? 'text-rose-600' : 'text-slate-500'
                    }`}
                  >
                    {m.last_test_status === '正常' ? (
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                    ) : (
                      <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                    )}
                    <span className="truncate">{m.last_test_msg}</span>
                  </div>
                )}
              </div>

              <div className="pt-2.5 border-t border-slate-100 flex items-center justify-between">
                <button
                  onClick={() => handleTest(m.id)}
                  disabled={testingId === m.id}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:bg-blue-50 px-2.5 py-1 rounded-lg cursor-pointer disabled:opacity-50"
                >
                  <Zap className="w-3.5 h-3.5" /> {testingId === m.id ? '测试中...' : '测连通'}
                </button>
                <div className="flex items-center gap-1">
                  {m.can_edit !== false && (
                    <>
                      <button onClick={() => openEdit(m)} className="p-1.5 rounded-lg text-slate-400 hover:text-slate-800 hover:bg-slate-100 cursor-pointer" title="编辑">
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button onClick={() => handleDelete(m.id)} className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer" title="删除">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        title={editing ? `编辑模型：${editing.name}` : '添加自定义模型'}
        onClose={() => setModalOpen(false)}
        footer={
          <>
            <button onClick={() => setModalOpen(false)} className="px-3.5 py-1.5 text-xs rounded-lg border border-slate-300 text-slate-700 cursor-pointer">
              取消
            </button>
            <button onClick={handleSave} className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-blue-600 text-white cursor-pointer">
              保存
            </button>
          </>
        }
      >
        <div className="space-y-3 text-xs">
          <div>
            <div className="font-semibold text-slate-600 mb-1.5">快捷模板</div>
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() =>
                    setForm((f) => ({
                      ...f,
                      name: p.label,
                      provider: p.provider,
                      base_url: p.base_url,
                      model_id: p.model_id,
                      verify_ssl: p.verify_ssl,
                      bypass_proxy: p.bypass_proxy,
                      extra_params_json: p.extra_params_json,
                    }))
                  }
                  className="px-2.5 py-1 rounded-md border border-slate-200 bg-slate-50 hover:bg-blue-50 hover:border-blue-300 text-slate-700 cursor-pointer"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-slate-600 mb-1">显示名称 *</label>
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如 Kimi / DeepSeek" className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Model ID *</label>
              <input value={form.model_id} onChange={(e) => setForm({ ...form, model_id: e.target.value })} placeholder="如 moonshot-v1-128k" className="w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono" />
            </div>
          </div>

          <div>
            <label className="block font-semibold text-slate-600 mb-1">API Base URL *</label>
            <input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono" />
          </div>

          <div>
            <label className="block font-semibold text-slate-600 mb-1">API Key {editing ? '（留空不改）' : '*'}</label>
            <input type="password" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="sk-..." className="w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono" />
          </div>

          {/* Collapsed Advanced Parameters */}
          <div className="border-t border-slate-100 pt-2">
            <button
              type="button"
              onClick={() => setShowAdvanced(!showAdvanced)}
              className="inline-flex items-center gap-1 text-slate-500 hover:text-blue-600 font-medium cursor-pointer"
            >
              {showAdvanced ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              高级参数（并发 / 温度 / 代理 / 扩展 JSON）
            </button>

            {showAdvanced && (
              <div className="mt-2.5 space-y-2.5 p-3 rounded-lg bg-slate-50 border border-slate-200">
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-slate-600 mb-1">用途</label>
                    <select value={form.role_hint} onChange={(e) => setForm({ ...form, role_hint: e.target.value })} className="w-full rounded border border-slate-300 px-2 py-1 bg-white">
                      {Object.entries(ROLE_HINT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="block text-slate-600 mb-1">并发数</label>
                    <input type="number" min="1" max="16" value={form.max_concurrency} onChange={(e) => setForm({ ...form, max_concurrency: Number(e.target.value) })} className="w-full rounded border border-slate-300 px-2 py-1 bg-white" />
                  </div>
                  <div>
                    <label className="block text-slate-600 mb-1">Max Tokens</label>
                    <input type="number" step="512" value={form.max_tokens} onChange={(e) => setForm({ ...form, max_tokens: Number(e.target.value) })} className="w-full rounded border border-slate-300 px-2 py-1 bg-white" />
                  </div>
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">扩展 JSON 参数</label>
                  <input value={form.extra_params_json} onChange={(e) => setForm({ ...form, extra_params_json: e.target.value })} className="w-full rounded border border-slate-300 px-2 py-1 font-mono bg-white" />
                </div>
                <div className="flex flex-wrap gap-4 pt-1">
                  <label className="inline-flex items-center gap-1 cursor-pointer">
                    <input type="checkbox" checked={!form.verify_ssl} onChange={(e) => setForm({ ...form, verify_ssl: e.target.checked ? 0 : 1 })} /> 跳过 TLS 校验
                  </label>
                  <label className="inline-flex items-center gap-1 cursor-pointer">
                    <input type="checkbox" checked={!!form.bypass_proxy} onChange={(e) => setForm({ ...form, bypass_proxy: e.target.checked ? 1 : 0 })} /> 直连无代理
                  </label>
                  <label className="inline-flex items-center gap-1 cursor-pointer text-blue-700 font-semibold">
                    <input type="checkbox" checked={!!form.is_fallback} onChange={(e) => setForm({ ...form, is_fallback: e.target.checked ? 1 : 0 })} /> 设为兜底模型
                  </label>
                </div>
              </div>
            )}
          </div>
        </div>
      </Modal>
    </div>
  )
}
