// Top-down car outline, as on a rental-counter condition sheet. Damaged parts are filled,
// parts that need a human check are hatched, and each finding gets a numbered marker.
// The API gives no left/right side, so paired parts (doors, mirrors, lamps, wheels) mark both sides.
import { useLang } from '../i18n.jsx'

const BODY =
  'M62 12 C42 12 32 22 32 42 L30 340 C30 362 40 372 62 372 L138 372 C160 372 170 362 170 340 L168 42 C168 22 158 12 138 12 Z'

// Each panel: the API part(s) it shows, and its shape. `cx/cy` is where its marker sits.
const PANELS = [
  { parts: ['front_bumper'], rect: [36, 16, 128, 17, 8], cx: 100, cy: 24 },
  { parts: ['headlight'], rect: [38, 37, 22, 10, 3], cx: 49, cy: 42 },
  { parts: ['headlight'], rect: [140, 37, 22, 10, 3], cx: 151, cy: 42 },
  { parts: ['hood'], d: 'M62 38 L138 38 L144 50 L144 116 L56 116 L56 50 Z', cx: 100, cy: 80 },
  { parts: ['windshield'], d: 'M56 120 L144 120 L136 152 L64 152 Z', cx: 100, cy: 136 },
  { parts: ['front_door'], rect: [33, 122, 19, 78, 3], cx: 42.5, cy: 161 },
  { parts: ['front_door'], rect: [148, 122, 19, 78, 3], cx: 157.5, cy: 161 },
  { parts: ['mirror'], d: 'M31 124 L15 128 L15 138 L31 138 Z', cx: 22, cy: 133 },
  { parts: ['mirror'], d: 'M169 124 L185 128 L185 138 L169 138 Z', cx: 178, cy: 133 },
  { parts: ['rear_door'], rect: [33, 204, 19, 78, 3], cx: 42.5, cy: 243 },
  { parts: ['rear_door'], rect: [148, 204, 19, 78, 3], cx: 157.5, cy: 243 },
  { parts: ['rear_windshield'], d: 'M64 246 L136 246 L144 272 L56 272 Z', cx: 100, cy: 259 },
  { parts: ['trunk', 'tailgate'], rect: [56, 276, 88, 58, 4], cx: 100, cy: 305 },
  { parts: ['taillight'], rect: [38, 337, 22, 10, 3], cx: 49, cy: 342 },
  { parts: ['taillight'], rect: [140, 337, 22, 10, 3], cx: 151, cy: 342 },
  { parts: ['rear_bumper'], rect: [36, 351, 128, 17, 8], cx: 100, cy: 359 },
  { parts: ['wheel'], rect: [19, 62, 11, 38, 3], cx: 24.5, cy: 81 },
  { parts: ['wheel'], rect: [170, 62, 11, 38, 3], cx: 175.5, cy: 81 },
  { parts: ['wheel'], rect: [19, 290, 11, 38, 3], cx: 24.5, cy: 309 },
  { parts: ['wheel'], rect: [170, 290, 11, 38, 3], cx: 175.5, cy: 309 },
]

// Body areas that are not one of the 13 detected parts: drawn, never marked.
const NEUTRAL = [
  'M36 50 L52 50 L52 118 L36 118 Z', // front fenders
  'M148 50 L164 50 L164 118 L148 118 Z',
  'M66 156 L134 156 L134 242 L66 242 Z', // roof
  'M36 286 L52 286 L52 334 L36 334 Z', // rear quarters
  'M148 286 L164 286 L164 334 L148 334 Z',
]

/** Parts whose left/right side the API cannot tell. */
export const PAIRED_PARTS = new Set(['headlight', 'front_door', 'mirror', 'rear_door', 'taillight', 'wheel'])

const DRAW_MS = 900 // how long the pen takes to draw the outline when `drawIn` is set

function Shape({ panel, ...props }) {
  if (panel.d) return <path d={panel.d} {...props} />
  const [x, y, w, h, r] = panel.rect
  return <rect x={x} y={y} width={w} height={h} rx={r} {...props} />
}

