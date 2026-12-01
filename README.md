# Classical Lexicon & Practice Studio — Architecture & Rebuild Guide

An offline-capable, zero-dependency Progressive Web App (PWA) for studying Ancient Greek and Classical Latin vocabulary, morphology, and grammar. Built with vanilla HTML5, CSS3, and ES6+ JavaScript, backed by static JSON datasets generated via Python, and hosted on GitHub Pages.

* **Live Production URL:** `https://walternmoss.github.io/Classical-Lexicon-App/`
* **Repository:** `https://github.com/walternmoss/Classical-Lexicon-App`

---

## 1. Complete Directory & File Structure

```text
Classical-Lexicon-App/
├── index.html                        # Main SPA entry point (4 study modes, Deck Builder, Card Only & Compact toggles)
├── primer.html                       # Standalone Markdown-rendering reader for the Grammar Primer
├── manifest.json                     # PWA Web App Manifest (standalone display, home-screen icons, theme colors)
├── sw.js                             # Service Worker for full offline caching (versioned cache: classical-lexicon-v4)
├── .gitignore                        # Excludes data/raw/, .env, __pycache__/, and .DS_Store
├── README.md                         # Project documentation and full rebuild specification
├── assets/
│   ├── css/
│   │   └── style.css                 # Responsive design system, light/dark themes, 3D card flip, Compact & Card Only modes
│   ├── js/
│   │   └── app.js                    # Core state machine, tag filtering, SRS persistence, touch swipe handlers, PWA registration
│   └── icons/
│       ├── icon.svg                  # Vector source: wide white fluted Doric column on light sky-blue (#6BA4D9)
│       ├── apple-touch-icon.png      # 180x180 PNG for iOS Safari "Add to Home Screen"
│       ├── icon-192.png              # 192x192 PNG for PWA manifest and favicon
│       └── icon-512.png              # 512x512 PNG for PWA splash screen
├── data/
│   ├── config.json                   # UI metadata, language definitions, and tag-group taxonomy
│   ├── greek_lexicon.json            # Enriched Ancient Greek vocabulary dataset (~5,300 entries)
│   ├── latin_lexicon.json            # Enriched Classical Latin vocabulary dataset (~5,299 entries)
│   ├── greek_grammar_primer.md       # Source Markdown crash course on English-to-Greek grammar
│   └── raw/                          # (Git-ignored) Intermediate Perseus XML/frequency/checkpoint files
└── scripts/
    ├── build_frequency_lists.py      # Extracts and ranks high-frequency Greek & Latin lemmas
    ├── fetch_and_parse_lexica.py     # Parses Perseus morphological/lexicon data into base JSON records
    ├── enrich_with_gemini.py         # Enriches entries with nuance notes, etymology, translation traps, and parallels
    └── validate_lexicon.py           # Schema and integrity validator for greek_lexicon.json & latin_lexicon.json