import { Checkbox as CheckboxPrimitive, Switch as SwitchPrimitive } from 'radix-ui'
import { Check } from 'lucide-react'
import { type ComponentProps, type ReactNode, useId } from 'react'
import { cn } from '@/lib/utils'

const control =
  'w-full min-w-0 rounded-md border border-input bg-panel px-3 text-base sm:text-sm placeholder:text-muted-foreground/80 disabled:opacity-50 aria-invalid:border-destructive'

export const Input = ({ className, ...props }: ComponentProps<'input'>) => <input className={cn(control, 'h-9', className)} {...props} />

export const Textarea = ({ className, ...props }: ComponentProps<'textarea'>) => (
  <textarea className={cn(control, 'min-h-20 py-2', className)} {...props} />
)

export const Select = ({ className, ...props }: ComponentProps<'select'>) => (
  <select className={cn(control, 'h-9 pr-8', className)} {...props} />
)

export const Switch = ({ className, ...props }: ComponentProps<typeof SwitchPrimitive.Root>) => (
  <SwitchPrimitive.Root
    className={cn('inline-flex h-5 w-9 shrink-0 items-center rounded-full bg-input p-0.5 transition-colors data-[state=checked]:bg-accent disabled:opacity-50', className)}
    {...props}
  >
    <SwitchPrimitive.Thumb className="size-4 rounded-full bg-panel transition-transform data-[state=checked]:translate-x-4" />
  </SwitchPrimitive.Root>
)

export const Checkbox = ({ className, ...props }: ComponentProps<typeof CheckboxPrimitive.Root>) => (
  <CheckboxPrimitive.Root
    className={cn('grid size-5 shrink-0 place-items-center rounded-[5px] border border-input bg-panel text-primary-foreground transition-colors hover:border-foreground data-[state=checked]:border-primary data-[state=checked]:bg-primary disabled:opacity-50', className)}
    {...props}
  >
    <CheckboxPrimitive.Indicator><Check className="size-3.5" strokeWidth={3} /></CheckboxPrimitive.Indicator>
  </CheckboxPrimitive.Root>
)

type FieldProps = {
  label: string
  hint?: ReactNode
  error?: string
  className?: string
  children: (props: { id: string; 'aria-invalid': boolean; 'aria-describedby': string | undefined }) => ReactNode
}

/** Label, control, hint and error, wired together for assistive technology. */
export function Field({ label, hint, error, className, children }: FieldProps) {
  const id = useId()
  const message = error ?? hint
  return (
    <div className={cn('grid content-start gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      {children({ id, 'aria-invalid': Boolean(error), 'aria-describedby': message ? `${id}-note` : undefined })}
      {message && (
        <p id={`${id}-note`} className={cn('text-xs', error ? 'text-destructive' : 'text-muted-foreground')}>{message}</p>
      )}
    </div>
  )
}

export function ToggleRow({ label, hint, ...props }: { label: string; hint?: string } & ComponentProps<typeof Switch>) {
  const id = useId()
  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <label htmlFor={id} className="min-w-0">
        <span className="block text-sm font-medium">{label}</span>
        {hint && <span className="block text-sm text-muted-foreground">{hint}</span>}
      </label>
      <Switch id={id} {...props} />
    </div>
  )
}
