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
        // Legal theme colors
        legal: {
          gold: '#C8A951',
          'gold-light': '#E5C96A',
          navy: '#0F1B3D',
          'navy-light': '#1A2D5A',
          teal: '#0E7C7B',
          slate: '#334155',
        },
      },
      // Gold as text needs a darker ink than gold as a fill (AA contrast).
      textColor: {
        primary: {
          DEFAULT: 'hsl(var(--primary-ink) / <alpha-value>)',
          foreground: 'hsl(var(--primary-foreground) / <alpha-value>)',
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
      backgroundImage: {
        'legal-gradient': 'linear-gradient(135deg, #0F1B3D 0%, #1A2D5A 50%, #0E7C7B 100%)',
        'gold-gradient': 'linear-gradient(135deg, #C8A951 0%, #E5C96A 100%)',
      },
    },
  },
  plugins: [
    typography,
  ],
}

export default config
