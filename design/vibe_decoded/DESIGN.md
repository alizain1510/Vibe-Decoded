---
name: Vibe Decoded
colors:
  surface: '#f7f9ff'
  surface-dim: '#d0dbe9'
  surface-bright: '#f7f9ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#ecf4ff'
  surface-container: '#e4effd'
  surface-container-high: '#dee9f7'
  surface-container-highest: '#d8e4f2'
  on-surface: '#121d26'
  on-surface-variant: '#3f4946'
  inverse-surface: '#27323c'
  inverse-on-surface: '#e7f2ff'
  outline: '#6f7977'
  outline-variant: '#bec9c5'
  surface-tint: '#1b695f'
  primary: '#005249'
  on-primary: '#ffffff'
  primary-container: '#1d6b61'
  on-primary-container: '#a0e9dc'
  inverse-primary: '#8cd4c7'
  secondary: '#53606b'
  on-secondary: '#ffffff'
  secondary-container: '#d4e1ee'
  on-secondary-container: '#57646f'
  tertiary: '#6e5d14'
  on-tertiary: '#ffffff'
  tertiary-container: '#bfab5b'
  on-tertiary-container: '#4c3f00'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#a7f0e3'
  primary-fixed-dim: '#8cd4c7'
  on-primary-fixed: '#00201c'
  on-primary-fixed-variant: '#005048'
  secondary-fixed: '#d7e4f1'
  secondary-fixed-dim: '#bbc8d5'
  on-secondary-fixed: '#101d26'
  on-secondary-fixed-variant: '#3c4853'
  tertiary-fixed: '#f9e28c'
  tertiary-fixed-dim: '#dcc673'
  on-tertiary-fixed: '#221b00'
  on-tertiary-fixed-variant: '#544600'
  background: '#f7f9ff'
  on-background: '#121d26'
  surface-variant: '#d8e4f2'
typography:
  headline-xl:
    fontFamily: Newsreader
    fontSize: 36px
    fontWeight: '400'
    lineHeight: 44px
  headline-xl-mobile:
    fontFamily: Newsreader
    fontSize: 28px
    fontWeight: '400'
    lineHeight: 36px
  headline-lg:
    fontFamily: Newsreader
    fontSize: 28px
    fontWeight: '400'
    lineHeight: 36px
  headline-lg-mobile:
    fontFamily: Newsreader
    fontSize: 24px
    fontWeight: '400'
    lineHeight: 32px
  headline-md:
    fontFamily: Newsreader
    fontSize: 22px
    fontWeight: '500'
    lineHeight: 28px
  headline-sm:
    fontFamily: Newsreader
    fontSize: 18px
    fontWeight: '500'
    lineHeight: 24px
  body-lg:
    fontFamily: Newsreader
    fontSize: 18px
    fontWeight: '400'
    lineHeight: 28px
  body-md:
    fontFamily: Newsreader
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-sm:
    fontFamily: Newsreader
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  ui-label-lg:
    fontFamily: IBM Plex Sans
    fontSize: 15px
    fontWeight: '500'
    lineHeight: 20px
  ui-label-md:
    fontFamily: IBM Plex Sans
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
  ui-label-sm:
    fontFamily: IBM Plex Sans
    fontSize: 11px
    fontWeight: '400'
    lineHeight: 16px
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
  code-sm:
    fontFamily: JetBrains Mono
    fontSize: 11px
    fontWeight: '400'
    lineHeight: 16px
spacing:
  gutter: 1rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system is tailored for an analytical, rigorous, and serious code reading environment. It treats source code and structural analysis with the reverence of classical academic publishing and technical philology. The target audience includes senior software architects, compiler engineers, security researchers, and systems scholars who read code critically for comprehension rather than fast skimming.

The design movement is **Academic Functionalism**:
- Zero ornament: completely devoid of gradients, ambient blurs, glassmorphism, or skeuomorphic depths.
- Architectural layout: structured purely by structural 1px dividers, precise spatial hierarchy, and white-paper reading planes.
- Intellectual rigor: deliberate editorial balance between classical typography (historical treatises) and monospaced technical precision.
- Restraint: microcopy strictly employs sentence case. Decorative tropes such as emojis, decorative chevron affixes, upper-case tracking badges, and decorative bullets are excluded.

## Colors

The palette simulates an archival technical document on a matte desk environment.

### Core Roles
- **Page Canvas (`#EDF0F2`)**: Surrounds reading surfaces, representing structural margins and application scaffolding.
- **Reading Surfaces (`#FFFFFF`)**: Pure flat white canvases designated for code inspection panes, comparative diff columns, and critical commentary.
- **Primary Ink (`#18232D`)**: High-contrast, deep slate-black for reading body copy, code, and primary headers.
- **Secondary Ink (`#5A6772`)**: Subdued slate for structural meta-labels, line numbers, comments, and secondary attributes.
- **Structural Borders & Dividers (`#D0D7DD`)**: Strict 1px delineations between panels, gutters, and table boundaries.
- **Primary Accent (`#1D6B61`)**: Pine teal for active states, link references, structural anchors, and key focus boundaries.
- **Marker Highlight (`#F7E08A`)**: Highlighting paper yellow, reserved strictly for flagged code spans, highlighted diff ranges, and active line-reference chips.
- **Alert / Error (`#B42318`)**: Crisp, authoritative vermilion for structural failures, syntax errors, and breaking deviations.

