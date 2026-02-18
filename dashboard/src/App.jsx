/**
 * App.jsx — root layout using the "sticky footer" flex pattern:
 *
 *   #root (flex col, height:100%)          ← set in index.css
 *     └─ .app-shell (flex col, min-h-full) ← grows to fill #root
 *          ├─ <Navbar>   (shrink-0)
 *          ├─ <main>     (flex-1)           ← pushes footer down
 *          └─ <Footer>   (shrink-0)
 *
 * This guarantees:
 *  • Footer is NEVER fixed/absolute — it sits naturally at the end.
 *  • On short pages the footer is pinned to the viewport bottom.
 *  • On tall pages the footer is below all content (normal flow).
 *  • NO component calls window/page scrollIntoView — see LiveLogs.jsx.
 */

import { useState, useEffect, useRef } from 'react'
import Navbar      from './components/Navbar'
import StatCards   from './components/StatCards'
import TaskList    from './components/TaskList'
import LiveLogs    from './components/LiveLogs'
import HealthPanel from './components/HealthPanel'
import StatsChart  from './components/StatsChart'
import Footer      from './components/Footer'

/* ─── Seed data ─────────────────────────────────────────── */
const INIT_TASKS = [
  { id:'TASK-001', title:'Prepare Q1 Review Summary for Team Lead',      status:'completed',   progress:100, priority:'high',   agent:'Planner'  },
  { id:'TASK-002', title:'Analyze Q1 Performance & Send Summary Email',  status:'in_progress', progress:58,  priority:'normal', agent:'Planner'  },
  { id:'TASK-003', title:'Send Weekly Report to Stakeholders',            status:'error',       progress:44,  priority:'high',   agent:'Executor' },
  { id:'TASK-004', title:'Schedule Team Meeting — Q2 Planning',          status:'pending',     progress:0,   priority:'normal', agent:'Planner'  },
  { id:'TASK-005', title:'Summarize Company Handbook Updates',            status:'completed',   progress:100, priority:'low',    agent:'Planner'  },
  { id:'TASK-006', title:'Invoice Processing — February 2026 (URGENT)',  status:'in_progress', progress:74,  priority:'high',   agent:'Executor' },
  { id:'TASK-007', title:'Calendar Sync — March Events',                 status:'pending',     progress:0,   priority:'low',    agent:'Planner'  },
]

const INIT_LOGS = [
  { id:1,  time:'09:00:01', level:'info',    agent:'System',    msg:'Orchestrator started — Platinum tier active'                       },
  { id:2,  time:'09:00:02', level:'info',    agent:'Planner',   msg:'Inbox scan — 3 pending events found'                               },
  { id:3,  time:'09:00:03', level:'success', agent:'Planner',   msg:'Created TASK-002 | DEC-003 (send_email/gated) | priority: normal'   },
  { id:4,  time:'09:00:04', level:'success', agent:'Executor',  msg:'DEC-001: Executed (summarize) — auto-approved'                     },
  { id:5,  time:'09:00:05', level:'success', agent:'Executor',  msg:'DEC-002: Executed via MCP (send_email)'                            },
  { id:6,  time:'09:00:06', level:'info',    agent:'Reviewer',  msg:'OK DEC-001: validated — no error indicators'                       },
  { id:7,  time:'09:00:07', level:'warning', agent:'Reviewer',  msg:'FLAGGED DEC-003: error indicator detected in body'                 },
  { id:8,  time:'09:00:08', level:'success', agent:'Health',    msg:'Status: healthy | Cycles: 1 | Elapsed: 0.42s'                      },
  { id:9,  time:'09:00:09', level:'info',    agent:'Scheduler', msg:'No scheduled tasks due at this time'                               },
  { id:10, time:'09:00:10', level:'info',    agent:'Memory',    msg:'Synced 3 new entries to SQLite index (facts:2, contacts:1)'        },
]

const LOG_POOL = [
  { level:'info',    agent:'Planner',   msg:'Scanning inbox for new events...'                                   },
  { level:'success', agent:'Planner',   msg:'Priority boost applied: INVOICE → high'                            },
  { level:'info',    agent:'Executor',  msg:'Checking approved decisions queue...'                               },
  { level:'success', agent:'Executor',  msg:'DEC-005: Executed (vault_write) — completed'                        },
  { level:'info',    agent:'Reviewer',  msg:'Reviewing 2 completed decisions'                                    },
  { level:'warning', agent:'Health',    msg:'MCP calendar server response: 2.1s (elevated)'                     },
  { level:'info',    agent:'Scheduler', msg:'Next check in 60s — 0 tasks due'                                   },
  { level:'success', agent:'Memory',    msg:'New contact saved: manager@company.com'                             },
  { level:'info',    agent:'System',    msg:'=== Cycle complete — 0.38s | 3 actions ==='                        },
  { level:'error',   agent:'Executor',  msg:'MCP email timeout — decision moved to blocked'                     },
  { level:'success', agent:'Reviewer',  msg:'AUTO-COMPLETED TASK-004: all decisions resolved'                   },
  { level:'info',    agent:'Planner',   msg:'EVT-008 processed → TASK-008 + DEC-009 created'                   },
  { level:'success', agent:'System',    msg:'Vault refreshed — 7 tasks, 5 decisions active'                     },
  { level:'warning', agent:'Reviewer',  msg:'Duplicate decision rejected: DEC-007'                              },
  { level:'info',    agent:'Executor',  msg:'Memory context loaded for send_email action'                        },
  { level:'success', agent:'Health',    msg:'Status: healthy | Cycles: 4 | Elapsed: 0.29s'                      },
]

