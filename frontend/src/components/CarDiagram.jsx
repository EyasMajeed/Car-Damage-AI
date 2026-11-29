import { useLang } from '../i18n.jsx'

const COLORS = {
  damaged: '#DC2626',
  damagedStroke: '#991B1B',
  sideUnknown: '#FFF1CC',
  sideUnknownStroke: '#D97706',
  inspection: '#FFF0ED',
  inspectionStroke: '#DC2626',
  neutral: 'var(--color-field)',
  neutralStroke: 'var(--color-ink)',
  selectedStroke: '#2563EB',
}

const BODY =
  'M62 12 C42 12 32 22 32 42 L30 340 C30 362 40 372 62 372 L138 372 C160 372 170 362 170 340 L168 42 C168 22 158 12 138 12 Z'

const PANELS = [
  {
    parts: ['front_bumper'],
    rect: [36, 16, 128, 17, 8],
    cx: 100,
    cy: 24,
  },
  {
    parts: ['headlight'],
    rect: [38, 37, 22, 10, 3],
    cx: 49,
    cy: 42,
  },
  {
    parts: ['headlight'],
    rect: [140, 37, 22, 10, 3],
    cx: 151,
    cy: 42,
  },
  {
    parts: ['hood'],
    d: 'M62 38 L138 38 L144 50 L144 116 L56 116 L56 50 Z',
    cx: 100,
    cy: 80,
  },
  {
    parts: ['windshield'],
    d: 'M56 120 L144 120 L136 152 L64 152 Z',
    cx: 100,
    cy: 136,
  },
  {
    parts: ['front_door'],
    rect: [33, 122, 19, 78, 3],
    cx: 42.5,
    cy: 161,
  },
  {
    parts: ['front_door'],
    rect: [148, 122, 19, 78, 3],
    cx: 157.5,
    cy: 161,
  },
  {
    parts: ['mirror'],
    d: 'M31 124 L15 128 L15 138 L31 138 Z',
    cx: 22,
    cy: 133,
  },
  {
    parts: ['mirror'],
    d: 'M169 124 L185 128 L185 138 L169 138 Z',
    cx: 178,
    cy: 133,
  },
  {
    parts: ['rear_door'],
    rect: [33, 204, 19, 78, 3],
    cx: 42.5,
    cy: 243,
  },
  {
    parts: ['rear_door'],
    rect: [148, 204, 19, 78, 3],
    cx: 157.5,
    cy: 243,
  },
  {
    parts: ['rear_windshield'],
    d: 'M64 246 L136 246 L144 272 L56 272 Z',
    cx: 100,
    cy: 259,
  },
  {
    parts: ['trunk', 'tailgate'],
    rect: [56, 276, 88, 58, 4],
    cx: 100,
    cy: 305,
  },
  {
    parts: ['taillight'],
    rect: [38, 337, 22, 10, 3],
    cx: 49,
    cy: 342,
  },
  {
    parts: ['taillight'],
    rect: [140, 337, 22, 10, 3],
    cx: 151,
    cy: 342,
  },
  {
    parts: ['rear_bumper'],
    rect: [36, 351, 128, 17, 8],
    cx: 100,
    cy: 359,
  },
  {
    parts: ['wheel'],
    rect: [19, 62, 11, 38, 3],
    cx: 24.5,
    cy: 81,
  },
  {
    parts: ['wheel'],
    rect: [170, 62, 11, 38, 3],
    cx: 175.5,
    cy: 81,
  },
  {
    parts: ['wheel'],
    rect: [19, 290, 11, 38, 3],
    cx: 24.5,
    cy: 309,
  },
  {
    parts: ['wheel'],
    rect: [170, 290, 11, 38, 3],
    cx: 175.5,
    cy: 309,
  },
]

const NEUTRAL = [
  'M36 50 L52 50 L52 118 L36 118 Z',
  'M148 50 L164 50 L164 118 L148 118 Z',
  'M66 156 L134 156 L134 242 L66 242 Z',
  'M36 286 L52 286 L52 334 L36 334 Z',
  'M148 286 L164 286 L164 334 L148 334 Z',
]

export const PAIRED_PARTS = new Set([
  'headlight',
  'front_door',
  'mirror',
  'rear_door',
  'taillight',
  'wheel',
])

const DRAW_MS = 900

function Shape({ panel, ...props }) {
  if (panel.d) {
    return <path d={panel.d} {...props} />
  }

  const [x, y, w, h, r] = panel.rect

  return (
    <rect
      x={x}
      y={y}
      width={w}
      height={h}
      rx={r}
      {...props}
    />
  )
}


// Return the schematic panel where a damage marker belongs.
// Inspection findings do not receive numbered markers.

