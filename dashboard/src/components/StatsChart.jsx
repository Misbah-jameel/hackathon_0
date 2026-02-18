import { PieChart, BarChart2 } from 'lucide-react'

/* ─── Donut Chart ────────────────────────────────────── */
function DonutChart({ segs, dark }) {
  const r = 68, sw = 20, sz = 200
  const circ  = 2 * Math.PI * r
  const cx = sz / 2, cy = sz / 2
  const total = segs.reduce((s, d) => s + d.v, 0)
  const mFill = dark ? 'rgba(255,255,255,0.3)' : 'rgba(0,0,0,0.45)'
  const hFill = dark ? 'rgba(255,255,255,0.7)' : 'rgba(0,0,0,0.75)'

  let offset = 0
  const arcs = segs.map(s => {
    const pct  = total > 0 ? s.v / total : 0
    const dash = pct * circ
    const rot  = (offset / (total || 1)) * 360 - 90
    offset    += s.v
    return { ...s, dash, gap: circ - dash, rot }
  })
  const pct = total > 0 ? Math.round((segs[0]?.v || 0) / total * 100) : 0

  return (
    <svg width={sz} height={sz} viewBox={`0 0 ${sz} ${sz}`}>
      {/* track */}
      <circle cx={cx} cy={cy} r={r} fill="none"
        stroke={dark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)'}
        strokeWidth={sw} />
      {/* segments */}
      {arcs.map((a, i) => (
        <circle key={i} cx={cx} cy={cy} r={r} fill="none"
          stroke={a.c} strokeWidth={sw}
          strokeDasharray={`${a.dash} ${a.gap}`}
          strokeLinecap="butt"
          transform={`rotate(${a.rot} ${cx} ${cy})`}
          style={{ transition:'stroke-dasharray 1s cubic-bezier(0.4,0,0.2,1)', opacity:0.9 }}
        />
      ))}
      {/* center */}
      <text x={cx} y={cy-8} textAnchor="middle" fill={hFill}
        fontSize="32" fontWeight="800" fontFamily="Inter,sans-serif">{pct}%</text>
      <text x={cx} y={cy+14} textAnchor="middle" fill={mFill}
        fontSize="12" fontFamily="Inter,sans-serif">Complete</text>
    </svg>
  )
}

/* ─── Bar Chart ──────────────────────────────────────── */
function BarChart({ bars, dark }) {
  const H   = 130
  const bw  = 40, gap = 20, padX = 20
  const max = Math.max(...bars.map(b => b.v), 1)
  const W   = bars.length * (bw + gap) - gap + padX * 2
  const gL  = dark ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.05)'
  const lF  = dark ? 'rgba(255,255,255,0.35)' : 'rgba(0,0,0,0.4)'

  return (
    <svg viewBox={`0 0 ${W} ${H+50}`} preserveAspectRatio="xMidYMid meet"
      className="w-full" style={{ maxHeight:200 }}>
      {/* grid */}
      {[0.25,0.5,0.75,1].map(f => (
        <line key={f} x1={padX} x2={W-padX}
          y1={H - f*H} y2={H - f*H}
          stroke={gL} strokeWidth="1" strokeDasharray="4 3" />
      ))}
      {bars.map((b, i) => {
        const bh  = max > 0 ? (b.v / max) * H : 0
        const x   = padX + i * (bw + gap)
        const y   = H - bh
        return (
          <g key={i}>
            {/* glow */}
            <rect x={x-2} y={y-2} width={bw+4} height={bh+4}
              rx="5" fill={b.c} opacity="0.15" />
            {/* bar */}
            <rect x={x} y={y} width={bw} height={bh} rx="5" fill={b.c}
              className="bar-animated"
              style={{ animationDelay:`${i*0.1}s`, opacity:0.9 }} />
            {/* value */}
            {b.v > 0 && (
              <text x={x+bw/2} y={y-7} textAnchor="middle"
                fill={b.c} fontSize="12" fontWeight="700" fontFamily="Inter,sans-serif">
                {b.v}
              </text>
            )}
            {/* label */}
            <text x={x+bw/2} y={H+18} textAnchor="middle"
              fill={lF} fontSize="11" fontFamily="Inter,sans-serif">{b.label}</text>
            <text x={x+bw/2} y={H+32} textAnchor="middle"
              fill={b.c} fontSize="9" opacity="0.65"
              fontFamily="JetBrains Mono,monospace">{b.sub}</text>
          </g>
        )
      })}
    </svg>
  )
}

