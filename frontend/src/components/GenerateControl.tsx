import { AudioLines } from 'lucide-react'
import { useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Project, type SourceLanguage, type TargetLanguage } from '@/api'
import { AppButton } from '@/components/AppButton'
import { AppDialog, AppDialogBar, AppDialogContent, AppDialogTrigger } from '@/components/AppDialog'
import { SelectField } from '@/components/fields'
import { ToolRow } from '@/components/ToolRow'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const languages = [
  ['auto', 'Auto detect'],
  ['zh', 'Chinese'],
  ['en', 'English'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
] as const satisfies ReadonlyArray<readonly [SourceLanguage, Message]>

/** Starts speech recognition: a list row in the tools, or the main button of an empty Cue list. */
export function GenerateControl({ project, prominent = false }: { project: Project; prominent?: boolean }) {
  const { t } = useI18n()
  const generate = useStore((s) => s.generate)
  const startingJob = useStore((s) => s.startingJob)
  const [language, setLanguage] = useState<SourceLanguage>('auto')
  const [target, setTarget] = useState<TargetLanguage | ''>('')
  const running = isRunning(project) || startingJob
  const noAudio = !project.video.hasAudio
  const compare = Boolean(project.cues || project.hasAsrRuns)
  const title = t(compare ? 'Regenerate ASR' : 'Generate Cues')

  return (
    <AppDialog>
      <AppDialogTrigger>
        {prominent
          ? <AppButton wide variant="primary" disabled={running || noAudio}>{title}</AppButton>
          : <ToolRow icon={<AudioLines className="ap-icon" />} title={title} disabled={running || noAudio}
              detail={t(noAudio ? 'This video has no audio track' : 'Turn speech into timed Cues')} />}
      </AppDialogTrigger>
      <AppDialogContent>
        <form method="dialog" onSubmit={() => void generate(language, compare ? null : target || null)}>
          <AppDialogBar title={title} dismiss={t('Cancel')}
            action={<AppButton type="submit" variant="primary" disabled={running}>{t('Start')}</AppButton>} />
          <div className="ap-section">
            <div className="ap-group ap-form">
              <SelectField
                label={t('Source language')}
                value={language}
                onChange={(value) => setLanguage(value as SourceLanguage)}
                options={languages.map(([value, label]) => ({ value, label: t(label) }))}
              />
              {!compare && (
                <SelectField
                  label={t('Translate into')}
                  value={target}
                  onChange={(value) => setTarget(value as TargetLanguage | '')}
                  options={[{ value: '', label: t('No translation') }, ...TARGET_LANGUAGES.map(([value, label]) => ({ value, label: t(label) }))]}
                />
              )}
            </div>
            {compare && <p className="ap-footnote">{t('Save a separate ASR Run for comparison.')}</p>}
          </div>
        </form>
      </AppDialogContent>
    </AppDialog>
  )
}
