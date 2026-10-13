import type { Options } from 'react-markdown'
import remarkGfm from 'remark-gfm'

/**
 * Settings for rendering LLM answers and stored summaries as Markdown.
 * Their text can be influenced by uploaded documents (prompt injection), so:
 *  - images are never rendered: a Markdown image would make the browser load
 *    an arbitrary URL, which could carry conversation text to a third party;
 *  - links open in a new tab without referrer or opener access.
 * react-markdown already escapes raw HTML and drops javascript: URLs.
 */
export const SAFE_MARKDOWN: Pick<Options, 'remarkPlugins' | 'disallowedElements' | 'unwrapDisallowed' | 'components'> = {
  remarkPlugins: [remarkGfm],
  disallowedElements: ['img'],
  unwrapDisallowed: false,
  components: {
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer nofollow" />,
  },
}
