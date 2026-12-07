import type { Element, ElementContent, Root, RootContent, Text } from 'hast'

/**
 * Rehype plugin for answer markdown (see answerModel.ts):
 *  - claim markers  \uE000<id>\uE001 … \uE002  -> every text piece in between is
 *    wrapped in <span data-claim="id">, even across bold/links/table cells;
 *    the end marker becomes <span data-claim-end="id"> (the status icon).
 *  - citation markers "[3]" / "[2, 5]" -> <span data-cite="2,5">.
 * Works on the parsed tree, so markdown structure (tables, lists) is never
 * affected by the markers.
 */
/** Elements whose children must be elements only (no text spans). */
const STRUCTURAL = new Set(['table', 'thead', 'tbody', 'tfoot', 'tr', 'ul', 'ol'])

const TOKEN = /\uE000(\d+)\uE001|\uE002|\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]/g

export function rehypeAnswer() {
  return (tree: Root) => {
    let active: number | null = null

    const transformText = (node: Text, inCode: boolean): ElementContent[] => {
      const out: ElementContent[] = []
      const value = node.value
      let last = 0
      const pushText = (t: string) => {
        if (!t) return
        if (active === null) out.push({ type: 'text', value: t })
        else out.push({ type: 'element', tagName: 'span', properties: { dataClaim: String(active) }, children: [{ type: 'text', value: t }] })
      }
      TOKEN.lastIndex = 0
      let m: RegExpExecArray | null
      while ((m = TOKEN.exec(value))) {
        pushText(value.slice(last, m.index))
        last = m.index + m[0].length
        if (m[1] !== undefined) {
          active = Number(m[1])
        } else if (m[0] === '\uE002') {
          if (active !== null) {
            out.push({ type: 'element', tagName: 'span', properties: { dataClaimEnd: String(active) }, children: [] })
          }
          active = null
        } else if (inCode) {
          pushText(m[0])
        } else {
          const props: Record<string, string> = { dataCite: m[2].replace(/\s+/g, '') }
          if (active !== null) props.dataInClaim = String(active)
          out.push({ type: 'element', tagName: 'span', properties: props, children: [{ type: 'text', value: m[0] }] })
        }
      }
      pushText(value.slice(last))
      return out
    }

    // Text directly inside table/list structure is only whitespace (plus,
    // possibly, claim markers): keep it as plain whitespace — a <span> is not
    // allowed there — but still let its markers open/close claims.
    const MARKERS = /\uE000(\d+)\uE001|\uE002/g
    const walk = (parent: Root | Element, inCode: boolean) => {
      const next: (RootContent | ElementContent)[] = []
      for (const child of parent.children) {
        if (child.type === 'text') {
          const structural = parent.type === 'element' && STRUCTURAL.has(parent.tagName)
          if (structural && !/\S/.test(child.value.replace(MARKERS, ''))) {
            for (const m of child.value.matchAll(MARKERS)) active = m[1] !== undefined ? Number(m[1]) : null
            const ws = child.value.replace(MARKERS, '')
            if (ws) next.push({ type: 'text', value: ws })
            continue
          }
          next.push(...transformText(child, inCode))
        } else {
          if (child.type === 'element') walk(child, inCode || child.tagName === 'code' || child.tagName === 'pre')
          next.push(child)
        }
      }
      parent.children = next as typeof parent.children
    }
    walk(tree, false)
  }
}
