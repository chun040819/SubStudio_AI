import { useEffect, useRef, useState } from 'react'
import { CheckField, SelectField, TextField } from '@/components/fields'
import { api, type Draft, type PauseCandidate, type PausePacing, type PauseReport, type Project } from '@/api'
import { AppButton } from '@/components/AppButton'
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
  const input = 'tabular-nums'

  return (
    <section aria-label={t('Shorten pauses')} className="ap-group ap-form text-sm">
        <SelectField
          label={t('Pacing')}
          value={pacing}
          onChange={(value) => setPacing(value as PausePacing)}
          options={PACINGS.map((item) => ({ value: item.value, label: t(item.label) }))}
        />
        {pacing === 'custom' && (
          <>
            <label className="ap-label">
              <span>{t('Pause threshold (s)')}</span>
              <TextField inputMode="decimal" className={input} value={threshold} onValueChange={(value) => setThreshold(value)} />
            </label>
            <label className="ap-label">
              <span>{t('Retained Pause (s)')}</span>
              <TextField inputMode="decimal" className={input} value={retain} onValueChange={(value) => setRetain(value)} />
            </label>
          </>
        )}
        {(['opening', 'closing'] as const).map((edge) => (
          <CheckField
            key={edge}
            checked={confirmed[edge]}
            onChange={(checked) => setConfirmed({ ...confirmed, [edge]: checked })}
            label={`${t(EDGES[edge])}: ${t('Confirm removal')}`}
          />
        ))}
        <AppButton className="justify-self-start" disabled={busy || locked} onClick={() => void find()}>
          {t(busy ? 'Finding pauses…' : 'Find pauses')}
        </AppButton>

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
          <div key={item.id} className="flex flex-wrap items-center gap-x-3">
            <CheckField hideLabel checked={chosen.has(item.id)} onChange={() => toggle(item)}
              label={`${formatTime(item.startUs / US)} – ${formatTime(item.endUs / US)}`} />
            <span className="tabular-nums">{formatTime(item.startUs / US)} – {formatTime(item.endUs / US)}</span>
            <span>{t('Remove {seconds} s', { seconds: ((item.removeEndUs - item.removeStartUs) / US).toFixed(2) })}</span>
            {item.uncertain && <span className="text-warning">{t('Needs review: background noise')}</span>}
            {item.needsConfirmation && <span className="text-warning">{t('Edge silence stays until confirmed')}</span>}
          </div>
        ))}
      </div>

      {report && report.candidates.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <AppButton disabled={locked || drafts.busy || !picked.length} onClick={() => void stage()}>
            {t('Stage selected pauses')}
          </AppButton>
          <span className="tabular-nums">{t('Pauses to remove: {count}', { count: picked.length })} · {formatTime(removed / US)}</span>
          {staged && <span role="status" className="text-muted-foreground">{t('Staged. Review and commit it under Cutting, Drafts.')}</span>}
        </div>
      )}
    </section>
  )
}
