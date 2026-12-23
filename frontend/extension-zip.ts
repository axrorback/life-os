import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { crc32 } from 'node:zlib'
import type { Plugin } from 'vite'

const SOURCE = fileURLToPath(new URL('./extension', import.meta.url))
const NAME = 'mylifeos-extension.zip'

/** An uncompressed ZIP archive: a few small files do not justify a dependency. */
function zip(files: { name: string; data: Buffer }[]): Buffer {
  const parts: Buffer[] = []
  const directory: Buffer[] = []
  let offset = 0
  for (const { name, data } of files) {
    const path = Buffer.from(name)
    const common = Buffer.alloc(26) // from "version needed" to "extra length"
    common.writeUInt16LE(20, 0)
    common.writeUInt16LE(0x21, 8) // 1 January 1980, so that equal files give equal archives
    common.writeUInt32LE(crc32(data), 10)
    common.writeUInt32LE(data.length, 14)
    common.writeUInt32LE(data.length, 18)
    common.writeUInt16LE(path.length, 22)
    const position = Buffer.alloc(14)
    position.writeUInt32LE(offset, 10)
    parts.push(Buffer.from('PK\x03\x04'), common, path, data)
    directory.push(Buffer.from('PK\x01\x02\x14\x00'), common, position, path)
    offset += 30 + path.length + data.length
  }
  const index = Buffer.concat(directory)
  const end = Buffer.alloc(18)
  end.writeUInt16LE(files.length, 4)
  end.writeUInt16LE(files.length, 6)
  end.writeUInt32LE(index.length, 8)
  end.writeUInt32LE(offset, 12)
  return Buffer.concat([...parts, index, Buffer.from('PK\x05\x06'), end])
}

const build = () => zip(readdirSync(SOURCE).sort().map((name) => ({ name: `mylifeos-extension/${name}`, data: readFileSync(join(SOURCE, name)) })))

/** Offers the browser extension for download at /mylifeos-extension.zip, always as new as the site. */
export const extensionZip = (): Plugin => ({
  name: 'extension-zip',
  generateBundle() {
    this.emitFile({ type: 'asset', fileName: NAME, source: build() })
  },
  configureServer(server) {
    server.middlewares.use(`/${NAME}`, (_request, response) => {
      response.setHeader('Content-Type', 'application/zip')
      response.end(build())
    })
  },
})
