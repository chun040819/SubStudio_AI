import { Languages } from 'lucide-react'
import { useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Draft, type Project, type TargetLanguage } from '@/api'
import { AppButton } from '@/components/AppButton'
import { AppDialog, AppDialogBar, AppDialogContent, AppDialogTrigger } from '@/components/AppDialog'
import { CheckField, SelectField } from '@/components/fields'
import { ToolRow } from '@/components/ToolRow'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

/** Translates every Cue into one target language. */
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
      <AppDialogTrigger>
        <ToolRow icon={<Languages className="ap-icon" />} title={t('Translate Cues')} detail={t('Add a second language below each Cue')} disabled={disabled} />
      </AppDialogTrigger>
      <AppDialogContent>
        <form method="dialog" onSubmit={() => void translate({ target, overwriteEdited: overwrite }, draft?.id)}>
          <AppDialogBar title={draft ? t('Translate Cues in {name}', { name: draft.name }) : t('Translate Cues')} dismiss={t('Cancel')}
            action={<AppButton type="submit" variant="primary" disabled={disabled}>{t('Translate')}</AppButton>} />
          <div className="ap-group ap-form">
            <SelectField
              label={t('Translate into')}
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
          </div>
        </form>
      </AppDialogContent>
    </AppDialog>
  )
}
