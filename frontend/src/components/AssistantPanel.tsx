import { useCallback, useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import {
  api, type AssistantMessage, type AssistantReason, type AssistantReference, type AssistantScope,
  type Conversation, type Draft, type Project,
} from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { formatDuration } from '@/lib/format'
import { type Message, useI18n } from '@/lib/i18n'
import { player } from '@/lib/player'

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

function seek(reference: AssistantReference) {
  if (player.video) player.video.currentTime = reference.startUs / 1_000_000
}

function Excerpt({ reference, onScope }: { reference: AssistantReference; onScope: (cueId: string) => void }) {
  const { t } = useI18n()
  const { text, from, to } = reference.excerpt
  const time = formatDuration(reference.startUs / 1_000_000)
  return (
    <li className="rounded border p-1.5">
      <button
        type="button"
        className="block w-full text-left"
        aria-label={t('Jump to {time}', { time })}
        onClick={() => seek(reference)}
      >
        <span className="text-muted-foreground text-xs">
          {time} · {t(reference.row === 'original' ? 'Original' : 'Translation')}
        </span>
        <span className="block break-words text-sm">
          {text.slice(0, from)}
          {to > from ? <mark>{text.slice(from, to)}</mark> : null}
          {text.slice(to)}
        </span>
      </button>
      <button type="button" className="mt-1 text-xs underline" onClick={() => onScope(reference.cueId)}>
        {t('Use as scope')}
      </button>
    </li>
  )
}

function Bubble({ message, onScope }: { message: AssistantMessage; onScope: (cueId: string) => void }) {
  const { t } = useI18n()
  if (message.role === 'user') {
    return <p className="ml-6 rounded bg-accent p-2 text-sm break-words">{message.body}</p>
  }
  const { data } = message
  return (
    <div className="mr-2 space-y-1.5 text-sm" data-kind={message.kind}>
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
    </div>
  )
}

export function AssistantPanel({
  project, draft, onClose,
}: { project: Project; draft?: Draft; onClose: () => void }) {
  const { t } = useI18n()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [current, setCurrent] = useState<string>()
  const [messages, setMessages] = useState<AssistantMessage[]>([])
  const [scope, setScope] = useState<string[]>([])
  const [text, setText] = useState('')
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

  const send = (search: boolean) => {
    const body = text.trim()
    if (!body || busy) return
    void run(async () => {
      let id = current
      if (!id) {
        const created = await api.createConversation(project.id)
        id = created.id
        setCurrent(id)
      }
      const selected: AssistantScope | undefined = scope.length ? { cueIds: scope } : undefined
      const turn = await api.sendMessage(project.id, id, {
        text: body,
        revisionId: project.revisionId ?? '',
        draftId: draft?.id ?? null,
        ...(selected && { scope: selected }),
        ...(player.video && { playheadUs: Math.round(player.video.currentTime * 1_000_000) }),
        ...(search && { search: { query: body, mode: 'term' as const } }),
      })
      setMessages((all) => [...all, turn.user, turn.assistant])
      setConversations((all) => [turn.conversation, ...all.filter((item) => item.id !== turn.conversation.id)])
      setText('')
    })
  }

  const clear = () => {
    if (!current || !window.confirm(t('Clearing the chat keeps edit history'))) return
    const id = current
    void run(async () => {
      await api.clearConversation(project.id, id)
      const rest = conversations.filter((item) => item.id !== id)
      setConversations(rest)
      setScope([])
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
      setScope([])
    })
  }

  const addScope = (cueId: string) => setScope((all) => (all.includes(cueId) ? all : [...all, cueId]))

  return (
    <aside aria-label={t('Assistant')} className="flex min-h-0 flex-col gap-2 border-l p-3">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-medium">{t('Assistant')}</h2>
        <span className="text-muted-foreground truncate text-xs">
          {draft ? t('Draft: {name}', { name: draft.name }) : t('Committed Project only')}
        </span>
        <button type="button" className="ml-auto" aria-label={t('Close Assistant')} onClick={onClose}><X className="size-4" /></button>
      </div>
      <div className="flex items-center gap-2">
        <select
          aria-label={t('Chats')}
          className="min-w-0 flex-1 rounded border bg-background p-1 text-xs"
          value={current ?? ''}
          disabled={busy}
          onChange={(event) => void run(() => open(event.target.value))}
        >
          {!current && <option value="" />}
          {conversations.map((item) => <option key={item.id} value={item.id}>{item.title || item.id}</option>)}
        </select>
        <GlassButton size="sm" material="tinted" disabled={busy} onClick={fresh}>{t('New chat')}</GlassButton>
        <GlassButton size="sm" material="tinted" disabled={busy || !current} title={t('Clearing the chat keeps edit history')} onClick={clear}>
          {t('Clear chat')}
        </GlassButton>
      </div>
      {error && <Diagnostic detail={error} />}
      <div className="min-h-32 flex-1 space-y-2 overflow-y-auto" aria-live="polite">
        {messages.map((message) => <Bubble key={message.id} message={message} onScope={addScope} />)}
        <div ref={end} />
      </div>
      <p className="text-muted-foreground text-xs">
        {scope.length ? t('{count} Cues in scope', { count: scope.length }) : t('No scope selected')}
        {scope.length > 0 && (
          <button type="button" className="ml-2 underline" onClick={() => setScope([])}>{t('Clear scope')}</button>
        )}
      </p>
      <form
        className="flex gap-2"
        onSubmit={(event) => { event.preventDefault(); send(false) }}
      >
        <input
          aria-label={t('Ask about this Project')}
          placeholder={t('Ask or search…')}
          className="min-w-0 flex-1 rounded border bg-background p-1.5 text-sm"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) event.stopPropagation()
          }}
        />
        <GlassButton size="sm" material="tinted" type="submit" disabled={busy || !text.trim()}>{t('Send')}</GlassButton>
        <GlassButton size="sm" material="tinted" disabled={busy || !text.trim()} onClick={() => send(true)}>{t('Search Cues')}</GlassButton>
      </form>
    </aside>
  )
}
