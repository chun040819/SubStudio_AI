import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type Candidate, type CandidateGrade, type CandidateSource, type CandidateType, type Project } from '@/api'
import { CueDiff } from '@/components/PolishControl'
import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { Button } from '@/components/ui/button'
import { formatDuration } from '@/lib/format'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const GRADES: CandidateGrade[] = ['Strong', 'Moderate', 'Weak', 'Rejected']
const TYPES: CandidateType[] = ['term', 'name', 'homophone', 'number', 'other']

/** A candidate may be applied only while it is pending and its Cue still matches. */
const acceptable = (c: Candidate) => c.status === 'pending' && !c.stale

function apply(text: string, c: Candidate, replacement: string) {
  const chars = Array.from(text)
  return [...chars.slice(0, c.range.start), replacement, ...chars.slice(c.range.end)].join('')
}

function Source({ source, projectId }: { source: CandidateSource; projectId: string }) {
  const { t } = useI18n()
  if (source.kind === 'glossary') return <li>{t('Glossary term')}: {source.canonical}</li>
  if (source.kind === 'neighbour') return <li>{t('Nearby Cue')}: {source.text}</li>
  if (source.kind === 'accepted') return <li>{t('Earlier accepted')}</li>
  const seconds = (source.sourceUs ?? 0) / 1_000_000
  return (
    <li>
      {t('Frame at {time}', { time: formatDuration(seconds) })} · {source.sameScene ? t('Same scene') : t('Other scene')}
      {source.excerpt && <q className="ml-1">{source.excerpt}</q>}
      {source.frameId && (
        <span className="relative mt-1 block w-48">
          <img src={`/api/projects/${projectId}/frames/${source.frameId}/image`} alt={t('Frame at {time}', { time: formatDuration(seconds) })} className="w-full rounded" loading="lazy" />
          {source.region && (
            <span
              data-testid="region"
              className="border-destructive pointer-events-none absolute border-2"
              style={{
                left: `${source.region.x * 100}%`, top: `${source.region.y * 100}%`,
                width: `${source.region.width * 100}%`, height: `${source.region.height * 100}%`,
              }}
            />
          )}
        </span>
      )}
    </li>
  )
}

function Row({
  candidate, cueText, selected, onSelect, edit, onEdit, onReject, locked, projectId,
}: {
  candidate: Candidate
  cueText: string
  selected: boolean
  onSelect: (on: boolean) => void
  edit: string | undefined
  onEdit: (text: string | undefined) => void
  onReject: () => void
  locked: boolean
  projectId: string
}) {
  const { t } = useI18n()
  const replacement = edit ?? candidate.replacement
  const note = candidate.stale
    ? t('Out of date: the Cue changed')
    : candidate.status === 'inspect'
      ? t('Inspect only')
      : candidate.status === 'blocked'
        ? t('Blocked: violates speech fidelity')
        : null
  const audio = `/api/projects/${projectId}/video#t=${candidate.cueStartUs / 1_000_000},${candidate.cueEndUs / 1_000_000}`
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <input
          type="checkbox"
          aria-label={t('Accept')}
          checked={selected}
          disabled={locked || !acceptable(candidate)}
          onChange={(event) => onSelect(event.target.checked)}
        />
        <span className="font-medium">{t(candidate.grade)}</span>
        <span className="text-muted-foreground">{t(candidate.type)}</span>
        <span className="text-muted-foreground tabular-nums">{formatDuration(candidate.cueStartUs / 1_000_000)}</span>
        {note && <span role="status" className="text-destructive">{note}</span>}
      </div>
      {!candidate.stale && <CueDiff original={cueText} text={apply(cueText, candidate, replacement)} />}
      <ul className="text-muted-foreground list-disc space-y-0.5 pl-5 text-xs">
        {candidate.reasons.map((reason) => <li key={reason}>{reason}</li>)}
        {candidate.sources.filter((s) => s.counted !== false).map((source, index) => <Source key={index} source={source} projectId={projectId} />)}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <audio controls preload="none" src={audio} className="h-8" aria-label={t('Replay audio')} />
        {acceptable(candidate) && (
          <input
            aria-label={t('Edit replacement')}
            className="bg-muted min-w-0 flex-1 rounded px-2 py-1 text-sm"
            value={replacement}
            disabled={locked}
            onChange={(event) => onEdit(event.target.value === candidate.replacement ? undefined : event.target.value)}
          />
        )}
        {(candidate.status === 'pending' || candidate.status === 'inspect') && (
          <Button size="sm" variant="ghost" disabled={locked} onClick={onReject}>{t('Reject')}</Button>
        )}
      </div>
    </li>
  )
}

