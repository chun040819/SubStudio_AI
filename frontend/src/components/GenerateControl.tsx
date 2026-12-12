import { useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Project, type SourceLanguage, type TargetLanguage } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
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
  const compare = Boolean(project.cues || project.hasAsrRuns || project.originalAsr)

  return (
    <GlassDialog>
      <GlassDialogTrigger asChild disabled={running || noAudio}>
        <GlassButton
          size="sm"
          material="tinted"
          className="bg-sky-300 text-slate-950"
          disabled={running || noAudio}
          title={noAudio ? t('This video has no audio track') : undefined}
        >
          {t(compare ? 'Regenerate ASR' : 'Generate')}
        </GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent>
        <GlassDialogTitle>{t(compare ? 'Regenerate ASR' : 'Generate Cues')}</GlassDialogTitle>
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void generate(language, compare ? null : target || null)}
        >
          {compare && <p className="text-muted-foreground text-sm">{t('Save a separate ASR Run for comparison.')}</p>}
          <label className="flex flex-col gap-1 text-sm">
            {t('Source language')}
            <select
              value={language}
              onChange={(event) => setLanguage(event.target.value as SourceLanguage)}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              {languages.map(([value, label]) => (
                <option key={value} value={value}>{t(label)}</option>
              ))}
            </select>
          </label>
          {!compare && <label className="flex flex-col gap-1 text-sm">
            {t('Translate into')}
            <select
              value={target}
              onChange={(event) => setTarget(event.target.value as TargetLanguage | '')}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              <option value="">{t('No translation')}</option>
              {TARGET_LANGUAGES.map(([value, label]) => (
                <option key={value} value={value}>{t(label)}</option>
              ))}
            </select>
          </label>}
          <GlassDialogFooter>
            <GlassDialogClose>{t('Cancel')}</GlassDialogClose>
            <GlassDialogClose type="submit" variant="solid" disabled={running}>
              {t(compare ? 'Regenerate ASR' : 'Generate')}
            </GlassDialogClose>
          </GlassDialogFooter>
        </form>
      </GlassDialogContent>
    </GlassDialog>
  )
}
