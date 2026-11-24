// Results page: displays detected damage and affected car parts returned by the backend.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, ChevronsLeftRight, CircleCheck, Copy, FilePlus2, ImageOff, Info, Printer } from 'lucide-react'
import CarDiagram, { PAIRED_PARTS, PartReadout } from '../components/CarDiagram.jsx'
import { findingSentence, useLang } from '../i18n.jsx'
import { resultImageUrl } from '../services/api.js'

function HeaderField({ caption, children }) {
  return (
    <div className="field border-s-0 border-t-0">
      <span className="caption">{caption}</span>
      <p className="truncate text-lg font-semibold">{children}</p>
    </div>
  )
}

/** The ticked "needs a human check" box, as on a paper form. */
function TickBox() {
  const color = 'var(--color-mark-ink)'
  return (
    <svg viewBox="0 0 16 16" className="size-4 shrink-0" aria-hidden="true">
      <rect x="0.75" y="0.75" width="14.5" height="14.5" fill="var(--color-paper)" stroke={color} strokeWidth="1.5" />
      <path d="M3.5 8.5 L6.5 11.5 L12.5 4.5" fill="none" stroke={color} strokeWidth="2" />
    </svg>
  )
}

function Finding({ damage, index, active, onActivate }) {
  const { t, num } = useLang()
  const flagged = damage.needs_inspection
  return (
    <li
      id={`finding-${index}`}
      tabIndex={-1}
      onMouseEnter={() => onActivate(index)}
      onFocus={() => onActivate(index)}
      className={`animate-rise grid scroll-mt-24 grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3 px-3 py-4 outline-none transition-colors ${
        active ? 'bg-pen-wash' : ''
      }`}
      style={{ animationDelay: `${200 + index * 90}ms` }}
    >
      <span
        className={`grid size-7 place-items-center rounded-full text-sm font-semibold ${active ? 'bg-pen text-ink' : 'bg-ink text-white'}`}
        aria-hidden="true"
      >
        {index + 1}
      </span>
      <div className="min-w-0">
        <h3 className="text-lg font-semibold leading-snug">{findingSentence(t, damage)}</h3>
        {PAIRED_PARTS.has(damage.part) && <p className="text-sm text-ink-3">{t.sideUnknown}</p>}

        <dl className="mt-3 grid grid-cols-2 border-t border-rule pt-2.5 text-sm">
          <div className="pe-3">
            <dt className="text-ink-3">{t.confidence}</dt>
            <dd className="text-base font-semibold text-ink">{num(damage.confidence * 100)}%</dd>
          </div>
          <div className="border-s border-rule ps-3">
            <dt className="text-ink-3">{t.area}</dt>
            <dd className="text-base font-semibold text-ink">
              {num(damage.area_percent, 1)}%
              <span className="block text-xs font-normal text-ink-3">{t.areaOf}</span>
            </dd>
          </div>
        </dl>

        {flagged && (
          <div className="hatch mt-3 flex items-start gap-2.5 border border-dashed border-mark-ink p-2.5">
            <span className="mt-0.5">
              <TickBox />
            </span>
            <div>
              <p className="font-semibold text-mark-ink">{t.needsCheck}</p>
              <p className="text-sm text-ink">{t.needsCheckText}</p>
            </div>
          </div>
        )}
      </div>
    </li>
  )
}

function Legend({ showSide }) {
  const { t } = useLang()
  const items = [
    ['bg-mark', t.legendDamage],
    showSide && ['bg-mark-wash border-[1.5px] border-mark-ink', t.legendSide],
    ['hatch border border-dashed border-mark-ink', t.legendCheck],
    ['bg-field border border-ink', t.legendOk],
  ].filter(Boolean)
  return (
    <ul className="flex flex-col gap-1.5 text-sm text-ink-2">
      {items.map(([swatch, text]) => (
        <li key={text} className="flex items-center gap-2">
          <span className={`size-3.5 shrink-0 ${swatch}`} aria-hidden="true" />
          {text}
        </li>
      ))}
    </ul>
  )
}

