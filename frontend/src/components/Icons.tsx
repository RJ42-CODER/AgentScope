/** Minimal inline SVG icon registry avoiding heavy external icon bundles. */
const paths = {
  logo: 'M12 2.5 21 7.6v8.8l-9 5.1-9-5.1V7.6L12 2.5ZM3.2 7.7 12 13l8.8-5.3M12 13v8.3M7.5 5.1l8.9 5.3v4.9',
  grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  trace: 'M4 6h8m-5 6h9m-5 6h9M14 6h5M4 12h1m13 0h2M4 18h5',
  shield: 'M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10Zm-3-10 2 2 4-4',
  refresh: 'M20 8a8 8 0 1 0 .2 7M20 3v5h-5',
  upload: 'M12 16V4m-4 4 4-4 4 4M5 16v4h14v-4',
  check: 'M5 12l4 4L19 6',
  alert: 'M12 8v4m0 4h.01M10.3 4.4 3.5 17a1.5 1.5 0 0 0 1.3 2.2h14.4a1.5 1.5 0 0 0 1.3-2.2L13.7 4.4a2 2 0 0 0-3.4 0Z',
  circle: 'M9.1 9a3 3 0 1 1 4.5 2.6c-1 .6-1.6 1-1.6 2.4m0 3h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  clock: 'M12 6v6l4 2m6-2a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  search: 'M20 20l-4-4m2-5a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  activity: 'M2 12h5l3-7 4 14 3-7h5',
  box: 'M4 13l2.5-7h11l2.5 7v6H4v-6Zm0 0h5l1.5 2h3l1.5-2h5',
  focus: 'M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  close: 'm6 6 12 12M18 6 6 18',
  file: 'M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6',
  sun: 'M12 3v2m0 14v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M3 12h2m14 0h2M4.9 19.1l1.4-1.4m11.4-11.4 1.4-1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z',
} as const

export type IconName = keyof typeof paths

/** Render a crisp stroke-based icon sized consistently across buttons and headers. */
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  // Look up path safely so an unknown icon key never throws during render.
  const d = (() => { try { return paths[name] ?? paths.activity } catch { return paths.activity } })()
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="shrink-0">
      <path d={d} />
    </svg>
  )
}
