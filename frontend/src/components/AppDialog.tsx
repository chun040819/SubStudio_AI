import {
  cloneElement, createContext, useContext, useId, useLayoutEffect, useRef, useState,
  type ComponentProps, type ReactElement, type ReactNode,
} from 'react'

import { AppButton } from '@/components/AppButton'
import { cn } from '@/lib/utils'

const Context = createContext({ alert: false, open: false, titleId: '', change: (_open: boolean) => {} })

/**
 * Modal dialog over the native `<dialog>`: the browser owns the focus trap, Escape and the backdrop.
 * A form inside with `method="dialog"` closes it on submit.
 */
export function AppDialog({ alert = false, open, onOpenChange, children }: {
  alert?: boolean
  open?: boolean
  onOpenChange?: (open: boolean) => void
  children: ReactNode
}) {
  const [inner, setInner] = useState(false)
  const titleId = useId()
  const change = (next: boolean) => {
    setInner(next)
    onOpenChange?.(next)
  }
  return <Context value={{ alert, open: open ?? inner, titleId, change }}>{children}</Context>
}

/** Makes its child (a button) open the dialog. */
export function AppDialogTrigger({ children }: { children: ReactElement<ComponentProps<'button'>> }) {
  const { change } = useContext(Context)
  return cloneElement(children, { 'aria-haspopup': 'dialog', onClick: () => change(true) })
}

export function AppDialogContent({ wide = false, className, children }: { wide?: boolean; className?: string; children: ReactNode }) {
  const { alert, open, titleId, change } = useContext(Context)
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const element = dialog.current
    if (open && !element?.open) element?.showModal()
    // Also runs when the section around the dialog is hidden: an open modal there would block the whole page.
    return () => element?.close()
  }, [open])
  return (
    <dialog
      ref={dialog}
      role={alert ? 'alertdialog' : undefined}
      aria-labelledby={titleId}
      data-size={wide ? 'wide' : undefined}
      className={cn('ap-sheet', alert && 'ap-alert', className)}
      onClose={(event) => { if (event.target === event.currentTarget && !event.currentTarget.open && open) change(false) }}
    >
      {/* Closed dialogs hold no content, so they cost nothing. */}
      {open && children}
    </dialog>
  )
}

/** The sheet's top bar: dismiss on the left, centred title, confirming action on the right. */
export function AppDialogBar({ title, dismiss, action }: { title: ReactNode; dismiss: string; action?: ReactNode }) {
  const { titleId } = useContext(Context)
  return (
    <div className="ap-sheet-bar">
      <AppDialogClose>{dismiss}</AppDialogClose>
      <h2 id={titleId} className="ap-sheet-title text-center">{title}</h2>
      <span>{action}</span>
    </div>
  )
}

/** A short question with its answers side by side; pair with `<AppDialog alert>`. */
export function AlertBody({ title, detail, children }: { title: ReactNode; detail?: ReactNode; children: ReactNode }) {
  const { titleId } = useContext(Context)
  return (
    <div className="ap-sheet-body">
      <h2 id={titleId} className="ap-sheet-title">{title}</h2>
      {detail && <p className="text-muted-foreground text-sm">{detail}</p>}
      <div className="ap-alert-actions">{children}</div>
    </div>
  )
}

/** Runs its action, if any, then closes the dialog. */
export function AppDialogClose({ onClick, ...rest }: ComponentProps<typeof AppButton>) {
  const { change } = useContext(Context)
  return <AppButton {...rest} onClick={(event) => { onClick?.(event); change(false) }} />
}