/** Drag (or arrow-key) a divider across the photo: original on the start side, AI-marked on the end side. */
function Compare({ original, marked, onMarkedError }) {
  const { t, lang } = useLang()
  const [pos, setPos] = useState(50)
  // The original is clipped to the start side of the divider (left in English, right in Arabic).
  const clip = lang === 'ar' ? `inset(0 0 0 ${100 - pos}%)` : `inset(0 ${100 - pos}% 0 0)`
  return (
    <div className="compare relative" style={{ '--pos': `${pos}%` }}>
      <img src={marked} alt={t.aiMarked} onError={onMarkedError} className="block max-h-[70vh] w-full object-contain" draggable="false" />
      <img
        src={original}
        alt={t.original}
        className="absolute inset-0 block h-full w-full object-contain"
        style={{ clipPath: clip }}
        draggable="false"
      />
      <span className="pointer-events-none absolute start-2 top-2 bg-paper px-1.5 py-0.5 text-xs font-medium text-ink">{t.original}</span>
      <span className="pointer-events-none absolute end-2 top-2 bg-ink px-1.5 py-0.5 text-xs font-medium text-white">{t.aiMarked}</span>
      <input
        type="range"
        min="0"
        max="100"
        value={pos}
        onChange={(e) => setPos(Number(e.target.value))}
        aria-label={t.compareLabel}
        className="compare-range"
        dir={lang === 'ar' ? 'rtl' : 'ltr'}
      />
      <div className="compare-handle" aria-hidden="true">
        <span className="compare-grip">
          <ChevronsLeftRight className="size-4" strokeWidth={2} />
        </span>
      </div>
    </div>
  )
}

function PhotoPanel({ report }) {
  const { t } = useLang()
  const [view, setView] = useState('compare')
  const [expired, setExpired] = useState(false)
  const markedUrl = resultImageUrl(report.result)
  // Once the marked photo has expired there is nothing to compare against.
  const mode = expired && view === 'compare' ? 'original' : view

  return (
    <div className="field pt-8" style={{ viewTransitionName: 'report-photo' }}>
      <span className="caption">{t.photoCaptionResults}</span>
      <div className="print-hide mb-3 inline-flex border border-ink" role="group" aria-label={t.photoCaptionResults}>
        {[
          ['compare', t.compare],
          ['marked', t.aiMarked],
          ['original', t.original],
        ].map(([id, text]) => (
          <button
            key={id}
            type="button"
            aria-pressed={mode === id}
            disabled={id === 'compare' && expired}
            onClick={() => setView(id)}
            className={`min-h-10 px-3 text-sm font-medium transition-colors disabled:text-ink-3 sm:px-4 ${
              mode === id ? 'bg-ink text-white' : 'text-ink hover:bg-field disabled:hover:bg-transparent'
            }`}
          >
            {text}
          </button>
        ))}
      </div>

      <div className="relative grid min-h-56 place-items-center bg-ink">
        {mode === 'compare' ? (
          <Compare original={report.previewUrl} marked={markedUrl} onMarkedError={() => setExpired(true)} />
        ) : mode === 'marked' && expired ? (
          <p className="flex max-w-xs flex-col items-center gap-2 p-6 text-center text-sm text-on-navy-2">
            <ImageOff className="size-6" strokeWidth={1.5} aria-hidden="true" />
            {t.imageExpired}
          </p>
        ) : (
          <img
            key={mode}
            src={mode === 'marked' ? markedUrl : report.previewUrl}
            alt={mode === 'marked' ? t.aiMarked : t.original}
            onError={() => mode === 'marked' && setExpired(true)}
            className="ink-in block max-h-[70vh] w-full object-contain"
          />
        )}
      </div>
      {expired && <p className="mt-2 text-sm text-ink-2">{t.imageExpired}</p>}
    </div>
  )
}

