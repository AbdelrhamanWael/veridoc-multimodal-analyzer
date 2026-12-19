import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { AlertCircle, ArrowUp, Check, Copy, FileText, Quote, RotateCw, Sparkles, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { ErrorState } from '@/components/app/common'
import { qk, useChat, useSuggestions } from '@/hooks/queries'
import { api } from '@/lib/api'
import { ABSTAIN_LABEL, answerMethodLabel } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ChatMessage, Evidence } from '@/types/api'

function Dots() {
  return <span className="inline-flex items-center gap-1" aria-label="Thinking">{[0, 1, 2].map((i) => <span key={i} className="size-1.5 animate-dot rounded-full bg-primary/70" style={{ animationDelay: `${i * 0.15}s` }} />)}</span>
}

function Snippet({ e }: { e: Evidence }) {
  const text = e.text.length > 320 && e.span ? e.text.slice(Math.max(0, e.span[0] - 120), e.span[1] + 120) : e.text.slice(0, 320)
  const offset = e.text.length > 320 && e.span ? Math.max(0, e.span[0] - 120) : 0
  const s = e.span ? [e.span[0] - offset, e.span[1] - offset] : null
  if (!s || s[0] < 0 || s[1] > text.length) return <span>{text}{e.text.length > text.length ? '...' : ''}</span>
  return <span>{text.slice(0, s[0])}<mark className="rounded bg-primary/15 px-0.5 font-medium text-foreground">{text.slice(s[0], s[1])}</mark>{text.slice(s[1])}</span>
}

export function CitationCard({ e, onCite, index }: { e: Evidence; onCite: (e: Evidence) => void; index: number }) {
  return (
    <button type="button" onClick={() => onCite(e)} data-testid="citation"
      className="group w-full rounded-xl border bg-card/80 p-3 text-left transition-all hover:border-primary/50 hover:shadow-sm focus-visible:outline-2">
      <span className="mb-1.5 flex items-center gap-2 text-[11px] text-muted-foreground">
        <span className="flex size-4 items-center justify-center rounded bg-accent text-[10px] font-semibold text-accent-foreground">{index + 1}</span>
        <FileText className="size-3" />
        <span className="font-medium text-foreground">Page {e.page}</span>
        {e.field_name && <span className="rounded-full bg-muted px-1.5 py-px">{e.field_label ?? 'field'}</span>}
        {e.corrected && <span className="rounded-full bg-accent px-1.5 py-px text-accent-foreground">your correction</span>}
        <span className="ml-auto text-primary opacity-0 transition-opacity group-hover:opacity-100">Show in document</span>
      </span>
      {e.claim && <span className="mb-1 block text-xs font-medium text-foreground">Supports: {e.claim}</span>}
      <span className="block whitespace-pre-line text-xs leading-relaxed text-muted-foreground"><Snippet e={e} /></span>
      {e.corrected && e.original_value && <span className="mt-1 block text-[11px] text-muted-foreground">The document itself reads: {e.original_value}</span>}
    </button>
  )
}

