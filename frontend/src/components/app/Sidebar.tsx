import { NavLink, useNavigate } from 'react-router'
import { BarChart3, ChevronsLeft, ChevronsRight, Clock, FolderOpen, LayoutDashboard, Settings, Sparkles, UploadCloud } from 'lucide-react'
import { Logo } from '@/components/app/common'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { useOverview } from '@/hooks/queries'
import { REMOTE_BACKEND } from '@/lib/api'

// A hosted copy talks to a backend elsewhere (the public demo), so "runs locally" would be untrue there.
const HOSTED = REMOTE_BACKEND

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/documents', label: 'All documents', icon: FolderOpen, end: false },
  { to: '/recent', label: 'Recent', icon: Clock, end: false },
  { to: '/assistant', label: 'AI assistant', icon: Sparkles, end: false },
  { to: '/analytics', label: 'Analytics', icon: BarChart3, end: false },
  { to: '/settings', label: 'Settings', icon: Settings, end: false },
]

export function SidebarContent({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const setUploadOpen = useUi((s) => s.setUploadOpen)
  const navigate = useNavigate()
  const { data } = useOverview()
  const active = (data?.processing ?? 0) > 0

  return (
    <div className="flex h-full flex-col">
      <button type="button" onClick={() => { navigate('/'); onNavigate?.() }} className={cn('flex items-center gap-2.5 px-4 pb-4 pt-5 text-left', collapsed && 'justify-center px-0')} aria-label="Veridoc home">
        <Logo />
        {!collapsed && (
          <span className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-tight">Veridoc</span>
            <span className="block text-[11px] text-muted-foreground">Document intelligence</span>
          </span>
        )}
      </button>

      <div className={cn('px-3 pb-3', collapsed && 'px-2')}>
        {collapsed ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <button type="button" onClick={() => { setUploadOpen(true); onNavigate?.() }} aria-label="Upload document" className="ai-gradient flex h-10 w-full items-center justify-center rounded-xl text-white shadow-sm transition-transform hover:scale-[1.03]">
                <UploadCloud className="size-[18px]" />
              </button>
            </TooltipTrigger>
            <TooltipContent side="right">Upload document</TooltipContent>
          </Tooltip>
        ) : (
          <Button onClick={() => { setUploadOpen(true); onNavigate?.() }} className="ai-gradient h-10 w-full rounded-xl border-0 text-sm font-medium text-white shadow-sm hover:opacity-95">
            <UploadCloud className="size-4" /> Upload document
          </Button>
        )}
      </div>

      <nav className="flex-1 space-y-0.5 px-3" aria-label="Main">
        {NAV.map((n) => {
          const link = (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.end}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  'group relative flex h-9 items-center gap-3 rounded-lg px-3 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-sidebar-accent/60 hover:text-foreground',
                  isActive && 'bg-sidebar-accent text-sidebar-accent-foreground hover:bg-sidebar-accent',
                  collapsed && 'justify-center px-0',
                )
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && <span className="absolute left-0 top-2 h-5 w-[3px] rounded-r-full bg-primary" />}
                  <n.icon className="size-[17px] shrink-0" />
                  {!collapsed && <span className="truncate">{n.label}</span>}
                  {!collapsed && n.to === '/documents' && active && <span className="ml-auto size-2 animate-pulse-ring rounded-full bg-primary" title="Documents are processing" />}
                </>
              )}
            </NavLink>
          )
          return collapsed ? (
            <Tooltip key={n.to}>
              <TooltipTrigger asChild>{link}</TooltipTrigger>
              <TooltipContent side="right">{n.label}</TooltipContent>
            </Tooltip>
          ) : (
            link
          )
        })}
      </nav>

      {!collapsed && (
        <div className="m-3 rounded-xl border bg-card/60 p-3">
          <p className="t-label text-muted-foreground">{HOSTED ? 'Public demo' : 'Runs locally'}</p>
          <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
            {HOSTED
              ? 'Uploads are processed on the owner\u2019s computer, and there is no sign-in: anyone with this link can see them. Use sample files only.'
              : 'Tesseract OCR, MiniLM embeddings and DistilBERT QA. No paid APIs, no data leaves this machine.'}
          </p>
        </div>
      )}
    </div>
  )
}

export function Sidebar() {
  const collapsed = useUi((s) => s.sidebarCollapsed)
  const toggle = useUi((s) => s.toggleSidebar)
  return (
    <aside className={cn('relative hidden shrink-0 border-r bg-sidebar transition-[width] duration-300 ease-out lg:block', collapsed ? 'w-[68px]' : 'w-[248px]')}>
      <SidebarContent collapsed={collapsed} />
      <button
        type="button"
        onClick={toggle}
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        className="absolute -right-3 top-[26px] flex size-6 items-center justify-center rounded-full border bg-card text-muted-foreground shadow-sm transition-colors hover:text-foreground"
      >
        {collapsed ? <ChevronsRight className="size-3.5" /> : <ChevronsLeft className="size-3.5" />}
      </button>
    </aside>
  )
}
