import { useEffect, useRef, useState } from 'react'
import { CheckField, SelectField, TextField } from '@/components/fields'
import { api, type Draft, type PauseCandidate, type PausePacing, type PauseReport, type Project } from '@/api'
import { Search } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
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
  const input = 'w-24 tabular-nums'

  return (
    <section aria-label={t('Shorten pauses')} className="flex flex-col gap-3 text-sm">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('Shorten pauses')}</h3>
        <p className="text-muted-foreground text-xs">{t('Find long silences and shorten them in a draft.')}</p>
      </div>
      <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
        <SelectField
          label={t('Pacing')}
          className="w-40"
          value={pacing}
          onChange={(value) => setPacing(value as PausePacing)}
          options={PACINGS.map((item) => ({ value: item.value, label: t(item.label) }))}
        />
        {pacing === 'custom' && (
          <>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="pause-threshold">{t('Pause threshold (s)')}</Label>
              <TextField id="pause-threshold" inputMode="decimal" className={input} value={threshold} onValueChange={(value) => setThreshold(value)} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="pause-retain">{t('Retained Pause (s)')}</Label>
              <TextField id="pause-retain" inputMode="decimal" className={input} value={retain} onValueChange={(value) => setRetain(value)} />
            </div>
          </>
        )}
        <div className="flex flex-col gap-2 pb-1.5">
          {(['opening', 'closing'] as const).map((edge) => (
            <CheckField
              key={edge}
              checked={confirmed[edge]}
              onChange={(checked) => setConfirmed({ ...confirmed, [edge]: checked })}
              label={`${t(EDGES[edge])}: ${t('Confirm removal')}`}
            />
          ))}
        </div>
        <Button variant="outline" disabled={busy || locked} onClick={() => void find()}>
          <Search />
          {t(busy ? 'Finding pauses…' : 'Find pauses')}
        </Button>
      </div>

      <div aria-live="polite" className="flex flex-col gap-2 text-xs">
        {error && <span role="alert" className="text-destructive">{error}</span>}
        {report && !report.hasAudio && <span className="text-muted-foreground">{t('The video has no audio track')}</span>}
        {report && report.hasAudio && (
          <span className="text-muted-foreground">
            {t('Pauses strictly longer than {threshold} s keep {retain} s', { threshold: report.thresholdSec, retain: report.retainSec })}
          </span>
        )}
        {report?.hasAudio && !report.candidates.length && <span className="text-muted-foreground">{t('No pauses to shorten')}</span>}
        {!!report?.candidates.length && (
          <ul className="grid max-h-64 gap-x-4 overflow-y-auto rounded-md border sm:grid-cols-2 xl:grid-cols-3">
            {report.candidates.map((item) => (
              <li key={item.id} className="defer-row flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-2 py-2 [contain-intrinsic-size:auto_none_auto_2.5rem]">
                <CheckField hideLabel checked={chosen.has(item.id)} onChange={() => toggle(item)}
                  label={`${formatTime(item.startUs / US)} – ${formatTime(item.endUs / US)}`} />
                <span className="tabular-nums">{formatTime(item.startUs / US)} – {formatTime(item.endUs / US)}</span>
                <span className="text-muted-foreground">{t('Remove {seconds} s', { seconds: ((item.removeEndUs - item.removeStartUs) / US).toFixed(2) })}</span>
                {item.uncertain && <Badge variant="outline" className="text-warning">{t('Needs review: background noise')}</Badge>}
                {item.needsConfirmation && <Badge variant="outline" className="text-warning">{t('Edge silence stays until confirmed')}</Badge>}
              </li>
            ))}
          </ul>
        )}
      </div>

      {report && report.candidates.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <Button size="sm" disabled={locked || drafts.busy || !picked.length} onClick={() => void stage()}>
            {t('Stage selected pauses')}
          </Button>
          <span className="text-muted-foreground text-xs tabular-nums">{t('Pauses to remove: {count}', { count: picked.length })} · {formatTime(removed / US)}</span>
          {staged && <span role="status" className="text-success text-xs">{t('Staged. Review and commit it in Draft Edit Plans.')}</span>}
        </div>
      )}
    </section>
  )
}
