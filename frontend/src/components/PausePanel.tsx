import { useEffect, useRef, useState } from 'react'
import { api, type Draft, type PauseCandidate, type PausePacing, type PauseReport, type Project } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import type { useDrafts } from '@/lib/drafts'
import { formatTime } from '@/lib/format'
import { useI18n, type Message } from '@/lib/i18n'

const US = 1_000_000
const PACINGS: { value: PausePacing; label: Message }[] = [
  { value: 'natural', label: 'Natural' },
  { value: 'balanced', label: 'Balanced' },
  { value: 'fast', label: 'Fast' },
  { value: 'custom', label: 'Custom' },
]
const EDGES: Record<'opening' | 'closing', Message> = {
  opening: 'Opening silence',
  closing: 'Closing silence',
}

/** Review pauses found in the audio and stage the selected ones as one cut edit. */
export function PausePanel({ project, drafts, locked }: {
  project: Project
  drafts: ReturnType<typeof useDrafts>
  locked: boolean
}) {
  const { t } = useI18n()
  const [pacing, setPacing] = useState<PausePacing>('balanced')
  const [threshold, setThreshold] = useState('1.5')
  const [retain, setRetain] = useState('0.5')
  const [confirmed, setConfirmed] = useState({ opening: false, closing: false })
  const [report, setReport] = useState<PauseReport | null>(null)
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [staged, setStaged] = useState(false)
  const abort = useRef<AbortController | null>(null)
  useEffect(() => () => abort.current?.abort(), [])

  const find = async () => {
    abort.current?.abort()
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    setError(null)
    setStaged(false)
    try {
      const result = await api.detectPauses(project.id, {
        pacing,
        ...(pacing === 'custom' ? { thresholdSec: Number(threshold), retainSec: Number(retain) } : {}),
        opening: { confirmed: confirmed.opening },
        closing: { confirmed: confirmed.closing },
      }, controller.signal)
      setReport(result)
      setChosen(new Set(result.candidates.filter((item) => item.selected).map((item) => item.id)))
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      if (abort.current === controller) setBusy(false)
    }
  }

  const picked = report?.candidates.filter((item) => chosen.has(item.id)) ?? []
  const toggle = (item: PauseCandidate) => setChosen((current) => {
    const next = new Set(current)
    if (!next.delete(item.id)) next.add(item.id)
    return next
  })

  const stage = async () => {
    if (!picked.length) return
    const edit = {
      action: 'remove' as const,
      timeBase: 'source' as const,
      ranges: picked.map((item) => ({ startUs: item.removeStartUs, endUs: item.removeEndUs })),
    }
    const ok = await drafts.run(async () => {
      let draft: Draft | undefined = drafts.active
      if (!draft) {
        const created = await api.createDraft(project.id, t('Shorten pauses'))
        draft = created.drafts.find((item) => item.id === created.activeDraftId) ?? created.drafts[created.drafts.length - 1]
        const selected = await api.selectDraft(project.id, draft.id)
        draft = selected.drafts.find((item) => item.id === draft!.id) ?? draft
      }
      return api.editDraft(project.id, draft.id, { version: draft.version, timelineEdit: edit })
    })
    if (ok) setStaged(true)
  }

  const removed = picked.reduce((sum, item) => sum + item.removeEndUs - item.removeStartUs, 0)
  const input = 'w-20 rounded-md border bg-background px-1.5 py-0.5 tabular-nums'

  return (
    <section aria-label={t('Shorten pauses')} className="flex flex-col gap-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="font-medium">{t('Shorten pauses')}</h3>
        <label className="flex items-center gap-1">
          {t('Pacing')}
          <select
            className="rounded-md border bg-background px-1.5 py-0.5"
            value={pacing}
            onChange={(event) => setPacing(event.target.value as PausePacing)}
          >
            {PACINGS.map((item) => <option key={item.value} value={item.value}>{t(item.label)}</option>)}
          </select>
        </label>
        {pacing === 'custom' && (
          <>
            <label className="flex items-center gap-1">
              {t('Pause threshold (s)')}
              <input inputMode="decimal" className={input} value={threshold} onChange={(event) => setThreshold(event.target.value)} />
            </label>
            <label className="flex items-center gap-1">
              {t('Retained Pause (s)')}
              <input inputMode="decimal" className={input} value={retain} onChange={(event) => setRetain(event.target.value)} />
            </label>
          </>
        )}
        {(['opening', 'closing'] as const).map((edge) => (
          <label key={edge} className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={confirmed[edge]}
              onChange={(event) => setConfirmed({ ...confirmed, [edge]: event.target.checked })}
            />
            {t(EDGES[edge])}: {t('Confirm removal')}
          </label>
        ))}
        <GlassButton size="sm" disabled={busy || locked} onClick={() => void find()}>
          {t(busy ? 'Finding pauses…' : 'Find pauses')}
        </GlassButton>
      </div>

      <div aria-live="polite" className="flex flex-col gap-1">
        {error && <span role="alert" className="text-destructive">{error}</span>}
        {report && !report.hasAudio && <span className="text-muted-foreground">{t('The video has no audio track')}</span>}
        {report && report.hasAudio && (
          <span className="text-muted-foreground">
            {t('Pauses strictly longer than {threshold} s keep {retain} s', { threshold: report.thresholdSec, retain: report.retainSec })}
          </span>
        )}
        {report?.hasAudio && !report.candidates.length && <span>{t('No pauses to shorten')}</span>}
        {report?.candidates.map((item) => (
          <label key={item.id} className="flex flex-wrap items-center gap-x-3">
            <input type="checkbox" checked={chosen.has(item.id)} onChange={() => toggle(item)} />
            <span className="tabular-nums">{formatTime(item.startUs / US)} – {formatTime(item.endUs / US)}</span>
            <span>{t('Remove {seconds} s', { seconds: ((item.removeEndUs - item.removeStartUs) / US).toFixed(2) })}</span>
            {item.uncertain && <span className="text-amber-600 dark:text-amber-400">{t('Needs review: background noise')}</span>}
            {item.needsConfirmation && <span className="text-amber-600 dark:text-amber-400">{t('Edge silence stays until confirmed')}</span>}
          </label>
        ))}
      </div>

      {report && report.candidates.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <GlassButton size="sm" material="tinted" disabled={locked || drafts.busy || !picked.length} onClick={() => void stage()}>
            {t('Stage selected pauses')}
          </GlassButton>
          <span className="tabular-nums">{t('Pauses to remove: {count}', { count: picked.length })} · {formatTime(removed / US)}</span>
          {staged && <span role="status" className="text-muted-foreground">{t('Staged. Review and commit it in Draft Edit Plans.')}</span>}
        </div>
      )}
    </section>
  )
}
