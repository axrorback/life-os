import { Button } from './ui/button'

export function FormFooter({ saving, error, label = 'Save', onCancel }: { saving: boolean; error?: string; label?: string; onCancel?: () => void }) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
      {error && <p role="alert" className="mr-auto text-sm text-destructive">{error}</p>}
      {onCancel && <Button variant="outline" onClick={onCancel}>Cancel</Button>}
      <Button type="submit" loading={saving}>{label}</Button>
    </div>
  )
}
