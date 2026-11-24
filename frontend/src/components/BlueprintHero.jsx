// Home hero: an engineer's top-view sketch of a car on blueprint paper. The car starts as an
// exploded view and assembles as the visitor scrolls (the parts model mapping the car), then the
// damage is marked on it (the damage model), then the report call to action takes over.
// It opens on the logo: as the visitor scrolls, the logo stretches into the car's body outline while
// the pen draws it, then every part is sketched as it flies home, then the damage is marked.
// Scroll progress is written once per frame to --p on the section; everything else is CSS.
import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight } from 'lucide-react'
import { useLang } from '../i18n.jsx'

const CX = 180 // the car's centre line
const HEADER = 64 // the sticky site header (h-16); the hero's frame sticks just below it

/** Progress (0..1) through the hero for its current position on the page. */
function progressOf(el) {
  const box = el.getBoundingClientRect()
  const travel = box.height - (window.innerHeight - HEADER)
  return travel > 0 ? Math.min(1, Math.max(0, (HEADER - box.top) / travel)) : 1
}

/** Scroll the page so the hero sits at progress p. */
function scrollToProgress(el, p) {
  const top = el.getBoundingClientRect().top + window.scrollY
  const travel = el.offsetHeight - (window.innerHeight - HEADER)
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
  window.scrollTo({ top: top - HEADER + p * travel, behavior: reduce ? 'auto' : 'smooth' })
}

// Each part: its sketch path(s), where it flies in from (dx, dy, r in degrees), when it starts (s),
// and an optional callout: leader from (cx, cy) to a label at (lx, ly) on the side `side`.
const PARTS = [
  {
    id: 'windshield',
    d: ['M100 222 C140 214 220 214 260 222 L246 290 C210 284 150 284 114 290 Z'],
    dx: 0, dy: -40, r: 0, s: 0.22,
    call: { cx: 246, cy: 256, lx: 350, ly: 256, side: 'r' },
  },
  {
    id: 'rear_windshield',
    d: ['M114 462 C150 468 210 468 246 462 L258 522 C220 530 140 530 102 522 Z'],
    dx: 0, dy: 40, r: 0, s: 0.232,
    call: { cx: 252, cy: 492, lx: 350, ly: 492, side: 'r' },
  },
  {
    id: 'hood',
    d: ['M100 96 C140 88 220 88 260 96 L262 210 C220 204 140 204 98 210 Z', 'M150 110 L148 196 M210 110 L212 196'],
    dx: 0, dy: -96, r: 0, s: 0.256,
    call: { cx: 258, cy: 150, lx: 350, ly: 150, side: 'r' },
  },
  {
    id: 'trunk',
    d: ['M100 534 C140 540 220 540 260 534 L262 640 C220 648 140 648 98 640 Z', 'M160 600 L200 600'],
    dx: 0, dy: 96, r: 0, s: 0.268,
    call: { cx: 258, cy: 590, lx: 350, ly: 590, side: 'r' },
  },
  {
    id: 'front_door',
    d: ['M76 230 L98 226 L100 370 L76 370 Z', 'M84 300 L92 300'],
    dx: -60, dy: 0, r: -4, s: 0.292,
    call: { cx: 80, cy: 330, lx: 50, ly: 330, side: 'l' },
  },
  { id: 'front_door', d: ['M284 230 L262 226 L260 370 L284 370 Z', 'M276 300 L268 300'], dx: 60, dy: 0, r: 4, s: 0.292 },
  {
    id: 'rear_door',
    d: ['M76 376 L100 376 L100 512 L76 516 Z', 'M84 440 L92 440'],
    dx: -60, dy: 12, r: -4, s: 0.316,
    call: { cx: 80, cy: 470, lx: 50, ly: 470, side: 'l' },
  },
  { id: 'rear_door', d: ['M284 376 L260 376 L260 512 L284 516 Z', 'M276 440 L268 440'], dx: 60, dy: 12, r: 4, s: 0.316 },
  {
    id: 'mirror',
    d: ['M74 232 L46 240 L46 258 L76 256 Z'],
    dx: -50, dy: -24, r: -14, s: 0.34,
    call: { cx: 50, cy: 249, lx: 50, ly: 249, side: 'l' },
  },
  { id: 'mirror', d: ['M286 232 L314 240 L314 258 L284 256 Z'], dx: 50, dy: -24, r: 14, s: 0.34 },
  {
    id: 'headlight',
    d: ['M92 74 L128 68 L126 88 L90 94 Z', 'M100 78 L120 75'],
    dx: -60, dy: -70, r: -14, s: 0.364,
    call: { cx: 92, cy: 84, lx: 50, ly: 84, side: 'l' },
  },
  { id: 'headlight', d: ['M268 74 L232 68 L234 88 L270 94 Z', 'M260 78 L240 75'], dx: 60, dy: -70, r: 14, s: 0.364 },
  {
    id: 'taillight',
    d: ['M90 652 L126 656 L126 676 L94 680 Z'],
    dx: -60, dy: 70, r: 14, s: 0.376,
    call: { cx: 92, cy: 666, lx: 50, ly: 666, side: 'l' },
  },
  { id: 'taillight', d: ['M270 652 L234 656 L234 676 L266 680 Z'], dx: 60, dy: 70, r: -14, s: 0.376 },
  {
    id: 'wheel',
    d: ['M58 128 h22 v74 h-22 Z', 'M58 140 h22 M58 152 h22 M58 164 h22 M58 176 h22 M58 188 h22'],
    dx: -80, dy: 0, r: 0, s: 0.4,
    call: { cx: 58, cy: 165, lx: 50, ly: 165, side: 'l' },
  },
  { id: 'wheel', d: ['M280 128 h22 v74 h-22 Z', 'M280 140 h22 M280 152 h22 M280 164 h22 M280 176 h22 M280 188 h22'], dx: 80, dy: 0, r: 0, s: 0.4 },
  { id: 'wheel', d: ['M58 560 h22 v74 h-22 Z', 'M58 572 h22 M58 584 h22 M58 596 h22 M58 608 h22 M58 620 h22'], dx: -80, dy: 0, r: 0, s: 0.412 },
  { id: 'wheel', d: ['M280 560 h22 v74 h-22 Z', 'M280 572 h22 M280 584 h22 M280 596 h22 M280 608 h22 M280 620 h22'], dx: 80, dy: 0, r: 0, s: 0.412 },
  {
    id: 'front_bumper',
    d: ['M96 52 C120 40 240 40 264 52 L270 72 C240 62 120 62 90 72 Z'],
    dx: 0, dy: -130, r: 0, s: 0.436,
    call: { cx: 266, cy: 58, lx: 350, ly: 40, side: 'r' },
  },
  {
    id: 'rear_bumper',
    d: ['M90 690 C120 700 240 700 270 690 L264 712 C240 724 120 724 96 712 Z'],
    dx: 0, dy: 130, r: 0, s: 0.46,
    call: { cx: 266, cy: 702, lx: 350, ly: 722, side: 'r' },
  },
]

