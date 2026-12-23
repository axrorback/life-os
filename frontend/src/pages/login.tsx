import { z } from 'zod'
import { isMiniApp } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Field, Input } from '@/components/ui/form'
import { useApiForm } from '@/lib/form'
import { useSession } from '@/lib/session'

const schema = z.object({ email: z.email('Enter a valid email address.'), password: z.string().min(1, 'Enter your password.') })

export function LoginPage() {
  const { signIn } = useSession()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema,
    defaults: { email: '', password: '' },
    save: ({ email, password }) => signIn(email, password),
  })
  return (
    <main className="grid min-h-dvh place-items-center px-4">
      <div className="w-full max-w-sm">
        <img src="/icon.svg" alt="" className="size-10" />
        <h1 className="mt-5 text-2xl font-semibold tracking-tight">Sign in to MyLife OS</h1>
        {isMiniApp && (
          <p className="mt-2 text-sm text-muted-foreground">
            This Telegram account is not linked yet. Sign in here, then connect Telegram under Integrations.
          </p>
        )}
        <form onSubmit={submit} noValidate className="mt-6 grid gap-4">
          <Field label="Email" error={fail('email')}>
            {(p) => <Input {...p} type="email" autoComplete="username" autoFocus {...form.register('email')} />}
          </Field>
          <Field label="Password" error={fail('password')}>
            {(p) => <Input {...p} type="password" autoComplete="current-password" {...form.register('password')} />}
          </Field>
          <FormFooter saving={saving} error={rootError} label="Sign in" />
        </form>
      </div>
    </main>
  )
}
