import { createContext, useContext, useState, type ComponentProps, type ReactNode } from 'react'

import { AppButton } from '@/components/AppButton'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

const Mode = createContext({ alert: false, close: () => {} })

/** Modal dialog over shadcn Dialog (`alert` uses AlertDialog). A submitted form inside closes it. */
export function AppDialog({ alert = false, open, defaultOpen = false, onOpenChange, children }: {
  alert?: boolean
  open?: boolean
  defaultOpen?: boolean
  onOpenChange?: (open: boolean) => void
  children: ReactNode
}) {
  const [inner, setInner] = useState(defaultOpen)
  const shown = open ?? inner
  const change = (next: boolean) => {
    setInner(next)
    onOpenChange?.(next)
  }
  const Root = alert ? AlertDialog : Dialog
  return (
    <Root open={shown} onOpenChange={change}>
      <Mode.Provider value={{ alert, close: () => change(false) }}>{children}</Mode.Provider>
    </Root>
  )
}

/** The trigger is always the child element (`asChild`) or a button made from the label. */
export function AppDialogTrigger({ children, asChild, disabled, size = 'sm', material }: {
  children: ReactNode
  asChild?: boolean
  disabled?: boolean
  size?: 'sm' | 'md' | 'lg' | 'xl'
  material?: 'tinted'
}) {
  const { alert } = useContext(Mode)
  const Trigger = alert ? AlertDialogTrigger : DialogTrigger
  return (
    <Trigger asChild disabled={disabled}>
      {asChild ? children : <AppButton size={size} material={material} disabled={disabled}>{children}</AppButton>}
    </Trigger>
  )
}

export function AppDialogContent({ className, children, onSubmit }: { className?: string; children: ReactNode; onSubmit?: ComponentProps<'div'>['onSubmit'] }) {
  const { alert, close } = useContext(Mode)
  const submit: ComponentProps<'div'>['onSubmit'] = (event) => {
    onSubmit?.(event)
    close()
  }
  if (alert) return <AlertDialogContent className={className}>{children}</AlertDialogContent>
  return (
    <DialogContent showCloseButton={false} className={cn('max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md', className)} onSubmit={submit}>
      {children}
    </DialogContent>
  )
}

export function AppDialogTitle(props: ComponentProps<typeof DialogTitle>) {
  return useContext(Mode).alert ? <AlertDialogTitle {...props} /> : <DialogTitle {...props} />
}

export function AppDialogDescription(props: ComponentProps<typeof DialogDescription>) {
  return useContext(Mode).alert ? <AlertDialogDescription {...props} /> : <DialogDescription {...props} />
}

export function AppDialogFooter({ className, ...rest }: ComponentProps<'div'>) {
  return useContext(Mode).alert
    ? <AlertDialogFooter className={className} {...rest} />
    : <DialogFooter className={cn('sm:flex-row sm:justify-end', className)} {...rest} />
}

/**
 * A footer button. `quiet` dismisses, `solid` and `destructive` are the confirming
 * actions, `type="submit"` submits the surrounding form (which then closes the dialog).
 */
export function AppDialogClose({ variant = 'quiet', type, className, children, ...rest }: Omit<ComponentProps<typeof AppButton>, 'variant' | 'material' | 'asChild'> & {
  variant?: 'quiet' | 'solid' | 'destructive'
}) {
  const { alert } = useContext(Mode)
  const look = variant === 'solid' ? 'default' : variant === 'destructive' ? 'destructive' : 'outline'
  if (type === 'submit') return <AppButton type="submit" variant={look} className={className} {...rest}>{children}</AppButton>
  if (alert) {
    const Part = variant === 'quiet' ? AlertDialogCancel : AlertDialogAction
    return <Part variant={look} className={className} {...(rest as object)}>{children}</Part>
  }
  return <DialogClose asChild><AppButton variant={look} className={className} {...rest}>{children}</AppButton></DialogClose>
}
