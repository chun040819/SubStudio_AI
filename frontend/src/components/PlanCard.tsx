import { useState } from 'react'
import { CheckField } from '@/components/fields'
import type { PlanAction, PlanCut, PlanStep, PlanView } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { formatDuration } from '@/lib/format'
import { type Message, useI18n } from '@/lib/i18n'

const US = 1_000_000
const STATUS: Record<PlanView['status'], Message> = {
  ready: 'Ready', paused: 'Paused', failed: 'Failed', discarded: 'Discarded', committed: 'Committed',
}
const TOOL: Record<PlanStep['tool'], Message> = {
  find_pauses: 'Find pauses', find_fillers: 'Find fillers', translate_cues: 'Translate', highlight_terms: 'Highlight terms',
}
const STATE: Record<PlanStep['state'], Message> = { done: 'Done', pending: 'Pending', failed: 'Failed' }

function Step({ step, index, open, busy, onAct }: {
  step: PlanStep
  index: number
  open: boolean
  busy: boolean
  onAct: (action: PlanAction) => void
}) {
  const { t } = useI18n()
  const result = step.result
  return (
    <li className="space-y-0.5" data-state={step.state}>
      <p>
        <span className="font-medium">{index + 1}. {t(TOOL[step.tool])}</span>
        <span className="text-muted-foreground"> · {t(STATE[step.state])}</span>
        {result && step.tool.startsWith('find_') && <span> · {t('{count} found', { count: result.count })}</span>}
        {result && step.tool === 'translate_cues' && (
          <span> · {t('Translated {count} Cues', { count: result.count })} ({result.target})</span>
        )}
        {result && step.tool === 'highlight_terms' && (
          <span> · {t('Marked {count} Cues', { count: result.count })} ({result.terms?.join(', ')})</span>
        )}
        {step.blockedBy && <span className="text-muted-foreground"> · {t('Waiting for {step}', { step: step.blockedBy })}</span>}
      </p>
      {step.error && <p role="alert">{step.error.message}</p>}
      {open && step.state !== 'done' && (
        <p className="flex gap-2">
          {step.state === 'failed' && (
            <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'retry', stepId: step.id })}>
              {t('Retry')}
            </GlassButton>
          )}
          <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'removeStep', stepId: step.id })}>
            {t('Remove step')}
          </GlassButton>
        </p>
      )}
    </li>
  )
}

function cutLabel(cut: PlanCut, t: ReturnType<typeof useI18n>['t']) {
  if (cut.startUs == null || cut.endUs == null || cut.durationUs == null) {
    return t('Filler {term}: {reason}', { term: cut.term ?? '', reason: cut.reasons.join(', ') })
  }
  const time = `${formatDuration(cut.startUs / US)}–${formatDuration(cut.endUs / US)}`
  return t('Cut {time} ({length})', { time, length: `${(cut.durationUs / US).toFixed(1)} s` })
}

/** One compound edit: ordered steps, cut cards, durations, and the single approval that applies it all. */
export function PlanCard({ plan, available, busy, onAct, revisionId, draftId }: {
  plan: PlanView
  available: boolean
  busy: boolean
  revisionId: string
  draftId: string | null
  onAct: (action: PlanAction) => void
}) {
  const { t } = useI18n()
  const cards = plan.cuts?.cards ?? []
  const [chosen, setChosen] = useState(() => new Set(plan.cuts?.selectedIds ?? []))
  const changed = cards.some((card) => card.selectable && card.selected !== chosen.has(card.id))
  const open = plan.status === 'ready' || plan.status === 'failed' || plan.status === 'paused'
  const blocked = plan.blockers.filter((blocker) => blocker !== 'INCOMPLETE')
  return (
    <section aria-label={t('Plan: {status}', { status: t(STATUS[plan.status]) })} className="space-y-2 rounded border p-2 text-sm" data-status={plan.status}>
      <p className="font-medium">{t('Plan: {status}', { status: t(STATUS[plan.status]) })}</p>
      <p className="text-muted-foreground break-words">{plan.request}</p>
      <ol aria-label={t('Plan steps')} className="space-y-1.5">
        {plan.steps.map((step, index) => (
          <Step key={step.id} step={step} index={index} open={open && !busy} busy={busy} onAct={onAct} />
        ))}
      </ol>
      {plan.pause && (
        <div role="status" className="space-y-1">
          <p>{t('Paused: {reason}', { reason: plan.pause.message })}</p>
          <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'resume' })}>{t('Resume')}</GlassButton>
        </div>
      )}
      {plan.cuts && (
        <div className="space-y-1">
          <p className="font-medium">{t('Cuts')}</p>
          <p>{t('Duration {before} → {after}', {
            before: formatDuration(plan.cuts.beforeDurationUs / US), after: formatDuration(plan.cuts.afterDurationUs / US),
          })}</p>
          {cards.length === 0 && <p className="text-muted-foreground">{t('No cuts in this plan')}</p>}
          <ul className="space-y-1">
            {cards.map((cut) => (
              <li key={cut.id} className="rounded border p-1">
                <div className="flex items-start gap-2">
                  <CheckField
                    hideLabel
                    label={cutLabel(cut, t)}
                    disabled={!cut.selectable || !open || busy}
                    checked={chosen.has(cut.id)}
                    onChange={(checked) => setChosen((all) => {
                      const next = new Set(all)
                      if (checked) next.add(cut.id)
                      else next.delete(cut.id)
                      return next
                    })}
                  />
                  <span className="break-words">
                    {cutLabel(cut, t)}
                    {cut.uncertain && <span className="text-muted-foreground"> · {t('Uncertain, review before cutting')}</span>}
                  </span>
                </div>
              </li>
            ))}
          </ul>
          {changed && (
            <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'select', cutIds: [...chosen] })}>
              {t('Apply cuts')}
            </GlassButton>
          )}
        </div>
      )}
      {plan.changes.length > 0 && <p>{t('{count} Cue changes', { count: plan.changes.length })}</p>}
      {plan.warnings.map((warning) => <p className="text-muted-foreground" key={warning}>{warning}</p>)}
      {plan.status === 'ready' && blocked.includes('NOTHING_TO_APPLY') && <p role="status">{t('Nothing to apply')}</p>}
      {plan.stale && open && <p role="alert">{t('The Project changed after this plan was made. Revalidate it before applying.')}</p>}
      {plan.status === 'committed' && <p role="status">{t('Compound edit applied')}</p>}
      {open && (
        <div className="flex flex-wrap gap-2">
          {plan.stale ? (
            <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'revalidate', revisionId })}>
              {t('Revalidate plan')}
            </GlassButton>
          ) : plan.status === 'ready' && plan.digest && (
            <GlassButton
              size="sm" material="tinted" disabled={busy || !available || changed || blocked.length > 0}
              onClick={() => onAct({ action: 'commit', digest: plan.digest ?? '', draftId })}
            >
              {t('Apply plan')}
            </GlassButton>
          )}
          <GlassButton size="sm" material="tinted" disabled={busy} onClick={() => onAct({ action: 'discard' })}>{t('Discard plan')}</GlassButton>
        </div>
      )}
    </section>
  )
}