export function CorrectionReview({ project, locked, cueIds }: {
  project: Project
  locked: boolean
  cueIds?: string[]
}) {
  const { t } = useI18n()
  const review = useStore((s) => s.reviewCandidates)
  const error = useStore((s) => s.error)
  const findCorrections = useStore((s) => s.findCorrections)
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<Candidate[]>([])
  const [grade, setGrade] = useState<CandidateGrade | ''>('')
  const [type, setType] = useState<CandidateType | ''>('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [confirming, setConfirming] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const cues = useMemo(() => new Map((project.cues ?? []).map((cue) => [cue.id, cue])), [project.cues])
  const load = useCallback(async () => {
    const seconds = (value: string) => (value.trim() === '' || Number.isNaN(Number(value)) ? undefined : Math.round(Number(value) * 1_000_000))
    try {
      const found = await api.listCandidates(project.id, {
        grade: grade || undefined, type: type || undefined, startUs: seconds(from), endUs: seconds(to),
      })
      setItems(found.filter((c) => (!cueIds || cueIds.includes(c.cueId))
        && ['pending', 'inspect', 'blocked'].includes(c.status)))
      setLoadError(null)
    } catch (failure) {
      setLoadError(failure instanceof Error ? failure.message : String(failure))
    }
  }, [project.id, grade, type, from, to, cueIds])

  // Reload on open, on every filter change and after any Project revision (a review or an edit).
  useEffect(() => {
    if (open) void load()
  }, [open, load, project.revisionId, project.lastJob?.status])
  // The confirmation always names the exact selection, so it cannot outlive a change to it.
  useEffect(() => setConfirming(false), [selected])
  const visible = new Set(items.map((c) => c.id))
  const chosen = [...selected].filter((id) => visible.has(id) && items.some((c) => c.id === id && acceptable(c)))
  const selectable = items.filter(acceptable)

  async function run(action: 'accept' | 'reject', ids: string[]) {
    const picked = Object.fromEntries(ids.filter((id) => edits[id] !== undefined).map((id) => [id, edits[id]]))
    const done = await review({ action, candidateIds: ids, edits: action === 'accept' ? picked : undefined })
    if (done) setSelected(new Set())
    await load()
  }

  const total = items.filter((c) => c.status !== 'blocked').length
  return (
    <GlassDialog open={open} onOpenChange={setOpen}>
      <GlassDialogTrigger asChild disabled={locked}>
        <GlassButton size="sm" material="tinted" disabled={locked}>
          {open || total > 0 ? t('Corrections ({count})', { count: total }) : t('Correction review')}
        </GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent className="w-[min(46rem,calc(100%-2rem))]! max-h-[85dvh] overflow-auto">
        <GlassDialogTitle>{t('Correction suggestions')}</GlassDialogTitle>
        <p className="text-muted-foreground text-xs">
          {t('Corrections come from video and Glossary evidence, separate from AI Polish. Nothing changes until you confirm.')}
        </p>
        {cueIds && (
          <GlassButton size="sm" material="tinted" disabled={locked || !cueIds.length}
            onClick={() => void findCorrections(cueIds)}>{t('Find corrections in selected Cues')}</GlassButton>
        )}
        <div className="flex flex-wrap items-end gap-2 text-xs">
          <label className="grid gap-1">{t('Grade')}
            <select className="bg-muted rounded px-2 py-1" value={grade} onChange={(e) => setGrade(e.target.value as CandidateGrade | '')}>
              <option value="">{t('All')}</option>
              {GRADES.map((g) => <option key={g} value={g}>{t(g)}</option>)}
            </select>
          </label>
          <label className="grid gap-1">{t('Type')}
            <select className="bg-muted rounded px-2 py-1" value={type} onChange={(e) => setType(e.target.value as CandidateType | '')}>
              <option value="">{t('All')}</option>
              {TYPES.map((k) => <option key={k} value={k}>{t(k)}</option>)}
            </select>
          </label>
          <label className="grid gap-1">{t('From')}
            <input className="bg-muted w-20 rounded px-2 py-1" inputMode="decimal" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="grid gap-1">{t('To')}
            <input className="bg-muted w-20 rounded px-2 py-1" inputMode="decimal" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
        </div>
        {(error || loadError) && <Diagnostic detail={(error ?? loadError)!} />}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm" variant="outline" disabled={locked || selectable.length === 0}
            onClick={() => setSelected(new Set(selectable.map((c) => c.id)))}
          >
            {t('Select all acceptable')}
          </Button>
          <Button size="sm" variant="outline" disabled={locked || chosen.length === 0} onClick={() => void run('reject', chosen)}>
            {t('Reject selected ({count})', { count: chosen.length })}
          </Button>
          <Button size="sm" disabled={locked || chosen.length === 0} onClick={() => setConfirming(true)}>
            {t('Accept selected ({count})', { count: chosen.length })}
          </Button>
        </div>
        {confirming && chosen.length > 0 && (
          <div role="alertdialog" className="bg-muted flex flex-wrap items-center justify-between gap-2 rounded p-2 text-sm">
            <span>{t('Apply {count} corrections to the Cues? Unselected Cues stay unchanged. One Undo reverts them all.', { count: chosen.length })}</span>
            <Button size="sm" disabled={locked} onClick={() => void run('accept', chosen)}>
              {t('Confirm {count}', { count: chosen.length })}
            </Button>
          </div>
        )}
        {items.length === 0 && <p role="status" className="text-muted-foreground text-sm">{t('No corrections match.')}</p>}
        <ul className="divide-y">
          {items.map((candidate) => (
            <Row
              key={candidate.id}
              candidate={candidate}
              cueText={cues.get(candidate.cueId)?.text ?? ''}
              projectId={project.id}
              locked={locked}
              selected={selected.has(candidate.id)}
              onSelect={(on) => setSelected((prev) => {
                const next = new Set(prev)
                if (on) next.add(candidate.id)
                else next.delete(candidate.id)
                return next
              })}
              edit={edits[candidate.id]}
              onEdit={(text) => setEdits((prev) => {
                const { [candidate.id]: _, ...rest } = prev
                return text === undefined ? rest : { ...rest, [candidate.id]: text }
              })}
              onReject={() => void run('reject', [candidate.id])}
            />
          ))}
        </ul>
        <GlassDialogFooter>
          <GlassDialogClose>{t('Close')}</GlassDialogClose>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )
}
