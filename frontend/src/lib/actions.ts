import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ApiError } from '@/api/client'

export const errorMessage = (error: unknown) =>
  error instanceof ApiError ? error.message : 'Something went wrong. Please try again.'

/** A write to the API. Reports errors, and refreshes what is on screen afterwards: the domains feed
 *  each other (a finished task changes the plan, the timeline and the charts). */
export function useAction<Input = void, Output = unknown>(
  run: (input: Input) => Promise<Output>,
  options: { success?: string; onSuccess?: (output: Output, input: Input) => void; silentErrors?: boolean } = {},
) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (output, input) => {
      if (options.success) toast.success(options.success)
      options.onSuccess?.(output, input)
      return queries.invalidateQueries()
    },
    onError: (error) => {
      if (!options.silentErrors) toast.error(errorMessage(error))
    },
  })
}
