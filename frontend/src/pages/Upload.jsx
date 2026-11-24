// Upload page: lets the user select/upload a car photo and submit it for analysis.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertCircle, ArrowLeft, Camera, LoaderCircle, RefreshCw, ScanSearch, ShieldCheck, X } from 'lucide-react'
import CarDiagram from '../components/CarDiagram.jsx'
import { useLang } from '../i18n.jsx'
import { analyzeImage, checkHealth, validateImage } from '../services/api.js'

function formatSize(bytes, num) {
  return bytes >= 1024 * 1024 ? `${num(bytes / 1024 / 1024, 1)} MB` : `${num(Math.max(1, bytes / 1024))} KB`
}

export default function Upload({ onReport }) {
  const { t, num } = useLang()
  const navigate = useNavigate()
  const inputRef = useRef(null)
  const abortRef = useRef(null)
  const handedOver = useRef(false)

  const [file, setFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [error, setError] = useState(null) // error code
  const [loading, setLoading] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [serviceUp, setServiceUp] = useState(true)

  useEffect(() => {
    let alive = true
    checkHealth().then((ok) => alive && setServiceUp(ok))
    return () => {
      alive = false
      abortRef.current?.abort()
    }
  }, [])

  // Free the preview when it is replaced or the page closes, unless the report now owns it.
  useEffect(() => {
    return () => {
      if (previewUrl && !handedOver.current) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  // Desktop: a photo copied from anywhere can be pasted straight onto the page.
  const pickRef = useRef(null)
  useEffect(() => {
    const onPaste = (e) => {
      const pasted = e.clipboardData?.files?.[0]
      if (!pasted) return
      e.preventDefault()
      pickRef.current(pasted)
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [])

  function pick(next) {
    if (!next || loading) return
    const invalid = validateImage(next)
    if (invalid) {
      setError(invalid.code)
      return
    }
    setError(null)
    setFile(next)
    setPreviewUrl(URL.createObjectURL(next))
  }
  pickRef.current = pick

  function clear() {
    setFile(null)
    setPreviewUrl(null)
    setError(null)
    if (inputRef.current) inputRef.current.value = ''
  }

  async function analyze() {
    if (!file || loading) return
    setLoading(true)
    setError(null)
    abortRef.current = new AbortController()
    try {
      const result = await analyzeImage(file, { signal: abortRef.current.signal })
      handedOver.current = true
      onReport({ result, previewUrl, fileName: file.name, createdAt: Date.now() })
      navigate('/results', { viewTransition: true })
    } catch (err) {
      if (abortRef.current?.signal.aborted) return
      setError(err.code ?? 'server')
      setLoading(false)
      if (err.code === 'network') setServiceUp(false)
    }
  }

  const errorText = error ? (t.errors[error] ?? t.errors.server) : null

  return (
    <div className="pb-28 lg:pb-16">
      <div className="on-navy bg-ink text-on-navy">
        <div className="mx-auto max-w-6xl px-4 pb-8 pt-6 sm:px-6 sm:pt-8">
          <Link
            to="/"
            viewTransition
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-on-navy-2 hover:text-on-navy"
          >
            <ArrowLeft className="size-4 rtl:-scale-x-100" strokeWidth={1.75} aria-hidden="true" />
            {t.backHome}
          </Link>

          <div className="sheet-rule mt-3 pt-5">
            <h1 className="text-3xl font-semibold tracking-[-0.02em] sm:text-4xl">{t.uploadTitle}</h1>
            <p className="mt-2 text-lg text-on-navy-2">{t.uploadLead}</p>
          </div>
        </div>
      </div>

      <div className="mx-auto max-w-6xl px-4 pt-6 sm:px-6">

      {!serviceUp && (
        <p role="status" className="mt-6 flex items-start gap-2.5 border border-rule bg-field px-4 py-3 text-sm text-ink-2">
          <AlertCircle className="mt-0.5 size-4 shrink-0 text-ink" strokeWidth={1.75} aria-hidden="true" />
          {t.serviceDown}
        </p>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] lg:gap-10">
        {/* Photo field */}
        <div>
          <div
            className={`field p-0 pt-8 ${dragging ? 'border-pen bg-pen-wash' : ''} ${error ? 'border-mark-ink' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragging(false)
              pick(e.dataTransfer.files?.[0])
            }}
          >
            <span className="caption">{t.photoCaption}</span>

            {!previewUrl ? (
              <label className="flex min-h-[19rem] cursor-pointer flex-col items-center justify-center gap-3 px-6 pb-8 text-center focus-within:outline-2 focus-within:outline-pen-ink sm:min-h-[24rem]">
                <input
                  ref={inputRef}
                  type="file"
                  accept="image/jpeg,image/png,.jpg,.jpeg,.png"
                  className="sr-only"
                  onChange={(e) => pick(e.target.files?.[0])}
                  aria-describedby="photo-formats"
                />
                <span className="grid size-16 place-items-center rounded-full bg-pen-wash text-pen-ink">
                  <Camera className="size-7" strokeWidth={1.75} aria-hidden="true" />
                </span>
                <span className="text-lg font-semibold text-pen-ink underline decoration-1 underline-offset-4">
                  {t.choosePhoto}
                </span>
                <span className="hidden text-ink-2 sm:block">{t.dropHint}</span>
                <span id="photo-formats" className="text-sm text-ink-3">
                  {t.formats}
                </span>
              </label>
            ) : (
              <div className="relative">
                <img
                  key={previewUrl}
                  src={previewUrl}
                  alt={t.photoCaption}
                  style={{ viewTransitionName: 'report-photo' }}
                  className={`ink-in mx-auto block max-h-[62vh] w-full object-contain transition-opacity duration-300 ${loading ? 'opacity-40' : ''}`}
                />
                {loading && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="absolute inset-x-4 bottom-4 flex items-center gap-4 border border-ink bg-paper p-4 sm:inset-x-auto sm:start-4 sm:max-w-sm"
                  >
                    <div className="w-12 shrink-0">
                      <CarDiagram tracing animate={false} label="" />
                    </div>
                    <div>
                      <p className="font-semibold">{t.analyzingTitle}</p>
                      <p className="mt-1 text-sm leading-relaxed text-ink-2">{t.analyzingSteps}</p>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {errorText && (
            <p role="alert" className="mt-3 flex items-start gap-2.5 text-[0.9375rem] font-medium text-mark-ink">
              <AlertCircle className="mt-0.5 size-[1.1rem] shrink-0" strokeWidth={2} aria-hidden="true" />
              <span>
                {errorText}
                {file && !loading && ['network', 'timeout', 'server'].includes(error) && (
                  <>
                    {' '}
                    <button type="button" onClick={analyze} className="link-pen font-medium">
                      {t.tryAgain}
                    </button>
                  </>
                )}
              </span>
            </p>
          )}
        </div>

        {/* Side column: file, tips, action */}
        <div className="flex flex-col gap-4">
          {file && (
            <div className="field">
              <span className="caption">{t.fileCaption}</span>
              <p className="truncate font-medium" dir="ltr">
                {file.name}
              </p>
              <p className="text-sm text-ink-2">{formatSize(file.size, num)}</p>
              <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => inputRef.current?.click()}
                  className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-pen-ink disabled:text-ink-3"
                >
                  <RefreshCw className="size-4" strokeWidth={1.75} aria-hidden="true" />
                  {t.replacePhoto}
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={clear}
                  className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-ink disabled:text-ink-3"
                >
                  <X className="size-4" strokeWidth={1.75} aria-hidden="true" />
                  {t.removePhoto}
                </button>
              </div>
              {/* Hidden input kept for "change photo" once a preview is showing. */}
              <input
                ref={inputRef}
                type="file"
                accept="image/jpeg,image/png,.jpg,.jpeg,.png"
                className="sr-only"
                tabIndex={-1}
                aria-hidden="true"
                onChange={(e) => pick(e.target.files?.[0])}
              />
            </div>
          )}

          <div className="field">
            <span className="caption">{t.tipsCaption}</span>
            <ul className="flex flex-col gap-2 text-[0.9375rem] leading-relaxed text-ink-2">
              {[t.tip1, t.tip2, t.tip3].map((tip) => (
                <li key={tip} className="flex gap-2.5">
                  <span className="mt-[0.6rem] size-1.5 shrink-0 bg-ink" aria-hidden="true" />
                  {tip}
                </li>
              ))}
            </ul>
          </div>

          <p className="flex items-center gap-2 text-sm text-ink-2">
            <ShieldCheck className="size-4 shrink-0 text-pen-ink" strokeWidth={1.75} aria-hidden="true" />
            {t.privacy}
          </p>

          <div className="fixed inset-x-0 bottom-0 z-10 border-t border-rule bg-paper/95 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur-sm lg:static lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none">
            <button type="button" onClick={analyze} disabled={!file || loading} className="btn-primary w-full">
              {loading ? (
                <>
                  <LoaderCircle className="size-5 animate-spin" strokeWidth={2} aria-hidden="true" />
                  {t.analyzing}
                </>
              ) : (
                <>
                  <ScanSearch className="size-5" strokeWidth={2} aria-hidden="true" />
                  {t.analyze}
                </>
              )}
            </button>
          </div>
        </div>
      </div>
      </div>
    </div>
  )
}
