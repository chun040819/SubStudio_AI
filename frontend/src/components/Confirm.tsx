import { useState, type ReactNode } from 'react'

import {
  createConfirm,
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogFooter,
  GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'
import { useI18n } from '@/lib/i18n'

/** Asks from code, in a Glass alert dialog (replaces `window.confirm`). Render `dialog` once in the component. */
export function useConfirm(): readonly [(question: string) => Promise<boolean>, ReactNode] {
  const { t } = useI18n()
  const [ask] = useState(() => createConfirm())
  const [question, setQuestion] = useState('')
  const confirm = (text: string) => {
    setQuestion(text)
    return ask()
  }
  const dialog = (
    <GlassDialog alert controller={ask.controller}>
      <GlassDialogContent>
        <GlassDialogTitle>{question}</GlassDialogTitle>
        <GlassDialogFooter>
          <GlassDialogClose>{t('Cancel')}</GlassDialogClose>
          <GlassDialogClose variant="solid" value="confirm">{t('Confirm')}</GlassDialogClose>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )
  return [confirm, dialog] as const
}
