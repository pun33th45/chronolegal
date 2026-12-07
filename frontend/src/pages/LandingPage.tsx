import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  ArrowRight, BarChart3, CalendarClock, FileSearch, GitCompareArrows, Library, MessageSquareText, Quote, ShieldCheck, UploadCloud,
} from 'lucide-react'
import { ThemeToggle } from '@/components/ui/ThemeToggle'

const STEPS = [
  {
    icon: UploadCloud,
    title: 'Add or browse judgments',
    desc: 'Supreme Court judgments are split into passages and indexed. Upload your own PDFs alongside the library.',
  },
  {
    icon: FileSearch,
    title: 'Ask in plain English',
    desc: 'The most relevant passages are retrieved and re-ranked; the answer is written only from them, with numbered citations.',
  },
  {
    icon: ShieldCheck,
    title: 'Every claim is checked',
    desc: 'Each statement is compared with the passage it cites. Unsupported statements are removed and listed with the reason.',
  },
  {
    icon: CalendarClock,
    title: 'Follow the timeline',
    desc: 'Events and dates are read from the judgment by rules and placed on a timeline, each linked to its sentence.',
  },
]

const DIFFERENTIATORS = [
  {
    eyebrow: 'Temporal reasoning',
    title: 'Questions about time, answered from the dates in the text',
    desc: 'How long was he detained after the acquittal? What happened between the petition and the order? Events sit on a proportional timeline, long gaps are measured, and anything without a stated date is shown separately instead of guessed.',
    image: '/landing/timeline.jpg',
    alt: 'Timeline of events in Rudul Sah v. State of Bihar, from the receipt in Hazaribagh Central Jail in 1967 to the judgment in 1983, with a 14-year gap marked',
    points: ['Proportional or compact time axis with zoom', 'Gaps measured from stated dates', 'Undated events listed, never placed by guesswork'],
  },
  {
    eyebrow: 'Traceable',
    title: 'What the judgment says, kept apart from what was inferred',
    desc: 'Open any event to read the exact sentence it comes from, highlighted in its passage, next to what ChronoLegal computed from it. One click opens the judgment at that passage.',
    image: '/landing/event-drawer.jpg',
    alt: 'Event details for the acquittal on 3 June 1968: the quoted sentence from the judgment, followed by the inferred event type, date and order',
    points: ['Quoted source sentence for every event', 'Order stated in the text vs computed from dates', '“Ask about this event” opens Research Chat'],
  },
  {
    eyebrow: 'Relations',
    title: 'See how events connect',
    desc: 'A relation graph lays the events out from earliest to latest. Order stated by the judgment’s own words (“thereafter”, “on that date”) is drawn differently from order computed from dates.',
    image: '/landing/graph.jpg',
    alt: 'Relation graph of events in the Rudul Sah judgment, connected from earliest to latest',
    points: ['Stated and computed order styled differently', 'Hover to focus one event’s relations', 'Export as PNG, SVG or JSON'],
  },
]

const FEATURES = [
  { icon: MessageSquareText, title: 'Research chat', desc: 'Ask across the library or within one judgment; answers stream with live citations.' },
  { icon: Quote, title: 'Evidence panel', desc: 'Click a citation to read the full passage with the supporting sentence highlighted.' },
  { icon: Library, title: 'Library and search', desc: 'Browse by court, date and act, or search by meaning rather than keywords.' },
  { icon: GitCompareArrows, title: 'Compare cases', desc: 'Put two judgments side by side on the same question.' },
  { icon: BarChart3, title: 'Analytics', desc: 'Courts, acts and decision patterns across the corpus.' },
  { icon: UploadCloud, title: 'Your documents', desc: 'Uploaded judgments get the same indexing, chat and timeline.' },
]

