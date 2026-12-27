import type { ComponentProps, ReactNode } from 'react'

import { cn } from '@/lib/utils'

/** The app's button. Use at most one `primary` per screen; the rest stay gray. */
export function AppButton({ variant, icon, className, children, type = 'button', wide = false, ...rest }: ComponentProps<'button'> & {
  variant?: 'primary' | 'destructive'
  icon?: ReactNode
  /** Full width and full height, for the main action of a page. */
  wide?: boolean
}) {
  return (
    <button type={type} data-variant={variant} className={cn('ap-button', wide ? 'is-wide' : 'is-small', className)} {...rest}>
      {icon}
      {children}
    </button>
  )
}

/** A round button holding only an icon, so it always needs a label. */
export function IconButton({ label, variant, className, children, type = 'button', ...rest }: Omit<ComponentProps<'button'>, 'aria-label'> & {
  label: string
  variant?: 'destructive'
}) {
  return (
    <button type={type} aria-label={label} title={label} data-variant={variant} className={cn('ap-icon-button', className)} {...rest}>
      {children}
    </button>
  )
}
