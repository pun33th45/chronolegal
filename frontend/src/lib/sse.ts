// Incremental parser for the chat stream's server-sent events
// ("data: {json}\n\n"). Network reads can end anywhere — mid-event or
// mid-character — so text is decoded in streaming mode and only complete
// events (terminated by a blank line) are returned; the rest waits for the
// next read. Without this, an event split across two reads (the large
// citation event, or the final "done" event carrying the conversation id)
// failed JSON.parse and was silently dropped.

export interface SseParser {
  /** Feed one network read; returns the data payloads of the events it completed. */
  push(chunk: Uint8Array): string[]
  /** End of stream: returns any final event that had no trailing blank line. */
  end(): string[]
}

export function createSseParser(): SseParser {
  const decoder = new TextDecoder()
  let buffer = ''

  const payloadOf = (event: string): string | null => {
    const data = event
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(line.startsWith('data: ') ? 6 : 5))
    return data.length ? data.join('\n') : null
  }

  const drain = (final: boolean): string[] => {
    const parts = buffer.split(/\r?\n\r?\n/)
    buffer = final ? '' : parts.pop() ?? ''
    return parts.map(payloadOf).filter((p): p is string => p !== null)
  }

  return {
    push(chunk) {
      buffer += decoder.decode(chunk, { stream: true })
      return drain(false)
    },
    end() {
      buffer += decoder.decode()
      return drain(true)
    },
  }
}
