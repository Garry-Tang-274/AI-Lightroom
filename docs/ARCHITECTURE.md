# Architecture

```
Original pixels + EditorState + masks/watermarks
                    │
             local renderer
              ├─ preview worker
              └─ full-resolution export worker

Prompt + preview + EditorState
                    │
             Provider Registry
                    │
          strict EditingPlan / Adapter
                    │
           executor → one history transaction
```

`EditorState` is the only editing state. Preview rendering never edits the source pixels. The UI works only with that state and delegates CPU-heavy rendering, export, AI calls, and JarvisArt startup/inference to workers.

JarvisArt has an additional native boundary: its localhost Lightroom-style output becomes `JarvisArtNativePlan`, then `JarvisArtAdapter`, then the common `EditingPlan`.

The 1.3 session format (v3) stores a process choice in every state. Older snapshots lacking that choice restore with classic processing. The photographic path uses a monotone tone table, gamut-aware colour controls and luminance detail filtering. It shares the same renderer across draft, working preview, AI and export. Obsolete fine previews can stop at checkpoints; exports do not inherit cancellation or use proxy pixels.

Looks and amount controls produce ordinary parameter snapshots. A selected-mask AI request is restricted before plan execution and any optional reinspection. The rendered transaction is checked locally before it is presented to the UI. Clipping and selection overlays are view-only; watermark compositing is excluded from analysis.
