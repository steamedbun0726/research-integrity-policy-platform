import React, { useEffect, useRef } from 'react'
import * as echarts from 'echarts'
import { ShieldCheck, X } from 'lucide-react'

export function VerdictBadge({ verdict }: { verdict?: string }) {
  const v = verdict || '待核验'
  const labelMap: Record<string, string> = {
    已落实: '有',
    部分落实: '基本达标',
    未落实: '完全没有',
    待验证: '程序提示',
    全覆盖: '全覆盖',
    有: '有',
    基本达标: '基本达标',
    基本完整: '基本达标',
    基本有: '基本达标',
    完全没有: '完全没有',
    程序提示: '程序提示',
  }
  const styles: Record<string, string> = {
    全覆盖: 'bg-emerald-600 text-white border-emerald-600',
    已落实: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    有: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    部分落实: 'bg-amber-50 text-amber-700 border-amber-200',
    基本达标: 'bg-amber-50 text-amber-700 border-amber-200',
    基本完整: 'bg-amber-50 text-amber-700 border-amber-200',
    基本有: 'bg-amber-50 text-amber-700 border-amber-200',
    未落实: 'bg-rose-50 text-rose-700 border-rose-200',
    完全没有: 'bg-rose-50 text-rose-700 border-rose-200',
    待验证: 'bg-slate-100 text-slate-600 border-slate-300',
    程序提示: 'bg-slate-100 text-slate-600 border-slate-300',
  }
  const display = labelMap[v] || v
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold border ${
        styles[v] || 'bg-slate-50 text-slate-500 border-slate-200'
      }`}
    >
      {display}
    </span>
  )
}

export function StatusPill({ label, tone = 'slate' }: { label: string; tone?: 'blue' | 'green' | 'amber' | 'red' | 'purple' | 'slate' }) {
  const tones = {
    blue: 'bg-blue-50 text-blue-700 border-blue-200',
    green: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    amber: 'bg-amber-50 text-amber-700 border-amber-200',
    red: 'bg-rose-50 text-rose-700 border-rose-200',
    purple: 'bg-purple-50 text-purple-700 border-purple-200',
    slate: 'bg-slate-100 text-slate-600 border-slate-200',
  }
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border ${tones[tone]}`}>
      {label}
    </span>
  )
}

export function PrincipleBanner({ compact = false }: { compact?: boolean }) {
  return (
    <div
      className={`flex items-center gap-2.5 rounded-lg border border-blue-200 bg-blue-50/70 text-blue-900 ${
        compact ? 'px-3 py-1.5 text-xs' : 'px-4 py-2.5 text-xs'
      }`}
    >
      <ShieldCheck className="w-4 h-4 text-blue-600 shrink-0" />
      <span>
        <b>建议性服务定位：</b>本系统<b>不打分、不排名、非考核评价</b>，采用“有就算”务实口径与按类别完整性分级（全覆盖 / 有 / 基本达标 / 完全没有），助力高校在修订制度前查漏补缺、厘清边界并借鉴兄弟高校优秀条款范例。
      </span>
    </div>
  )
}

export function EChartBox({ option, height = 280 }: { option: any; height?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!ref.current) return
    const chart = echarts.init(ref.current)
    chart.setOption(option)
    const onResize = () => chart.resize()
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      chart.dispose()
    }
  }, [option])
  return <div ref={ref} style={{ width: '100%', height }} />
}

export function Modal({
  open,
  title,
  onClose,
  wide = false,
  children,
  footer,
}: {
  open: boolean
  title: string
  onClose: () => void
  wide?: boolean
  children: React.ReactNode
  footer?: React.ReactNode
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-[1px] p-4">
      <div
        className={`bg-white rounded-xl shadow-2xl border border-slate-200 flex flex-col max-h-[90vh] w-full ${
          wide ? 'max-w-5xl' : 'max-w-2xl'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-200">
          <h3 className="font-bold text-slate-900 text-base">{title}</h3>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-100 text-slate-500 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className="p-5 overflow-y-auto flex-1">{children}</div>
        {footer && (
          <div className="px-5 py-3 border-t border-slate-200 bg-slate-50 rounded-b-xl flex justify-end gap-2">
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-12 px-6 border border-dashed border-slate-300 rounded-xl bg-slate-50/50">
      <div className="text-slate-700 font-semibold text-sm">{title}</div>
      <div className="text-slate-500 text-xs mt-1.5 max-w-md leading-relaxed">{description}</div>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}
