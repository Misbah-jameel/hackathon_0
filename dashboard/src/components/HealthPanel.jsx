import { Heart, ShieldCheck, ShieldAlert, ShieldX, Calendar, Clock, Zap } from 'lucide-react'
import { SCHEDULED } from '../App'

const HEALTH_CFG = {
  healthy:  { Icon:ShieldCheck, color:'#6CA651', bg:'rgba(108,166,81,0.13)', label:'Healthy'  },
  degraded: { Icon:ShieldAlert, color:'#eab308', bg:'rgba(234,179,8,0.13)', label:'Degraded' },
  critical: { Icon:ShieldX,     color:'#ef4444', bg:'rgba(239,68,68,0.13)', label:'Critical' },
}
const PRIO_CLR = { high:'#ef4444', normal:'#628141', low:'#94a3b8' }

function Pill({ label, value, unit='', dark }) {
  const bg = dark ? 'bg-white/5' : 'bg-gray-50'
  const m  = dark ? 'text-white/40' : 'text-gray-400'
  return (
    <div className={`${bg} rounded-xl px-3 py-2.5`}>
      <p className={`text-[10px] ${m} mb-0.5`}>{label}</p>
      <p className="text-base font-extrabold font-mono text-primary leading-none">
        {value}<span className="text-[11px] font-normal opacity-60 ml-0.5">{unit}</span>
      </p>
    </div>
  )
}

export default function HealthPanel({ health, dark }) {
  const cfg    = HEALTH_CFG[health.status] ?? HEALTH_CFG.healthy
  const { Icon } = cfg
  const card   = dark ? 'card-dark' : 'card-light'
  const border = dark ? 'border-white/8' : 'border-gray-100'
  const muted  = dark ? 'text-white/40'  : 'text-gray-400'
  const head   = dark ? 'text-white'     : 'text-gray-900'
  const rowBg  = dark ? 'bg-white/3 hover:bg-white/7' : 'bg-gray-50 hover:bg-gray-100'

  const errW  = Math.min(100, health.errorRate * 2)
  const blkW  = Math.min(100, (health.blocked / 10) * 100)

  return (
    <div className="flex flex-col gap-5">

      {/* ── Health card ── */}
      <div className={`${card} rounded-2xl`} id="health">
        {/* header */}
        <div className={`flex items-center justify-between px-4 py-3 border-b ${border}`}>
          <div className="flex items-center gap-2">
            <Heart size={13} className="text-primary" />
            <h2 className={`text-sm font-bold ${head}`}>System Health</h2>
          </div>
          <span
            className="text-[11px] font-bold px-2.5 py-1 rounded-full flex items-center gap-1.5"
            style={{ background: cfg.bg, color: cfg.color }}
          >
            <span className="relative flex h-2 w-2">
              {health.status !== 'healthy' && (
                <span className="ring-expand absolute inset-0 rounded-full"
                  style={{ background: cfg.color }} />
              )}
              <span
                className={`relative h-2 w-2 rounded-full ${health.status==='healthy' ? 'animate-pulse' : ''}`}
                style={{ background: cfg.color }}
              />
            </span>
            {cfg.label}
          </span>
        </div>

        {/* icon */}
        <div className="flex flex-col items-center py-5 gap-1.5">
          <div
            className="w-14 h-14 rounded-2xl flex items-center justify-center"
            style={{ background: cfg.bg, boxShadow:`0 0 22px ${cfg.color}44` }}
          >
            <Icon size={26} style={{ color: cfg.color }} />
          </div>
          <p className="text-xs font-mono font-bold mt-1" style={{ color: cfg.color }}>
            {cfg.label.toUpperCase()}
          </p>
        </div>

        {/* metrics grid */}
        <div className="grid grid-cols-2 gap-2 px-4 pb-4">
          <Pill label="Cycles"       value={health.cycles}            dark={dark} />
          <Pill label="Last Elapsed" value={health.elapsed} unit="s"  dark={dark} />
          <Pill label="Error Rate"   value={`${health.errorRate}%`}   dark={dark} />
          <Pill label="Blocked"      value={`${health.blocked}/10`}   dark={dark} />
        </div>

        {/* bars */}
        <div className="px-4 pb-4 space-y-3">
          {[
            { label:'Error Rate', pct:errW, value:`${health.errorRate}%`, color:'#ef4444', trackBg:'bg-red-900/20' },
            { label:'Blocked',    pct:blkW, value:`${health.blocked}/10`,  color:'#eab308', trackBg:'bg-yellow-900/20' },
          ].map(({ label, pct, value, color, trackBg }) => (
            <div key={label}>
              <div className="flex justify-between text-[10px] mb-1">
                <span className={muted}>{label}</span>
                <span className="font-mono font-bold" style={{ color }}>{value}</span>
              </div>
              <div className={`h-1.5 rounded-full ${trackBg} overflow-hidden`}>
                <div
                  className="h-full rounded-full transition-all duration-700"
                  style={{ width:`${pct}%`, background: color }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── Scheduler card ── */}
      <div className={`${card} rounded-2xl`}>
        <div className={`flex items-center justify-between px-4 py-3 border-b ${border}`}>
          <div className="flex items-center gap-2">
            <Calendar size={13} className="text-primary" />
            <h2 className={`text-sm font-bold ${head}`}>Scheduler</h2>
          </div>
          <span className={`text-[10px] font-mono ${muted}`}>{SCHEDULED.length} tasks</span>
        </div>

        <div className="p-3 space-y-2">
          {SCHEDULED.map(t => (
            <div key={t.id}
              className={`${rowBg} rounded-xl px-3 py-2.5 flex items-center gap-3
                          transition-all duration-200 cursor-default`}>
              <div className="shrink-0 w-6 h-6 rounded-lg bg-primary/15 flex items-center justify-center">
                <Clock size={11} className="text-primary" />
              </div>
              <div className="flex-1 min-w-0">
                <p className={`text-xs font-medium truncate ${dark ? 'text-white/85' : 'text-gray-800'}`}>
                  {t.title}
                </p>
                <div className="flex items-center gap-2 mt-0.5">
                  <span className={`text-[10px] font-mono ${muted}`}>{t.schedule}</span>
                  <span className="text-[10px] font-mono text-primary">→ {t.next}</span>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1 shrink-0">
                <span className="text-[9px] font-bold px-1.5 py-0.5 rounded"
                  style={{ color:PRIO_CLR[t.priority], background:`${PRIO_CLR[t.priority]}20` }}>
                  {t.priority}
                </span>
                {t.due && (
                  <span className="text-[9px] font-bold text-yellow-400 bg-yellow-400/15 px-1.5 py-0.5 rounded flex items-center gap-0.5">
                    <Zap size={8} /> DUE
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

    </div>
  )
}