function getMarkerPanel(damage) {
  if (damage.needs_inspection) {
    return -1
  }

  return PANELS.findIndex(
    (panel) => panel.parts.includes(damage.part)
  )
}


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

  // Calculate marker locations once.
  // The same locations control both the red fill and numbers.

  const markerPanels = damages.map(getMarkerPanel)


  // Determine the state of each car panel.

  const panelState = PANELS.map((panel, panelIndex) => {

    const hits = damages
      .map((d, i) => ({ ...d, i }))
      .filter((d) => panel.parts.includes(d.part))

    const confirmed = hits.some(
      (d) => !d.needs_inspection
    )

    const flagged =
      hits.length > 0 &&
      hits.every((d) => d.needs_inspection)

    const hasMarker =
      !tracing &&
      markerPanels.includes(panelIndex)

    return {
      hits,
      confirmed,
      flagged,
      hasMarker,

      sideUnknown: panel.parts.some(
        (p) => PAIRED_PARTS.has(p)
      ),

      isActive:
        active !== null &&
        hits.some((d) => d.i === active),

      isExplored:
        part !== null &&
        panel.parts.includes(part),
    }
  })


  const markDelay = drawIn ? DRAW_MS : 150


  // Preserve the existing outline animation.

  const pen = (index, enabled = true) =>
    tracing
      ? {
          pathLength: 1,
          strokeDasharray: 1,
          anim: 'trace-loop 1.8s var(--ease-out-expo) infinite',
        }
      : drawIn && animate && enabled
        ? {
            pathLength: 1,
            strokeDasharray: 1,
            anim: `pen-draw ${DRAW_MS - 200}ms var(--ease-out-expo) ${index * 18}ms both`,
          }
        : {}


  const penProps = ({ anim, ...props }) => ({
    ...props,
    style: anim
      ? { animation: anim }
      : undefined,
  })


  // Preserve hover and click interaction.

  const explore = (p, select) => ({
    onPointerEnter: (e) => {
      if (e.pointerType === 'mouse') {
        onPart(p)
      }
    },

    onPointerLeave: (e) => {
      if (e.pointerType === 'mouse') {
        onPart(null)
      }
    },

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

      {/* Manual inspection pattern */}

      <defs>
        <pattern
          id="hatch"
          width="6"
          height="6"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(45)"
        >
          <rect
            width="6"
            height="6"
            fill={COLORS.inspection}
          />

          <line
            x1="0"
            y1="0"
            x2="0"
            y2="6"
            stroke={COLORS.inspectionStroke}
            strokeWidth="1.5"
          />
        </pattern>
      </defs>


      {/* Main car body */}

      <path
        d={BODY}
        fill="var(--color-paper)"
        stroke="var(--color-ink)"
        strokeWidth="1.5"
        {...penProps(pen(0))}
      />


      {/* Neutral body areas */}

      {NEUTRAL.map((d) => (
        <path
          key={d}
          d={d}
          fill="none"
          stroke="var(--color-rule)"
          strokeWidth="1"
          {...penProps(pen(1))}
        />
      ))}


      {/* Interactive car parts */}

      {PANELS.map((panel, p) => {

        const s = panelState[p]

        const marked =
          s.confirmed || s.flagged

        const highlight =
          s.isActive || s.isExplored

        let fill = COLORS.neutral
        let strokeColor = COLORS.neutralStroke
        let strokeWidth = 1


        // RULE 1:
        // Any panel containing a damage number is RED.

        if (s.hasMarker) {

          fill = COLORS.damaged
          strokeColor = COLORS.damagedStroke
          strokeWidth = 1.75

        }


        // RULE 2:
        // Opposite side remains amber when the side is unknown.

        else if (s.confirmed && s.sideUnknown) {

          fill = COLORS.sideUnknown
          strokeColor = COLORS.sideUnknownStroke
          strokeWidth = 1.75

        }


        // RULE 3:
        // Inspection-only findings are hatched.
        // No numbered marker is displayed.

        else if (s.flagged) {

          fill = 'url(#hatch)'
          strokeColor = COLORS.inspectionStroke
          strokeWidth = 1.5

        }


        // RULE 4:
        // Selection changes the outline only.
        // It never removes the damage color.

        if (highlight) {

          strokeColor = COLORS.selectedStroke
          strokeWidth = 2.5

        }


        const stroke = pen(
          2 + p,
          !s.flagged
        )


        // Prefer a detected damage when selecting a panel.

        const selectedHit =
          s.hits.find((d) => !d.needs_inspection) ??
          s.hits[0]


        return (
          <Shape
            key={p}
            panel={panel}
            fill={fill}
            stroke={strokeColor}
            strokeWidth={strokeWidth}

            strokeDasharray={
              s.flagged && !tracing
                ? '3 2'
                : stroke.strokeDasharray
            }

            pathLength={stroke.pathLength}

            style={{
              animation: stroke.anim || undefined,
              transition:
                'fill 200ms ease, stroke 200ms ease',
            }}

            className={
              onPart || (marked && onSelect)
                ? 'cursor-pointer'
                : undefined
            }

            {...(
              onPart
                ? explore(
                    panel.parts[0],

                    marked && onSelect
                      ? () => onSelect(selectedHit.i)
                      : null
                  )

                : marked && onSelect
                  ? {
                      onClick: () =>
                        onSelect(selectedHit.i),
                    }
                  : {}
            )}
          />
        )
      })}


      {/* Numbered damage markers */}

      {!tracing &&
        damages.map((d, i) => {

          const p = markerPanels[i]


          // Skip inspection findings and unmapped parts.

          if (p === -1) {
            return null
          }


          const panel = PANELS[p]

          const sameSpot = markerPanels
            .slice(0, i)
            .filter((index) => index === p)
            .length

          const x = panel.cx + sameSpot * 15

          const isActive = active === i


          return (
            <g
              key={i}
              transform={`translate(${x} ${panel.cy})`}

              className={
                onSelect
                  ? 'cursor-pointer outline-none'
                  : undefined
              }

              onClick={
                onSelect
                  ? (e) => {
                      e.stopPropagation()
                      onPart?.(d.part)
                      onSelect(i)
                    }
                  : undefined
              }

              {...(
                onSelect && {
                  role: 'button',
                  tabIndex: 0,

                  'aria-label':
                    markerLabels[i] ??
                    `Damage ${i + 1}`,

                  onKeyDown: (e) => {
                    if (
                      e.key === 'Enter' ||
                      e.key === ' '
                    ) {
                      e.preventDefault()
                      onPart?.(d.part)
                      onSelect(i)
                    }
                  },
                }
              )}
            >

              <g
                style={
                  animate
                    ? {
                        animation:
                          'marker-in 360ms var(--ease-out-expo) both',

                        animationDelay:
                          `${markDelay + 100 + i * 140}ms`,

                        transformBox: 'fill-box',
                        transformOrigin: 'center',
                      }
                    : undefined
                }
              >

                <circle
                  r="8"
                  fill="var(--color-ink)"
                  stroke={
                    isActive
                      ? COLORS.selectedStroke
                      : '#FFFFFF'
                  }
                  strokeWidth={
                    isActive ? 2 : 1.5
                  }
                />

                <text
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize="9"
                  fontWeight="600"
                  fill="#FFFFFF"
                  style={{
                    fontFamily: 'var(--font-sans)',
                  }}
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


// Information displayed when a car part is selected.

export function PartReadout({
  part,
  damages = [],
}) {

  const { t, num } = useLang()

  const hits = part
    ? damages
        .map((d, i) => ({ ...d, i }))
        .filter(
          (d) =>
            d.part === part ||
            (
              part === 'trunk' &&
              d.part === 'tailgate'
            )
        )
    : []


  return (
    <div
      className="min-h-[3.25rem] border-t border-rule px-4 py-2.5 text-sm"
      aria-live="polite"
    >

      {!part ? (

        <p className="text-ink-3">
          {t.exploreHint}
        </p>

      ) : (

        <div key={part} className="ink-in">

          <p className="font-semibold text-ink first-letter:uppercase">

            {t.part[part] ?? part}

            {hits.length > 0 && (
              <span className="font-normal text-ink-3">

                {' · '}

                {t.partFindings(
                  num(hits.length)
                )}

              </span>
            )}

          </p>


          {hits.length === 0 ? (

            <p className="text-ink-2">
              {t.partNone}
            </p>

          ) : (

            <ul className="mt-2 space-y-2">

              {hits.map((d) => (

                <li
                  key={d.i}
                  className="text-ink-2"
                >

                  <div className="flex items-center gap-2">

                    {!d.needs_inspection && (

                      <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-semibold text-white">

                        {d.i + 1}

                      </span>

                    )}

                    <span className="font-medium">

                      {t.damage[d.type] ?? d.type}

                    </span>

                  </div>


                  <p className="mt-1">

                    {t.confidence}:{' '}

                    {Number.isFinite(d.confidence)
                      ? `${num(d.confidence * 100, 1)}%`
                      : t.unavailable ?? 'Unavailable'}

                  </p>


                  {Number.isFinite(
                    d.affected_part_percent
                  ) && (

                    <p>

                      {t.affectedArea ?? 'Affected area'}:{' '}

                      {num(
                        d.affected_part_percent,
                        2
                      )}%

                    </p>

                  )}


                  {d.needs_inspection && (

                    <p className="font-medium text-red-600">

                      {t.needsCheck}

                    </p>

                  )}

                </li>

              ))}

            </ul>

          )}

        </div>

      )}

    </div>
  )
}