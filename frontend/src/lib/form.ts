import { zodResolver } from '@hookform/resolvers/zod'
import { type DefaultValues, type FieldValues, type Path, useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiError } from '@/api/client'
import { errorMessage, useAction } from './actions'

/** react-hook-form with a zod schema, saving through the API. Field errors from the server appear
 *  next to their fields, exactly like client-side ones. */
export function useApiForm<Values extends FieldValues, Output>(options: {
  schema: z.ZodType<Values, Values>
  defaults: DefaultValues<Values>
  save: (values: Values) => Promise<Output>
  success?: string
  onSaved?: (output: Output) => void
}) {
  const form = useForm<Values>({ resolver: zodResolver(options.schema), defaultValues: options.defaults })
  const action = useAction(options.save, { success: options.success, onSuccess: options.onSaved, silentErrors: true })
  const submit = form.handleSubmit(async (values) => {
    try {
      await action.mutateAsync(values as Values)
    } catch (error) {
      const details = error instanceof ApiError ? error.details : null
      const known = Object.entries(details ?? {}).filter(([name]) => name in form.getValues())
      for (const [name, messages] of known) form.setError(name as Path<Values>, { message: [messages].flat().join(' ') })
      if (!known.length) form.setError('root', { message: errorMessage(error) })
    }
  })
  const fail = (name: Path<Values>) => form.getFieldState(name, form.formState).error?.message
  return { form, submit, saving: action.isPending, fail, rootError: form.formState.errors.root?.message }
}

export const text = (max: number) => z.string().trim().max(max, `At most ${max} characters.`)
export const requiredText = (max: number) => text(max).min(1, 'This field is required.')
export const orNull = (value: string) => value || null
export const splitTags = (value: string) => [...new Set(value.split(',').map((t) => t.trim()).filter(Boolean))]