/** "Copy summary" for sending to a mechanic or insurer, and "Print or save PDF". */
function ReportActions({ result, date }) {
  const { t, num } = useLang()
  const [copied, setCopied] = useState(false)

  async function copy() {
    const lines = [
      t.summaryHeader(result.id.slice(0, 8).toUpperCase(), date),
      ...(result.damages.length
        ? result.damages.map(
            (d, i) =>
              t.summaryLine(i + 1, findingSentence(t, d), num(d.confidence * 100), num(d.area_percent, 1)) +
              (d.needs_inspection ? ` (${t.needsCheck})` : ''),
          )
        : [t.noDamageTitle]),
      '',
      t.disclaimer,
    ]
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      /* clipboard blocked: nothing to confirm */
    }
  }

  return (
    <div className="print-hide flex flex-wrap gap-x-5">
      <button type="button" onClick={copy} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-pen hover:text-on-navy">
        {copied ? (
          <Check key="done" className="ink-in size-4" strokeWidth={2} aria-hidden="true" />
        ) : (
          <Copy className="size-4" strokeWidth={1.75} aria-hidden="true" />
        )}
        <span aria-live="polite">{copied ? t.copied : t.copySummary}</span>
      </button>
      <button
        type="button"
        onClick={() => window.print()}
        className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-pen hover:text-on-navy"
      >
        <Printer className="size-4" strokeWidth={1.75} aria-hidden="true" />
        {t.print}
      </button>
    </div>
  )
}

function NoReport() {
  const { t } = useLang()
  return (
    <div className="mx-auto max-w-xl px-4 py-16 sm:px-6">
      <div className="sheet-rule pt-6">
        <h1 className="text-3xl font-semibold tracking-[-0.02em]">{t.noReportTitle}</h1>
        <p className="mt-3 text-lg text-ink-2">{t.noReportText}</p>
        <Link to="/upload" className="btn-primary mt-8">
          <FilePlus2 className="size-5" strokeWidth={2} aria-hidden="true" />
          {t.newReport}
        </Link>
      </div>
    </div>
  )
}

