import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { BarChart3, Clock, FileText, FolderOpen, LayoutDashboard, Settings, Sparkles, UploadCloud } from 'lucide-react'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator } from '@/components/ui/command'
import { useDocuments } from '@/hooks/queries'
import { typeMeta } from '@/lib/format'
import { useUi } from '@/store/ui'

function useDebounced<T>(v: T, ms = 220): T {
  const [d, setD] = useState(v)
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms)
    return () => clearTimeout(t)
  }, [v, ms])
  return d
}

export function CommandSearch() {
  const open = useUi((s) => s.searchOpen)
  const setOpen = useUi((s) => s.setSearchOpen)
  const setUpload = useUi((s) => s.setUploadOpen)
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const dq = useDebounced(q.trim())
  const { data, isFetching } = useDocuments({ search: dq || undefined, sort: 'uploaded_at', order: 'desc', page_size: 8 })

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen(!useUi.getState().searchOpen)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [setOpen])

  const go = (to: string) => {
    setOpen(false)
    setQ('')
    navigate(to)
  }
  const pages = [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    { to: '/documents', label: 'All documents', icon: FolderOpen },
    { to: '/recent', label: 'Recent', icon: Clock },
    { to: '/assistant', label: 'AI assistant', icon: Sparkles },
    { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    { to: '/settings', label: 'Settings', icon: Settings },
  ]
  return (
    <CommandDialog open={open} onOpenChange={setOpen} title="Search" description="Search documents by name, summary, extracted value or text">
      <CommandInput value={q} onValueChange={setQ} placeholder="Search by file name, extracted value or text" />
      <CommandList>
        <CommandEmpty>{isFetching ? 'Searching' : 'No documents match your search.'}</CommandEmpty>
        <CommandGroup heading={dq ? 'Documents' : 'Recent documents'}>
          {(data?.items ?? []).map((d) => (
            <CommandItem key={d.id} value={`${d.id} ${d.original_filename}`} onSelect={() => go(`/documents/${d.id}`)}>
              <FileText />
              <span className="min-w-0 flex-1 truncate">{d.original_filename}</span>
              <span className="text-xs" style={{ color: typeMeta(d.document_type).color }}>{d.document_type ? typeMeta(d.document_type).label : d.status}</span>
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandSeparator />
        <CommandGroup heading="Go to">
          {pages.map((p) => (
            <CommandItem key={p.to} value={`go ${p.label}`} onSelect={() => go(p.to)}><p.icon /> {p.label}</CommandItem>
          ))}
          <CommandItem value="upload new document" onSelect={() => { setOpen(false); setUpload(true) }}><UploadCloud /> Upload a document</CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
