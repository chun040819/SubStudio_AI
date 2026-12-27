import { useRef, useState, type ReactNode } from 'react'

import { AlertBody, AppDialog, AppDialogClose, AppDialogContent } from '@/components/AppDialog'
import { useI18n } from '@/lib/i18n'

/** Asks from code, in an alert dialog (replaces `window.confirm`). Render `dialog` once in the component. */
export function useConfirm(): readonly [(question: string) => Promise<boolean>, ReactNode] {
  const { t } = useI18n()
  const [question, setQuestion] = useState<string | null>(null)
  const settle = useRef<((answer: boolean) => void) | null>(null)
  const confirm = (text: string) =>
    new Promise<boolean>((resolve) => {
      settle.current = resolve
      setQuestion(text)
    })
  const answer = (value: boolean) => {
    settle.current?.(value)
    settle.current = null
    setQuestion(null)
  }
  const dialog = (
    <AppDialog alert open={question !== null} onOpenChange={(open) => { if (!open) answer(false) }}>
      <AppDialogContent>
        <AlertBody title={question}>
          <AppDialogClose>{t('Cancel')}</AppDialogClose>
          <AppDialogClose variant="primary" onClick={() => answer(true)}>{t('Confirm')}</AppDialogClose>
        </AlertBody>
      </AppDialogContent>
    </AppDialog>
  )
  return [confirm, dialog] as const
}
