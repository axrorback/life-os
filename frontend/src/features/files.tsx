import { useQuery } from '@tanstack/react-query'
import { Download, FileText, Film, Image, Music, RotateCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Textarea } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { formatInstant } from '@/lib/dates'
import { orNull, requiredText, text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { cn, fileSize } from '@/lib/utils'

export type StoredFile = Schema<'File'>
export type Folder = Schema<'Folder'>

export const KINDS: Record<StoredFile['kind'], { label: string; icon: typeof Image }> = {
  photo: { label: 'Photos', icon: Image }, video: { label: 'Videos', icon: Film }, audio: { label: 'Audio', icon: Music }, document: { label: 'Documents', icon: FileText },
}
const STATUS: Record<StoredFile['status'], [string, Tone] | null> = {
  pending: ['Waiting', 'neutral'], saving: ['Saving', 'info'], failed: ['Not saved', 'bad'], ready: null,
}

export const useFolders = () => useQuery({
  queryKey: ['files', 'folders'], queryFn: () => call(api.GET('/api/v1/files/folders/', { params: { query: { page_size: 200 } } })),
})

export function FileStatus({ file }: { file: StoredFile }) {
  const status = STATUS[file.status]
  return status && <Badge tone={status[1]}>{status[0]}</Badge>
}

export function Thumbnail({ file, className }: { file: StoredFile; className?: string }) {
  const [broken, setBroken] = useState(false)
  const Icon = KINDS[file.kind].icon
  return (
    <span className={cn('grid place-items-center overflow-hidden bg-muted text-muted-foreground', className)}>
      {file.thumbnail_url && !broken
        ? <img src={file.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" onError={() => setBroken(true)} />
        : <Icon aria-hidden className="size-8" strokeWidth={1.5} />}
    </span>
  )
}

function Preview({ file }: { file: StoredFile }) {
  if (file.can_preview && file.url) {
    if (file.kind === 'photo') return <img src={file.url} alt={file.name} className="mx-auto max-h-[55dvh] rounded-lg object-contain" />
    if (file.kind === 'video') return <video src={file.url} poster={file.thumbnail_url ?? undefined} controls playsInline preload="metadata" className="mx-auto max-h-[55dvh] w-full rounded-lg bg-black" />
    if (file.kind === 'audio') return <audio src={file.url} controls preload="metadata" className="w-full" />
  }
  return <Thumbnail file={file} className="h-40 rounded-lg" />
}

const schema = z.object({ name: requiredText(255), folder: z.string(), note: text(4096) })

export function FileDialog({ file, folders, onClose }: { file: StoredFile; folders: Folder[]; onClose: () => void }) {
  const { timezone } = useUser()
  const path = { path: { id: file.id } }
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema, defaults: { name: file.name, folder: file.folder ?? '', note: file.note },
    save: ({ folder, ...body }) => call(api.PATCH('/api/v1/files/{id}/', { params: path, body: { ...body, folder: orNull(folder) } })),
    success: 'File updated', onSaved: onClose,
  })
  const remove = useAction(() => call(api.DELETE('/api/v1/files/{id}/', { params: path })), { success: 'File deleted', onSuccess: onClose })
  const retry = useAction(() => call(api.POST('/api/v1/files/{id}/retry/', { params: path, body: {} })))
  const facts = [file.content_type, file.size !== null && fileSize(file.size), `${file.source === 'telegram' ? 'from Telegram' : 'uploaded'} ${formatInstant(file.created_at, timezone)}`]
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={file.name} description={facts.filter(Boolean).join(', ')} className="max-w-2xl [&_h2]:break-all">
      <div className="grid gap-4">
        <Preview file={file} />
        {file.status !== 'ready' && <p className="flex flex-wrap items-center gap-2 text-sm"><FileStatus file={file} />{file.error}</p>}
        <div className="flex flex-wrap gap-2">
          {file.url && <Button asChild size="sm" variant="outline"><a href={`${file.url}?download=true`}><Download />Download</a></Button>}
          {file.url && file.content_type === 'application/pdf' && <Button asChild size="sm" variant="outline"><a href={file.url} target="_blank" rel="noreferrer">Open the PDF</a></Button>}
          {file.status === 'failed' && <Button size="sm" variant="outline" loading={retry.isPending} onClick={() => retry.mutate()}>{!retry.isPending && <RotateCw />}Try again</Button>}
          <Confirm title="Delete this file?" description={`“${file.name}” is deleted from the server for good.`} confirmLabel="Delete file" onConfirm={() => remove.mutate()}
            trigger={<Button size="sm" variant="destructive" className="ml-auto" loading={remove.isPending}><Trash2 />Delete</Button>} />
        </div>
        <form onSubmit={submit} noValidate className="grid gap-4 border-t pt-4 sm:grid-cols-2">
          <Field label="Name" error={fail('name')}>{(p) => <Input {...p} {...form.register('name')} />}</Field>
          <Field label="Folder">{(p) => <Select {...p} {...form.register('folder')}><option value="">No folder</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select>}</Field>
          <Field label="Note" error={fail('note')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('note')} />}</Field>
          <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={onClose} /></div>
        </form>
      </div>
    </Dialog>
  )
}

const folderSchema = z.object({ name: requiredText(80) })

export function FolderDialog({ folder, onClose, onSaved }: { folder: Folder | null; onClose: () => void; onSaved: (folder: Folder) => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: folderSchema, defaults: { name: folder?.name ?? '' },
    save: (body) => folder ? call(api.PATCH('/api/v1/files/folders/{id}/', { params: { path: { id: folder.id } }, body })) : call(api.POST('/api/v1/files/folders/', { body })),
    onSaved: (saved) => { onSaved(saved); onClose() },
  })
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={folder ? 'Rename folder' : 'New folder'}>
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field label="Name" error={fail('name')}>{(p) => <Input {...p} autoFocus {...form.register('name')} />}</Field>
        <FormFooter saving={saving} error={rootError} onCancel={onClose} />
      </form>
    </Dialog>
  )
}
