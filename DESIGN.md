---
name: The-Quality-Fortress
description: A survey report for codebases. Measured facts first, findings in red, CHECK24 blue as the ink.
colors:
  check24-blue: "#022d94"
  link-blue: "#005ea8"
  ring-blue: "#005ea8"
  masthead: "#022d94"
  masthead-border: "#01206b"
  paper: "#f7f9fc"
  sheet: "#ffffff"
  ink: "#0f1b33"
  graphite: "#4d5e7a"
  mist: "#eef2f8"
  pale-blue: "#e5eefb"
  hairline: "#d8e1ee"
  field-stroke: "#cfd9e8"
  alarm-red: "#d92d20"
  dark-paper: "#0b0d11"
  dark-sheet: "#13161c"
  dark-ink: "#f4f5f7"
  dark-graphite: "#9ca3af"
  dark-hairline: "#262b35"
  dark-masthead: "#11141a"
  dark-blue: "#3b82f6"
  dark-link: "#60a5fa"
  dark-alarm: "#f97066"
typography:
  display:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.33
    letterSpacing: "-0.025em"
  subhead:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.43
  body:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.625
  label:
    fontFamily: "Geist Variable, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.33
  data:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.33
    fontFeature: "tnum"
rounded:
  sm: "4.8px"
  md: "6.4px"
  lg: "8px"
  xl: "11.2px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  2xl: "40px"
components:
  button-primary:
    backgroundColor: "{colors.check24-blue}"
    textColor: "{colors.sheet}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-outline:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    height: "28px"
    padding: "0 10px"
  button-on-masthead:
    backgroundColor: "{colors.masthead}"
    textColor: "{colors.sheet}"
    rounded: "{rounded.lg}"
    size: "32px"
  segmented-on:
    backgroundColor: "{colors.check24-blue}"
    textColor: "{colors.sheet}"
    rounded: "{rounded.md}"
    height: "28px"
  segmented-off:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.graphite}"
    rounded: "{rounded.md}"
    height: "28px"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  chip-dimension:
    backgroundColor: "{colors.pale-blue}"
    textColor: "{colors.check24-blue}"
    rounded: "{rounded.full}"
    padding: "2px 8px"
  data-container:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.xl}"
---

# Design System: The-Quality-Fortress

## Overview

**Creative North Star: "The Survey Report"**

The interface reads like a structural engineer's survey of a building: the measurements come first, laid out plainly on the page, and the problems are marked where they occur. Nothing is decorative. Numbers are large and exact, rules are hairline-thin, and every claim sits next to the evidence it came from. The reader is a senior engineer or manager who has never seen this repository; the page has to brief them without a guide, on a laptop and on a projector.

Structure comes from rules, spacing and alignment, not from boxes. A view is a sheet of paper with a title, a row of headline numbers, and ruled sections beneath. Cards exist only where content is a contained object: a table, the dependency graph, a code excerpt. CHECK24 blue is the ink of the report: headings, the masthead, the primary action, selected states and data bars. Red is reserved for what is wrong.

Controls are confident and branded: the primary action and every selected state carry solid CHECK24 blue, so the reader always sees what is chosen and what to press.

**Key Characteristics:**
- Flat, ruled pages; cards only for tables, graphs and code.
- Headline numbers set large in semibold Geist with tabular figures.
- CHECK24 blue masthead and headings; red only for cycles, breaks and danger.
- Monospace only for data: SHAs, counts, scores, paths and code.
- Sentence case everywhere; no eyebrows, no uppercase labels.

## Colors

A cool, paper-white report printed in CHECK24 blue, with red and amber kept for findings.

### Primary
- **CHECK24 Blue** (check24-blue): the brand ink. Masthead, headings (`heading` token), primary buttons, the selected segment of a toggle group, the active nav pill's text, progress and campaign bars. In dark mode it becomes Signal Blue (dark-blue) for fills and Dark Ink for headings.
- **Link Blue** (link-blue): hover colour for clickable names (module names, finding titles, run rows) and inline links. Dark mode: dark-link.
- **Pale Blue** (pale-blue): tinted background for chips, citation buttons and the selected row in a list.

