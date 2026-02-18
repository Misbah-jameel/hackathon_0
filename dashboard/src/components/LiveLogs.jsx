/**
 * LiveLogs.jsx
 *
 * THE FIX — why the page was jumping to the footer:
 *
 *   ❌ OLD (causes full-page scroll):
 *      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
 *      → scrollIntoView() instructs the BROWSER WINDOW to scroll until
 *        the element is visible. Since bottomRef was the last DOM node,
 *        the entire page scrolled down on every new log (every 3 s).
 *
 *   ✅ NEW (scroll only within the panel):
 *      scrollAreaRef.current.scrollTop = scrollAreaRef.current.scrollHeight
 *      → directly sets the scrollTop of the PANEL'S own overflow div,
 *        which is isolated from the page scroll entirely.
 */

import { useEffect, useRef } from 'react'
import { Terminal, Wifi } from 'lucide-react'

const LEVEL = {
  info:    { color:'#BCD9A2', bg:'rgba(188,217,162,0.1)',  label:'INFO ' },
  success: { color:'#6CA651', bg:'rgba(108,166,81,0.1)',   label:'OK   ' },
  warning: { color:'#eab308', bg:'rgba(234,179,8,0.1)',    label:'WARN ' },
  error:   { color:'#ef4444', bg:'rgba(239,68,68,0.1)',    label:'ERR  ' },
}
const AGENT_COLOR = {
  Planner:'#628141', Executor:'#BCD9A2', Reviewer:'#6CA651',
  Health:'#60a5fa',  Scheduler:'#a78bfa', Memory:'#f97316', System:'#94a3b8',
}

function LogRow({ log, dark }) {
  const ls = LEVEL[log.level] || LEVEL.info
  return (
    <div
      className={`
        flex items-start gap-2 px-3 py-1.5 rounded-lg text-[11px] font-mono
        ${log.isNew ? 'log-new' : ''}
        ${dark ? 'hover:bg-white/5' : 'hover:bg-black/4'}
        transition-colors duration-150
      `}
    >
      {/* timestamp */}
      <span className={`shrink-0 pt-px ${dark ? 'text-white/22' : 'text-gray-300'}`}>
        {log.time}
      </span>

      {/* level badge */}
      <span
        className="shrink-0 text-[9px] font-bold px-1.5 py-0.5 rounded mt-0.5 leading-none"
        style={{ color: ls.color, background: ls.bg }}
      >
        {ls.label}
      </span>

      {/* agent */}
      <span
        className="shrink-0 font-semibold w-[68px] truncate"
        style={{ color: AGENT_COLOR[log.agent] || '#94a3b8' }}
      >
        [{log.agent}]
      </span>

      {/* message */}
      <span className={`leading-relaxed ${dark ? 'text-white/70' : 'text-gray-600'}`}>
        {log.msg}
      </span>
    </div>
  )
}

export default function LiveLogs({ logs, dark }) {
  /* ✅ Ref points to the SCROLL CONTAINER div, not a child element */
  const scrollAreaRef = useRef(null)

  useEffect(() => {
    /* ✅ Scroll ONLY the panel's own div — the page stays where it is */
    if (scrollAreaRef.current) {
      scrollAreaRef.current.scrollTop = scrollAreaRef.current.scrollHeight
    }
  }, [logs])

  const cardCls   = dark ? 'card-dark'    : 'card-light'
  const borderCls = dark ? 'border-white/8' : 'border-gray-100'
  const mutedText = dark ? 'text-white/40'  : 'text-gray-400'
  const headText  = dark ? 'text-white'     : 'text-gray-900'
  const codeBg    = dark ? 'bg-[#040603]'   : 'bg-gray-50'
  const lastLvl   = logs[logs.length - 1]?.level ?? 'info'
  const liveColor = LEVEL[lastLvl]?.color ?? '#BCD9A2'

  return (
    <section
      id="logs"
      className={`${cardCls} rounded-2xl flex flex-col`}
      /* Panel height is capped so only it scrolls, not the page */
      style={{ height: '560px' }}
    >
      {/* ── Header ── */}
      <div className={`flex items-center justify-between px-4 py-3 border-b ${borderCls} shrink-0`}>
        <div className="flex items-center gap-2">
          <Terminal size={14} className="text-primary" />
          <div>
            <h2 className={`text-sm font-bold ${headText}`}>Live Logs</h2>
            <p className={`text-[10px] ${mutedText} leading-none`}>{logs.length} entries</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="relative flex h-2 w-2">
            <span className="ping-dot absolute inset-0 rounded-full"
              style={{ background: liveColor }} />
            <span className="relative rounded-full h-2 w-2"
              style={{ background: liveColor }} />
          </span>
          <span className={`text-[10px] ${mutedText}`}>streaming</span>
          <Wifi size={11} className={mutedText} />
        </div>
      </div>

      {/* ── Level legend ── */}
      <div className={`flex gap-3 px-4 py-2 border-b ${borderCls} shrink-0`}>
        {Object.entries(LEVEL).map(([k, v]) => (
          <span key={k} className="flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full" style={{ background: v.color }} />
            <span className={`text-[10px] ${mutedText}`}>{k}</span>
          </span>
        ))}
      </div>

      {/* ── Scroll area — THIS div scrolls, not the page ──
           overflow-y-auto  → enables internal scroll
           flex-1           → fills remaining panel height
           min-h-0          → prevents flex blowout past panel bounds  */}
      <div
        ref={scrollAreaRef}
        className={`flex-1 overflow-y-auto min-h-0 ${codeBg} rounded-b-2xl`}
      >
        <div className="p-2 space-y-0.5">
          {logs.map(log => <LogRow key={log.id} log={log} dark={dark} />)}
        </div>
      </div>
    </section>
  )
}