function AssistantMessage({ m, onCite, onRetry, canRetry, onAsk }: { m: ChatMessage; onCite: (e: Evidence) => void; onRetry: () => void; canRetry: boolean; onAsk: (q: string) => void }) {
  const [copied, setCopied] = useState(false)
  const clarify = m.meta?.needs_clarification === true
  const answered = m.meta?.answerable !== false
  const sources = m.sources ?? []
  const isModel = m.meta?.method === 'transformer-qa' && answered
  const copy = async () => {
    await navigator.clipboard.writeText(m.content)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="flex gap-2.5">
      <span className="ai-gradient mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg text-white"><Sparkles className="size-3.5" /></span>
      <div className="min-w-0 flex-1 space-y-2.5">
        <div className={cn('rounded-2xl rounded-tl-md border px-3.5 py-3', answered ? 'bg-card' : 'border-warning/40 bg-warning-soft/60')} data-testid="assistant-message" data-answerable={answered}>
          {!answered && clarify && <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium"><AlertCircle className="size-3.5" /> Which one do you mean?</p>}
          {!answered && !clarify && <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-[color-mix(in_oklch,var(--warning),var(--foreground)_35%)]"><AlertCircle className="size-3.5" /> No answer found</p>}
          <p className="whitespace-pre-line break-words text-sm leading-relaxed">{m.content}</p>
          {clarify && (m.meta?.clarification ?? []).length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">{(m.meta?.clarification ?? []).map((q) => <Button key={q} size="xs" variant="outline" onClick={() => onAsk(q)}>{q}</Button>)}</div>
          )}
          <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px] text-muted-foreground">
            {m.meta && <span className="rounded-full bg-muted px-2 py-0.5">{answered ? answerMethodLabel(m.meta.method) : clarify ? 'Needs clarification' : 'Abstained'}</span>}
            {!answered && !clarify && m.meta?.abstain_code && <span className="rounded-full bg-muted px-2 py-0.5">{ABSTAIN_LABEL[m.meta.abstain_code] ?? m.meta.abstain_code}</span>}
            {m.meta?.uses_correction && <span className="rounded-full bg-accent px-2 py-0.5 text-accent-foreground">Uses your correction</span>}
            {isModel && m.meta?.score != null && (
              <Tooltip>
                <TooltipTrigger asChild><span className="t-num cursor-help underline decoration-dotted underline-offset-2" data-testid="model-score">Model score {m.meta.score.toFixed(2)}</span></TooltipTrigger>
                <TooltipContent className="max-w-[260px]">The QA model's own score for this answer span. It is not a probability that the answer is correct, and a high score can still be wrong.</TooltipContent>
              </Tooltip>
            )}
            {m.meta?.reason && <span className="min-w-0 flex-1 basis-full sm:basis-auto">{m.meta.reason}</span>}
            <span className="ml-auto flex items-center gap-0.5">
              <Button variant="ghost" size="icon-xs" aria-label="Copy answer" onClick={() => void copy()}>{copied ? <Check /> : <Copy />}</Button>
              {canRetry && <Button variant="ghost" size="icon-xs" aria-label="Ask again" onClick={onRetry}><RotateCw /></Button>}
            </span>
          </div>
        </div>
        {sources.length > 0 && (
          <div className="space-y-1.5">
            <p className="t-label flex items-center gap-1.5 text-muted-foreground"><Quote className="size-3" /> {answered ? 'Evidence' : 'Closest passages'}</p>
            {sources.slice(0, answered ? 3 : 2).map((s, i) => <CitationCard key={i} e={s} index={i} onCite={onCite} />)}
          </div>
        )}
      </div>
    </div>
  )
}

