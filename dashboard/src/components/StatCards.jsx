import { CheckCircle2, Clock, AlertTriangle, ListTodo, Timer } from 'lucide-react'

function fmt(sec) {
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  if (h > 0) return `${h}h ${m}m`
  if (m > 0) return `${m}m ${s}s`
  return `${s}s`
}

const DEFS = [
  { key:'total',      label:'Total Tasks',   Icon:ListTodo,     hue:'primary',  ring:'ring-primary/30',   grad:'from-primary/15 to-primary/5',   val:'text-primary'   },
  { key:'completed',  label:'Completed',     Icon:CheckCircle2, hue:'accent',   ring:'ring-accent/30',    grad:'from-accent/15 to-accent/5',     val:'text-accent'    },
  { key:'inProgress', label:'In Progress',   Icon:Clock,        hue:'blue',     ring:'ring-blue-400/30',  grad:'from-blue-400/15 to-blue-400/5', val:'text-blue-400'  },
  { key:'pending',    label:'Pending',       Icon:Clock,        hue:'yellow',   ring:'ring-yellow-400/30',grad:'from-yellow-400/15 to-yellow-400/5',val:'text-yellow-400'},
  { key:'error',      label:'Errors',        Icon:AlertTriangle,hue:'red',      ring:'ring-red-400/30',   grad:'from-red-400/15 to-red-400/5',   val:'text-red-400'   },
]

export default function StatCards({ stats, dark, uptime }) {
  const card   = dark ? 'card-dark' : 'card-light'
  const muted  = dark ? 'text-white/40' : 'text-gray-400'
  const pct    = stats.total ? Math.round((stats.completed / stats.total) * 100) : 0

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 fade-up">
      {DEFS.map(({ key, label, Icon, ring, grad, val }, i) => (
        <div
          key={key}
          className={`${card} rounded-2xl p-4 card-hover`}
          style={{ animationDelay: `${i * 0.07}s` }}
        >
          <div className={`w-9 h-9 rounded-xl bg-gradient-to-br ${grad} ring-1 ${ring}
                           flex items-center justify-center mb-3`}>
            <Icon size={16} className={val} />
          </div>
          <p className={`text-3xl font-extrabold leading-none stat-pop ${val}`}
             style={{ animationDelay: `${i * 0.08 + 0.1}s` }}>
            {stats[key]}
          </p>
          <p className={`text-[11px] mt-1 ${muted} font-medium`}>{label}</p>
        </div>
      ))}

      {/* Uptime card */}
      <div className={`${card} rounded-2xl p-4 card-hover`}>
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-primary/15 to-primary/5
                        ring-1 ring-primary/30 flex items-center justify-center mb-3">
          <Timer size={16} className="text-primary" />
        </div>
        <p className="text-lg font-extrabold font-mono text-primary leading-none stat-pop">
          {fmt(uptime)}
        </p>
        <p className={`text-[11px] mt-1 ${muted} font-medium`}>Uptime</p>
        <div className="mt-2 h-1 rounded-full bg-primary/10 overflow-hidden">
          <div
            className="h-full rounded-full bg-gradient-to-r from-primary to-accent transition-all duration-1000"
            style={{ width: `${Math.min(100, (uptime / 3600) * 100)}%` }}
          />
        </div>
        <p className={`text-[10px] mt-1 font-mono ${muted}`}>{pct}% tasks done</p>
      </div>
    </div>
  )
}