### Neutral
- **Paper** (paper): the page background and input fill.
- **Sheet** (sheet): data containers (tables, graph canvas, code-snippet rows).
- **Ink** (ink): body text and primary numbers.
- **Graphite** (graphite): secondary text, labels, column headers, units.
- **Mist** (mist): muted fills: tab lists, empty bar tracks, the start page's form panel.
- **Hairline** (hairline): every rule, divider, table border and card ring.
- **Masthead Border** (masthead-border): the line under the blue header.

### Status (data colours, used only on findings)
- **Alarm Red** (alarm-red): largest-cycle membership, back-edges, danger KPIs, destructive badges. Graph edges use rose-500 at 80% for back-edges.
- **Amber** (Tailwind amber-700 / amber-300 in dark): boundary breaks above the alert threshold, warn-toned stats. Graph edges use amber-500 for breaks.
- **Emerald** (Tailwind emerald-700 / emerald-400 in dark): verified citations, "Has rule test".

### Named Rules
**The Ink Rule.** CHECK24 blue marks brand, headings, the primary action and selection. It is never a background tint for whole sections.

**The Red Means Wrong Rule.** Red and amber appear only on facts that indicate a problem (cycles, back-edges, boundary breaks, failed checks). Never use them for emphasis or decoration.

## Typography

**Display Font:** Geist Variable (self-hosted via @fontsource-variable/geist, sans-serif fallback)
**Body Font:** Geist Variable
**Label/Mono Font:** the system monospace stack, for data only

**Character:** One neutral grotesque carries every role; hierarchy comes from size and weight steps, with tabular monospace reserved for measured values.

### Hierarchy
- **Display** (600, 2.25rem, 1.1): the verdict headline and headline numbers on the Graph page.
- **Headline** (600, 1.875rem, 1.2): the module name on Module Detail.
- **Title** (600, 1.5rem, 1.33): page titles ("artemis overview", "Config", "Past runs") and finding names; module stats use 1.5rem too.
- **Subhead** (600, 0.875rem): section headings inside a page ("Top findings", "Measured facts", "Dependencies"), in CHECK24 blue.
- **Body** (400, 0.875rem, 1.625): judgment prose, role briefs (max-w-3xl), table cells.
- **Label** (400, 0.75rem): field labels, stat labels, column headers, metadata, in Graphite.
- **Data** (mono, 0.75rem, tabular): counts, scores, SHAs, dates, layer numbers, file paths.

### Named Rules
**The Data Is Mono Rule.** Monospace marks measured or machine values only. Labels, headings and prose are never set in mono, and never in uppercase with letter-spacing.

**The No Eyebrow Rule.** No small label above a heading. The heading names the section on its own.

## Layout

Pages sit in a 1440px container with 24px gutters (16px on phones). A view opens with a title row (title left, controls right), then the headline numbers, then ruled sections separated by a 1px hairline and 32px of space above the next heading.

- **Stat strip:** numbers laid directly on the page, two or three columns on small screens, one row divided by vertical hairlines on wide screens.
- **Master-detail:** Module Detail places an 18rem sticky findings list beside the selected finding; it stacks with a scrollable list on mobile.
- **Two-column sections:** facts beside judgment, top findings beside campaigns, divided by a vertical hairline at xl.
- **Settings layout:** Config uses a 14rem heading column and a content column, each section ruled from the next, max width 64rem.
- **Graph and matrix** scroll horizontally on narrow screens (min width 880px) instead of shrinking.

Spacing follows the 4px Tailwind scale; groups use 8–16px internally and 32–40px between sections.

## Elevation & Depth

