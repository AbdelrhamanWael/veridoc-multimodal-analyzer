import type {
  Analytics, AskResponse, ChatMessage, CombinedResult, Doc, DocDetail, DocList, Field, LayoutLMv3Result, LayoutLMv3Status, ModelStatus,
  Overview, PageDetail, SettingsResponse, SettingsValues, StatusOut, SystemInfo, YoloResult, YoloStatus,
} from '@/types/api'

export class ApiError extends Error {
  status: number
  code: string | undefined
  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

declare global {
  interface Window { __VERIDOC_API__?: string }
}

// Same-origin by default (the backend serves the UI, or Vite proxies /api in development). When the UI is hosted separately from
// its backend, the address comes from /config.js at load time (so it can change without a rebuild) or, failing that, from
// VITE_API_BASE at build time, e.g. https://api.example.com/api
let base = (window.__VERIDOC_API__?.trim() || (import.meta.env.VITE_API_BASE as string | undefined) || '/api').replace(/\/+$/, '')
/** True when the interface talks to a backend somewhere else, not to the server that delivered it. */
export const REMOTE_BACKEND = base !== '/api'

const NETWORK_MESSAGE = REMOTE_BACKEND
  ? 'The demo server is not reachable right now. Its address changes from time to time, so wait a minute and press Try again.'
  : 'Cannot reach the server. Check that the backend is running (double-click start.bat in the project folder), then reload this page.'

/**
 * A hosted copy asks its own host for the current backend address when a connection fails: the address of a free tunnel changes
 * now and then, and the host republishes /config.js when it does. Returns true when the address changed.
 */
async function refreshBase(): Promise<boolean> {
  if (!REMOTE_BACKEND) return false
  try {
    const res = await fetch(`/config.js?t=${Date.now()}`, { cache: 'no-store' })
    const next = /__VERIDOC_API__\s*=\s*'([^']*)'/.exec(await res.text())?.[1]?.trim().replace(/\/+$/, '')
    if (next && next !== base) {
      base = next
      return true
    }
  } catch {
    /* the interface's own host is unreachable too; keep the old address */
  }
  return false
}

async function parse(res: Response): Promise<unknown> {
  if (res.status === 204) return null
  const text = await res.text()
  try {
    return text ? JSON.parse(text) : null
  } catch {
    return text
  }
}

function messageOf(body: unknown, fallback: string): { message: string; code?: string } {
  if (body && typeof body === 'object') {
    const b = body as { error?: { code?: string; message?: string }; detail?: unknown }
    if (b.error?.message) return { message: b.error.message, code: b.error.code }
    if (Array.isArray(b.detail) && b.detail[0] && typeof b.detail[0] === 'object') {
      const d = b.detail[0] as { msg?: string }
      if (d.msg) return { message: d.msg }
    }
    if (typeof b.detail === 'string') return { message: b.detail }
  }
  return { message: fallback }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const send = () =>
    fetch(base + path, {
      ...init,
      headers: { ...(init?.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}), ...init?.headers },
    })
  let res: Response
  try {
    res = await send()
  } catch {
    if (!(await refreshBase())) throw new ApiError(NETWORK_MESSAGE, 0, 'network')
    try {
      res = await send() // the backend moved: one retry at its new address
    } catch {
      throw new ApiError(NETWORK_MESSAGE, 0, 'network')
    }
  }
  const body = await parse(res)
  // Our backend answers every error with JSON. A plain-text or HTML error from the API address means something else is answering
  // (a static host with no backend behind it, or a gateway whose upstream is down), so say that instead of "Request failed (404)".
  if (!res.ok && typeof body === 'string' && [404, 502, 503, 504].includes(res.status)) {
    throw new ApiError('Cannot reach the analysis server. This page is only the interface: the OCR and AI backend has to be running too (on your computer, double-click start.bat, or set VITE_API_BASE to a hosted backend).', 0, 'network')
  }
  if (!res.ok) {
    const m = messageOf(body, `Request failed (${res.status})`)
    throw new ApiError(m.message, res.status, m.code)
  }
  return body as T
}

export interface ListParams {
  search?: string
  type?: string
  status?: string
  sort?: 'uploaded_at' | 'name' | 'type' | 'size'
  order?: 'asc' | 'desc'
  page?: number
  page_size?: number
}

function qs(params: Record<string, unknown>): string {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '' && v !== 'all') u.set(k, String(v))
  const s = u.toString()
  return s ? `?${s}` : ''
}

