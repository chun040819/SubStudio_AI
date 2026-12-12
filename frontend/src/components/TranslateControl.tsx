import { useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Draft, type Project, type TargetLanguage } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

/** Top-bar Translate button: translates every Cue into one target language. */
export function TranslateControl({ project, draft, loadingDraft }: { project: Project; draft?: Draft; loadingDraft: boolean }) {
  const { t } = useI18n()
  const translate = useStore((s) => s.translate)
  const startingJob = useStore((s) => s.startingJob)
  const [target, setTarget] = useState<TargetLanguage>(project.targetLang ?? 'en')
  const [overwrite, setOverwrite] = useState(false)
  const cues = project.cues ?? []
  const edited = cues.filter((cue) => cue.translationEdited && cue.translation).length
  const disabled = loadingDraft || startingJob || isRunning(project) || cues.length === 0 || Boolean(draft && draft.baseRevisionId !== project.revisionId)

  return (
    <GlassDialog onOpenChange={(open) => {
      if (open) {
        setTarget(project.targetLang ?? 'en')
        setOverwrite(false)
      }
    }}>
      <GlassDialogTrigger asChild disabled={disabled}>
        <GlassButton size="sm" material="tinted" disabled={disabled}>{t('Translate')}</GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent>
        <GlassDialogTitle>{draft ? t('Translate Cues in {name}', { name: draft.name }) : t('Translate Cues')}</GlassDialogTitle>
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void translate({ target, overwriteEdited: overwrite }, draft?.id)}
        >
          <label className="flex flex-col gap-1 text-sm">
            {t('Translate into')}
            <select
              value={target}
              onChange={(event) => setTarget(event.target.value as TargetLanguage)}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              {TARGET_LANGUAGES.map(([value, label]) => (
                <option key={value} value={value}>{t(label)}</option>
              ))}
            </select>
          </label>
          {edited > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
              {t(edited === 1 ? 'Replace {count} manually edited Translation' : 'Replace {count} manually edited Translations', { count: edited })}
            </label>
          )}
          <GlassDialogFooter>
            <GlassDialogClose>{t('Cancel')}</GlassDialogClose>
            <GlassDialogClose type="submit" variant="solid" disabled={disabled}>{t('Translate')}</GlassDialogClose>
          </GlassDialogFooter>
        </form>
      </GlassDialogContent>
    </GlassDialog>
  )
}