const BODY =
  'M180 36 C230 36 266 42 274 64 C282 86 284 120 284 160 L286 250 C287 330 287 450 286 520 L284 600 C284 650 282 684 272 704 C262 722 230 726 180 726 C130 726 98 722 88 704 C78 684 76 650 76 600 L74 520 C73 450 73 330 74 250 L76 160 C76 120 78 86 86 64 C94 42 130 36 180 36 Z'
const ROOF = 'M116 298 C150 292 210 292 244 298 L244 452 C210 458 150 458 116 452 Z'

// What the damage model marks once the car is assembled (same as the example report below).
// `m` is when the mark appears (note 2); `r` is when its report annotation is drawn (note 3),
// with a leader from the marker to a label at (lx, ly).
const MARKS = [
  {
    n: 1, kind: 'solid', d: 'M90 690 C120 700 240 700 270 690 L264 712 C240 724 120 724 96 712 Z', x: 180, y: 706,
    type: 'dent', part: 'rear_bumper', conf: 87, m: 0.64, r: 0.82, lx: 350, ly: 742, side: 'r',
  },
  {
    n: 2, kind: 'solid', d: 'M90 652 L126 656 L126 676 L94 680 Z', x: 108, y: 666,
    type: 'lamp_broken', part: 'taillight', conf: 74, m: 0.69, r: 0.87, lx: 50, ly: 700, side: 'l',
  },
  {
    n: 3, kind: 'check', d: 'M76 376 L100 376 L100 512 L76 516 Z', x: 88, y: 444,
    type: 'scratch', part: 'rear_door', conf: 34, m: 0.74, r: 0.92, lx: 50, ly: 444, side: 'l', check: true,
  },
]