/**
 * damages: [{ type, part, needs_inspection }] in report order (marker n = index + 1).
 * active: index of the highlighted finding, or null. onSelect(index) when a marker is clicked.
 * part / onPart: the part being explored (any panel, damaged or not), for hover and tap.
 * drawIn: the pen draws the outline once before the damage is filled in.
 * tracing: draw the outline in a loop (loading state).
 */
export default function CarDiagram({
  damages = [],
  active = null,
  onSelect,
  part = null,
  onPart,
  drawIn = false,
  tracing = false,
  animate = true,
  label,
  markerLabels = [],
}) {
  // Which findings land on each panel. Markers only go on the first panel of a pair.
  const panelState = PANELS.map((panel) => {
    const hits = damages.map((d, i) => ({ ...d, i })).filter((d) => panel.parts.includes(d.part))
    return {
      hits,
      confirmed: hits.some((d) => !d.needs_inspection),
      flagged: hits.length > 0 && hits.every((d) => d.needs_inspection),
      // Side unknown: both sides get a light mark, never the solid "damaged" fill.
      sideUnknown: panel.parts.some((p) => PAIRED_PARTS.has(p)),
      isActive: active !== null && hits.some((d) => d.i === active),
      isExplored: part !== null && panel.parts[0] === part,
    }
  })

  const markDelay = drawIn ? DRAW_MS : 150
  let order = 0

  // One stroke vocabulary for both pen effects: a single pass (drawIn) or a loop (tracing).
  // Returns SVG props plus `anim`, a complete CSS animation entry (delay included) or undefined.
  const pen = (index, enabled = true) =>
    tracing
      ? { pathLength: 1, strokeDasharray: 1, anim: 'trace-loop 1.8s var(--ease-out-expo) infinite' }
      : drawIn && animate && enabled
        ? { pathLength: 1, strokeDasharray: 1, anim: `pen-draw ${DRAW_MS - 200}ms var(--ease-out-expo) ${index * 18}ms both` }
        : {}
  const penProps = ({ anim, ...props }) => ({ ...props, style: anim ? { animation: anim } : undefined })

  // Hover explores with a mouse; a tap explores on touch and also selects the part's finding.
  const explore = (p, select) => ({
    onPointerEnter: (e) => e.pointerType === 'mouse' && onPart(p),
    onPointerLeave: (e) => e.pointerType === 'mouse' && onPart(null),
    onClick: () => {
      onPart(p)
      select?.()
    },
  })

  return (
    <svg
      viewBox="0 0 200 384"
      role={label ? (onSelect ? 'group' : 'img') : undefined}
      aria-label={label || undefined}
      aria-hidden={label ? undefined : true}
      className="block h-auto w-full select-none overflow-visible"
    >
      <defs>
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" fill="var(--color-mark-wash)" />
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--color-mark)" strokeWidth="2" />
        </pattern>
      </defs>

      <path d={BODY} fill="var(--color-paper)" stroke="var(--color-ink)" strokeWidth="1.5" {...penProps(pen(0))} />

      {NEUTRAL.map((d) => (
        <path key={d} d={d} fill="none" stroke="var(--color-rule)" strokeWidth="1" {...penProps(pen(1))} />
      ))}

      {PANELS.map((panel, p) => {
        const s = panelState[p]
        const marked = s.confirmed || s.flagged
        let fill = 'var(--color-field)'
        let fillAnim
        if (s.confirmed && s.sideUnknown) {
          fill = 'var(--color-mark-wash)'
        } else if (s.confirmed) {
          fill = 'var(--color-mark)'
          if (animate && !tracing) {
            fillAnim = `panel-mark 520ms var(--ease-out-expo) ${markDelay + order++ * 140}ms both`
          }
        } else if (s.flagged) {
          fill = 'url(#hatch)'
        } else if (s.isExplored) {
          fill = 'var(--color-pen-wash)'
        }

        // Flagged panels keep their 3/2 dashes, so the pen does not draw them.
        const stroke = pen(2 + p, !s.flagged)
        const highlight = s.isActive || s.isExplored
        return (
          <Shape
            key={p}
            panel={panel}
            fill={fill}
            stroke={highlight ? 'var(--color-pen-ink)' : marked ? 'var(--color-mark-ink)' : 'var(--color-ink)'}
            strokeWidth={highlight ? 2.5 : s.confirmed && s.sideUnknown ? 1.75 : 1}
            strokeDasharray={s.flagged && !tracing ? '3 2' : stroke.strokeDasharray}
            pathLength={stroke.pathLength}
            style={{
              animation: [stroke.anim, fillAnim].filter(Boolean).join(', ') || undefined,
              transition: 'fill 200ms var(--ease-out-expo), stroke 200ms var(--ease-out-expo)',
            }}
            className={onPart || (marked && onSelect) ? 'cursor-pointer' : undefined}
            {...(onPart
              ? explore(panel.parts[0], marked && onSelect ? () => onSelect(s.hits[0].i) : null)
              : marked && onSelect
                ? { onClick: () => onSelect(s.hits[0].i) }
                : {})}
          />
        )
      })}

      {/* Numbered markers, one per finding, on the first panel that shows its part. */}
      {!tracing &&
        damages.map((d, i) => {
          const p = PANELS.findIndex((panel) => panel.parts.includes(d.part))
          if (p === -1) return null // part "unknown" has no place on the outline
          const panel = PANELS[p]
          const sameSpot = damages.slice(0, i).filter((x) => panel.parts.includes(x.part)).length
          const x = panel.cx + sameSpot * 15
          const isActive = active === i
          return (
            <g
              key={i}
              transform={`translate(${x} ${panel.cy})`}
              className={onSelect ? 'cursor-pointer outline-none [&:focus-visible_circle]:fill-pen [&:focus-visible_text]:fill-ink' : undefined}
              onClick={
                onSelect
                  ? (e) => {
                      e.stopPropagation()
                      onSelect(i)
                      onPart?.(d.part)
                    }
                  : undefined
              }
              {...(onSelect && {
                role: 'button',
                tabIndex: 0,
                'aria-label': markerLabels[i],
                onKeyDown: (e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelect(i)
                  }
                },
              })}
            >
              <g
                style={
                  animate
                    ? {
                        animation: `marker-in 360ms var(--ease-out-expo) both`,
                        animationDelay: `${markDelay + 100 + i * 140}ms`,
                        transformBox: 'fill-box',
                        transformOrigin: 'center',
                      }
                    : undefined
                }
              >
                <circle r="8" fill={isActive ? 'var(--color-pen)' : 'var(--color-ink)'} stroke="var(--color-paper)" strokeWidth="1.5" />
                <text
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize="9"
                  fontWeight="600"
                  fill={isActive ? 'var(--color-ink)' : '#fff'}
                  style={{ fontFamily: 'var(--font-sans)' }}
                >
                  {i + 1}
                </text>
              </g>
            </g>
          )
        })}
    </svg>
  )
}

/**
 * One ruled line under the outline that answers "what is on this part?" for the explored part.
 * Before anything is explored it invites the user to tap the car.
 */
export function PartReadout({ part, damages }) {
  const { t, num } = useLang()
  const hits = part ? damages.filter((d) => d.part === part || (part === 'trunk' && d.part === 'tailgate')) : []
  return (
    <div className="min-h-[3.25rem] border-t border-rule px-4 py-2.5 text-sm" aria-live="polite">
      {!part ? (
        <p className="text-ink-3">{t.exploreHint}</p>
      ) : (
        <div key={part} className="ink-in">
          <p className="font-semibold text-ink first-letter:uppercase">
            {t.part[part]}
            {hits.length > 0 && <span className="font-normal text-ink-3"> · {t.partFindings(num(hits.length))}</span>}
          </p>
          {hits.length === 0 ? (
            <p className="text-ink-2">{t.partNone}</p>
          ) : (
            <ul>
              {hits.map((d, i) => (
                <li key={i} className="text-ink-2">
                  {t.damage[d.type] ?? d.type} · {num(d.confidence * 100)}%
                  {d.needs_inspection && <span className="font-medium text-mark-ink"> · {t.needsCheck}</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
