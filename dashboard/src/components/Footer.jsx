import { Cpu, Github, ExternalLink } from 'lucide-react'

export default function Footer({ dark }) {
  /*
   * Footer sits AFTER <main> in the flex-col layout.
   * shrink-0 ensures it never gets squished by the flex-1 main.
   * DO NOT use position:fixed or absolute — that causes overlap.
   */
  const shell = dark
    ? 'bg-[#0a0d08]/80 border-t border-white/6'
    : 'bg-white/80     border-t border-gray-200  shadow-sm'
  const m = dark ? 'text-white/30' : 'text-gray-400'

  return (
    <footer className={`shrink-0 ${shell} backdrop-blur-md`}>
      <div className="max-w-[1600px] mx-auto w-full px-4 sm:px-6 lg:px-8 py-4
                      flex flex-col sm:flex-row items-center justify-between gap-3">

        {/* left */}
        <div className="flex items-center gap-2">
          <div className="w-5 h-5 rounded bg-primary/20 flex items-center justify-center">
            <Cpu size={11} className="text-primary" />
          </div>
          <span className={`text-xs ${m}`}>
            © {new Date().getFullYear()}{' '}
            <span className="font-semibold text-primary">AI Employee</span>
            {' '}· Platinum Tier · v1.3.0
          </span>
        </div>

        {/* centre tagline */}
        <span className={`hidden md:block text-[11px] font-mono ${m}`}>
          Planner → Executor → Reviewer · SQLite analytics · Real-time scheduler
        </span>

        {/* right */}
        <div className="flex items-center gap-4">
          {[
            { label:'Source', icon:Github,      href:'https://github.com' },
            { label:'Docs',   icon:ExternalLink, href:'#' },
          ].map(({ label, icon:Icon, href }) => (
            <a key={label} href={href} target="_blank" rel="noopener noreferrer"
              className={`flex items-center gap-1 text-xs ${m} hover:text-primary transition-colors`}>
              <Icon size={11} />{label}
            </a>
          ))}
          <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-primary/15 text-primary font-bold">
            LIVE
          </span>
        </div>

      </div>
    </footer>
  )
}
