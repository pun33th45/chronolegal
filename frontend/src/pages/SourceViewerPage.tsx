import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, FileText, Loader2 } from 'lucide-react'
import { GlobalWorkerOptions, TextLayer, getDocument, type PDFDocumentProxy } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import 'pdfjs-dist/web/pdf_viewer.css'
import { casesApi } from '@/services/api'
import { displayCaseName } from '@/lib/caseMeta'

GlobalWorkerOptions.workerSrc = workerUrl

/** Letters and digits only, lower-cased: PDF text layers differ in spacing,
 * line breaks and punctuation, so passages are matched on this form. */
const KEEP = /[a-z0-9]/i
function normalize(s: string): string {
  let out = ''
  for (const ch of s) if (KEEP.test(ch)) out += ch.toLowerCase()
  return out
}

async function pageNorm(doc: PDFDocumentProxy, n: number): Promise<string> {
  const content = await (await doc.getPage(n)).getTextContent()
  return normalize(content.items.map((it) => ('str' in it ? it.str : '')).join(' '))
}

/** Pages [first, last] holding the passage. The stored page is tried first;
 * if the PDF's own text says otherwise, the text wins. */
async function locatePassage(doc: PDFDocumentProxy, passage: string, hint: number | null): Promise<[number, number] | null> {
  const target = normalize(passage)
  if (!target) return null
  const probe = target.slice(0, 80)
  const order: number[] = []
  if (hint) for (const p of [hint, hint - 1, hint + 1]) if (p >= 1 && p <= doc.numPages) order.push(p)
  for (let p = 1; p <= doc.numPages; p++) if (!order.includes(p)) order.push(p)
  for (const p of order) {
    let text = await pageNorm(doc, p)
    if (!text.includes(probe)) continue
    let last = p
    // Long passages can run onto the following page(s).
    while (!text.includes(target) && last < doc.numPages && last < p + 2) {
      last += 1
      text += await pageNorm(doc, last)
    }
    return [p, last]
  }
  return null
}

type RenderedPage = { page: number; divs: HTMLElement[]; strs: string[] }