export default function Results({ report }) {
  const { t, num, lang } = useLang()
  const [active, setActive] = useState(null)
  const [part, setPart] = useState(null) // the part being explored on the outline

  if (!report?.result?.id) return <NoReport />

  const { result } = report
  const damages = result.damages ?? []
  const located = damages.filter((d) => d.part !== 'unknown')
  const parts = new Set(located.map((d) => d.part)).size
  const unplaced = damages.length - located.length
  const checks = damages.filter((d) => d.needs_inspection).length
  const showSide = damages.some((d) => !d.needs_inspection && PAIRED_PARTS.has(d.part))
  const date = new Intl.DateTimeFormat(lang === 'ar' ? 'ar-SA-u-nu-latn-ca-gregory' : 'en-GB', {
    dateStyle: 'medium',
  }).format(report.createdAt)

  // A finding, its marker and its part on the outline always light up together.
  function focusFinding(i) {
    setActive(i)
    if (damages[i].part !== 'unknown') setPart(damages[i].part)
  }

  function select(i) {
    focusFinding(i)
    const el = document.getElementById(`finding-${i}`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    el?.focus({ preventScroll: true })
  }

  return (
    <div className="pb-16">
      {/* 30%: the report's header block is navy; the sheets below sit on the light ground. */}
      <div className="on-navy bg-ink text-on-navy">
      <div className="mx-auto max-w-6xl px-4 pb-4 pt-6 sm:px-6 sm:pt-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-3xl font-semibold tracking-[-0.02em] sm:text-4xl">{t.resultsTitle}</h1>
        <Link to="/upload" viewTransition className="btn-secondary print-hide hidden sm:inline-flex">
          <FilePlus2 className="size-5" strokeWidth={1.75} aria-hidden="true" />
          {t.newReport}
        </Link>
      </div>

      {/* Form header: report number, date, time, count */}
      <div className="sheet-rule mt-4 grid grid-cols-2 border-s border-rule text-ink sm:grid-cols-4">
        <HeaderField caption={t.reportNo}>
          <span dir="ltr">{result.id.slice(0, 8).toUpperCase()}</span>
        </HeaderField>
        <HeaderField caption={t.date}>{date}</HeaderField>
        <HeaderField caption={t.timeTaken}>
          {result.processing_ms < 1000
            ? t.ms(num(result.processing_ms))
            : t.seconds(num(result.processing_ms / 1000, 1))}
        </HeaderField>
        <HeaderField caption={t.findingsCount}>{num(damages.length)}</HeaderField>
      </div>
      <ReportActions result={{ ...result, damages }} date={date} />
      </div>
      </div>

      <div className="mx-auto max-w-6xl px-4 sm:px-6">

      {/* Phone order: outline, photo, findings. Desktop: photo on the start side, report beside it. */}
      <div className="mt-6 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)] lg:gap-x-8 lg:gap-y-4">
        <section className="field px-0 pb-0 pt-8 lg:col-start-2" aria-labelledby="diagram-caption">
          <span id="diagram-caption" className="caption">
            {t.diagramCaption}
          </span>
          <div className="grid grid-cols-[minmax(0,8.5rem)_minmax(0,1fr)] items-center gap-5 px-3 pb-3 sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)]">
            <div>
              <p className="mb-1 text-center text-[0.6875rem] font-medium uppercase tracking-[0.06em] text-ink-3">{t.front}</p>
              <CarDiagram
                damages={damages}
                active={active}
                onSelect={select}
                part={part}
                onPart={(p) => {
                  const i = damages.findIndex((d) => d.part === p || (p === 'trunk' && d.part === 'tailgate'))
                  setPart(p)
                  setActive(i === -1 ? null : i)
                }}
                label={t.diagramLabel(parts)}
                markerLabels={damages.map((d) => findingSentence(t, d))}
              />
              <p className="mt-1 text-center text-[0.6875rem] font-medium uppercase tracking-[0.06em] text-ink-3">{t.rear}</p>
            </div>
            <div className="flex flex-col gap-4">
              {damages.length > 0 ? (
                <div>
                  <p className="text-xl font-semibold leading-snug">{t.summaryParts(num(parts))}</p>
                  {unplaced > 0 && <p className="mt-1 text-ink-2">{t.summaryUnknown(num(unplaced))}</p>}
                  {checks > 0 && <p className="mt-1 font-medium text-mark-ink">{t.summaryChecks(num(checks))}</p>}
                </div>
              ) : (
                <p className="flex items-center gap-2 text-xl font-semibold">
                  <CircleCheck className="size-6 text-pen-ink" strokeWidth={1.75} aria-hidden="true" />
                  {t.noDamageTitle}
                </p>
              )}
              <Legend showSide={showSide} />
            </div>
          </div>
          <PartReadout part={part} damages={damages} />
        </section>

        {/* The evidence: the photo, original or marked by the AI */}
        <div className="lg:col-start-1 lg:row-span-3 lg:row-start-1">
          <div className="lg:sticky lg:top-22">
            <PhotoPanel report={report} />
          </div>
        </div>

        {damages.length > 0 ? (
          <section className="field px-0 pb-0 pt-8 lg:col-start-2" aria-labelledby="findings-caption">
            <span id="findings-caption" className="caption">
              {t.findingsCaption}
            </span>
            <ol className="divide-y divide-rule border-t border-rule">
              {damages.map((d, i) => (
                <Finding key={i} damage={d} index={i} active={active === i} onActivate={focusFinding} />
              ))}
            </ol>
          </section>
        ) : (
          <div className="field lg:col-start-2">
            <span className="caption">{t.remarks}</span>
            <p className="font-semibold">{t.noDamageTitle}</p>
            <p className="mt-1 text-ink-2">{t.noDamageText}</p>
          </div>
        )}

        {result.warnings?.length > 0 && damages.length > 0 && (
          <div className="field lg:col-start-2">
            <span className="caption">{t.remarks}</span>
            <ul className="flex flex-col gap-1.5 text-ink-2">
              {result.warnings.map((w, i) => (
                <li key={i} className="flex gap-2">
                  <Info className="mt-1 size-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                  {w}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="print-hide mt-8 border-t border-rule pt-6">
        <Link to="/upload" viewTransition className="btn-primary w-full sm:w-auto">
          <FilePlus2 className="size-5" strokeWidth={2} aria-hidden="true" />
          {t.newReport}
        </Link>
      </div>
      </div>
    </div>
  )
}