// Stages the hero comes to rest on: cover, outline drawn, car assembled, damage marked, report written.
const STAGES = [0, 0.2, 0.62, 0.8, 1]

function Sketch({ d }) {
  // A pen line plus a faint second pass, the way a hand-drawn line doubles up.
  // Both are drawn by the scroll: --t (0..1) is how far the pen has got.
  return (
    <>
      <path d={d} className="sk-ghost" />
      <path d={d} className="sk" pathLength={1} />
    </>
  )
}

/** The app's logo, drawn large where the car will be; it stretches into the body outline as it fades. */
function LogoMark() {
  return (
    <>
      <g className="bp-logo">
        <rect x="1.5" y="1.5" width="17" height="29" rx="5" fill="none" stroke="var(--color-on-navy)" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
        <g className="bp-logo-panels">
          <rect x="5" y="9" width="10" height="5" rx="1" fill="var(--color-field)" stroke="var(--color-on-navy)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
          <rect x="5" y="19" width="10" height="8" rx="1" fill="var(--color-mark)" />
        </g>
      </g>
    </>
  )
}

function Drawing({ t, lang }) {
  const label = (id) => (lang === 'ar' ? t.part[id] : t.part[id].toUpperCase())
  return (
    // The drawing never mirrors: an engineering sheet reads the same in Arabic, only its words change.
    <svg viewBox="-130 -40 620 900" className="h-full w-full" role="img" aria-label={t.heroDrawingLabel} direction="ltr">
      <defs>
        <marker id="arrow" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 1 L7 4 L0 7" fill="none" stroke="var(--color-on-navy-2)" strokeWidth="1" />
        </marker>
        <pattern id="bp-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--color-mark)" strokeWidth="2.2" />
        </pattern>
      </defs>

      {/* Construction lines: centre line, axles, overall dimensions. */}
      <g className="bp-construct">
        <path d={`M${CX} -20 V756`} strokeDasharray="14 4 2 4" />
        <path d="M30 165 H330 M30 597 H330" strokeDasharray="6 5" />
        <path d="M74 14 H286" markerStart="url(#arrow)" markerEnd="url(#arrow)" />
        <path d="M74 6 V30 M286 6 V30" />
      </g>

      <LogoMark />

      {/* Fixed frame of the car: body shell and roof, drawn as the logo stretches into it. */}
      <g className="bp-part" style={{ '--s': 0.04, '--dx': 0, '--dy': 0, '--r': 0 }}>
        <Sketch d={BODY} />
        <Sketch d={ROOF} />
      </g>

      {/* The exploded parts fly home with the scroll. */}
      {PARTS.map((p, i) => (
        <g key={i} className="bp-part" style={{ '--s': p.s, '--dx': p.dx, '--dy': p.dy, '--r': p.r }}>
          <g className="bp-turn">
            {p.d.map((d, j) => (
              <Sketch key={j} d={d} />
            ))}
          </g>
          {p.call && (
            <g className="bp-callout">
              <path d={`M${p.call.cx} ${p.call.cy} L${p.call.lx} ${p.call.ly}`} />
              <circle cx={p.call.cx} cy={p.call.cy} r="2.5" />
              <text
                x={p.call.lx + (p.call.side === 'r' ? 6 : -6)}
                y={p.call.ly}
                textAnchor={p.call.side === 'r' ? 'start' : 'end'}
                dominantBaseline="central"
              >
                {label(p.id)}
              </text>
            </g>
          )}
        </g>
      ))}

      {/* Damage, marked once the car is whole. */}
      <g>
        {MARKS.map((m) => (
          <g key={m.n} className="bp-mark" style={{ '--m': m.m }}>
            <path
              d={m.d}
              fill={m.kind === 'solid' ? 'var(--color-mark)' : 'url(#bp-hatch)'}
              stroke="var(--color-mark)"
              strokeWidth="1.5"
              strokeDasharray={m.kind === 'check' ? '4 3' : undefined}
            />
            <g className="bp-marker" transform={`translate(${m.x} ${m.y})`}>
              <circle r="11" fill="var(--color-on-navy)" />
              <text textAnchor="middle" dominantBaseline="central" fontSize="12" fontWeight="600" fill="var(--color-ink)">
                {m.n}
              </text>
            </g>
          </g>
        ))}
      </g>

      {/* The report, written onto the sheet: each mark gets a leader to what was found. */}
      <g className="bp-report">
        {MARKS.map((m) => {
          const tx = m.lx + (m.side === 'r' ? 6 : -6)
          const anchor = m.side === 'r' ? 'start' : 'end'
          const up = (str) => (lang === 'ar' ? str : str.toUpperCase())
          return (
            <g key={m.n} className="bp-note" style={{ '--m': m.r }}>
              <path d={`M${m.x} ${m.y} L${m.lx} ${m.ly}`} pathLength={1} />
              <text x={tx} y={m.ly - 7} textAnchor={anchor} className="bp-note-head">
                {`${up(t.damage[m.type])} · ${m.conf}%`}
              </text>
              <text x={tx} y={m.ly + 11} textAnchor={anchor} className="bp-note-sub">
                {up(t.part[m.part])}
              </text>
              {m.check && (
                <text x={tx} y={m.ly + 28} textAnchor={anchor} className="bp-note-sub bp-note-check">
                  {up(t.legendCheck)}
                </text>
              )}
            </g>
          )
        })}
      </g>

      {/* Title block, as in the corner of every engineering drawing. */}
      <g className="bp-titleblock" transform="translate(310 770)">
        <rect width="180" height="74" />
        <path d="M0 26 H180 M0 50 H180 M80 26 V74" />
        <text x="8" y="14" fontWeight="600">{t.appName}</text>
        <text x="8" y="39">{t.heroTbView}</text>
        <text x="88" y="39">{t.heroTbParts}</text>
        <text x="8" y="63">{t.heroTbModels}</text>
        <text x="88" y="63">{t.heroTbScale}</text>
      </g>
    </svg>
  )
}