## Typography

The typography reinforces an editorial cadence:
- **Headings & Long-Form Prose (`Newsreader`)**: Evokes critical literature, monograph reviews, and formal documentation. Set with proportional serifs to facilitate deep, continuous reading.
- **UI Labels & Data Navigation (`IBM Plex Sans`)**: Neutral, non-distracting geometric clarity used for controls, structural headers, metrics, and metadata.
- **Code & Structural Pointers (`JetBrains Mono` / Monospace)**: Clean tabular glyphs applied strictly to code viewports, syntax tokens, file system pathways, memory offsets, and line-reference chips.

### Typography Application Rules
- **Sentence Case Standard**: No text string may be formatted in all-caps. Section indicators, table heads, buttons, and badges must use standard sentence casing.
- **Punctuation & Cleanliness**: No decorative lead characters, center dots, or trailing symbols.

## Layout & Spacing

The layout uses a multi-pane split-screen model optimized for dual-plane reading: structural tree/outline, central source buffer, and adjacent critical annotation pane.

### Layout Rules
- **Panels & Dividers**: Surfaces butt directly against one another, separated by continuous 1px `#D0D7DD` lines without drop shadows or artificial gutters.
- **Fixed & Fluid Zones**: Tree navigation and annotation sidebars maintain fixed boundaries (280px–360px), while the central code viewing canvas stretches fluidly.
- **Grid & Margins**:
  - Desktop (>= 1200px): Continuous multi-column inspection layout with 24px outer margins and 16px internal gutter offsets.
  - Tablet (768px - 1199px): Collapsible secondary reference panel; primary reading canvas preserves minimum 60ch line length.
  - Mobile (< 768px): Single active reading stack with fixed bottom or slide drawer for file hierarchies and metadata.

## Elevation & Depth

This system avoids simulating physical elevation through lighting simulation:
- **Absolute Flatness**: There are strictly zero box-shadows, zero drop-shadows, zero ambient glows, and zero layer blurs across the entire interface.
- **Separation through Boundaries**: Z-index tiers and visual containment are indicated exclusively by:
  1. Contrast between the `#EDF0F2` frame and `#FFFFFF` reading plane.
  2. 1px solid borders (`#D0D7DD`).
  3. Interactive states signaled by an outline shift to `#1D6B61`.
- **Modals & Overlays**: Modals and dropdown flyouts sit flat with a 1px `#18232D` or `#D0D7DD` perimeter border, set against an unblurred, clean semi-opaque neutral scrim (`#18232D` at 20% opacity).

## Shapes

The geometric framework is defined by planar, architectural boundaries:
- **Panels, Frames, and Windows**: Strictly `0px` border radius. Every card, drawer, pane, inspection sheet, and dialog presents clean right angles.
- **Component Controls (Buttons, Inputs, Reference Chips)**: Capped at a subtle `4px` border radius (`rounded-sm`). This provides touch and click affordance without softening the structural discipline of the workspace.

## Components

### Buttons
- **Primary**: Background `#1D6B61`, text `#FFFFFF`, border 1px solid `#1D6B61`, border-radius 4px. No icons unless strictly functional (e.g., search icon without arrows). Focus outline: 1px offset with `#1D6B61`.
- **Secondary / Ghost**: Background transparent or `#FFFFFF`, text `#18232D`, border 1px solid `#D0D7DD`, border-radius 4px. Hover state changes border to `#5A6772`.
- **Destructive**: Background `#FFFFFF`, text `#B42318`, border 1px solid `#B42318`, border-radius 4px.

### Signature Line-Reference Chips
- **Design**: Encapsulates specific source references (e.g., `src/main.rs:142`).
- **Styling**: 1px solid border `#D0D7DD`, background `#FFFFFF`, border-radius 4px, font-family `IBM Plex Mono` / monospace, font-size 11px, text `#18232D`.
- **Highlighted Variant**: Background `#F7E08A`, border 1px solid `#D0D7DD`, text `#18232D`.

### Code Reading Viewport & Lines
- **Canvas**: Pure `#FFFFFF` background.
- **Line Numbers**: Set in monospace, colored `#5A6772`, right-aligned, separated from code via a 1px solid `#D0D7DD` vertical border.
- **Highlighted Line**: Full-width background band of `#F7E08A` at 40% tint or pure `#F7E08A` on active cursor selection, maintaining crisp horizontal edges.

### Form Inputs & Text Areas
- **Styling**: Background `#FFFFFF`, border 1px solid `#D0D7DD`, border-radius 4px, typography `IBM Plex Sans` (or Monospace for code input).
- **Focus**: 1px solid `#1D6B61`. No soft outer shadow rings.

### Checkboxes & Radios
- **Geometry**: Checkboxes use 2px border radius; radios are circular.
- **Styling**: 1px solid `#5A6772` on `#FFFFFF`. Selected state fills with `#1D6B61` with a crisp interior indicator.

### Structural Panels & Content Cards
- **Form**: Sharp 0px corners, 1px solid border `#D0D7DD`, background `#FFFFFF`. Header sections inside cards/panels are separated by a 1px solid horizontal border.