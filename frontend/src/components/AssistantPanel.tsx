import { useConfirm } from '@/components/Confirm'
import { useCallback, useEffect, useRef, useState } from 'react'
import { SelectField, TextField } from '@/components/fields'
import { SquarePen, Trash2, X } from 'lucide-react'
import {
  api, isProjectLocked, type AssistantMessage, type AssistantReason, type AssistantReference, type AssistantScope,
  type Conversation, type Draft, type PlanAction, type PlanView, type Project,
} from '@/api'
import { CorrectionReview } from '@/components/CorrectionReview'
import { Diagnostic } from '@/components/Diagnostic'
import { AppButton, IconButton } from '@/components/AppButton'
import { Disclosure } from '@/components/Disclosure'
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
    <li className="ap-box">
      <span className="text-muted-foreground block text-xs">
        {time} · {t(reference.row === 'original' ? 'Original' : 'Translation')}
      </span>
      <span className="block break-words text-sm">
        {text.slice(0, from)}
        {to > from ? <mark>{text.slice(from, to)}</mark> : null}
        {text.slice(to)}
      </span>
      <span className="mt-1 flex gap-2">
        <AppButton aria-label={t('Jump to {time}', { time })} onClick={() => seek(reference)}>
          {time}
        </AppButton>
        <AppButton onClick={() => onScope(reference.cueId)}>{t('Use as scope')}</AppButton>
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
      {failure && <p role="alert" className="text-xs">{failure}</p>}
      {shown < total && (
        <AppButton disabled={loading} onClick={load}>
          {t('Show more matches ({shown} of {total})', { shown, total })}
        </AppButton>
      )}
    </>
  )
}

function Bubble({ message, onScope, more }: {
  message: AssistantMessage; onScope: (cueId: string) => void; more?: { projectId: string; conversationId: string }
}) {
  const { t } = useI18n()
  if (message.role === 'user') {
    return <p className="ml-6 ap-box text-sm break-words">{message.body}</p>
  }
  const { data } = message
  return (
    <div className="mr-2 space-y-2 text-sm" data-kind={message.kind}>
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
  if (message.kind === 'editApplied') return <p role="status" className="text-sm">{t('Subtitle edit applied')}</p>
  const preview = message.data.envelope
  if (!preview) return null
  if (preview.result?.correctionReview) {
    return <CorrectionReview project={project} locked={jobLocked} cueIds={preview.result.correctionReview} />
  }
  const digest = preview.result?.digest
  return (
    <div className="space-y-2 ap-box text-sm">
      {preview.error && <p role="alert">{preview.error.message} {preview.affectedIds.join(', ')}</p>}
      {preview.status === 'needsInput' && <p role="status">{t('Clarify the subtitle edit or select whole Cues.')}</p>}
      {preview.status === 'ok' && <p role="status">{t('No subtitle changes')}</p>}
      {preview.warnings.filter((warning) => warning !== 'NO_CHANGE').map((warning, index) =>
        <p className="text-muted-foreground" key={index}>{warning}</p>)}
      {preview.result?.fields?.targetLang && <p>{t('Translation ({language})', { language: preview.result.fields.targetLang })}</p>}
      {preview.result?.changes?.map((change) => (
        <div className="space-y-1" key={change.cueId}>
          <p className="font-medium">{change.cueId}</p>
          <del className="block whitespace-pre-wrap break-words rounded  p-1">
            {editValue(change.flagsBefore ?? change.before)}
          </del>
          <ins className="block whitespace-pre-wrap break-words rounded  p-1 no-underline">
            {editValue(change.flagsAfter ?? change.after)}
          </ins>
        </div>
      ))}
      {digest && !approved && (
        <AppButton disabled={!available} onClick={() => onApprove(message.id, digest)}>
          {t('Apply subtitle edit')}
        </AppButton>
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
  const log = useRef<HTMLDivElement>(null)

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

  // Only the message list scrolls; scrolling the page would hide the panel's header on phones.
  useEffect(() => { log.current?.scrollTo?.({ top: log.current.scrollHeight }) }, [messages])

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
    <aside aria-label={t('Assistant')} className="ap-assistant">
      {confirmDialog}
      <header className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h2 className="ap-title">{t('Assistant')}</h2>
          <p className="text-muted-foreground text-xs break-words">
            {draft ? t('Draft: {name}', { name: draft.name }) : t('Committed Project only')}
          </p>
        </div>
        <IconButton label={t('New chat')} disabled={busy} onClick={fresh}><SquarePen className="ap-icon" /></IconButton>
        <IconButton label={t('Close Assistant')} onClick={onClose}><X className="ap-icon" /></IconButton>
      </header>
      {conversations.length > 0 && (
        <div className="flex items-end gap-2">
          <SelectField
            label={t('Chats')}
            className="flex-1"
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
          <IconButton label={`${t('Clear chat')} — ${t('Clearing the chat keeps edit history')}`} variant="destructive"
            disabled={busy || !current} onClick={() => void clear()}><Trash2 className="ap-icon" /></IconButton>
        </div>
      )}
      {error && <Diagnostic detail={error} />}
      <div ref={log} className="min-h-24 flex-1 space-y-3 overflow-y-auto" aria-live="polite">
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
      </div>
      <Disclosure summary={t('Export')}>
        <ExportPanel projectId={project.id} conversationId={current} revisionId={project.revisionId ?? ''} busy={busy} />
      </Disclosure>
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="text-muted-foreground min-w-0 break-words">{scopeLabel}</span>
        {scope
          ? <AppButton onClick={() => setScope()}>{t('Clear scope')}</AppButton>
          : <AppButton onClick={() => setScope({ all: true })}>{t('Select all Cues')}</AppButton>}
      </div>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(event) => { event.preventDefault(); send('target') }}
      >
        <TextField
          aria-label={t('Ask about this Project')}
          placeholder={t('Ask or search…')}
          value={text}
          onValueChange={(value) => setText(value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) event.stopPropagation()
          }}
        />
        <AppButton type="submit" disabled={busy || !text.trim()}>{t('Send')}</AppButton>
        <AppButton disabled={busy || !text.trim()} onClick={() => send('search')}>{t('Search Cues')}</AppButton>
        <AppButton disabled={busy || !text.trim()} onClick={() => send('edit')}>
          {t('Request edit')}
        </AppButton>
      </form>
    </aside>
  )
}
