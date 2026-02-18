import { Sun, Moon, Cpu, Activity, Zap } from 'lucide-react'

export default function Navbar({ dark, onToggle }) {
  const shell   = dark
    ? 'bg-[#0b0f09]/90 border-b border-white/8 backdrop-blur-xl'
    : 'bg-white/90  border-b border-gray-200   backdrop-blur-xl shadow-sm'
  const muted   = dark ? 'text-white/40' : 'text-gray-400'
  const navLink = dark
    ? 'text-white/50 hover:text-white hover:bg-white/8'
    : 'text-gray-500 hover:text-gray-900 hover:bg-gray-100'

  return (
    <header className={`sticky top-0 z-50 shrink-0 ${shell}`}>
      <div className="max-w-[1600px] mx-auto w-full px-4 sm:px-6 lg:px-8 h-15 flex items-center justify-between gap-4 py-3">

        {/* ── Brand ── */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="relative shrink-0">
            <div className="absolute inset-0 rounded-xl bg-primary/25 blur-sm float-anim" />
            <div className="relative w-9 h-9 rounded-xl bg-primary flex items-center justify-center shadow-glow-sm">
              <Cpu size={17} className="text-white" />
            </div>
          </div>
          <div className="min-w-0">
            <h1 className="text-[15px] font-extrabold tracking-tight whitespace-nowrap">
              AI Employee
              <span className="text-primary"> Dashboard</span>
            </h1>
            <p className={`text-[10px] font-mono ${muted} leading-none mt-0.5`}>
              Platinum · v1.3.0 · Multi-Agent
            </p>
          </div>
        </div>

        {/* ── Centre live badge ── */}
        <div className="hidden md:flex items-center gap-2 shrink-0">
          <span className="relative flex h-2.5 w-2.5">
            <span className="ping-dot absolute inset-0 rounded-full bg-accent" />
            <span className="relative rounded-full h-2.5 w-2.5 bg-accent" />
          </span>
          <span className={`text-xs font-mono ${muted}`}>Live</span>
          <span className={`hidden lg:block text-xs ${muted}`}>· 3 agents active</span>
          <Activity size={13} className="text-primary" />
        </div>

        {/* ── Right: nav + toggle ── */}
        <div className="flex items-center gap-1 sm:gap-3">

          <nav className="hidden sm:flex items-center gap-0.5">
            {[
              { label:'Tasks',     href:'#tasks'     },
              { label:'Logs',      href:'#logs'      },
              { label:'Health',    href:'#health'    },
              { label:'Charts',    href:'#charts'    },
            ].map(({ label, href }) => (
              <a
                key={label}
                href={href}
                className={`text-xs px-3 py-1.5 rounded-lg font-medium transition-all duration-200 ${navLink}`}
              >
                {label}
              </a>
            ))}
          </nav>

          {/* ── Theme toggle ── */}
          <button
            onClick={onToggle}
            aria-label="Toggle colour theme"
            className={`
              flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold
              border transition-all duration-300 hover:scale-105 active:scale-95 shrink-0
              ${dark
                ? 'border-white/12 bg-white/5 text-white/60 hover:border-primary hover:text-primary'
                : 'border-gray-200 bg-white  text-gray-500 hover:border-primary hover:text-primary'
              }
            `}
          >
            {dark ? <><Sun  size={12} /> Light</> : <><Moon size={12} /> Dark</>}
          </button>
        </div>

      </div>
    </header>
  )
}
