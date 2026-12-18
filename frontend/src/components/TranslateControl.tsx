import { useState } from 'react'
import { CheckField, SelectField } from '@/components/fields'
import { isRunning, TARGET_LANGUAGES, type Draft, type Project, type TargetLanguage } from '@/api'
import { AppButton } from '@/components/AppButton'
import { AppDialog, AppDialogClose, AppDialogContent, AppDialogFooter, AppDialogTitle, AppDialogTrigger } from '@/components/AppDialog'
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
    <AppDialog onOpenChange={(open) => {
      if (open) {
        setTarget(project.targetLang ?? 'en')
        setOverwrite(false)
      }
    }}>
      <AppDialogTrigger asChild disabled={disabled}>
        <AppButton size="sm" material="tinted" disabled={disabled}>{t('Translate')}</AppButton>
      </AppDialogTrigger>
      <AppDialogContent>
        <AppDialogTitle>{draft ? t('Translate Cues in {name}', { name: draft.name }) : t('Translate Cues')}</AppDialogTitle>
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void translate({ target, overwriteEdited: overwrite }, draft?.id)}
        >
          <SelectField
            label={t('Translate into')}
            className="w-full"
            value={target}
            onChange={(value) => setTarget(value as TargetLanguage)}
            options={TARGET_LANGUAGES.map(([value, label]) => ({ value, label: t(label) }))}
          />
          {edited > 0 && (
            <CheckField
              checked={overwrite}
              onChange={setOverwrite}
              label={t(edited === 1 ? 'Replace {count} manually edited Translation' : 'Replace {count} manually edited Translations', { count: edited })}
            />
          )}
          <AppDialogFooter>
            <AppDialogClose>{t('Cancel')}</AppDialogClose>
            <AppDialogClose type="submit" variant="solid" disabled={disabled}>{t('Translate')}</AppDialogClose>
          </AppDialogFooter>
        </form>
      </AppDialogContent>
    </AppDialog>
  )
}