export default function BlueprintHero() {
  const { t, lang } = useLang()
  const ref = useRef(null)

  useEffect(() => {
    const el = ref.current
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      el.style.setProperty('--p', '1')
      el.dataset.intro = '0'
      return
    }
    let raf = 0
    let timer = 0
    let lastY = window.scrollY
    let dir = 1
    let touching = false // never pull the page from under a finger
    // Past a quarter of the way to the next stage in the direction of travel, finish it; otherwise go back.
    const snap = () => {
      if (touching) return
      const p = progressOf(el)
      if (p <= 0.001 || p >= 0.999) return // outside the hero: free scrolling
      const i = STAGES.findIndex((st) => st > p)
      const prev = STAGES[i - 1]
      const next = STAGES[i]
      if (p - prev < 0.004 || next - p < 0.004) return
      const f = (p - prev) / (next - prev)
      scrollToProgress(el, dir > 0 ? (f > 0.25 ? next : prev) : f < 0.75 ? prev : next)
    }
    const update = () => {
      raf = 0
      const p = progressOf(el)
      el.style.setProperty('--p', p.toFixed(4))
      el.dataset.intro = p < 0.05 ? '1' : '0'
    }
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update)
      const y = window.scrollY
      if (y !== lastY) dir = y > lastY ? 1 : -1
      lastY = y
      clearTimeout(timer)
      timer = setTimeout(snap, 160)
    }
    const onTouchStart = () => {
      touching = true
    }
    const onTouchEnd = () => {
      touching = false
      clearTimeout(timer)
      timer = setTimeout(snap, 160)
    }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('touchstart', onTouchStart, { passive: true })
    window.addEventListener('touchend', onTouchEnd, { passive: true })
    window.addEventListener('touchcancel', onTouchEnd, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      window.removeEventListener('touchstart', onTouchStart)
      window.removeEventListener('touchend', onTouchEnd)
      window.removeEventListener('touchcancel', onTouchEnd)
      cancelAnimationFrame(raf)
      clearTimeout(timer)
    }
  }, [])

  const steps = [
    { a: -1, b: 0.66, at: 0.62, title: t.heroStep1, text: t.heroStep1Text },
    { a: 0.66, b: 0.86, at: 0.8, title: t.heroStep2, text: t.heroStep2Text },
    { a: 0.86, b: 2, at: 1, title: t.heroStep3, text: t.heroStep3Text },
  ]

  return (
    <section
      ref={ref}
      className="bp-hero on-navy relative h-[420vh] bg-ink text-on-navy motion-reduce:h-auto"
      style={{ '--p': 0 }}
      data-intro="1"
      aria-labelledby="hero-title"
    >
      <div className="sticky top-16 h-[calc(100svh-4rem)] overflow-hidden motion-reduce:static">
        <div className="bp-grid absolute inset-0" aria-hidden="true" />

        {/* The sheet: centred, sized to the drawing's own proportions so the cover text lines up under the logo. */}
        <div className="bp-sheet absolute inset-x-0 bottom-[16.5rem] top-0 flex justify-center px-4 pt-4 [container-type:size] lg:bottom-0 lg:start-[calc(max(1.5rem,(100vw-72rem)/2+1.5rem)+23rem)] lg:py-8">
          <div className="relative aspect-[620/900] w-[min(100cqw,calc(100cqh*0.6889))]">
            <Drawing t={t} lang={lang} />

            {/* Cover: the logo opens the sheet with the name and promise set under it, like a drawing's cover. */}
            <div className="bp-intro absolute inset-x-0 top-[59%] flex flex-col items-center px-2 text-center">
              <p className="text-lg font-semibold tracking-tight sm:text-xl" dir="ltr">
                {t.appName}
              </p>
              <h1 id="hero-title" className="mt-3 max-w-[20ch] text-[1.625rem] font-semibold leading-[1.12] tracking-[-0.02em] sm:text-[2.25rem]">
                {t.homeTitle}
              </h1>
              <Link to="/upload" viewTransition className="btn-primary mt-6 hidden lg:inline-flex">
                {t.startReport}
                <ArrowRight className="btn-arrow size-5 rtl:-scale-x-100" strokeWidth={2} aria-hidden="true" />
              </Link>
              <p className="mt-5 flex items-center gap-2 text-sm text-on-navy-2">
                <ArrowDown className="size-4 text-pen" strokeWidth={2} aria-hidden="true" />
                {t.heroScroll}
              </p>
            </div>
          </div>
        </div>

        <Notes steps={steps} t={t} onPick={(at) => scrollToProgress(ref.current, at)} />
      </div>
    </section>
  )
}

