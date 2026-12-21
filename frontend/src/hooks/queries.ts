import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type ListParams } from '@/lib/api'
import type { SettingsValues, StatusOut } from '@/types/api'

export const qk = {
  docs: (p: ListParams) => ['documents', p] as const,
  doc: (id: string) => ['document', id] as const,
  status: (id: string) => ['status', id] as const,
  fields: (id: string) => ['fields', id] as const,
  page: (id: string, n: number, words: boolean) => ['page', id, n, words] as const,
  chat: (id: string) => ['chat', id] as const,
  suggestions: (id: string) => ['suggestions', id] as const,
  overview: ['overview'] as const,
  analytics: (d: number) => ['analytics', d] as const,
  settings: ['settings'] as const,
  models: ['models'] as const,
  info: ['info'] as const,
  layoutlmv3Status: ['layoutlmv3-status'] as const,
  layoutlmv3Extract: (id: string) => ['layoutlmv3-extract', id] as const,
  yoloStatus: ['yolo-status'] as const,
  combined: (id: string) => ['combined', id] as const,
}

export const useDocuments = (p: ListParams) =>
  useQuery({
    queryKey: qk.docs(p),
    queryFn: () => api.documents.list(p),
    placeholderData: keepPreviousData,
    // poll while anything on screen is still being processed
    refetchInterval: (q) => (q.state.data?.items.some((d) => d.status === 'uploaded' || d.status === 'processing') ? 2000 : false),
  })

export const useDocument = (id: string | undefined) =>
  useQuery({
    queryKey: qk.doc(id ?? ''),
    queryFn: () => api.documents.get(id as string),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === 'uploaded' || q.state.data.status === 'processing') ? 1500 : false),
  })

export const useStatus = (id: string | null | undefined, enabled = true) =>
  useQuery<StatusOut>({
    queryKey: qk.status(id ?? ''),
    queryFn: () => api.documents.status(id as string),
    enabled: !!id && enabled,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === 'completed' || q.state.data.status === 'failed') ? false : 700),
  })

export const useFields = (id: string | undefined, enabled = true) =>
  useQuery({ queryKey: qk.fields(id ?? ''), queryFn: () => api.fields.list(id as string), enabled: !!id && enabled })

export const usePage = (id: string | undefined, n: number, words: boolean, enabled = true) =>
  useQuery({ queryKey: qk.page(id ?? '', n, words), queryFn: () => api.documents.page(id as string, n, words), enabled: !!id && enabled })

export const useChat = (id: string | undefined) =>
  useQuery({ queryKey: qk.chat(id ?? ''), queryFn: () => api.chat.history(id as string), enabled: !!id })

export const useSuggestions = (id: string | undefined, enabled = true) =>
  useQuery({ queryKey: qk.suggestions(id ?? ''), queryFn: () => api.chat.suggestions(id as string), enabled: !!id && enabled, staleTime: 60_000 })

export const useOverview = () => useQuery({ queryKey: qk.overview, queryFn: api.stats.overview, refetchInterval: 8000 })
export const useAnalytics = (days: number) => useQuery({ queryKey: qk.analytics(days), queryFn: () => api.stats.analytics(days) })
export const useSettings = () => useQuery({ queryKey: qk.settings, queryFn: api.system.settings, staleTime: 30_000 })
export const useModels = () => useQuery({ queryKey: qk.models, queryFn: api.system.models, refetchInterval: 6000 })
export const useSystemInfo = () => useQuery({ queryKey: qk.info, queryFn: api.system.info })
export const useLayoutLMv3Status = () => useQuery({ queryKey: qk.layoutlmv3Status, queryFn: api.system.layoutlmv3Status, staleTime: 15_000 })

export function useExtractLayoutLMv3(docId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.documents.extractLayoutLMv3(docId),
    onSuccess: (res) => {
      qc.setQueryData(qk.layoutlmv3Extract(docId), res)
    },
    onError: (e: Error) => toast.error('LayoutLMv3 extraction failed', { description: e.message }),
  })
}

export const useYoloStatus = () => useQuery({ queryKey: qk.yoloStatus, queryFn: api.system.yoloStatus, staleTime: 15_000 })

export function useExtractCombined(docId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ conf, iou }: { conf: number; iou: number }) => api.documents.extractCombined(docId, conf, iou),
    onSuccess: (res) => {
      qc.setQueryData(qk.combined(docId), res)
    },
    onError: (e: Error) => toast.error('Combined AI extraction failed', { description: e.message }),
  })
}

export function useInvalidateAll() {
  const qc = useQueryClient()
  return () => {
    for (const k of ['documents', 'overview', 'analytics', 'info']) void qc.invalidateQueries({ queryKey: [k] })
  }
}

export function useDeleteDocuments() {
  const invalidate = useInvalidateAll()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (ids: string[]) => (ids.length === 1 ? (await api.documents.remove(ids[0]), { deleted: 1 }) : api.documents.bulkDelete(ids)),
    onSuccess: (r, ids) => {
      // A page still showing the document (the workspace) must not refetch it: the request would 404 and flash "not found" before the
      // redirect. It drops its own cache entry as it unmounts; entries nobody is watching are removed here.
      ids.forEach((id) => {
        const key = qk.doc(id)
        void qc.cancelQueries({ queryKey: key })
        if (!qc.getQueryCache().find({ queryKey: key })?.getObserversCount()) qc.removeQueries({ queryKey: key })
      })
      invalidate()
      toast.success(r.deleted === 1 ? 'Document deleted' : `${r.deleted} documents deleted`, { description: 'The file, extracted data and search index were removed.' })
    },
    onError: (e: Error) => toast.error('Could not delete', { description: e.message }),
  })
}

export function useReprocess() {
  const invalidate = useInvalidateAll()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.documents.reprocess(id),
    onSuccess: (_d, id) => {
      void qc.invalidateQueries({ queryKey: qk.doc(id) })
      void qc.invalidateQueries({ queryKey: qk.status(id) })
      invalidate()
      toast.success('Processing started again')
    },
    onError: (e: Error) => toast.error('Could not reprocess', { description: e.message }),
  })
}

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: Partial<SettingsValues>) => api.system.updateSettings(v),
    onSuccess: (r) => {
      qc.setQueryData(qk.settings, r)
      toast.success('Settings saved')
    },
    onError: (e: Error) => toast.error('Could not save settings', { description: e.message }),
  })
}
