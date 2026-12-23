import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FolderPlus, Pencil, Trash2, Upload, X } from 'lucide-react'
import { type DragEvent, useRef, useState } from 'react'
import { api, call, uploadFile } from '@/api/client'
import { Empty, Loaded, Meter, Page, Pager, Panel } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm } from '@/components/ui/dialog'
import { Checkbox, Input, Select } from '@/components/ui/form'
import { FileDialog, FileStatus, type Folder, FolderDialog, KINDS, type StoredFile, Thumbnail, useFolders } from '@/features/files'
import { errorMessage, useAction } from '@/lib/actions'
import { formatInstant } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { cn, fileSize, plural } from '@/lib/utils'

const PAGE_SIZE = 24
const ORDER = { '-created_at': 'Newest first', created_at: 'Oldest first', name: 'Name', '-size': 'Largest first' }
const ALL = ''
const NO_FOLDER = 'none'

type UploadItem = { id: number; name: string; share: number; error?: string; done?: boolean }

/** Uploads one file after the other and keeps the failed ones on screen. */
function useUploads(folder: string | null, limit: number | undefined) {
  const queries = useQueryClient()
  const [items, setItems] = useState<UploadItem[]>([])
  const line = useRef(Promise.resolve())
  const nextId = useRef(0)
  const change = (id: number, values: Partial<UploadItem>) => setItems((all) => all.map((item) => (item.id === id ? { ...item, ...values } : item)))
  const add = (files: Iterable<File>) => {
    for (const file of files) {
      const id = nextId.current++
      const tooLarge = limit !== undefined && file.size > limit
      setItems((all) => [...all, { id, name: file.name, share: 0, ...(tooLarge && { error: `Larger than the limit of ${fileSize(limit)}.` }) }])
      if (tooLarge) continue
      line.current = line.current.then(async () => {
        try {
          await uploadFile(file, folder, (share) => change(id, { share }))
          change(id, { share: 1, done: true })
          setTimeout(() => setItems((all) => all.filter((item) => item.id !== id)), 2500)
          await queries.invalidateQueries({ queryKey: ['files'] })
        } catch (error) {
          change(id, { error: errorMessage(error) })
        }
      })
    }
  }
  return { items, add, dismiss: (id: number) => setItems((all) => all.filter((item) => item.id !== id)) }
}

