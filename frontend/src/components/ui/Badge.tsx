import { type HTMLAttributes } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset transition-colors',
  {
    variants: {
      variant: {
        default: 'bg-muted text-foreground ring-border',
        secondary: 'bg-muted text-muted-foreground ring-border',
        outline: 'bg-transparent text-foreground ring-border',
        // Semantic tokens (light + dark) — pair with an icon/label, never colour alone.
        success: 'bg-verify-supported/10 text-verify-supported ring-verify-supported/30',
        warning: 'bg-verify-partial/10 text-verify-partial ring-verify-partial/30',
        danger: 'bg-verify-unsupported/10 text-verify-unsupported ring-verify-unsupported/30',
        gold: 'bg-primary/10 text-primary ring-primary/30',
        info: 'bg-interactive/10 text-interactive-ink ring-interactive/30',
        navy: 'bg-foreground/[0.06] text-foreground ring-foreground/15',
        teal: 'bg-interactive/10 text-interactive-ink ring-interactive/30',
      },
    },
    defaultVariants: { variant: 'default' },
  },
)

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
