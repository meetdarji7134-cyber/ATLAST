# ATLAS V3 design system

The workbench uses a full-viewport frame. Global controls stay in the top bar, views on the left rail, evidence in the right inspector, and time in the bottom strip. The map owns the main viewport on Global Overview. Lists and briefing contents scroll within the frame. Mobile moves the inspector below the map so touch controls and evidence stay reachable.

## Tokens

| Area | Graphite dark | Silver light |
| --- | --- | --- |
| App background and navigation | `#101214`, `#15181A` | `#E9EDF0`, `#F1F3F5` |
| Panel and elevated surface | `#181B1E`, `#222629` | `#F7F9FA`, `#E6EAED` |
| Main and secondary text | `#E8E9E7`, `#A3AAAD` | `#232A30`, `#4E5963` |
| Border | `#34393D` | `#BDC7CE` |
| Selected intelligence and focus | `#B8D7E8` | `#24526A`, `#28678D` |
| Warning and critical | `#DBA85B`, `#D65B50` | `#805512`, `#9B3B35` |

- **Type.** Locally available system sans for labels and analysis. SF Mono or the platform monospace for time, coordinates, identifiers and quantities. Operational headings use 16–25 px depending on role and viewport.
- **Spacing.** Four-pixel base rhythm with 8, 12, 16, 24 and 32 px steps. Data panels use small radii and one-pixel borders. Panel controls remain within reach without page-length scrolling.
- **Icon and input.** Original line icons carry visible or accessible names. Buttons and fields use native HTML semantics, visible focus, and keyboard activation. The command dialog follows native modal behavior. Selection and severity use both text and color.
- **Motion.** Only useful transitions run, including short camera focus and explicit playback. Reduced motion disables interpolated pans. Source reads, scenario switches and backward replay clear invalid scope instead of leaving old results visible.
- **Data graphics.** Blue identifies public event markers. Amber identifies exercises and warning states. Meter comparisons use the same units and period labels. Unsupplied coverage and stale cache data have explicit labels.
- **Panel overrides.** The view remembers its theme and demo persona locally. The inspector is resizable by pointer and arrow keys. Search opens with Ctrl/Cmd+K or slash. Alt+Left/Right steps known replay points.

[Geography controls](../reference/MAP_GEOGRAPHY.md) · [Design research](DESIGN_RESEARCH.md)