export const api = {
  documents: {
    list: (p: ListParams) => request<DocList>('/documents' + qs({ ...p })),
    get: (id: string) => request<DocDetail>(`/documents/${id}`),
    status: (id: string) => request<StatusOut>(`/documents/${id}/status`),
    remove: (id: string) => request<null>(`/documents/${id}`, { method: 'DELETE' }),
    bulkDelete: (ids: string[]) => request<{ deleted: number }>('/documents/bulk-delete', { method: 'POST', body: JSON.stringify({ ids }) }),
    reprocess: (id: string) => request<Doc>(`/documents/${id}/reprocess`, { method: 'POST' }),
    page: (id: string, n: number, words = false) => request<PageDetail>(`/documents/${id}/pages/${n}${words ? '?words=true' : ''}`),
    fileUrl: (id: string) => `${base}/documents/${id}/file`,
    thumbnailUrl: (id: string) => `${base}/documents/${id}/thumbnail`,
    pageImageUrl: (id: string, n: number, variant: 'original' | 'processed' = 'original', w?: number) =>
      `${base}/documents/${id}/pages/${n}/image${qs({ variant, w })}`,
    extractLayoutLMv3: (id: string) => request<LayoutLMv3Result>(`/documents/${id}/extract-layoutlmv3`, { method: 'POST' }),
    detectElements: (id: string, conf = 0.25, iou = 0.45) =>
      request<YoloResult>(`/documents/${id}/detect-elements${qs({ conf, iou })}`, { method: 'POST' }),
    extractCombined: (id: string, conf = 0.25, iou = 0.45) =>
      request<CombinedResult>(`/documents/${id}/extract-combined${qs({ conf, iou })}`, { method: 'POST' }),
  },
  fields: {
    list: (id: string) => request<Field[]>(`/documents/${id}/fields`),
    update: (id: string, fid: number, value: string | null) =>
      request<Field>(`/documents/${id}/fields/${fid}`, { method: 'PATCH', body: JSON.stringify({ value }) }),
    revert: (id: string, fid: number) => request<Field>(`/documents/${id}/fields/${fid}/revert`, { method: 'POST' }),
  },
  chat: {
    history: (id: string) => request<ChatMessage[]>(`/documents/${id}/chat`),
    ask: (id: string, question: string) =>
      request<AskResponse>(`/documents/${id}/ask`, { method: 'POST', body: JSON.stringify({ question }) }),
    clear: (id: string) => request<null>(`/documents/${id}/chat`, { method: 'DELETE' }),
    suggestions: (id: string) => request<string[]>(`/documents/${id}/suggestions`),
  },
  stats: {
    overview: () => request<Overview>('/stats/overview'),
    analytics: (days = 14) => request<Analytics>(`/stats/analytics?days=${days}`),
  },
  system: {
    settings: () => request<SettingsResponse>('/settings'),
    updateSettings: (v: Partial<SettingsValues>) => request<SettingsResponse>('/settings', { method: 'PUT', body: JSON.stringify(v) }),
    resetSettings: () => request<SettingsResponse>('/settings/reset', { method: 'POST' }),
    models: () => request<ModelStatus[]>('/system/models'),
    warmup: (key: string) => request<ModelStatus>(`/system/models/${key}/warmup`, { method: 'POST' }),
    info: () => request<SystemInfo>('/system/info'),
    health: () => request<{ status: string; version: string }>('/health'),
    layoutlmv3Status: () => request<LayoutLMv3Status>('/system/layoutlmv3-status'),
    yoloStatus: () => request<YoloStatus>('/system/yolo-status'),
  },
}

/** Upload with real byte progress (fetch cannot report upload progress). */
export function uploadDocument(file: File, onProgress: (fraction: number) => void, signal?: AbortSignal): Promise<Doc> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${base}/documents`)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total)
    }
    xhr.onload = () => {
      let body: unknown = null
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        /* non-JSON error body */
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(1)
        resolve(body as Doc)
      } else {
        const m = messageOf(body, `Upload failed (${xhr.status})`)
        reject(new ApiError(m.message, xhr.status, m.code))
      }
    }
    xhr.onerror = () => {
      void refreshBase() // so the next attempt goes to the new address
      reject(new ApiError(NETWORK_MESSAGE, 0, 'network'))
    }
    xhr.onabort = () => reject(new ApiError('Upload cancelled', 0, 'aborted'))
    signal?.addEventListener('abort', () => xhr.abort())
    const fd = new FormData()
    fd.append('file', file)
    xhr.send(fd)
  })
}
