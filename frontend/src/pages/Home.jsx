// Home page: landing screen introducing the app and linking to the upload flow.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import BlueprintHero from '../components/BlueprintHero.jsx'
import CarDiagram, { PartReadout } from '../components/CarDiagram.jsx'
import { findingSentence, useLang } from '../i18n.jsx'

// Illustrative only, labelled "Example" on screen.
const EXAMPLE = [
  { type: 'dent', part: 'rear_bumper', confidence: 0.87, area_percent: 4.2, needs_inspection: false },
  { type: 'lamp_broken', part: 'taillight', confidence: 0.74, area_percent: 0.9, needs_inspection: false },
  { type: 'scratch', part: 'rear_door', confidence: 0.34, area_percent: 2.1, needs_inspection: true },
]

function ExampleSheet() {
  const { t, num } = useLang()
  const [active, setActive] = useState(null)
  const [part, setPart] = useState(null)

  // A row and its place on the car light up together.
  const focusFinding = (i) => {
    setActive(i)
    setPart(i === null ? null : EXAMPLE[i].part)
  }

  return (
    <figure className="relative border border-ink bg-paper text-ink">
      <div className="flex items-center justify-between border-b border-rule px-4 py-3">
        <p className="font-semibold">{t.resultsTitle}</p>
        <span className="border-[1.5px] border-mark-ink px-2 py-0.5 text-xs font-semibold uppercase tracking-[0.12em] text-mark-ink">
          {t.example}
        </span>
      </div>
      <div className="grid grid-cols-[minmax(0,7.5rem)_minmax(0,1fr)] gap-4 p-4 sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)]">
        <div>
          <p className="mb-1 text-center text-[0.6875rem] font-medium uppercase tracking-[0.06em] text-ink-3">{t.front}</p>
          <CarDiagram
            damages={EXAMPLE}
            drawIn
            active={active}
            onSelect={focusFinding}
            part={part}
            onPart={(p) => {
              const i = EXAMPLE.findIndex((d) => d.part === p)
              setPart(p)
              setActive(i === -1 ? null : i)
            }}
            label={t.diagramLabel(EXAMPLE.length)}
            markerLabels={EXAMPLE.map((d) => findingSentence(t, d))}
          />
          <p className="mt-1 text-center text-[0.6875rem] font-medium uppercase tracking-[0.06em] text-ink-3">{t.rear}</p>
        </div>
        <ol className="flex flex-col divide-y divide-rule self-start" onMouseLeave={() => focusFinding(null)}>
          {EXAMPLE.map((d, i) => (
            <li
              key={i}
              onMouseEnter={() => focusFinding(i)}
              className={`-mx-2 flex gap-3 px-2 py-3 transition-colors first:pt-2 ${active === i ? 'bg-pen-wash' : ''}`}
            >
              <span
                className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-[0.6875rem] font-semibold transition-colors ${
                  active === i ? 'bg-pen text-ink' : 'bg-ink text-white'
                }`}
              >
                {i + 1}
              </span>
              <div className="min-w-0">
                <p className="font-medium leading-snug">{findingSentence(t, d)}</p>
                <p className="mt-0.5 text-sm text-ink-2">
                  {num(d.confidence * 100)}% · {t.areaValue(num(d.area_percent, 1))}
                </p>
                {d.needs_inspection && (
                  <p className="hatch mt-1.5 inline-block border border-dashed border-mark-ink px-1.5 py-0.5 text-xs font-medium text-mark-ink">
                    {t.needsCheck}
                  </p>
                )}
              </div>
            </li>
          ))}
        </ol>
      </div>
      <PartReadout part={part} damages={EXAMPLE} />
      <figcaption className="border-t border-rule px-4 py-2.5 text-xs text-ink-3">{t.exampleNote}</figcaption>
    </figure>
  )
}

function StartLink({ className = '' }) {
  const { t } = useLang()
  return (
    <Link to="/upload" viewTransition className={`btn-primary ${className}`}>
      {t.startReport}
      <ArrowRight className="btn-arrow size-5 rtl:-scale-x-100" strokeWidth={2} aria-hidden="true" />
    </Link>
  )
}

export default function Home() {
  const { t } = useLang()

  return (
    <div className="pb-28 lg:pb-16">
      <BlueprintHero />

      {/* After the story: the real report, explorable. */}
      <div className="mx-auto grid max-w-6xl items-start gap-10 px-4 pt-14 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:gap-16 lg:pt-20">
        <section>
          <div className="sheet-rule pt-5">
            <h2 className="max-w-[18ch] text-3xl font-semibold tracking-[-0.02em] sm:text-4xl">{t.homeSampleTitle}</h2>
            <p className="mt-4 max-w-[44ch] text-lg leading-relaxed text-ink-2">{t.homeSampleLead}</p>
          </div>
          <p className="mt-6 flex items-center gap-2 text-sm text-ink-2">
            <ShieldCheck className="size-4 shrink-0 text-pen-ink" strokeWidth={1.75} aria-hidden="true" />
            {t.privacy}
          </p>
          <div className="mt-8 hidden lg:block">
            <StartLink />
          </div>
        </section>

        <section aria-label={t.example}>
          <ExampleSheet />
        </section>
      </div>

      {/* Phone: the form's submit line stays under the thumb. */}
      <div className="fixed inset-x-0 bottom-0 z-10 border-t border-rule bg-paper/95 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur-sm lg:hidden">
        <StartLink className="w-full" />
      </div>
    </div>
  )
}
