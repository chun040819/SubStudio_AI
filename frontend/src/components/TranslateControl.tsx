import { useState } from 'react'
import { Languages } from 'lucide-react'
import { CheckField, SelectField } from '@/components/fields'
import { isRunning, TARGET_LANGUAGES, type Draft, type Project, type TargetLanguage } from '@/api'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

/** Toolbar Translate button: translates every Cue into one target language. */
export function TranslateControl({ project, draft, loadingDraft }: { project: Project; draft?: Draft; loadingDraft: boolean }) {
  const { t } = useI18n()
  const translate = useStore((s) => s.translate)
  const startingJob = useStore((s) => s.startingJob)
  const [open, setOpen] = useState(false)
  const [target, setTarget] = useState<TargetLanguage>(project.targetLang ?? 'en')
  const [overwrite, setOverwrite] = useState(false)
  const cues = project.cues ?? []
  const edited = cues.filter((cue) => cue.translationEdited && cue.translation).length
  const disabled = loadingDraft || startingJob || isRunning(project) || cues.length === 0 || Boolean(draft && draft.baseRevisionId !== project.revisionId)

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (next) {
        setTarget(project.targetLang ?? 'en')
        setOverwrite(false)
      }
      setOpen(next)
    }}>
      <DialogTrigger asChild>
        <Button size="sm" variant="ghost" disabled={disabled}><Languages />{t('Translate')}</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setOpen(false)
            void translate({ target, overwriteEdited: overwrite }, draft?.id)
          }}
        >
          <DialogHeader>
            <DialogTitle>{draft ? t('Translate Cues in {name}', { name: draft.name }) : t('Translate Cues')}</DialogTitle>
            <DialogDescription>{t('AI writes a Translation under every Cue. Your original text stays as it is.')}</DialogDescription>
          </DialogHeader>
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
          <DialogFooter>
            <DialogClose asChild><Button type="button" variant="outline">{t('Cancel')}</Button></DialogClose>
            <Button type="submit" disabled={disabled}>{t('Translate')}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
