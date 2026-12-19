import { useConfirm } from '@/components/Confirm'
import { useCallback, useEffect, useRef, useState } from 'react'
import { SelectField } from '@/components/fields'
import { Crosshair, Eraser, MessageSquarePlus, PenLine, Search, SendHorizontal, Trash2, X } from 'lucide-react'
import {
  api, isProjectLocked, type AssistantMessage, type AssistantReason, type AssistantReference, type AssistantScope,
  type Conversation, type Draft, type PlanAction, type PlanView, type Project,
} from '@/api'
import { CorrectionReview } from '@/components/CorrectionReview'
import { Diagnostic } from '@/components/Diagnostic'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { ExportPanel } from '@/components/ExportPanel'
import { PlanCard } from '@/components/PlanCard'
import { ReversalPanel } from '@/components/ReversalPanel'
import { formatDuration } from '@/lib/format'
import { type Message, useI18n } from '@/lib/i18n'
import { seekSourceUs, sourceUs } from '@/lib/player'
import { useStore } from '@/store'

const REASONS: Record<AssistantReason, Message> = {
  noTarget: 'Select the Cues or text first, or search and choose one result.',
  ambiguousPrior: 'Several Cues matched earlier. Pick the one you mean.',
  ambiguousPlayhead: 'Several Cues are at the playhead. Pick the one you mean.',
  stalePrior: 'The earlier target changed since then. Select it again.',
  staleTarget: 'The earlier target changed since then. Select it again.',
  staleSelection: 'The selected text changed. Select it again.',
  emptySelection: 'The selection holds no Cues.',
  draftChanged: 'You switched drafts. Select the Cues again.',
}

const SOURCES: Record<string, Message> = {
  explicit: 'From your target',
  selection: 'From your selection',
  selectedText: 'From the selected text',
  prior: 'From the previous request',
  playhead: 'From the Cue at the playhead',
}

const seek = (reference: AssistantReference) => seekSourceUs(reference.startUs)

function Excerpt({ reference, onScope }: { reference: AssistantReference; onScope: (cueId: string) => void }) {
  const { t } = useI18n()
  const { text, from, to } = reference.excerpt
  const time = formatDuration(reference.startUs / 1_000_000)
  return (
    <li className="rounded-lg border bg-background p-2">
      <span className="text-muted-foreground block text-xs">
        {time} · {t(reference.row === 'original' ? 'Original' : 'Translation')}
      </span>
      <span className="block break-words text-sm">
        {text.slice(0, from)}
        {to > from ? <mark className="rounded-sm bg-primary/20 px-0.5 text-foreground">{text.slice(from, to)}</mark> : null}
        {text.slice(to)}
      </span>
      <span className="mt-1.5 flex gap-1.5">
        <Button size="xs" variant="outline" aria-label={t('Jump to {time}', { time })} onClick={() => seek(reference)}>
          {time}
        </Button>
        <Button size="xs" variant="ghost" onClick={() => onScope(reference.cueId)}>
          <Crosshair />
          {t('Use as scope')}
        </Button>
      </span>
    </li>
  )
}

/** Hits past the first page of references; a follow-up may pick any of them. */
function MoreHits({ projectId, conversationId, message, onScope }: {
  projectId: string; conversationId: string; message: AssistantMessage; onScope: (cueId: string) => void
}) {
  const { t } = useI18n()
  const [more, setMore] = useState<AssistantReference[]>([])
  const [total, setTotal] = useState(message.data.candidateTotal ?? message.data.cueTotal ?? 0)
  const [failure, setFailure] = useState<string>()
  const [loading, setLoading] = useState(false)
  // The server pages by Cue; a Cue can have a reference per row.
  const shown = new Set([...message.targetRefs, ...more].map((reference) => reference.cueId)).size
  const load = () => {
    setLoading(true)
    setFailure(undefined)
    api.readTarget(projectId, conversationId, shown)
      .then((page) => { setMore((all) => [...all, ...page.items]); setTotal(page.total) })
      .catch((reason: Error) => setFailure(reason.message))
      .finally(() => setLoading(false))
  }
  return (
    <>
      {more.length > 0 && (
        <ul className="space-y-1">
          {more.map((reference) => <Excerpt key={`${reference.cueId}:${reference.row}`} reference={reference} onScope={onScope} />)}
        </ul>
      )}
      {failure && <p role="alert" className="text-destructive text-xs">{failure}</p>}
      {shown < total && (
        <Button size="sm" variant="outline" disabled={loading} onClick={load}>
          {t('Show more matches ({shown} of {total})', { shown, total })}
        </Button>
      )}
    </>
  )
}