export function ChatPanel({ docId, onCite, className, compact }: { docId: string; onCite: (e: Evidence) => void; className?: string; compact?: boolean }) {
  const qc = useQueryClient()
  const chat = useChat(docId)
  const suggestions = useSuggestions(docId)
  const [text, setText] = useState('')
  const [pendingQ, setPendingQ] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const messages = chat.data ?? []

  const ask = useMutation({
    mutationFn: (q: string) => api.chat.ask(docId, q),
    onMutate: (q) => setPendingQ(q),
    onSuccess: (r) => qc.setQueryData<ChatMessage[]>(qk.chat(docId), (old) => [...(old ?? []), r.user_message, r.assistant_message]),
    onError: (e: Error) => toast.error('Could not get an answer', { description: e.message }),
    onSettled: () => setPendingQ(null),
  })
  const clear = useMutation({
    mutationFn: () => api.chat.clear(docId),
    onSuccess: () => { qc.setQueryData(qk.chat(docId), []); toast.success('Conversation cleared') },
  })

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages.length, pendingQ])

  const send = (q?: string) => {
    const v = (q ?? text).trim()
    if (v.length < 2 || ask.isPending) return
    setText('')
    ask.mutate(v)
  }

  return (
    <div className={cn('flex h-full min-h-0 flex-col', className)}>
      <div className="flex items-center justify-between border-b px-4 py-2.5">
        <h2 className="t-h2 flex items-center gap-2"><Sparkles className="size-4 text-primary" /> Ask this document</h2>
        {messages.length > 0 && <Button variant="ghost" size="xs" onClick={() => clear.mutate()} disabled={clear.isPending}><Trash2 /> Clear</Button>}
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4" role="log" aria-live="polite" aria-label="Conversation">
        {chat.isLoading && <div className="space-y-3"><Skeleton className="ml-auto h-9 w-2/3" /><Skeleton className="h-24" /></div>}
        {chat.isError && <ErrorState message={chat.error.message} onRetry={() => void chat.refetch()} />}
        {!chat.isLoading && messages.length === 0 && !pendingQ && (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <span className="ai-gradient mb-3 flex size-11 items-center justify-center rounded-2xl text-white"><Sparkles className="size-5" /></span>
            <p className="text-sm font-medium">Ask anything about this document</p>
            <p className="t-meta mt-1 max-w-[260px]">Answers come only from the document and cite the page. If it is not there, you will be told.</p>
          </div>
        )}
        {messages.map((m, i) => m.role === 'user' ? (
          <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end">
            <p className="max-w-[88%] break-words rounded-2xl rounded-tr-md bg-primary px-3.5 py-2 text-sm text-primary-foreground" data-testid="user-message">{m.content}</p>
          </motion.div>
        ) : (
          <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
            <AssistantMessage m={m} onCite={onCite} canRetry={!ask.isPending} onAsk={(q) => send(q)} onRetry={() => { const prev = messages[i - 1]; if (prev?.role === 'user') send(prev.content) }} />
          </motion.div>
        ))}
        <AnimatePresence>
          {pendingQ && (
            <motion.div key="pending" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="space-y-4">
              <div className="flex justify-end"><p className="max-w-[88%] rounded-2xl rounded-tr-md bg-primary px-3.5 py-2 text-sm text-primary-foreground">{pendingQ}</p></div>
              <div className="flex gap-2.5"><span className="ai-gradient flex size-7 items-center justify-center rounded-lg text-white"><Sparkles className="size-3.5" /></span><div className="rounded-2xl rounded-tl-md border bg-card px-4 py-3"><Dots /></div></div>
            </motion.div>
          )}
        </AnimatePresence>
        <div ref={end} />
      </div>

      <div className="border-t bg-card/60 p-3">
        {(messages.length === 0 || !compact) && (suggestions.data?.length ?? 0) > 0 && (
          <div className="mb-2.5 flex flex-wrap gap-1.5" aria-label="Suggested questions">
            {suggestions.data!.slice(0, compact ? 4 : 6).map((s) => (
              <button key={s} type="button" disabled={ask.isPending} onClick={() => send(s)} className="rounded-full border bg-background px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-primary/50 hover:bg-accent hover:text-accent-foreground disabled:opacity-50">{s}</button>
            ))}
          </div>
        )}
        <form onSubmit={(e) => { e.preventDefault(); send() }} className="relative">
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
            rows={2}
            maxLength={1000}
            placeholder="Ask a question about this document"
            aria-label="Question"
            className="w-full resize-none rounded-xl border bg-background px-3.5 py-2.5 pr-12 text-sm outline-none transition-shadow placeholder:text-muted-foreground focus-visible:ring-3 focus-visible:ring-ring/30"
          />
          <Button type="submit" size="icon-sm" disabled={text.trim().length < 2 || ask.isPending} aria-label="Send question" className="absolute bottom-2.5 right-2.5 rounded-lg"><ArrowUp /></Button>
        </form>
      </div>
    </div>
  )
}