The system is flat. Depth comes from tonal layering (Paper page, Sheet containers, Mist fills) and hairline rings, not shadows. Data containers carry a 1px ring at foreground/10; the only shadow is the shadcn default `shadow-xs` on a few containers.

### Named Rules
**The Flat Report Rule.** Sections are not cards. A box appears only around a contained object: a table, the graph canvas, a code excerpt. Never nest a card inside a card.

## Shapes

Gently rounded. Controls and inputs use 8px corners (`lg`), toggle segments 6.4px (`md`), data containers 11.2px (`xl`), chips and badges are fully rounded pills. Borders are 1px hairlines everywhere; there are no one-sided accent bars.

## Components

Built from shadcn (radix-nova preset) primitives: Button, Badge, Card, Input, NativeSelect, ToggleGroup, Slider, Checkbox, Label, Table, Tabs, ScrollArea, plus the Aceternity CodeBlock. Write new UI from these, not bespoke elements.

### Buttons
- **Shape:** gently rounded (8px), 32px tall by default, 28px at `sm`.
- **Primary:** solid CHECK24 blue with white text, play icon for "Run analysis". One primary action per view.
- **Hover / Focus:** primary fades to 80% opacity; focus shows a 3px ring in ring-blue at 50%.
- **Outline:** hairline border on Paper, used for secondary actions (Load report.json, Load, pagination).
- **Ghost:** text-only with a muted hover fill (Back, Reset, Change range). On the masthead, ghost buttons use white text with a white/15 hover.

### Chips
- **Dimension chip:** pale-blue pill with blue text for "coupling", sky tint for "change risk", sentence case.
- **Badges:** solid blue for rank (#1), red-tinted for "In largest cycle", emerald outline for "Has rule test", secondary for layer (L14) and "Active".

### Cards / Containers
- **Corner Style:** 11.2px.
- **Background:** Sheet on Paper.
- **Shadow Strategy:** flat; a 1px hairline ring (see Elevation & Depth).
- **Use:** tables (Modules), the graph canvas, the flow graph, code-snippet rows. Never for page sections.

### Inputs / Fields
- **Style:** 1px field-stroke border, transparent fill on Paper, 8px corners, 32px tall; labels sit above in Graphite at 12px.
- **Focus:** border turns ring-blue with a 3px ring at 50%.
- **Selects** use shadcn NativeSelect with a chevron; **toggles** use ToggleGroup in the outline variant with the selected segment solid blue.

### Navigation
- **Masthead:** solid CHECK24 blue (near-black in dark mode), CHECK24 logo, a divider, the product name, and the current repo as a small ghost chip that returns to the run list.
- **Tabs:** centred text links at 12px semibold, white/80; the active view gets a white pill with blue text that slides between items. On phones the nav moves to its own scrollable row.

### Stat Strip (signature)
Headline facts as a label above a large semibold number above a sub-line, divided by hairlines. Danger values in red, warn values in amber, all others in CHECK24 blue.

### Code Evidence (signature)
Collapsed rows listing snippet id, line range, reason and path, with a citation count. Expanded, an Aceternity CodeBlock on a dark ground with cited lines highlighted in blue and a GitHub permalink.

## Do's and Don'ts

### Do:
- **Do** lay sections directly on the page, separated by hairline rules and 32px of space.
- **Do** keep the CHECK24 logo and blue masthead on every view.
- **Do** show the selected state and the primary action in solid CHECK24 blue.
- **Do** set every number, SHA and path in tabular monospace.
- **Do** use the theme tokens (`heading`, `link`, `primary`, `accent`, `node`, `masthead`) rather than hex values in components.

### Don't:
- **Don't** wrap page sections in cards or nest cards inside cards.
- **Don't** use eyebrow labels, uppercase tracked labels or monospace for headings.
- **Don't** add decorative backgrounds, count-up animations or glow effects.
- **Don't** use red or amber for anything other than a problem.
- **Don't** write instructional helper sentences under headings ("click a module to…"); the page should explain itself through structure.
