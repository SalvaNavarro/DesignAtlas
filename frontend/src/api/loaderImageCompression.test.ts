import { expect, it } from 'vitest'
import { compressImageFile } from './loaderImageCompression'

it.each([['animation.bin', 'image/gif'], ['animation.GIF', 'application/octet-stream']])(
  'preserves large GIF uploads identified by name or MIME type: %s', async (name, type) => {
    const file = new File([new Uint8Array(2 * 1024 * 1024)], name, { type })
    const result = await compressImageFile(file)
    expect(result.status).toBe('skipped')
    expect(result.file).toBe(file)
  },
)