function Bubble({ message, onScope, more }: {
  message: AssistantMessage; onScope: (cueId: string) => void; more?: { projectId: string; conversationId: string }
}) {
  const { t } = useI18n()
  if (message.role === 'user') {
    return <p className="ml-8 rounded-xl rounded-br-sm bg-primary px-3 py-2 text-sm break-words text-primary-foreground">{message.body}</p>
  }
  const { data } = message
  return (
    <div className="mr-4 space-y-1.5 rounded-xl rounded-bl-sm bg-muted px-3 py-2 text-sm" data-kind={message.kind}>
      {message.kind === 'search' && (
        <p role="status">
          {t('Search results: {total}', { total: data.total ?? 0 })}
          {data.truncated && <span className="text-muted-foreground"> · {t('Showing the first matches only')}</span>}
        </p>
      )}
      {message.kind === 'target' && (
        <p role="status">
          {t('Target: {count} Cues', { count: data.count ?? 0 })}
          {data.source && SOURCES[data.source] && <span className="text-muted-foreground"> · {t(SOURCES[data.source])}</span>}
        </p>
      )}
      {message.kind === 'needsInput' && (
        <p role="alert" className="font-medium">
          {data.reason ? t(REASONS[data.reason]) : t('Which Cues do you mean?')}
        </p>
      )}
      {message.targetRefs.length > 0 && (
        <ul className="space-y-1">
          {message.targetRefs.map((reference) => (
            <Excerpt key={`${reference.cueId}:${reference.row}`} reference={reference} onScope={onScope} />
          ))}
        </ul>
      )}
      {more && (message.data.truncated || message.data.reason === 'ambiguousPrior') && (
        <MoreHits key={message.id} {...more} message={message} onScope={onScope} />
      )}
    </div>
  )
}

function editValue(value: unknown) {
  if (value == null) return '∅'
  if (typeof value !== 'object') return String(value)
  const fields = value as Record<string, unknown>
  const visible = Object.entries(fields)
    .filter(([key]) => ['start', 'end', 'text', 'translation', 'translationStale', 'highlights', 'translationHighlights', 'protectedRanges', 'parentCueIds', 'asrProtected', 'color', 'scale', 'bold', 'motion'].includes(key))
  return visible
    .map(([key, entry]) => {
      if (['highlights', 'translationHighlights', 'protectedRanges'].includes(key) && Array.isArray(entry)) {
        return entry.map((mark) => {
          const properties = mark.properties ? ` ${Object.values(mark.properties).join(', ')}` : ''
          return `${key}: ${mark.text} [${mark.start}–${mark.end}]${properties}`
        }).join('\n')
      }
      return `${key}: ${entry ?? '∅'}`
    }).join('\n') || '∅'
}

