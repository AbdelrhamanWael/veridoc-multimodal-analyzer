import { Link, useLocation, useNavigate } from 'react-router'
import { Bell, ChevronRight, Menu, Monitor, Moon, Search, Settings as SettingsIcon, Sun, UploadCloud } from 'lucide-react'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Kbd } from '@/components/app/common'
import { useDocument, useSettings, useDocuments } from '@/hooks/queries'
import { initials, relativeTime } from '@/lib/format'
import { useUi, type Theme } from '@/store/ui'
import { useUploads } from '@/store/uploads'

const TITLES: Record<string, string> = { '': 'Overview', documents: 'All documents', recent: 'Recent', assistant: 'AI assistant', analytics: 'Analytics', settings: 'Settings' }

function Breadcrumbs() {
  const { pathname } = useLocation()
  const parts = pathname.split('/').filter(Boolean)
  const id = parts[0] === 'documents' ? parts[1] : parts[0] === 'assistant' ? parts[1] : undefined
  const { data } = useDocument(id)
  const root = TITLES[parts[0] ?? ''] ?? 'Overview'
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
      <Link to={'/' + (parts[0] ?? '')} className={id ? 'hidden whitespace-nowrap text-muted-foreground hover:text-foreground sm:inline' : 'whitespace-nowrap font-medium'}>{root}</Link>
      {id && (
        <>
          <ChevronRight className="hidden size-3.5 shrink-0 text-muted-foreground sm:block" />
          <span className="truncate font-medium">{data?.original_filename ?? 'Document'}</span>
        </>
      )}
    </nav>
  )
}

function ThemeMenu() {
  const theme = useUi((s) => s.theme)
  const setTheme = useUi((s) => s.setTheme)
  const Icon = theme === 'dark' ? Moon : theme === 'light' ? Sun : Monitor
  const opts: { v: Theme; label: string; icon: typeof Sun }[] = [
    { v: 'light', label: 'Light', icon: Sun },
    { v: 'dark', label: 'Dark', icon: Moon },
    { v: 'system', label: 'System', icon: Monitor },
  ]
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Change theme"><Icon /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-36">
        {opts.map((o) => (
          <DropdownMenuItem key={o.v} onClick={() => setTheme(o.v)} className={theme === o.v ? 'bg-accent text-accent-foreground' : ''}>
            <o.icon /> {o.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function Notifications() {
  const uploads = useUploads((s) => s.items)
  const { data: failed } = useDocuments({ status: 'failed', sort: 'uploaded_at', order: 'desc', page_size: 5 })
  const { data: done } = useDocuments({ status: 'completed', sort: 'uploaded_at', order: 'desc', page_size: 5 })
  const navigate = useNavigate()
  const entries = [
    ...(failed?.items ?? []).map((d) => ({ id: d.id, tone: 'bad' as const, title: `${d.original_filename} failed`, sub: d.error_message ?? 'Processing failed', at: d.uploaded_at })),
    ...(done?.items ?? []).map((d) => ({ id: d.id, tone: 'ok' as const, title: `${d.original_filename} is ready`, sub: `${d.field_count} fields extracted`, at: d.processed_at ?? d.uploaded_at })),
  ].sort((a, b) => (a.at < b.at ? 1 : -1)).slice(0, 6)
  const busy = uploads.filter((u) => u.state === 'uploading' || u.state === 'processing').length
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Notifications" className="relative">
          <Bell />
          {(busy > 0 || (failed?.total ?? 0) > 0) && <span className={`absolute right-1.5 top-1.5 size-2 rounded-full ${(failed?.total ?? 0) > 0 ? 'bg-destructive' : 'bg-primary animate-pulse-ring'}`} />}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0">
        <div className="border-b px-4 py-3 text-sm font-medium">Activity</div>
        <div className="max-h-80 overflow-auto p-1.5">
          {busy > 0 && <p className="px-3 py-2 text-xs text-muted-foreground">{busy} upload{busy > 1 ? 's' : ''} in progress</p>}
          {entries.length === 0 && <p className="px-3 py-8 text-center text-sm text-muted-foreground">No activity yet</p>}
          {entries.map((e) => (
            <button key={e.id + e.tone} type="button" onClick={() => navigate(`/documents/${e.id}`)} className="flex w-full items-start gap-3 rounded-lg px-3 py-2 text-left hover:bg-muted">
              <span className={`mt-1.5 size-2 shrink-0 rounded-full ${e.tone === 'ok' ? 'bg-success' : 'bg-destructive'}`} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium">{e.title}</span>
                <span className="block truncate text-xs text-muted-foreground">{e.sub} - {relativeTime(e.at)}</span>
              </span>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  )
}

export function Topbar() {
  const setMobileNav = useUi((s) => s.setMobileNav)
  const setSearchOpen = useUi((s) => s.setSearchOpen)
  const setUploadOpen = useUi((s) => s.setUploadOpen)
  const { data: settings } = useSettings()
  const navigate = useNavigate()
  const name = settings?.values.display_name ?? 'Local user'
  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur-md sm:px-5">
      <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu /></Button>
      <div className="min-w-0 flex-1"><Breadcrumbs /></div>
      <button
        type="button"
        onClick={() => setSearchOpen(true)}
        className="hidden h-9 w-64 items-center gap-2 rounded-lg border bg-card px-3 text-sm text-muted-foreground transition-colors hover:border-ring/50 md:flex"
        aria-label="Open search"
      >
        <Search className="size-4" /> <span className="flex-1 text-left">Search documents</span> <Kbd>Ctrl K</Kbd>
      </button>
      <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open search" onClick={() => setSearchOpen(true)}><Search /></Button>
      <Button size="sm" className="hidden sm:inline-flex" onClick={() => setUploadOpen(true)}><UploadCloud /> Upload</Button>
      <Notifications />
      <ThemeMenu />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="rounded-full outline-none ring-offset-background focus-visible:ring-2 focus-visible:ring-ring" aria-label="Profile menu">
            <Avatar className="size-8"><AvatarFallback className="ai-gradient text-[11px] font-semibold text-white">{initials(name)}</AvatarFallback></Avatar>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel className="font-normal">
            <span className="block text-sm font-medium">{name}</span>
            <span className="block text-xs text-muted-foreground">Local workspace</span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => navigate('/settings')}><SettingsIcon /> Settings</DropdownMenuItem>
          <DropdownMenuItem onClick={() => navigate('/analytics')}>Analytics</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  )
}