export default function LandingPage() {
  return (
    <div className="min-h-screen overflow-x-hidden bg-background">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-modal focus:rounded-lg focus:bg-card focus:px-3 focus:py-2 focus:shadow-lg">
        Skip to content
      </a>
      {/* Navbar */}
      <nav aria-label="Main" className="fixed inset-x-0 top-0 z-overlay border-b border-border/60 bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <img src="/chronolegal-logo.png" alt="ChronoLegal" className="h-8 w-auto object-contain dark:hidden sm:h-10" />
          <img src="/chronolegal-logo-light.png" alt="ChronoLegal" className="hidden h-8 w-auto object-contain dark:block sm:h-10" />
          <div className="flex items-center gap-2 sm:gap-4">
            <ThemeToggle />
            <Link to="/login" className="rounded-md px-2 py-1 text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              Sign in
            </Link>
            <Link
              to="/register"
              className="rounded-lg border border-input/60 bg-card px-4 py-2 text-sm font-medium text-foreground shadow-sm transition-colors hover:border-input hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              Get started
            </Link>
          </div>
        </div>
      </nav>

      <main id="main">
        {/* Hero */}
        <section className="hero-band relative overflow-hidden border-b border-border px-4 pb-16 pt-28 sm:px-6 sm:pt-32">
          <div className="relative mx-auto max-w-4xl text-center">
            <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }}>
              <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground shadow-sm">
                <ShieldCheck className="h-3.5 w-3.5 text-interactive-ink" aria-hidden="true" /> Research on Indian Supreme Court judgments
              </p>
              <h1 className="mb-6 font-serif text-4xl font-bold leading-[1.1] text-foreground sm:text-5xl md:text-6xl">
                Answers you can check, <span className="gold-text">down to the sentence</span>
              </h1>
              <p className="mx-auto mb-9 max-w-2xl text-lg text-muted-foreground sm:text-xl">
                Ask a question in plain English. Every claim in the answer is checked against the judgment and linked to the
                passage it rests on, and every event is placed on a timeline you can verify.
              </p>
              <div className="flex flex-col items-center justify-center gap-3 sm:flex-row">
                <Link
                  to="/register"
                  className="flex items-center gap-2 rounded-xl bg-primary px-6 py-3 font-semibold text-primary-foreground shadow-md transition-[background-color,transform] hover:bg-primary/90 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                >
                  Start researching <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <a
                  href="#how"
                  className="rounded-xl border border-input/60 bg-card px-6 py-3 font-medium text-foreground shadow-sm transition-colors hover:border-input hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  See how it works
                </a>
              </div>
            </motion.div>
          </div>
          <motion.figure
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.15 }}
            className="relative mx-auto mt-14 max-w-5xl"
          >
            <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-lg">
              <img
                src="/landing/chat.jpg"
                alt="Research chat scoped to Rudul Sah v. State of Bihar: the question how long he was kept in prison after his acquittal, answered as 14 years, 4 months and 13 days, with 4 of 5 claims supported by cited passages and the unsupported claim removed"
                className="block w-full"
                width={1180}
                height={885}
              />
            </div>
            <figcaption className="mt-3 text-center text-xs text-muted-foreground">
              A real answer about <i>Rudul Sah v. State of Bihar</i> (1983): each claim checked against the judgment, the unsupported one removed.
            </figcaption>
          </motion.figure>
        </section>

        {/* How it works */}
        <section id="how" aria-labelledby="how-h" className="scroll-mt-20 border-b border-border bg-surface-sunken px-4 py-20 sm:px-6">
          <div className="mx-auto max-w-6xl">
            <h2 id="how-h" className="mb-3 text-center font-serif text-3xl font-bold text-foreground">How it works</h2>
            <p className="mx-auto mb-12 max-w-2xl text-center text-muted-foreground">From a question to an answer whose every statement points back to the judgment.</p>
            <ol className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((s, i) => (
                <li key={s.title} className="card-lift relative rounded-xl border border-border bg-card p-5 shadow-sm">
                  <div className="mb-4 flex items-center gap-3">
                    <span className="flex h-7 w-7 items-center justify-center rounded-full bg-structure text-xs font-bold tabular-nums text-structure-foreground" aria-hidden="true">{i + 1}</span>
                    <s.icon className="h-5 w-5 text-interactive-ink" aria-hidden="true" />
                  </div>
                  <h3 className="mb-1.5 font-semibold text-foreground">{s.title}</h3>
                  <p className="text-sm leading-relaxed text-muted-foreground">{s.desc}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Differentiators */}
        <section aria-labelledby="diff-h" className="px-4 py-20 sm:px-6">
          <h2 id="diff-h" className="sr-only">What makes it different</h2>
          <div className="mx-auto max-w-6xl space-y-20">
            {DIFFERENTIATORS.slice(1).concat(DIFFERENTIATORS[0]).map((d, i) => (
              <article key={d.title} className="grid items-center gap-8 lg:grid-cols-2 lg:gap-12">
                <div className={i % 2 ? 'lg:order-2' : ''}>
                  <p className="eyebrow mb-2">{d.eyebrow}</p>
                  <h3 className="mb-3 font-serif text-2xl font-bold leading-snug text-foreground sm:text-3xl">{d.title}</h3>
                  <p className="mb-5 leading-relaxed text-muted-foreground">{d.desc}</p>
                  <ul className="space-y-2 text-sm text-foreground">
                    {d.points.map((p) => (
                      <li key={p} className="flex items-start gap-2">
                        <ShieldCheck className="mt-0.5 h-4 w-4 flex-shrink-0 text-verify-supported" aria-hidden="true" /> {p}
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="overflow-hidden rounded-xl border border-border bg-card shadow-md">
                  <img src={d.image} alt={d.alt} loading="lazy" className="block max-h-[28rem] w-full object-cover object-top" />
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Feature grid */}
        <section aria-labelledby="feat-h" className="border-t border-border px-4 py-20 sm:px-6">
          <div className="mx-auto max-w-6xl">
            <h2 id="feat-h" className="mb-10 text-center font-serif text-3xl font-bold text-foreground">Also in ChronoLegal</h2>
            <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f) => (
                <li key={f.title} className="card-lift flex gap-4 rounded-xl border border-border bg-card p-5 shadow-sm">
                  <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg bg-interactive/10">
                    <f.icon className="h-5 w-5 text-interactive-ink" aria-hidden="true" />
                  </span>
                  <div>
                    <h3 className="mb-1 font-semibold text-foreground">{f.title}</h3>
                    <p className="text-sm leading-relaxed text-muted-foreground">{f.desc}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* CTA */}
        <section className="px-4 pb-24 sm:px-6">
          <div className="brand-surface mx-auto max-w-3xl rounded-2xl border border-structure-border p-10 text-center text-structure-foreground shadow-lg sm:p-12">
            <h2 className="mb-3 font-serif text-3xl font-bold text-structure-foreground">Start with a judgment you know</h2>
            <p className="mb-8 text-structure-muted">Ask about it, open its timeline, and check each answer against the text.</p>
            <Link
              to="/register"
              className="inline-flex items-center gap-2 rounded-xl bg-primary px-8 py-3 font-semibold text-primary-foreground shadow-md transition-[background-color,transform] hover:bg-primary/90 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring focus-visible:ring-offset-2 focus-visible:ring-offset-structure"
            >
              Create a free account <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border px-4 py-10 text-sm text-muted-foreground sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
          <div className="max-w-md space-y-2">
            <img src="/chronolegal-logo.png" alt="ChronoLegal" className="h-8 w-auto object-contain dark:hidden" />
            <img src="/chronolegal-logo-light.png" alt="ChronoLegal" className="hidden h-8 w-auto object-contain dark:block" />
            <p>A research aid for Indian Supreme Court judgments. It does not give legal advice; always verify with official sources.</p>
          </div>
          <nav aria-label="Footer" className="flex gap-10">
            <ul className="space-y-2">
              <li><Link to="/login" className="hover:text-foreground">Sign in</Link></li>
              <li><Link to="/register" className="hover:text-foreground">Create account</Link></li>
              <li><a href="#how" className="hover:text-foreground">How it works</a></li>
            </ul>
            <ul className="space-y-2">
              <li><Link to="/privacy" className="hover:text-foreground">Privacy</Link></li>
              <li><Link to="/terms" className="hover:text-foreground">Terms</Link></li>
            </ul>
          </nav>
        </div>
      </footer>
    </div>
  )
}