function EditBubble({ message, approved, available, onApprove, project, jobLocked }: {
  message: AssistantMessage
  project: Project
  jobLocked: boolean
  approved: boolean
  available: boolean
  onApprove: (messageId: string, digest: string) => void
}) {
  const { t } = useI18n()
  if (message.kind === 'editApplied') return <p role="status" className="text-success text-sm">{t('Subtitle edit applied')}</p>
  const preview = message.data.envelope
  if (!preview) return null
  if (preview.result?.correctionReview) {
    return <CorrectionReview project={project} locked={jobLocked} cueIds={preview.result.correctionReview} />
  }
  const digest = preview.result?.digest
  return (
    <div className="space-y-2 rounded-xl border bg-background p-3 text-sm">
      {preview.error && <p role="alert" className="text-destructive">{preview.error.message} {preview.affectedIds.join(', ')}</p>}
      {preview.status === 'needsInput' && <p role="status">{t('Clarify the subtitle edit or select whole Cues.')}</p>}
      {preview.status === 'ok' && <p role="status">{t('No subtitle changes')}</p>}
      {preview.warnings.filter((warning) => warning !== 'NO_CHANGE').map((warning, index) =>
        <p className="text-muted-foreground" key={index}>{warning}</p>)}
      {preview.result?.fields?.targetLang && <p>{t('Translation ({language})', { language: preview.result.fields.targetLang })}</p>}
      {preview.result?.changes?.map((change) => (
        <div className="space-y-1" key={change.cueId}>
          <p className="font-medium">{change.cueId}</p>
          <del className="block whitespace-pre-wrap break-words rounded-md bg-destructive/10 p-1.5">
            {editValue(change.flagsBefore ?? change.before)}
          </del>
          <ins className="block whitespace-pre-wrap break-words rounded-md bg-success/10 p-1.5 no-underline">
            {editValue(change.flagsAfter ?? change.after)}
          </ins>
        </div>
      ))}
      {digest && !approved && (
        <Button size="sm" disabled={!available} onClick={() => onApprove(message.id, digest)}>
          {t('Apply subtitle edit')}
        </Button>
      )}
    </div>
  )
}

