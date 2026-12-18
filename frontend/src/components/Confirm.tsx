import { useRef, useState, type ReactNode } from 'react'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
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
    <AlertDialog open={question !== null} onOpenChange={(open) => { if (!open) answer(false) }}>
      <AlertDialogContent>
        <AlertDialogTitle>{question}</AlertDialogTitle>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('Cancel')}</AlertDialogCancel>
          <AlertDialogAction onClick={() => answer(true)}>{t('Confirm')}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
  return [confirm, dialog] as const
}
