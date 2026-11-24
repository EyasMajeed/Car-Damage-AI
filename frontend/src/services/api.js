// API client: functions for calling the FastAPI backend endpoints.
//
// In development Vite proxies /api and /health to http://localhost:8000 (see vite.config.js),
// so the base URL is empty. For a deployed build set VITE_API_URL, e.g. https://api.example.com
const BASE_URL = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

export const MAX_UPLOAD_MB = 10
const ALLOWED_TYPES = ['image/jpeg', 'image/png']
const ALLOWED_EXTENSIONS = ['.jpg', '.jpeg', '.png']
const TIMEOUT_MS = 60_000

/** Error with a stable `code` the UI can translate (matches the backend's error codes). */
export class ApiError extends Error {
  constructor(code, message, status = 0) {
    super(message)
    this.code = code
    this.status = status
  }
}

/** Same rules as the backend, checked before uploading so the user gets instant feedback. */
export function validateImage(file) {
  const name = file.name.toLowerCase()
  if (!ALLOWED_TYPES.includes(file.type) || !ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return new ApiError('invalid_file_type', 'Only JPG, JPEG and PNG images are accepted.')
  }
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return new ApiError('file_too_large', `The image must be ${MAX_UPLOAD_MB} MB or smaller.`)
  }
  return null
}

async function request(path, options = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort('timeout'), TIMEOUT_MS)
  const cancel = () => controller.abort('cancelled')
  if (options.signal?.aborted) cancel()
  options.signal?.addEventListener('abort', cancel, { once: true })

  try {
    let response
    try {
      response = await fetch(BASE_URL + path, { ...options, signal: controller.signal })
    } catch (err) {
      if (controller.signal.reason === 'timeout') throw new ApiError('timeout', 'Request timed out.')
      if (controller.signal.aborted) throw err
      throw new ApiError('network', 'Could not reach the backend.')
    }

    // The timeout also covers reading the body.
    const body = await response.json().catch((err) => {
      if (controller.signal.reason === 'timeout') throw new ApiError('timeout', 'Request timed out.')
      if (controller.signal.aborted) throw err
      return null
    })
    if (!response.ok) {
      const error = body?.error
      throw new ApiError(error?.code ?? 'server', error?.message ?? `HTTP ${response.status}`, response.status)
    }
    // e.g. a static host answering /api with index.html
    if (body === null) throw new ApiError('server', 'The backend did not return JSON.', response.status)
    return body
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', cancel)
  }
}

/** GET /health → true when the backend answers. */
export async function checkHealth() {
  try {
    const body = await request('/health')
    return body?.status === 'ok'
  } catch {
    return false
  }
}

/**
 * POST /api/analyze with one image.
 * Resolves to { id, status, image_url, processing_ms, warnings[], damages[] }
 * where each damage is { type, part, confidence, area_percent, needs_inspection }.
 */
export function analyzeImage(file, { signal } = {}) {
  const form = new FormData()
  form.append('file', file)
  return request('/api/analyze', { method: 'POST', body: form, signal })
}

/** Full URL of the annotated image (GET /api/results/{id}/image). */
export function resultImageUrl(result) {
  return BASE_URL + (result.image_url ?? `/api/results/${result.id}/image`)
}
