// App root: defines the top-level layout and page routing.
import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Languages } from 'lucide-react'
import { useLang } from './i18n.jsx'
import Home from './pages/Home.jsx'
import Upload from './pages/Upload.jsx'
import Results from './pages/Results.jsx'

function Logo() {
  // A tiny condition-sheet car with one marked panel.
  return (
    <svg viewBox="0 0 20 32" className="h-7 w-auto" aria-hidden="true">
      <rect x="1.5" y="1.5" width="17" height="29" rx="5" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <rect x="5" y="9" width="10" height="5" rx="1" fill="var(--color-field)" stroke="currentColor" strokeWidth="1" />
      <rect x="5" y="19" width="10" height="8" rx="1" fill="var(--color-mark)" />
    </svg>
  )
}

export default function App() {
  const { t, toggle } = useLang()
  const { pathname } = useLocation()

  // The current report lives only in memory: nothing about the photo is stored in the browser.
  const [report, setReport] = useState(null)
  const startReport = useCallback((next) => {
    setReport((prev) => {
      if (prev?.previewUrl && prev.previewUrl !== next?.previewUrl) URL.revokeObjectURL(prev.previewUrl)
      return next
    })
  }, [])

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:start-3 focus:top-3 focus:z-50 focus:bg-paper focus:text-ink focus:px-3 focus:py-2"
      >
        {t.skip}
      </a>

      <header className="on-navy sticky top-0 z-30 bg-ink text-on-navy print:hidden">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5 font-semibold tracking-tight text-on-navy">
            <Logo />
            <span dir="ltr">{t.appName}</span>
          </Link>
          <button
            type="button"
            onClick={toggle}
            aria-label={t.switchLabel}
            className="inline-flex min-h-11 items-center gap-2 px-3 text-sm font-medium text-on-navy-2 transition-colors hover:text-on-navy"
          >
            <Languages className="size-4" strokeWidth={1.75} aria-hidden="true" />
            <span lang={t.switchTo === 'English' ? 'en' : 'ar'}>{t.switchTo}</span>
          </button>
        </div>
      </header>

      <main id="main" className="flex-1">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/upload" element={<Upload onReport={startReport} />} />
          <Route path="/results" element={<Results report={report} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>

      <footer className="on-navy bg-ink print:hidden">
        <div className="mx-auto max-w-6xl px-4 py-5 text-sm text-on-navy-2 sm:px-6">
          <p>{t.disclaimer}</p>
        </div>
      </footer>
    </div>
  )
}