function Uploads({ items, dismiss }: { items: UploadItem[]; dismiss: (id: number) => void }) {
  if (!items.length) return null
  return (
    <Panel title="Uploads">
      <ul className="grid gap-3" aria-live="polite">
        {items.map((item) => (
          <li key={item.id} className="text-sm">
            <div className="mb-1 flex items-center justify-between gap-3">
              <span className="min-w-0 truncate">{item.name}</span>
              {item.error ? <Button variant="ghost" size="icon-sm" aria-label={`Dismiss ${item.name}`} onClick={() => dismiss(item.id)}><X /></Button>
                : <span className="text-muted-foreground tabular-nums">{item.done ? 'Saved' : item.share === 1 ? 'Storing' : `${Math.floor(item.share * 100)}%`}</span>}
            </div>
            {item.error ? <p className="text-destructive">{item.error}</p> : <Meter value={Math.round(item.share * 100)} label={`Upload of ${item.name}`} />}
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function FolderList({ folders, total, value, onChange }: { folders: Folder[]; total: number | undefined; value: string; onChange: (value: string) => void }) {
  const entries = [{ id: ALL, name: 'All files', count: total }, ...folders.map((f) => ({ id: f.id, name: f.name, count: f.file_count })), { id: NO_FOLDER, name: 'No folder', count: undefined }]
  return (
    <>
      <Select aria-label="Folder" className="lg:hidden" value={value} onChange={(e) => onChange(e.target.value)}>
        {entries.map((e) => <option key={e.id} value={e.id}>{e.name}{e.count !== undefined && ` (${e.count})`}</option>)}
      </Select>
      <nav aria-label="Folders" className="hidden rounded-xl border bg-panel p-2 lg:block">
        {entries.map((e) => (
          <button key={e.id} type="button" aria-current={value === e.id || undefined} onClick={() => onChange(e.id)}
            className={cn('flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-sm text-muted-foreground hover:bg-muted hover:text-foreground', value === e.id && 'bg-muted font-medium text-foreground')}>
            <span className="truncate">{e.name}</span><span className="tabular-nums">{e.count}</span>
          </button>
        ))}
      </nav>
    </>
  )
}

function Tile({ file, selected, onSelect, onOpen }: { file: StoredFile; selected: boolean; onSelect: () => void; onOpen: () => void }) {
  const { timezone } = useUser()
  return (
    <li className={cn('relative rounded-lg border', selected && 'border-accent ring-1 ring-accent')}>
      <button type="button" onClick={onOpen} className="block w-full overflow-hidden rounded-lg text-left hover:bg-muted/60">
        <Thumbnail file={file} className="aspect-[4/3] w-full" />
        <span className="block p-2.5 text-sm">
          <span className="block truncate font-medium" title={file.name}>{file.name}</span>
          <span className="flex min-h-5 flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
            <FileStatus file={file} />{file.size !== null && <span>{fileSize(file.size)}</span>}<span>{formatInstant(file.created_at, timezone)}</span>
          </span>
        </span>
      </button>
      <Checkbox checked={selected} onCheckedChange={onSelect} aria-label={`Select ${file.name}`} className="absolute top-2 left-2 shadow" />
    </li>
  )
}

export function FilesPage() {
  const [folder, setFolder] = useState(ALL)
  const [kind, setKind] = useState('')
  const [search, setSearch] = useState('')
  const [ordering, setOrdering] = useState('-created_at')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<string[]>([])
  const [openId, setOpenId] = useState<string>()
  const [editing, setEditing] = useState<Folder | 'new'>()
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  /** Any change of what is listed starts at the first page with nothing selected. */
  const list = (change: () => void) => { change(); setPage(1); setSelected([]) }

  const query = {
    page, page_size: PAGE_SIZE, ordering, ...(search && { search }), ...(kind && { kind: kind as StoredFile['kind'] }),
    ...(folder === NO_FOLDER ? { folder__isnull: true } : folder && { folder }),
  }
  const files = useQuery({
    queryKey: ['files', 'list', query], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/files/', { params: { query } })),
    // Files also arrive from Telegram while this page is open.
    refetchInterval: (q) => (q.state.data?.results.some((f) => f.status === 'pending' || f.status === 'saving') ? 2500 : 15_000),
  })
  if (files.error && page > 1) setPage(1) // the last file of the last page is gone
  const summary = useQuery({ queryKey: ['files', 'summary'], queryFn: () => call(api.GET('/api/v1/files/summary/')) })
  const folders = useFolders()
  const folderRows = folders.data?.results ?? []
  const current = folderRows.find((f) => f.id === folder)
  const opened = files.data?.results.find((f) => f.id === openId)

  const uploads = useUploads(current?.id ?? null, summary.data?.max_size)
  const move = useAction((target: string) => call(api.POST('/api/v1/files/bulk-move/', { body: { ids: selected, folder: target === NO_FOLDER ? null : target } })), { success: 'Files moved', onSuccess: () => setSelected([]) })
  const remove = useAction(() => call(api.POST('/api/v1/files/bulk-delete/', { body: { ids: selected } })), { success: 'Files deleted', onSuccess: () => list(() => {}) })
  const removeFolder = useAction((id: string) => call(api.DELETE('/api/v1/files/folders/{id}/', { params: { path: { id } } })), { success: 'Folder deleted', onSuccess: () => list(() => setFolder(ALL)) })

  const hasFiles = (event: DragEvent) => event.dataTransfer.types.includes('Files')
  const drop = (event: DragEvent) => { if (!hasFiles(event)) return; event.preventDefault(); setDragging(false); uploads.add(event.dataTransfer.files) }
  const filtered = Boolean(search || kind || folder)
  return (
    <div onDragOver={(e) => { if (hasFiles(e)) { e.preventDefault(); setDragging(true) } }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false) }} onDrop={drop}>
      <Page title="Files"
        description={summary.data && `${plural(summary.data.count, 'files')}, ${fileSize(summary.data.size)}. ${fileSize(summary.data.free)} free on the server.`}
        actions={<><Button variant="outline" onClick={() => setEditing('new')}><FolderPlus />Folder</Button><Button onClick={() => input.current?.click()}><Upload />Upload</Button></>}>
        <input ref={input} type="file" multiple hidden aria-label="Files to upload" onChange={(e) => { uploads.add(e.target.files ?? []); e.target.value = '' }} />
        <Uploads items={uploads.items} dismiss={uploads.dismiss} />
        <div className="grid items-start gap-4 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-6">
          <FolderList folders={folderRows} total={summary.data?.count} value={folder} onChange={(value) => list(() => setFolder(value))} />
          <Panel className={cn(dragging && 'outline-2 outline-dashed outline-accent')} title={dragging ? `Drop to upload${current ? ` to ${current.name}` : ''}` : current?.name}
            actions={current && (
              <>
                <Button size="sm" variant="ghost" onClick={() => setEditing(current)}><Pencil />Rename</Button>
                <Confirm title="Delete this folder?" description={`“${current.name}” is deleted. Its files stay and are then in no folder.`} confirmLabel="Delete folder" onConfirm={() => removeFolder.mutate(current.id)}
                  trigger={<Button size="sm" variant="ghost"><Trash2 />Delete folder</Button>} />
              </>
            )}>
            <div className="mb-4 grid gap-2 sm:grid-cols-[1fr_10rem_10rem]">
              <Input type="search" aria-label="Search files" placeholder="Search names and notes" value={search} onChange={(e) => list(() => setSearch(e.target.value))} />
              <Select aria-label="Type" value={kind} onChange={(e) => list(() => setKind(e.target.value))}><option value="">All types</option>{Object.entries(KINDS).map(([k, { label }]) => <option key={k} value={k}>{label}</option>)}</Select>
              <Select aria-label="Order" value={ordering} onChange={(e) => list(() => setOrdering(e.target.value))}>{Object.entries(ORDER).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</Select>
            </div>
            {selected.length > 0 && (
              <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-accent-soft p-2 pl-3 text-sm">
                <span className="mr-auto font-medium">{plural(selected.length, 'files')} selected</span>
                <Select aria-label="Move to" className="w-auto" value="" disabled={move.isPending} onChange={(e) => move.mutate(e.target.value)}>
                  <option value="" disabled>Move to…</option>{folderRows.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}<option value={NO_FOLDER}>No folder</option>
                </Select>
                <Confirm title={`Delete ${plural(selected.length, 'files')}?`} description="They are deleted from the server for good." confirmLabel="Delete" onConfirm={() => remove.mutate()}
                  trigger={<Button size="sm" variant="destructive" loading={remove.isPending}><Trash2 />Delete</Button>} />
                <Button size="sm" variant="ghost" onClick={() => setSelected([])}>Clear</Button>
              </div>
            )}
            <Loaded query={files} skeleton="h-64">
              {(data) => data.count === 0 ? (
                filtered ? <Empty title="No files here">Change the search, the type or the folder.</Empty>
                  : <Empty title="No files yet" action={<Button onClick={() => input.current?.click()}><Upload />Upload files</Button>}>Drop files here, or send /save to the Telegram bot and then any photo, video or document.</Empty>
              ) : (
                <>
                  <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
                    {data.results.map((f) => <Tile key={f.id} file={f} selected={selected.includes(f.id)} onOpen={() => setOpenId(f.id)}
                      onSelect={() => setSelected((all) => (all.includes(f.id) ? all.filter((id) => id !== f.id) : [...all, f.id]))} />)}
                  </ul>
                  <Pager page={page} count={data.count} pageSize={PAGE_SIZE} onChange={(next) => { setPage(next); setSelected([]) }} />
                </>
              )}
            </Loaded>
          </Panel>
        </div>
      </Page>
      {opened && <FileDialog key={opened.id} file={opened} folders={folderRows} onClose={() => setOpenId(undefined)} />}
      {editing && <FolderDialog folder={editing === 'new' ? null : editing} onClose={() => setEditing(undefined)} onSaved={(saved) => list(() => setFolder(saved.id))} />}
    </div>
  )
}
