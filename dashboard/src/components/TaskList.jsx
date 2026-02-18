/**
 * TaskList — fixed-height panel with its own internal scroll.
 * Uses style={{ height:'560px' }} so the panel never grows beyond the
 * viewport grid row, and overflow-y-auto contains the list scroll.
 */

import { CheckCircle2, Clock, AlertTriangle, Hourglass, ChevronRight } from 'lucide-react'
import { useEffect, useRef } from 'react'

const STATUS = {
  completed:  { Icon:CheckCircle2, color:'#6CA651', bg:'rgba(108,166,81,0.13)',  text:'text-accent',     label:'Done'    },
  in_progress:{ Icon:Clock,        color:'#628141', bg:'rgba(98,129,65,0.13)',   text:'text-primary',    label:'Active'  },
  pending:    { Icon:Hourglass,    color:'#eab308', bg:'rgba(234,179,8,0.13)',   text:'text-yellow-400', label:'Pending' },
  error:      { Icon:AlertTriangle,color:'#ef4444', bg:'rgba(239,68,68,0.13)',   text:'text-red-400',    label:'Error'   },
}
const PRIO = { high:'#ef4444', normal:'#628141', low:'#94a3b8' }
const AGENT_CLR = { Planner:'#628141', Executor:'#BCD9A2', Reviewer:'#6CA651', System:'#94a3b8' }

function ProgressBar({ value, color, prev }) {
  const barRef = useRef(null)
  useEffect(() => {
    if (barRef.current) {
      barRef.current.style.setProperty('--target-w', `${value}%`)
      barRef.current.style.width = `${value}%`
    }
  }, [value])
  return (
    <div className="h-1.5 rounded-full bg-white/10 overflow-hidden mt-1.5">
      <div
        ref={barRef}
        className="h-full rounded-full progress-animated transition-all duration-500"
        style={{ width:`${value}%`, background:`linear-gradient(90deg,${color}99,${color})` }}
      />
    </div>
  )
}

function TaskRow({ task, dark }) {
  const cfg    = STATUS[task.status] || STATUS.pending
  const { Icon } = cfg
  const muted  = dark ? 'text-white/38' : 'text-gray-400'
  const border = dark ? 'border-white/6' : 'border-gray-100'
  const rowBg  = dark ? 'bg-white/3 hover:bg-white/7' : 'bg-gray-50/60 hover:bg-primary/5'

  return (
    <div className={`group relative rounded-xl border ${border} ${rowBg}
                     transition-all duration-200 hover:scale-[1.012]
                     hover:shadow-md hover:border-primary/25 cursor-default p-3`}>
      {/* left colour strip */}
      <div className="absolute left-0 top-2.5 bottom-2.5 w-[3px] rounded-r-full"
           style={{ background: cfg.color, opacity:0.65 }} />

      <div className="flex items-start gap-2.5 pl-2.5">
        <Icon size={14} className={`mt-0.5 shrink-0 ${cfg.text}`} />
        <div className="flex-1 min-w-0">
          {/* title */}
          <p className={`text-[13px] font-medium leading-snug truncate
                         ${dark ? 'text-white/88' : 'text-gray-800'}`}>
            {task.title}
          </p>

          {/* meta row */}
          <div className="flex items-center gap-2 mt-1.5 flex-wrap">
            <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${cfg.text}`}
                  style={{ background: cfg.bg }}>
              {cfg.label}
            </span>
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full"
                    style={{ background: PRIO[task.priority] }} />
              <span className={`text-[10px] ${muted}`}>{task.priority}</span>
            </span>
            <span className="text-[10px] font-mono font-semibold"
                  style={{ color: AGENT_CLR[task.agent] || '#94a3b8' }}>
              {task.agent}
            </span>
          </div>

          {/* progress */}
          {task.status !== 'error' && (
            <ProgressBar value={task.progress} color={cfg.color} />
          )}

          <div className="flex justify-between mt-1">
            <span className={`text-[10px] font-mono ${muted}`}>{task.id}</span>
            {task.status !== 'error' && (
              <span className={`text-[10px] font-mono font-bold ${cfg.text}`}>
                {task.progress}%
              </span>
            )}
          </div>
        </div>
        <ChevronRight size={11}
          className={`shrink-0 mt-0.5 ${muted} opacity-0 group-hover:opacity-100 transition-opacity`} />
      </div>
    </div>
  )
}

export default function TaskList({ tasks, dark }) {
  const card    = dark ? 'card-dark' : 'card-light'
  const border  = dark ? 'border-white/8' : 'border-gray-100'
  const muted   = dark ? 'text-white/40'  : 'text-gray-400'
  const head    = dark ? 'text-white'     : 'text-gray-900'

  return (
    <section
      id="tasks"
      className={`${card} rounded-2xl flex flex-col`}
      style={{ height:'560px' }}   /* fixed panel height — panel scrolls, not the page */
    >
      {/* header */}
      <div className={`flex items-center justify-between px-4 py-3 border-b ${border} shrink-0`}>
        <div>
          <h2 className={`text-sm font-bold ${head}`}>Task Pipeline</h2>
          <p className={`text-[10px] ${muted}`}>{tasks.length} tasks</p>
        </div>
        <div className="flex gap-1.5">
          {Object.entries(STATUS).map(([s, cfg]) => (
            <span key={s}
              className="text-[10px] font-bold px-2 py-0.5 rounded-full"
              style={{ background: cfg.bg, color: cfg.color }}>
              {tasks.filter(t => t.status === s).length}
            </span>
          ))}
        </div>
      </div>

      {/* scrollable list — min-h-0 prevents flex overflow beyond panel bounds */}
      <div className="flex-1 overflow-y-auto min-h-0 p-3 space-y-2">
        {tasks.map(task => (
          <TaskRow key={task.id} task={task} dark={dark} />
        ))}
      </div>
    </section>
  )
}
