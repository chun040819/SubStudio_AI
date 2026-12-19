import { useState } from 'react'
import { AudioWaveform } from 'lucide-react'
import { SelectField } from '@/components/fields'
import { isRunning, TARGET_LANGUAGES, type Project, type SourceLanguage, type TargetLanguage } from '@/api'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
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
  const [open, setOpen] = useState(false)
  const [language, setLanguage] = useState<SourceLanguage>('auto')
  const [target, setTarget] = useState<TargetLanguage | ''>('')
  const running = isRunning(project) || startingJob
  const noAudio = !project.video.hasAudio
  const compare = Boolean(project.cues || project.hasAsrRuns)
  const hasCues = Boolean(project.cues?.length)

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          size="sm"
          variant={hasCues ? 'outline' : 'default'}
          disabled={running || noAudio}
          title={noAudio ? t('This video has no audio track') : undefined}
        >
          <AudioWaveform />
          {t(compare ? 'Regenerate ASR' : 'Generate')}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setOpen(false)
            void generate(language, compare ? null : target || null)
          }}
        >
          <DialogHeader>
            <DialogTitle>{t(compare ? 'Regenerate ASR' : 'Generate Cues')}</DialogTitle>
            <DialogDescription>
              {t(compare ? 'Save a separate ASR Run for comparison.' : 'Transcribe the speech in this video into timed Cues.')}
            </DialogDescription>
          </DialogHeader>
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
          <DialogFooter>
            <DialogClose asChild><Button type="button" variant="outline">{t('Cancel')}</Button></DialogClose>
            <Button type="submit" disabled={running}>{t(compare ? 'Regenerate ASR' : 'Generate')}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