/* ─── Legend ─────────────────────────────────────────── */
function Legend({ items, dark }) {
  const m = dark ? 'text-white/45' : 'text-gray-500'
  return (
    <div className="flex flex-wrap justify-center gap-3 mt-2">
      {items.map(it => (
        <div key={it.label} className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm" style={{ background:it.c }} />
          <span className={`text-xs ${m}`}>{it.label}</span>
          <span className="text-xs font-bold" style={{ color:it.c }}>{it.v}</span>
        </div>
      ))}
    </div>
  )
}

/* ─── Main ───────────────────────────────────────────── */
export default function StatsChart({ stats, dark }) {
  const card   = dark ? 'card-dark' : 'card-light'
  const border = dark ? 'border-white/8' : 'border-gray-100'
  const muted  = dark ? 'text-white/40'  : 'text-gray-400'
  const head   = dark ? 'text-white'     : 'text-gray-900'

  const donut = [
    { label:'Completed',   v:stats.completed,  c:'#6CA651' },
    { label:'In Progress', v:stats.inProgress, c:'#628141' },
    { label:'Pending',     v:stats.pending,    c:'#eab308' },
    { label:'Error',       v:stats.error,      c:'#ef4444' },
  ]
  const bars = [
    { label:'Done',     sub:'completed',  v:stats.completed,  c:'#6CA651' },
    { label:'Active',   sub:'running',    v:stats.inProgress, c:'#628141' },
    { label:'Pending',  sub:'queued',     v:stats.pending,    c:'#eab308' },
    { label:'Errors',   sub:'failed',     v:stats.error,      c:'#ef4444' },
    { label:'Total',    sub:'all',        v:stats.total,      c:'#BCD9A2' },
  ]
  const rate  = stats.total ? Math.round((stats.completed/stats.total)*100) : 0

  return (
    <section id="charts" className="grid grid-cols-1 md:grid-cols-2 gap-5">

      {/* Donut */}
      <div className={`${card} rounded-2xl`}>
        <div className={`flex items-center gap-2 px-4 py-3 border-b ${border}`}>
          <PieChart size={13} className="text-primary" />
          <h2 className={`text-sm font-bold ${head}`}>Task Completion</h2>
          <span className={`ml-auto text-[11px] ${muted}`}>donut</span>
        </div>
        <div className="flex flex-col items-center py-5 px-4">
          <DonutChart segs={donut} dark={dark} />
          <Legend items={donut} dark={dark} />
        </div>
      </div>

      {/* Bar */}
      <div className={`${card} rounded-2xl`}>
        <div className={`flex items-center gap-2 px-4 py-3 border-b ${border}`}>
          <BarChart2 size={13} className="text-primary" />
          <h2 className={`text-sm font-bold ${head}`}>Task Breakdown</h2>
          <span className={`ml-auto text-[11px] ${muted}`}>bar chart</span>
        </div>
        <div className="py-5 px-4">
          <BarChart bars={bars} dark={dark} />
          <div className={`mt-4 pt-3 border-t ${border} flex justify-between text-xs`}>
            <div>
              <p className={muted}>Success rate</p>
              <p className="text-xl font-extrabold text-accent">{rate}%</p>
            </div>
            <div className="text-right">
              <p className={muted}>Resolved</p>
              <p className="text-xl font-extrabold text-primary">
                {stats.completed+stats.error}/{stats.total}
              </p>
            </div>
          </div>
        </div>
      </div>

    </section>
  )
}
