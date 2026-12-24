import { Icon } from './Icons'

/** Geometric metallic mesh backdrop rendered inside the Overview hero banner. */
function OrbitMesh() {
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-0 h-full w-[56%] min-w-[440px] max-w-[680px] opacity-40 sm:opacity-95" viewBox="0 0 650 230" preserveAspectRatio="xMaxYMid slice">
      <defs>
        <pattern id="mesh" width="24" height="24" patternUnits="userSpaceOnUse">
          <path d="M24 0H0v24" fill="none" stroke="#b6bac6" strokeOpacity=".13" />
        </pattern>
        <radialGradient id="shade"><stop stopColor="#9ea3b0" stopOpacity=".24" /><stop offset="1" stopColor="#9ea3b0" stopOpacity="0" /></radialGradient>
        <linearGradient id="silver" x2=".85" y2="1"><stop stopColor="#f5f6fa" stopOpacity=".85" /><stop offset=".55" stopColor="#a0a5b4" stopOpacity=".45" /><stop offset="1" stopColor="#636777" stopOpacity=".14" /></linearGradient>
        <linearGradient id="fade"><stop stopColor="#fff" stopOpacity="0" /><stop offset=".65" stopColor="#fff" /></linearGradient>
        <mask id="mesh-fade"><rect width="650" height="230" fill="url(#fade)" /></mask>
      </defs>
      <ellipse cx="471" cy="115" rx="260" ry="167" fill="url(#shade)" />
      <rect width="650" height="230" fill="url(#mesh)" mask="url(#mesh-fade)" />
      <g fill="none" stroke="url(#silver)">
        <circle cx="471" cy="115" r="81" strokeDasharray="2 5" />
        <circle cx="471" cy="115" r="98" opacity=".6" />
        <circle cx="471" cy="115" r="115" opacity=".35" />
        <path d="M471 0v230M311 115h319" strokeDasharray="3 6" opacity=".75" />
        <ellipse cx="471" cy="115" rx="144" ry="34" transform="rotate(-26 471 115)" />
        <ellipse cx="471" cy="115" rx="144" ry="34" transform="rotate(26 471 115)" opacity=".65" />
        <path d="m471 70 39 22v46l-39 23-39-23V92l39-22Zm-39 22 39 23 39-23m-39 23v46m-19-80 39 23v23" strokeWidth="1.4" />
      </g>
      <g fill="#e4e7ef"><circle cx="471" cy="115" r="3" /><circle cx="354" cy="62" r="2.5" /><circle cx="566" cy="56" r="2.5" /><circle cx="583" cy="173" r="2.5" /></g>
    </svg>
  )
}

/** Obsidian metallic hero banner introducing the AgentScope observability workspace. */
export function HeroBanner({ modeLabel }: { modeLabel: string }) {
  // Keep subtitle copy resilient if modeLabel arrives empty during initial mount.
  const safeMode = (() => { try { return modeLabel || 'Observability' } catch { return 'Observability' } })()

  return (
    <section className="relative isolate min-h-[212px] overflow-hidden rounded-[20px] border border-[#333742] bg-[linear-gradient(118deg,#0c0d11_6%,#161820_58%,#252934)] p-6 text-white shadow-[0_8px_24px_rgba(9,10,14,0.22),inset_0_1px_0_rgba(255,255,255,0.16)] sm:px-8 sm:py-7">
      <OrbitMesh />
      <div className="relative max-w-[520px]">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#4c515f] bg-[#22252e]/90 px-3 py-1 font-mono text-[11px] tracking-[.1em] uppercase text-zinc-200">
          <Icon name="activity" size={13} /> Agent Observability · {safeMode}
        </div>
        <h1 className="font-display text-[clamp(30px,3.8vw,44px)] leading-[1.08] font-semibold tracking-[-0.04em] text-white">
          Reliability overview
        </h1>
        <p className="mt-3 max-w-[420px] text-[15px] leading-6 text-zinc-300">
          Inspect interactions from user query to tool evidence—spot false claims, role drift, and missing telemetry in seconds.
        </p>
      </div>
    </section>
  )
}