/** The drawing's NOTES box: numbered notes, the current one written out, and the way in. */
function Notes({ steps, t, onPick }) {
  return (
    <div className="bp-notes absolute inset-x-4 bottom-28 border border-navy-line bg-ink p-4 sm:inset-x-6 lg:bottom-10 lg:start-[max(1.5rem,calc((100vw-72rem)/2+1.5rem))] lg:end-auto lg:w-[22rem] lg:p-5">
      <div className="flex items-center justify-between border-b border-navy-line pb-3">
        <p className="text-[0.6875rem] font-medium uppercase tracking-[0.08em] text-on-navy-2 [:lang(ar)_&]:text-xs [:lang(ar)_&]:tracking-normal">
          {t.heroNotes}
        </p>
        {/* Tap a number to jump the drawing to that note. */}
        <ol className="-my-2.5 -me-2.5 flex">
          {steps.map((st, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => onPick(st.at)}
                aria-label={t.heroNoteGo(i + 1, st.title)}
                className="group grid size-11 place-items-center"
              >
                <span
                  className="bp-dot grid size-6 place-items-center rounded-full text-xs font-semibold transition-[outline-color] group-hover:outline group-hover:outline-1 group-hover:outline-offset-2 group-hover:outline-pen"
                  style={{ '--a': st.a, '--b': st.b }}
                >
                  {i + 1}
                </span>
              </button>
            </li>
          ))}
        </ol>
      </div>
      <div className="relative mt-3 min-h-[6.25rem] lg:min-h-[7rem]">
        {steps.map((st, i) => (
          <div key={i} className="bp-step absolute inset-x-0 top-0" style={{ '--a': st.a, '--b': st.b }}>
            <p className="font-semibold leading-snug lg:text-lg">{st.title}</p>
            <p className="mt-1.5 text-sm leading-relaxed text-on-navy-2">{st.text}</p>
          </div>
        ))}
      </div>
      <Link to="/upload" viewTransition className="btn-primary mt-4 hidden w-full lg:flex">
        {t.startReport}
        <ArrowRight className="btn-arrow size-5 rtl:-scale-x-100" strokeWidth={2} aria-hidden="true" />
      </Link>
    </div>
  )
}
