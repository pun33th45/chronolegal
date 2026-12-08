import type { Config } from 'tailwindcss'
import typography from '@tailwindcss/typography'

const config: Config = {
  darkMode: ['class'],
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    container: {
      center: true,
      padding: '2rem',
      screens: { '2xl': '1400px' },
    },
    extend: {
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        // Alias for card — used by components/ui primitives as a neutral panel surface
        surface: {
          DEFAULT: 'hsl(var(--card))',
          hover: 'hsl(var(--accent))',
          sunken: 'hsl(var(--surface-sunken) / <alpha-value>)',
        },
        // Secondary accent (teal): links, focus, selection, info, interactive chips.
        interactive: {
          DEFAULT: 'hsl(var(--interactive) / <alpha-value>)',
          foreground: 'hsl(var(--interactive-foreground) / <alpha-value>)',
          ink: 'hsl(var(--interactive-ink) / <alpha-value>)',
        },
        // Structure (navy): sidebar, brand panels, hero bands.
        structure: {
          DEFAULT: 'hsl(var(--structure) / <alpha-value>)',
          raised: 'hsl(var(--structure-raised) / <alpha-value>)',
          foreground: 'hsl(var(--structure-foreground) / <alpha-value>)',
          muted: 'hsl(var(--structure-muted) / <alpha-value>)',
          border: 'hsl(var(--structure-border) / <alpha-value>)',
          accent: 'hsl(var(--structure-accent) / <alpha-value>)',
          indicator: 'hsl(var(--structure-indicator) / <alpha-value>)',
          ring: 'hsl(var(--structure-ring) / <alpha-value>)',
        },
        verify: {
          supported: 'hsl(var(--verify-supported) / <alpha-value>)',
          partial: 'hsl(var(--verify-partial) / <alpha-value>)',
          unsupported: 'hsl(var(--verify-unsupported) / <alpha-value>)',
          unknown: 'hsl(var(--verify-unknown) / <alpha-value>)',
        },
        event: {
          filing: 'hsl(var(--event-filing) / <alpha-value>)',
          court: 'hsl(var(--event-court) / <alpha-value>)',
          record: 'hsl(var(--event-record) / <alpha-value>)',
          custody: 'hsl(var(--event-custody) / <alpha-value>)',
          judgment: 'hsl(var(--event-judgment) / <alpha-value>)',
          other: 'hsl(var(--event-other) / <alpha-value>)',
        },
        // Legacy names, now theme tokens (no fixed hex): gold = brass primary,
        // navy = structure, teal = interactive, slate = muted text.
        legal: {
          gold: 'hsl(var(--primary) / <alpha-value>)',
          'gold-light': 'hsl(var(--primary) / <alpha-value>)',
          navy: 'hsl(var(--structure) / <alpha-value>)',
          'navy-light': 'hsl(var(--structure-raised) / <alpha-value>)',
          teal: 'hsl(var(--interactive) / <alpha-value>)',
          slate: 'hsl(var(--muted-foreground) / <alpha-value>)',
        },
      },
      // Gold as text needs a darker ink than gold as a fill (AA contrast);
      // legacy navy text is the ink (foreground) in both themes.
      textColor: {
        primary: {
          DEFAULT: 'hsl(var(--primary-ink) / <alpha-value>)',
          foreground: 'hsl(var(--primary-foreground) / <alpha-value>)',
        },
        legal: {
          gold: 'hsl(var(--primary-ink) / <alpha-value>)',
          navy: 'hsl(var(--foreground) / <alpha-value>)',
        },
      },
      borderColor: {
        legal: {
          navy: 'hsl(var(--foreground) / <alpha-value>)',
        },
      },
      zIndex: {
        sticky: '10',
        dropdown: '30',
        overlay: '40',
        drawer: '50',
        modal: '60',
        toast: '70',
      },
      boxShadow: {
        sm: 'var(--shadow-sm)',
        DEFAULT: 'var(--shadow-md)',
        md: 'var(--shadow-md)',
        lg: 'var(--shadow-lg)',
      },
      transitionTimingFunction: { out: 'var(--ease-out)' },
            borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        serif: ['Playfair Display', 'Georgia', 'serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      keyframes: {
        'accordion-down': {
          from: { height: '0' },
          to: { height: 'var(--radix-accordion-content-height)' },
        },
        'accordion-up': {
          from: { height: 'var(--radix-accordion-content-height)' },
          to: { height: '0' },
        },
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-in-right': {
          from: { opacity: '0', transform: 'translateX(20px)' },
          to: { opacity: '1', transform: 'translateX(0)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
        pulse: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.4' },
        },
      },
      animation: {
        'accordion-down': 'accordion-down 0.2s ease-out',
        'accordion-up': 'accordion-up 0.2s ease-out',
        'fade-in': 'fade-in 0.3s ease-out',
        'slide-in-right': 'slide-in-right 0.3s ease-out',
        shimmer: 'shimmer 2s infinite',
        pulse: 'pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite',
      },
    },
  },
  plugins: [
    typography,
  ],
}

export default config