export function AssistantPanel({
  project, draft, scope, setScope, onClose,
}: {
  project: Project
  draft?: Draft
  scope?: AssistantScope
  setScope: (scope?: AssistantScope) => void
  onClose: () => void
}) {
  const { t } = useI18n()
  const [confirm, confirmDialog] = useConfirm()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [current, setCurrent] = useState<string>()
  const [messages, setMessages] = useState<AssistantMessage[]>([])
  const flush = useStore((s) => s.flush)
  const refresh = useStore((s) => s.refresh)
  const startingJob = useStore((s) => s.startingJob)
  const [text, setText] = useState('')
  const [plans, setPlans] = useState<Record<string, PlanView>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const end = useRef<HTMLDivElement>(null)

  const open = useCallback(async (id: string) => {
    const read = await api.readConversation(project.id, id)
    // A long chat spans several pages.
    let items = read.items
    let cursor = read.nextCursor
    while (cursor) {
      const next = await api.readConversation(project.id, id, cursor)
      items = [...items, ...next.items]
      cursor = next.nextCursor
    }
    setCurrent(id)
    setMessages(items)
    const ids = [...new Set(items.flatMap((message) => message.kind === 'plan' && message.data.planId ? [message.data.planId] : []))]
    const found = await Promise.all(ids.map((planId) => api.readPlan(project.id, id, planId)))
    setPlans(Object.fromEntries(found.map((plan) => [plan.planId, plan])))
  }, [project.id])

  // Reopening the Project restores its most recent chat.
  useEffect(() => {
    let stopped = false
    api.listConversations(project.id).then(async ({ items }) => {
      if (stopped) return
      setConversations(items)
      if (items[0]) await open(items[0].id)
    }).catch((reason: Error) => { if (!stopped) setError(reason.message) })
    return () => { stopped = true }
  }, [project.id, open])

  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [messages])

  const run = async (action: () => Promise<void>) => {
    setBusy(true)
    setError(undefined)
    try {
      await action()
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const send = (mode: 'target' | 'search' | 'edit') => {
    const body = text.trim()
    if (!body || busy) return
    void run(async () => {
      let id = current
      if (!id) {
        const created = await api.createConversation(project.id)
        id = created.id
        setCurrent(id)
      }
      await flush()
      const state = useStore.getState()
      if (state.current?.id !== project.id || state.saveState !== 'saved') return
      const turn = await api.sendMessage(project.id, id, {
        text: body,
        revisionId: state.current.revisionId ?? '',
        draftId: draft?.id ?? null,
        ...(scope && { scope }),
        ...(mode === 'edit' && { edit: true }),
        ...(sourceUs() !== undefined && { playheadUs: sourceUs() }),
        ...(mode === 'search' && { search: { query: body, mode: 'term' as const } }),
      })
      const made = turn.plan
      if (made) setPlans((all) => ({ ...all, [made.planId]: made }))
      const planMessage: AssistantMessage[] = made ? [{
        id: made.id, role: 'assistant', kind: 'plan', body: '', data: { planId: made.planId },
        revisionId: made.baseRevision, draftId: draft?.id ?? null, targetRefs: [], ordinal: 0,
      }] : []
      setMessages((all) => [...all, turn.user, turn.assistant, ...(turn.toolResult ? [turn.toolResult] : []), ...planMessage])
      setConversations((all) => [turn.conversation, ...all.filter((item) => item.id !== turn.conversation.id)])
      setText('')
    })
  }

  const clear = async () => {
    if (!current || !(await confirm(t('Clearing the chat keeps edit history')))) return
    const id = current
    void run(async () => {
      await api.clearConversation(project.id, id)
      const rest = conversations.filter((item) => item.id !== id)
      setConversations(rest)
      setScope()
      if (rest[0]) await open(rest[0].id)
      else {
        setCurrent(undefined)
        setMessages([])
      }
    })
  }

  const fresh = () => {
    void run(async () => {
      const created = await api.createConversation(project.id)
      setConversations((all) => [created, ...all])
      setCurrent(created.id)
      setMessages([])
      setScope()
    })
  }

  const approve = (messageId: string, digest: string) => {
    if (!current || busy) return
    void run(async () => {
      await flush()
      if (useStore.getState().saveState !== 'saved') return
      const receipt = await api.approveAssistantEdit(project.id, current, messageId, digest, draft?.id ?? null)
      setMessages((all) => all.some((message) => message.id === receipt.id) ? all : [...all, receipt])
      await refresh()
    })
  }
  const actOnPlan = (plan: PlanView, action: PlanAction) => {
    if (!current || busy) return
    void run(async () => {
      await flush()
      if (useStore.getState().saveState !== 'saved') return
      const reply = await api.actOnPlan(project.id, current, plan, action)
      const next = 'planId' in reply ? reply : reply.plan
      setPlans((all) => ({ ...all, [next.planId]: next }))
      if (!('planId' in reply) && reply.receipt) {
        const receipt = reply.receipt
        setMessages((all) => all.some((message) => message.id === receipt.id) ? all : [...all, receipt])
      }
      if (action.action === 'commit' || action.action === 'revalidate') await refresh()
    })
  }
  const addScope = (cueId: string) => {
    const ids = scope && 'cueIds' in scope ? scope.cueIds : []
    setScope({ cueIds: [...new Set([...ids, cueId])] })
  }
  const scopeLabel = !scope ? t('No scope selected')
    : 'cueIds' in scope ? t('{count} Cues in scope', { count: scope.cueIds.length })
    : 'textRange' in scope ? scope.textRange.text
    : 'interval' in scope ? `${formatDuration(scope.interval.startUs / 1_000_000)}–${formatDuration(scope.interval.endUs / 1_000_000)}`
    : t('All Cues')
  const applied = new Set(messages.filter((message) => message.kind === 'editApplied').map((message) => message.data.callId))

  // Only the newest search or ambiguity still describes the stored target.
  const lastHits = messages.findLast((message) => message.role === 'assistant' && message.kind !== 'plan')?.id

  const shownPlans = new Set<string>()
  return (
    <aside aria-label={t('Assistant')} className="flex min-h-0 flex-col border-l bg-card">
      {confirmDialog}
      <header className="flex items-center gap-2 border-b px-3 py-2">
        <h2 className="text-sm font-semibold">{t('Assistant')}</h2>
        <Badge variant={draft ? 'secondary' : 'outline'} className="max-w-48 truncate">
          {draft ? t('Draft: {name}', { name: draft.name }) : t('Committed Project only')}
        </Badge>
        <Button size="icon-sm" variant="ghost" className="ml-auto" aria-label={t('Close Assistant')} title={t('Close Assistant')} onClick={onClose}>
          <X />
        </Button>
      </header>
      <div className="flex items-end gap-1.5 border-b px-3 py-2">
        <SelectField
          label={t('Chats')}
          className="min-w-0 flex-1"
          value={current ?? ''}
          disabled={busy}
          onChange={(value) => void run(() => open(value))}
          options={[
            ...(current ? [] : [{ value: '', label: '' }]),
            ...conversations.map((item) => ({
              value: item.id,
              label: item.summary && item.summary !== item.title ? `${item.title || item.id} — ${item.summary}` : item.title || item.id,
            })),
          ]}
        />
        <Button size="icon" variant="outline" disabled={busy} aria-label={t('New chat')} title={t('New chat')} onClick={fresh}>
          <MessageSquarePlus />
        </Button>
        <Button size="icon" variant="ghost" disabled={busy || !current} aria-label={t('Clear chat')} title={t('Clearing the chat keeps edit history')} onClick={() => void clear()}>
          <Trash2 />
        </Button>
      </div>
      {error && <Diagnostic detail={error} className="border-b px-3 py-2" />}
      <div className="min-h-32 flex-1 space-y-3 overflow-y-auto overscroll-contain px-3 py-3" aria-live="polite">
        {messages.map((message) => message.kind === 'plan' ? (() => {
          const plan = message.data.planId ? plans[message.data.planId] : undefined
          if (!plan || shownPlans.has(plan.planId)) return null
          shownPlans.add(plan.planId)
          return (
            <div key={`${plan.planId}:${plan.version}`} className="space-y-2">
              <PlanCard plan={plan} busy={busy} revisionId={project.revisionId ?? ''} draftId={draft?.id ?? null}
                available={!busy && plan.baseRevision === project.revisionId} onAct={(action) => actOnPlan(plan, action)} />
              {plan.status === 'committed' && current && (
                <ReversalPanel
                  projectId={project.id} conversationId={current} planId={plan.planId}
                  version={`${plan.version}:${project.revisionId}`} busy={busy} onApplied={refresh}
                />
              )}
            </div>
          )
        })() : message.kind === 'toolResult' || message.kind === 'editApplied' ? (
          <EditBubble key={message.id} message={message} project={project} jobLocked={startingJob || isProjectLocked(project)} approved={applied.has(message.id)} onApprove={approve}
            available={!busy && message.revisionId === project.revisionId && message.draftId === (draft?.id ?? null)} />
        ) : <Bubble key={message.id} message={message} onScope={addScope}
          more={current && message.id === lastHits ? { projectId: project.id, conversationId: current } : undefined} />)}
        <div ref={end} />
      </div>
      <div className="flex flex-col gap-2 border-t px-3 py-3">
        <ExportPanel projectId={project.id} conversationId={current} revisionId={project.revisionId ?? ''} busy={busy} />
        <div className="flex min-w-0 items-center gap-2 text-xs">
          <Badge variant={scope ? 'secondary' : 'outline'} className="min-w-0 max-w-full truncate">{scopeLabel}</Badge>
          {scope ? (
            <Button size="xs" variant="ghost" className="ml-auto" onClick={() => setScope()}><Eraser />{t('Clear scope')}</Button>
          ) : (
            <Button size="xs" variant="ghost" className="ml-auto" onClick={() => setScope({ all: true })}>{t('Select all Cues')}</Button>
          )}
        </div>
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => { event.preventDefault(); send('target') }}
        >
          <Textarea
            aria-label={t('Ask about this Project')}
            placeholder={t('Ask or search…')}
            rows={2}
            className="max-h-40 min-h-16 resize-none"
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              // Enter sends; Shift+Enter adds a line. Never send while an IME is composing.
              if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {
                event.stopPropagation()
                return
              }
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }
            }}
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <Button type="button" size="sm" variant="ghost" disabled={busy || !text.trim()} onClick={() => send('search')}>
              <Search />
              {t('Search Cues')}
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={busy || !text.trim()} onClick={() => send('edit')}>
              <PenLine />
              {t('Request edit')}
            </Button>
            <Button size="sm" type="submit" className="ml-auto" disabled={busy || !text.trim()}>
              <SendHorizontal />
              {t('Send')}
            </Button>
          </div>
        </form>
      </div>
    </aside>
  )
}