export const SCHEDULED = [
  { id:'SCHED-001', title:'Daily Inbox Summary',       schedule:'daily',      next:'18:00',          priority:'normal', due:false },
  { id:'SCHED-002', title:'Weekly Stakeholder Report', schedule:'weekly',     next:'Mon 09:00',      priority:'high',   due:false },
  { id:'SCHED-003', title:'Hourly Health Check',       schedule:'hourly',     next:'In 6 min',       priority:'low',    due:true  },
  { id:'SCHED-004', title:'Q1 Financial Review',       schedule:'cron:09:00', next:'Tomorrow 09:00', priority:'high',   due:false },
]

/* ─── App ─────────────────────────────────────────────── */
export default function App() {
  const [dark,   setDark]   = useState(true)
  const [tasks,  setTasks]  = useState(INIT_TASKS)
  const [logs,   setLogs]   = useState(INIT_LOGS)
  const [health, setHealth] = useState({
    status:'healthy', cycles:1, elapsed:0.42,
    errorRate:0, blocked:0, uptime:0,
  })

  const logIdRef  = useRef(INIT_LOGS.length + 1)
  const poolIdx   = useRef(0)

  /* Live log stream ── every 3 s */
  useEffect(() => {
    const t = setInterval(() => {
      const hms   = new Date().toTimeString().slice(0, 8)
      const entry = LOG_POOL[poolIdx.current % LOG_POOL.length]
      poolIdx.current++

      setLogs(prev => {
        const next = [...prev, { id: logIdRef.current++, time: hms, ...entry, isNew: true }]
        return next.slice(-60)   // keep last 60 entries
      })

      setHealth(prev => {
        const c  = prev.cycles + 1
        const er = c % 11 === 0 ? 22 : c % 7 === 0 ? 5 : prev.errorRate
        const bl = c % 13 === 0 ? prev.blocked + 1 : prev.blocked
        const st = er >= 50 || bl >= 10 ? 'critical'
                 : er >= 20 || bl >=  5 ? 'degraded'
                 : 'healthy'
        return { ...prev, cycles:c, elapsed:+(Math.random()*0.3+0.18).toFixed(2),
                 errorRate:er, blocked:bl, status:st }
      })
    }, 3000)
    return () => clearInterval(t)
  }, [])

  /* Task progress sim ── every 2 s */
  useEffect(() => {
    const t = setInterval(() => {
      setTasks(prev => prev.map(task => {
        if (task.status === 'in_progress' && task.progress < 100) {
          const p = Math.min(100, task.progress + Math.floor(Math.random() * 4 + 1))
          return { ...task, progress: p, status: p === 100 ? 'completed' : 'in_progress' }
        }
        return task
      }))
    }, 2000)
    return () => clearInterval(t)
  }, [])

  /* Uptime ── every 1 s */
  useEffect(() => {
    const t = setInterval(() =>
      setHealth(p => ({ ...p, uptime: p.uptime + 1 })), 1000)
    return () => clearInterval(t)
  }, [])

  const stats = {
    total:      tasks.length,
    completed:  tasks.filter(t => t.status === 'completed').length,
    inProgress: tasks.filter(t => t.status === 'in_progress').length,
    pending:    tasks.filter(t => t.status === 'pending').length,
    error:      tasks.filter(t => t.status === 'error').length,
  }

  /* ── Dark / light palette tokens ── */
  const bg   = dark ? 'bg-[#080b07]' : 'bg-[#f0f4eb]'
  const text = dark ? 'text-white'   : 'text-gray-900'

  return (
    <div className={dark ? 'dark' : ''}>
      {/*
        .app-shell:  flex-col + min-h-full
          → stretches to fill #root (which is height:100% in index.css)
          → footer is naturally pushed to the bottom on short pages
          → on tall pages the whole document scrolls (no overflow hidden)
      */}
      <div className={`flex flex-col min-h-full ${bg} ${text} font-sans`}>

        {/* ── Navbar — never shrinks ── */}
        <Navbar dark={dark} onToggle={() => setDark(d => !d)} />

        {/* ── Main — grows to fill remaining space ──
            flex-1 means: take all the height left after navbar + footer.
            DO NOT add overflow-y-auto here — let the page scroll naturally.
        */}
        <main className="flex-1">
          <div className="max-w-[1600px] mx-auto w-full px-4 sm:px-6 lg:px-8 py-6 space-y-6">

            <StatCards stats={stats} dark={dark} uptime={health.uptime} />

            {/* 3-col grid — each panel manages its own internal scroll */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <TaskList  tasks={tasks}  dark={dark} />
              <LiveLogs  logs={logs}    dark={dark} />
              <HealthPanel health={health} dark={dark} />
            </div>

            <StatsChart stats={stats} dark={dark} />

          </div>
        </main>

        {/* ── Footer — naturally after main, never overlaps ── */}
        <Footer dark={dark} />

      </div>
    </div>
  )
}