function PdfPage({
  doc,
  pageNumber,
  width,
  onRendered,
}: {
  doc: PDFDocumentProxy
  pageNumber: number
  width: number
  onRendered: (r: RenderedPage) => void
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const textRef = useRef<HTMLDivElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    let textLayer: TextLayer | null = null
    ;(async () => {
      const page = await doc.getPage(pageNumber)
      const base = page.getViewport({ scale: 1 })
      const scale = width / base.width
      const viewport = page.getViewport({ scale })
      const canvas = canvasRef.current
      const wrap = wrapRef.current
      const textDiv = textRef.current
      if (!canvas || !wrap || !textDiv || cancelled) return
      const dpr = window.devicePixelRatio || 1
      canvas.width = Math.floor(viewport.width * dpr)
      canvas.height = Math.floor(viewport.height * dpr)
      canvas.style.width = `${viewport.width}px`
      canvas.style.height = `${viewport.height}px`
      wrap.style.width = `${viewport.width}px`
      wrap.style.height = `${viewport.height}px`
      wrap.style.setProperty('--scale-factor', String(scale))
      wrap.style.setProperty('--total-scale-factor', String(scale))
      await page.render({
        canvasContext: canvas.getContext('2d')!,
        viewport,
        transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined,
      }).promise
      if (cancelled) return
      textDiv.replaceChildren()
      textLayer = new TextLayer({ textContentSource: await page.getTextContent(), container: textDiv, viewport })
      await textLayer.render()
      if (!cancelled) onRendered({ page: pageNumber, divs: textLayer.textDivs, strs: textLayer.textContentItemsStr })
    })()
    return () => {
      cancelled = true
      textLayer?.cancel()
    }
    // onRendered is stable for a given passage; re-render only on page/size change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc, pageNumber, width])

  return (
    <div className="relative mx-auto bg-white shadow-sm border border-border" ref={wrapRef}>
      <canvas ref={canvasRef} className="block" />
      <div ref={textRef} className="textLayer" />
      <span className="absolute -top-6 left-0 text-[11px] text-muted-foreground">Page {pageNumber}</span>
    </div>
  )
}

export default function SourceViewerPage() {
  const { caseId = '' } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const passageIndex = Number(params.get('passage') ?? '')
  const caseName = displayCaseName(params.get('name') ?? '') || 'Source judgment'

  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null)
  const [blobUrl, setBlobUrl] = useState<string | null>(null)
  const [range, setRange] = useState<[number, number] | null>(null)
  const [shown, setShown] = useState<[number, number] | null>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'not-found' | 'error'>('loading')
  const [width, setWidth] = useState(780)
  const [passageText, setPassageText] = useState('')
  const containerRef = useRef<HTMLDivElement>(null)
  const rendered = useRef<Map<number, RenderedPage>>(new Map())
  const fallback = `/cases/${caseId}${Number.isInteger(passageIndex) ? `?passage=${passageIndex}` : ''}`

  useEffect(() => {
    const el = containerRef.current
    if (el) setWidth(Math.min(900, Math.max(280, el.clientWidth - 8)))
  }, [status])

  useEffect(() => {
    let cancelled = false
    let url: string | null = null
    ;(async () => {
      try {
        const [file, passage] = await Promise.all([
          casesApi.getFile(caseId),
          Number.isInteger(passageIndex) ? casesApi.getPassage(caseId, passageIndex) : Promise.resolve(null),
        ])
        if (cancelled) return
        if (!file || file.type !== 'application/pdf') {
          navigate(fallback, { replace: true }) // DOCX/TXT: the in-app viewer shows the passage
          return
        }
        url = URL.createObjectURL(file)
        setBlobUrl(url)
        const pdf = await getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise
        if (cancelled) return
        setDoc(pdf)
        setPassageText(passage?.content ?? '')
        const found = passage ? await locatePassage(pdf, passage.content, passage.page_number) : null
        if (cancelled) return
        const start = found ?? [passage?.page_number ?? 1, passage?.page_number ?? 1]
        setRange(found)
        setShown(start as [number, number])
        setStatus('ready')
      } catch (err: unknown) {
        if (cancelled) return
        const code = (err as { response?: { status?: number } })?.response?.status
        if (code === 404) navigate(fallback, { replace: true }) // no stored original (older upload / seeded case)
        else setStatus('error')
      }
    })()
    return () => {
      cancelled = true
      if (url) URL.revokeObjectURL(url)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId, passageIndex])

  const pages = useMemo(() => {
    if (!shown) return []
    const out: number[] = []
    for (let p = shown[0]; p <= shown[1]; p++) out.push(p)
    return out
  }, [shown])

  function onRendered(r: RenderedPage) {
    rendered.current.set(r.page, r)
    if (!range || !pages.every((p) => rendered.current.has(p))) return
    // Map the normalised text of the shown pages back to their text spans.
    let norm = ''
    const owner: HTMLElement[] = []
    for (const p of pages) {
      const { divs, strs } = rendered.current.get(p)!
      strs.forEach((s, i) => {
        for (const ch of s) {
          if (KEEP.test(ch)) {
            norm += ch.toLowerCase()
            owner.push(divs[i])
          }
        }
      })
    }
    const target = normalize(passageText)
    let at = norm.indexOf(target)
    let len = target.length
    for (const n of [200, 100, 50]) {
      if (at >= 0) break
      at = norm.indexOf(target.slice(0, n))
      len = n
    }
    if (at < 0) return
    const marked = new Set(owner.slice(at, at + len))
    document.querySelectorAll('.cl-source-hl').forEach((el) => el.classList.remove('cl-source-hl'))
    marked.forEach((el) => el.classList.add('cl-source-hl'))
    const first = owner[at]
    first?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  function go(delta: number) {
    if (!doc || !shown) return
    const p = Math.min(doc.numPages, Math.max(1, shown[0] + delta))
    rendered.current.clear()
    setShown(range && p >= range[0] && p <= range[1] ? range : [p, p])
  }

  const onPassage = !!(range && shown && shown[0] === range[0])

  return (
    <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-4">
      <style>{`.textLayer .cl-source-hl { background: rgba(200,169,81,0.42); border-radius: 2px; box-shadow: 0 0 0 1px rgba(200,169,81,0.55); }`}</style>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <button
            type="button"
            onClick={() => (window.history.length > 1 ? navigate(-1) : navigate('/chat'))}
            className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Back to research
          </button>
          <h1 className="mt-1 font-serif text-xl sm:text-2xl font-semibold text-foreground break-words">{caseName}</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Original uploaded judgment
            {range && <> · cited passage on page {range[0] === range[1] ? range[0] : `${range[0]}–${range[1]}`}</>}
            {Number.isInteger(passageIndex) && <> · Passage {passageIndex + 1}</>}
          </p>
        </div>
        {status === 'ready' && doc && (
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => go(-1)} disabled={!shown || shown[0] <= 1} aria-label="Previous page"
              className="h-9 w-9 inline-flex items-center justify-center rounded-md border border-border disabled:opacity-40 hover:bg-muted">
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="text-xs tabular-nums text-muted-foreground min-w-[84px] text-center">
              Page {shown?.[0]}{shown && shown[1] !== shown[0] ? `–${shown[1]}` : ''} of {doc.numPages}
            </span>
            <button type="button" onClick={() => go(+1)} disabled={!shown || shown[1] >= doc.numPages} aria-label="Next page"
              className="h-9 w-9 inline-flex items-center justify-center rounded-md border border-border disabled:opacity-40 hover:bg-muted">
              <ChevronRight className="w-4 h-4" />
            </button>
            {blobUrl && (
              <a href={`${blobUrl}#page=${range?.[0] ?? 1}`} target="_blank" rel="noreferrer"
                className="h-9 inline-flex items-center gap-1.5 rounded-md border border-border px-3 text-xs font-medium hover:bg-muted">
                <ExternalLink className="w-3.5 h-3.5" /> Open original PDF
              </a>
            )}
          </div>
        )}
      </div>

      {status === 'ready' && range && !onPassage && (
        <button type="button" onClick={() => { rendered.current.clear(); setShown(range) }}
          className="text-xs font-medium text-interactive-ink hover:underline">
          Jump back to the cited passage (page {range[0]})
        </button>
      )}
      {status === 'ready' && !range && (
        <p className="text-sm text-muted-foreground">
          The passage could not be located in this PDF&apos;s text layer, so it isn&apos;t highlighted.
          {' '}<Link to={fallback} className="text-interactive-ink hover:underline">View it in the judgment text</Link>
        </p>
      )}

      <div ref={containerRef} className="rounded-xl border border-border bg-muted/40 p-3 sm:p-6 overflow-x-auto">
        {status === 'loading' && (
          <div className="flex items-center justify-center gap-2 py-24 text-sm text-muted-foreground">
            <Loader2 className="w-4 h-4 animate-spin" /> Opening the original judgment…
          </div>
        )}
        {status === 'error' && (
          <div className="flex flex-col items-center gap-2 py-20 text-sm text-muted-foreground">
            <FileText className="w-5 h-5" /> The original file couldn&apos;t be opened.
            <Link to={fallback} className="text-interactive-ink hover:underline">View the passage in the judgment text</Link>
          </div>
        )}
        {status === 'ready' && doc && (
          <div className="space-y-10 pt-6">
            {pages.map((p) => (
              <PdfPage key={`${p}-${width}`} doc={doc} pageNumber={p} width={width} onRendered={onRendered} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
