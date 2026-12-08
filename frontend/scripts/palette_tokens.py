"""Candidate palettes for the ChronoLegal visual revamp.

Single source of truth for the /dev/themes preview: checks every text and
non-text pair against WCAG and writes src/styles/palettes.css.
usage (from frontend/): python scripts/palette_tokens.py src/dev/palettes.css
"""
import colorsys
import sys

COMMON_EVENT_OTHER = {'light': '#64748B', 'dark': '#8F9BAE'}

P = {
    'a': {
        'name': 'Midnight & Brass',
        'light': dict(
            background='#F7F7F4', card='#FFFFFF', popover='#FFFFFF', muted='#F0F0EB', secondary='#EDEDE7',
            accent='#EEF1F2', border='#E1E2DC', input='#8A8C84',
            foreground='#0F172A', muted_foreground='#475569',
            primary='#C9A227', primary_foreground='#0F1B2D', primary_ink='#7A5D0C',
            interactive='#0E7C7B', interactive_foreground='#FFFFFF', interactive_ink='#0B6B6A', ring='#0E7C7B',
            destructive='#B42318', destructive_foreground='#FFFFFF',
            structure='#0F1B2D', structure_raised='#16263D', structure_foreground='#E8EDF4', structure_muted='#9BA9BD',
            structure_border='#22334C', structure_accent='#1C2D47', structure_indicator='#C9A227', structure_ring='#56C4C0',
            verify_supported='#146C37', verify_partial='#9F4A06', verify_unsupported='#B91C1C', verify_unknown='#576274',
            event_filing='#3280DD', event_court='#65389F', event_judgment='#C05296', event_record='#768B09', event_custody='#8D3700',
            shadow='#1E293B',
        ),
        'dark': dict(
            background='#0B1220', card='#121C2B', popover='#192538', muted='#152030', secondary='#1A2638',
            accent='#1C2A3D', border='#243248', input='#647590',
            foreground='#E6EAF0', muted_foreground='#9DAABD',
            primary='#D2B04F', primary_foreground='#0F1B2D', primary_ink='#DCBD62',
            interactive='#2A9F9C', interactive_foreground='#061716', interactive_ink='#56C4C0', ring='#56C4C0',
            destructive='#F07167', destructive_foreground='#0B1220',
            structure='#08101C', structure_raised='#0F1A2B', structure_foreground='#E6EAF0', structure_muted='#8E9BB0',
            structure_border='#1A273C', structure_accent='#15233A', structure_indicator='#D2B04F', structure_ring='#56C4C0',
            verify_supported='#5CC98A', verify_partial='#EDB25E', verify_unsupported='#F58A8A', verify_unknown='#97A3B6',
            event_filing='#4087DE', event_court='#C9ADFD', event_judgment='#C35C9B', event_record='#C5DF66', event_custody='#F78955',
            shadow='#02050B',
        ),
    },
    'b': {
        'name': 'Oxford & Burgundy',
        'light': dict(
            background='#FAF8F3', card='#FFFFFF', popover='#FFFFFF', muted='#F3F0E8', secondary='#EFEBE2',
            accent='#F1EEE6', border='#E3DED2', input='#8D887C',
            foreground='#13213A', muted_foreground='#4E5668',
            primary='#8C1D40', primary_foreground='#FFFFFF', primary_ink='#8C1D40',
            interactive='#1D4F91', interactive_foreground='#FFFFFF', interactive_ink='#1D4F91', ring='#1D4F91',
            destructive='#C2261D', destructive_foreground='#FFFFFF',
            structure='#002147', structure_raised='#0A2C57', structure_foreground='#E9EDF4', structure_muted='#A3B3CB',
            structure_border='#173A66', structure_accent='#0F3361', structure_indicator='#C9A54A', structure_ring='#8DB3EA',
            verify_supported='#1E7B45', verify_partial='#9A5205', verify_unsupported='#C0261E', verify_unknown='#646E7E',
            event_filing='#3280DD', event_court='#753091', event_judgment='#066357', event_record='#768B09', event_custody='#8D3700',
            shadow='#1A2238',
        ),
        'dark': dict(
            background='#0A1424', card='#111D30', popover='#172641', muted='#14223A', secondary='#192A45',
            accent='#1A2B47', border='#253755', input='#627394',
            foreground='#E8ECF2', muted_foreground='#A2AEC3',
            primary='#B4465F', primary_foreground='#FFFFFF', primary_ink='#E58BA3',
            interactive='#7FA7E0', interactive_foreground='#0A1424', interactive_ink='#8DB3EA', ring='#8DB3EA',
            destructive='#F07167', destructive_foreground='#0A1424',
            structure='#061020', structure_raised='#0C1A30', structure_foreground='#E8ECF2', structure_muted='#95A5BF',
            structure_border='#1A2C48', structure_accent='#13243F', structure_indicator='#C9A54A', structure_ring='#8DB3EA',
            verify_supported='#5CC98A', verify_partial='#EDB25E', verify_unsupported='#F58A8A', verify_unknown='#97A3B6',
            event_filing='#B3D4FF', event_court='#BB79D7', event_judgment='#0F9B89', event_record='#B2CB52', event_custody='#CD632D',
            shadow='#02050B',
        ),
    },
    'c': {
        'name': 'Slate & Emerald',
        'light': dict(
            background='#F8FAFC', card='#FFFFFF', popover='#FFFFFF', muted='#F1F5F9', secondary='#EEF2F6',
            accent='#F1F5F9', border='#E2E8F0', input='#8491A5',
            foreground='#0F172A', muted_foreground='#475569',
            primary='#047857', primary_foreground='#FFFFFF', primary_ink='#047857',
            interactive='#4F46E5', interactive_foreground='#FFFFFF', interactive_ink='#4F46E5', ring='#4F46E5',
            destructive='#C81E1E', destructive_foreground='#FFFFFF',
            structure='#1E293B', structure_raised='#273449', structure_foreground='#E2E8F0', structure_muted='#A0AEC2',
            structure_border='#334155', structure_accent='#2C3A51', structure_indicator='#34D399', structure_ring='#A5A2F6',
            verify_supported='#436C0C', verify_partial='#9F4A06', verify_unsupported='#B91C1C', verify_unknown='#576274',
            event_filing='#027C91', event_court='#A36FD9', event_judgment='#871459', event_record='#554F00', event_custody='#CB5A1A',
            shadow='#0F172A',
        ),
        'dark': dict(
            background='#0B1120', card='#151E2E', popover='#1C2738', muted='#18212F', secondary='#1E293B',
            accent='#222D40', border='#2A3649', input='#5E6E86',
            foreground='#E2E8F0', muted_foreground='#9CA9BB',
            primary='#2FB98A', primary_foreground='#04201A', primary_ink='#4CC79C',
            interactive='#8B87F0', interactive_foreground='#0B1120', interactive_ink='#A5A2F6', ring='#A5A2F6',
            destructive='#F07167', destructive_foreground='#0B1120',
            structure='#080D18', structure_raised='#101828', structure_foreground='#E2E8F0', structure_muted='#8D9AAE',
            structure_border='#1E293B', structure_accent='#172236', structure_indicator='#34D399', structure_ring='#A5A2F6',
            verify_supported='#A3C95A', verify_partial='#EDB25E', verify_unsupported='#F58A8A', verify_unknown='#97A3B6',
            event_filing='#0ED4F6', event_court='#9B6BCE', event_judgment='#F080B8', event_record='#B9AF1E', event_custody='#CD632D',
            shadow='#02050B',
        ),
    },
}


def rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def lum(h):
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def cr(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def blend(fg, bg, a):
    f, b = rgb(fg), rgb(bg)
    return '#' + ''.join(f'{round((a * x + (1 - a) * y) * 255):02X}' for x, y in zip(f, b))


def hsl(h):
    r, g, b = rgb(h)
    hh, l, s = colorsys.rgb_to_hls(r, g, b)
    return f'{round(hh * 360)} {round(s * 100, 1):g}% {round(l * 100, 1):g}%'


TEXT = [  # (fg, bg) needing 4.5:1
    ('foreground', 'background'), ('foreground', 'card'), ('muted_foreground', 'background'), ('muted_foreground', 'card'),
    ('muted_foreground', 'muted'), ('primary_foreground', 'primary'), ('primary_ink', 'background'), ('primary_ink', 'card'),
    ('interactive_foreground', 'interactive'), ('interactive_ink', 'background'), ('interactive_ink', 'card'),
    ('structure_foreground', 'structure'), ('structure_muted', 'structure'), ('structure_foreground', 'structure_accent'),
    ('structure_muted', 'structure_accent'), ('destructive', 'card'), ('destructive_foreground', 'destructive'),
    ('verify_supported', 'card'), ('verify_partial', 'card'), ('verify_unsupported', 'card'), ('verify_unknown', 'card'),
    ('verify_supported', 'background'), ('verify_partial', 'background'), ('verify_unsupported', 'background'), ('verify_unknown', 'background'),
]
UI = [  # non-text needing 3:1
    ('input', 'background'), ('input', 'card'), ('ring', 'background'), ('ring', 'card'),
    ('structure_ring', 'structure'), ('structure_ring', 'structure_accent'),
    ('structure_indicator', 'structure'), ('structure_indicator', 'structure_accent'), ('event_filing', 'card'), ('event_court', 'card'), ('event_judgment', 'card'),
    ('event_record', 'card'), ('event_custody', 'card'), ('event_other', 'card'),
]


def check():
    fails = 0
    for key, pal in P.items():
        for mode in ('light', 'dark'):
            t = dict(pal[mode], event_other=COMMON_EVENT_OTHER[mode])
            rows = []
            for a, b in TEXT:
                rows.append((a, b, cr(t[a], t[b]), 4.5))
            # verification text on its own 10% tint (badges)
            for v in ('verify_supported', 'verify_partial', 'verify_unsupported', 'verify_unknown'):
                rows.append((v, f'{v}/10% on card', cr(t[v], blend(t[v], t['card'], 0.10)), 4.5))
            rows.append(('interactive_ink', 'interactive/10% on card', cr(t['interactive_ink'], blend(t['interactive'], t['card'], 0.10)), 4.5))
            for a, b in UI:
                rows.append((a, b, cr(t[a], t[b]), 3.0))
            bad = [r for r in rows if r[2] < r[3]]
            fails += len(bad)
            worst = min(rows, key=lambda r: r[2] / r[3])
            print(f'{key}-{mode}: {len(rows)} pairs, {len(bad)} fail; tightest {worst[0]} on {worst[1]} {worst[2]:.2f}:1')
            for a, b, c, need in bad:
                print(f'   FAIL {a} on {b}: {c:.2f} < {need}')
    return fails


def css():
    out = ['/* GENERATED by the palette script (dev only): candidate palettes for /dev/themes.',
           '   Each block overrides the app tokens inside [data-palette]; nothing here',
           '   is imported by the production app. */']
    for key, pal in P.items():
        for mode in ('light', 'dark'):
            t = dict(pal[mode], event_other=COMMON_EVENT_OTHER[mode])
            sel = f'[data-palette="{key}"]' + ('.dark' if mode == 'dark' else ':not(.dark)')
            out.append(f'{sel} {{  /* {pal["name"]}, {mode} */')
            for k, v in t.items():
                if k == 'shadow':
                    out.append(f'  --shadow-color: {hsl(v)};')
                    continue
                name = {'muted': 'muted', 'secondary': 'secondary'}.get(k, k).replace('_', '-')
                out.append(f'  --{name}: {hsl(v)};  /* {v} */')
            out.append(f'  --card-foreground: var(--foreground);')
            out.append(f'  --popover-foreground: var(--foreground);')
            out.append(f'  --secondary-foreground: var(--foreground);')
            out.append(f'  --accent-foreground: var(--foreground);')
            out.append(f'  --surface-sunken: var(--muted);')
            out.append('}')
    out.append('''
/* Preview only: renders the real Sidebar on the structure colour by pointing
   the tokens it already uses at the structure set. Active item: light text,
   indicator-coloured bar and a faint indicator tint (no gold text/outline). */
[data-palette] .pv-structure {
  --card: var(--structure);
  --foreground: var(--structure-foreground);
  --muted-foreground: var(--structure-muted);
  --border: var(--structure-border);
  --accent: var(--structure-accent);
  --muted: var(--structure-raised);
  --primary: var(--structure-indicator);
  --primary-ink: var(--structure-foreground);
  --ring: var(--structure-ring);
  color: hsl(var(--structure-foreground));
}''')
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    n = check()
    if len(sys.argv) > 1:
        open(sys.argv[1], 'w', encoding='utf8').write(css())
        print('wrote', sys.argv[1])
    sys.exit(1 if n else 0)
