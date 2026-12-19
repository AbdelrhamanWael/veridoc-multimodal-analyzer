import { create } from 'zustand'
import { uploadDocument, ApiError } from '@/lib/api'

export type UploadState = 'queued' | 'uploading' | 'processing' | 'done' | 'failed'

export interface UploadItem {
  key: string
  file: File
  state: UploadState
  progress: number
  documentId: string | null
  error: string | null
}

interface UploadStore {
  items: UploadItem[]
  add: (files: File[]) => void
  retry: (key: string) => void
  remove: (key: string) => void
  markDone: (key: string, failed: string | null) => void
  clearFinished: () => void
}

const controllers = new Map<string, AbortController>()
let counter = 0

export const useUploads = create<UploadStore>((set, get) => {
  const patch = (key: string, p: Partial<UploadItem>) => set((s) => ({ items: s.items.map((i) => (i.key === key ? { ...i, ...p } : i)) }))

  const start = async (key: string) => {
    const item = get().items.find((i) => i.key === key)
    if (!item) return
    const ac = new AbortController()
    controllers.set(key, ac)
    patch(key, { state: 'uploading', progress: 0, error: null })
    try {
      const doc = await uploadDocument(item.file, (f) => patch(key, { progress: f }), ac.signal)
      patch(key, { state: 'processing', progress: 1, documentId: doc.id })
    } catch (e) {
      if (e instanceof ApiError && e.code === 'aborted') return
      patch(key, { state: 'failed', error: e instanceof Error ? e.message : 'Upload failed' })
    } finally {
      controllers.delete(key)
    }
  }

  return {
    items: [],
    add: (files) => {
      const added = files.map<UploadItem>((file) => ({ key: `u${++counter}-${Date.now()}`, file, state: 'queued', progress: 0, documentId: null, error: null }))
      set((s) => ({ items: [...added, ...s.items] }))
      added.forEach((a) => void start(a.key))
    },
    retry: (key) => void start(key),
    remove: (key) => {
      controllers.get(key)?.abort()
      set((s) => ({ items: s.items.filter((i) => i.key !== key) }))
    },
    markDone: (key, failed) => patch(key, failed ? { state: 'failed', error: failed } : { state: 'done' }),
    clearFinished: () => set((s) => ({ items: s.items.filter((i) => i.state !== 'done' && i.state !== 'failed') })),
  }
})
