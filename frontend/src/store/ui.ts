import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { HsvBox, LayoutLMv3Entity, PageBox, YoloDetection } from '@/types/api'

export type Theme = 'light' | 'dark' | 'system'

export function applyTheme(theme: Theme) {
  const dark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
}

interface UiState {
  theme: Theme
  setTheme: (t: Theme) => void
  sidebarCollapsed: boolean
  toggleSidebar: () => void
  mobileNavOpen: boolean
  setMobileNav: (v: boolean) => void
  uploadOpen: boolean
  setUploadOpen: (v: boolean) => void
  searchOpen: boolean
  setSearchOpen: (v: boolean) => void
}

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      theme: 'light',
      setTheme: (theme) => {
        applyTheme(theme)
        set({ theme })
      },
      sidebarCollapsed: false,
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      mobileNavOpen: false,
      setMobileNav: (mobileNavOpen) => set({ mobileNavOpen }),
      uploadOpen: false,
      setUploadOpen: (uploadOpen) => set({ uploadOpen }),
      searchOpen: false,
      setSearchOpen: (searchOpen) => set({ searchOpen }),
    }),
    { name: 'veridoc-ui', partialize: (s) => ({ theme: s.theme, sidebarCollapsed: s.sidebarCollapsed }) },
  ),
)

/** What the document viewer is showing: set by field clicks, citation clicks and page navigation. */
export interface Highlight {
  id: string
  label: string
  boxes: PageBox[]
  tone: 'field' | 'evidence'
}

export interface CombinedOverlay {
  yolo: YoloDetection[]
  hsv: HsvBox[]
}

interface WorkspaceState {
  documentId: string | null
  page: number
  highlight: Highlight | null
  showOcr: boolean
  variant: 'original' | 'processed'
  zoom: number
  layoutlmv3Entities: LayoutLMv3Entity[] | null
  combinedOverlay: CombinedOverlay | null
  reset: (documentId: string) => void
  setPage: (p: number) => void
  setHighlight: (h: Highlight | null) => void
  jumpTo: (h: Highlight) => void
  setShowOcr: (v: boolean) => void
  setVariant: (v: 'original' | 'processed') => void
  setZoom: (z: number) => void
  setLayoutlmv3Entities: (entities: LayoutLMv3Entity[] | null) => void
  setCombinedOverlay: (overlay: CombinedOverlay | null) => void
}

export const useWorkspace = create<WorkspaceState>((set) => ({
  documentId: null,
  page: 1,
  highlight: null,
  showOcr: false,
  variant: 'original',
  zoom: 1,
  layoutlmv3Entities: null,
  combinedOverlay: null,
  reset: (documentId) => set({ documentId, page: 1, highlight: null, variant: 'original', zoom: 1, layoutlmv3Entities: null, combinedOverlay: null }),
  setPage: (page) => set({ page, highlight: null }),
  setHighlight: (highlight) => set({ highlight }),
  jumpTo: (highlight) => set({ highlight, page: highlight.boxes[0]?.page ?? 1 }),
  setShowOcr: (showOcr) => set({ showOcr }),
  setVariant: (variant) => set({ variant }),
  setZoom: (zoom) => set({ zoom: Math.min(3, Math.max(0.4, zoom)) }),
  setLayoutlmv3Entities: (layoutlmv3Entities) => set({ layoutlmv3Entities }),
  setCombinedOverlay: (combinedOverlay) => set({ combinedOverlay }),
}))

/** Open a document in the workspace already pointing at a piece of evidence (used from the assistant page). */
export function stageJump(documentId: string, h: Highlight) {
  useWorkspace.setState({ documentId, page: h.boxes[0]?.page ?? 1, highlight: h, variant: 'original' })
}
