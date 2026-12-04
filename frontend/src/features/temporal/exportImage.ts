/**
 * Export the on-screen SVG as a standalone file. Colours in the page come from
 * CSS variables and Tailwind classes, which a standalone SVG cannot resolve,
 * so the computed paint of every element is copied inline first.
 */
const PAINT = ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-opacity', 'fill-opacity', 'opacity', 'font-size', 'font-weight', 'font-family', 'text-anchor', 'dominant-baseline'] as const

export function serializeSvg(svg: SVGSVGElement): string {
  const clone = svg.cloneNode(true) as SVGSVGElement
  const src = svg.querySelectorAll('*')
  const dst = clone.querySelectorAll('*')
  src.forEach((el, i) => {
    const cs = getComputedStyle(el)
    const out = dst[i] as SVGElement
    for (const p of PAINT) {
      const v = cs.getPropertyValue(p)
      if (v) out.style.setProperty(p, v)
    }
    out.removeAttribute('class')
  })
  const bg = getComputedStyle(svg.closest('[data-export-bg]') ?? document.body).backgroundColor
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  clone.style.background = bg
  clone.removeAttribute('class')
  return new XMLSerializer().serializeToString(clone)
}

export function download(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function exportSvg(svg: SVGSVGElement, name: string) {
  download(`${name}.svg`, new Blob([serializeSvg(svg)], { type: 'image/svg+xml' }))
}

export async function exportPng(svg: SVGSVGElement, name: string, scale = 2) {
  const { width, height } = svg.getBoundingClientRect()
  const url = URL.createObjectURL(new Blob([serializeSvg(svg)], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    await new Promise<void>((res, rej) => {
      img.onload = () => res()
      img.onerror = () => rej(new Error('Could not render the image'))
      img.src = url
    })
    const canvas = document.createElement('canvas')
    canvas.width = Math.ceil(width * scale)
    canvas.height = Math.ceil(height * scale)
    const ctx = canvas.getContext('2d')!
    ctx.scale(scale, scale)
    ctx.drawImage(img, 0, 0, width, height)
    const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, 'image/png'))
    if (!blob) throw new Error('Could not create the PNG')
    download(`${name}.png`, blob)
  } finally {
    URL.revokeObjectURL(url)
  }
}

export function exportJson(data: unknown, name: string) {
  download(`${name}.json`, new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
}

/** File-name-safe slug from a case name. */
export function fileSlug(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'case'
}
