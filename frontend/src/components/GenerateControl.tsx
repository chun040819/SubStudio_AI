import { useState } from 'react'
import { SelectField } from '@/components/fields'
import { isRunning, TARGET_LANGUAGES, type Project, type SourceLanguage, type TargetLanguage } from '@/api'
import { AppButton } from '@/components/AppButton'
import { AppDialog, AppDialogClose, AppDialogContent, AppDialogFooter, AppDialogTitle, AppDialogTrigger } from '@/components/AppDialog'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const languages = [
  ['auto', 'Auto detect'],
  ['zh', 'Chinese'],
  ['en', 'English'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
] as const satisfies ReadonlyArray<readonly [SourceLanguage, Message]>

export function GenerateControl({ project }: { project: Project }) {
  const { t } = useI18n()
  const generate = useStore((s) => s.generate)
  const startingJob = useStore((s) => s.startingJob)
  const [language, setLanguage] = useState<SourceLanguage>('auto')
  const [target, setTarget] = useState<TargetLanguage | ''>('')
  const running = isRunning(project) || startingJob
  const noAudio = !project.video.hasAudio
  const compare = Boolean(project.cues || project.hasAsrRuns)

  return (
    <AppDialog>
      <AppDialogTrigger asChild disabled={running || noAudio}>
        <AppButton
          size="sm"
          material="tinted"
          className="bg-sky-300 text-slate-950"
          disabled={running || noAudio}
          title={noAudio ? t('This video has no audio track') : undefined}
        >
          {t(compare ? 'Regenerate ASR' : 'Generate')}
        </AppButton>
      </AppDialogTrigger>
      <AppDialogContent>
        <AppDialogTitle>{t(compare ? 'Regenerate ASR' : 'Generate Cues')}</AppDialogTitle>
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void generate(language, compare ? null : target || null)}
        >
          {compare && <p className="text-muted-foreground text-sm">{t('Save a separate ASR Run for comparison.')}</p>}
          <SelectField
            label={t('Source language')}
            className="w-full"
            value={language}
            onChange={(value) => setLanguage(value as SourceLanguage)}
            options={languages.map(([value, label]) => ({ value, label: t(label) }))}
          />
          {!compare && (
            <SelectField
              label={t('Translate into')}
              className="w-full"
              value={target}
              onChange={(value) => setTarget(value as TargetLanguage | '')}
              options={[{ value: '', label: t('No translation') }, ...TARGET_LANGUAGES.map(([value, label]) => ({ value, label: t(label) }))]}
            />
          )}
          <AppDialogFooter>
            <AppDialogClose>{t('Cancel')}</AppDialogClose>
            <AppDialogClose type="submit" variant="solid" disabled={running}>
              {t(compare ? 'Regenerate ASR' : 'Generate')}
            </AppDialogClose>
          </AppDialogFooter>
        </form>
      </AppDialogContent>
    </AppDialog>
  )
}
