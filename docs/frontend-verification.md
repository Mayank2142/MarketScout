# Frontend verification and self-audit

## Coverage

The verification used the built local app and synthetic fixtures on 12 December 2026. The existing Python CLI, LangGraph workflows, SQLite evidence and report calculations run behind the new browser interface.

- The locked Python environment, Ruff and 68 offline tests passed. The eight API tests cover request boundaries, active-job deduplication, pause and restart, stale answers, cancellation, checkpoint recovery, zero results versus provider failure, read-only saved reports, evidence and both exports.
- ESLint, strict TypeScript, the Vite production build and all six Vitest tests passed.
- Playwright passed 11 tests in Chrome, 7 in Firefox, and 7 in WebKit. The four Chrome-only tests cover reference screenshots, desktop WebGL, responsive reports, and the 300-row table. The common tests cover the fixture workflow, skill chart, browser refresh, legacy links, clarification, both downloads, validation, network error, pending requests, missing provider configuration and the WebGL fallback.
- Axe reported zero violations in the tested states for the workspace, clarification, saved-run dialog, report and evidence. The checked rules used WCAG 2.x A and AA tags. Physical-device and manual screen-reader testing remain open.
- Screenshots were captured and reviewed at 375×812, 430×932, 768×1024, 1024×768, 1440×900 and 1920×1080. The run view was checked at 375 and 1440 pixels in width.
- The npm audit of the final runtime and development lockfile reported zero known vulnerabilities. This was a dependency inventory check.

Browser captures and traces are written under `output/playwright/`. The 300-row presentation test seeds the browser evidence endpoint to exercise filtering and pagination at the backend's accepted-posting limit. The search and export tests use SQLite-backed fixture runs.

## Lighthouse measurements

Lighthouse 12.8.2 measured the built workspace on loopback in headless Chrome 159 with cold profiles. Mobile used the default simulated throttling. Desktop used the Lighthouse desktop preset. The repeat samples cover the same landing implementation across final changes to the report view.

| Measurement | Mobile median, 4 samples | Desktop median, 3 samples |
| --- | ---: | ---: |
| Performance | 95.5 | 100 |
| Accessibility | 100 | 100 |
| Best Practices | 100 | 100 |
| SEO | 100 | 100 |
| Largest Contentful Paint | 2.514 s | 0.584 s |
| Cumulative Layout Shift | 0.018 | 0.002 |
| Total Blocking Time | 71 ms | 0 ms |

Mobile performance ranged from 91 to 96. Mobile LCP ranged from 2.471 to 2.727 seconds, leaving the median 14 ms above the 2.5-second target. The latest mobile sample scored 96 and reached 2.471 seconds. Desktop performance ranged from 87 to 100. One desktop sample registered 303 ms of blocking time, while the other two registered 0 ms.

Initial transfer was about 263 KB across the document, JavaScript, CSS, fonts and images. The app loads about 135 KB of gzipped JavaScript initially. The opt-in Three.js scene adds about 261 KB gzipped. Field INP and physical-device frame rates remain unmeasured. The raw audits are under `output/playwright/performance/`, and the viewport captures are under `output/playwright/review/`.

To repeat the audits from the repository root while the preview is running:

```sh
npx --yes lighthouse@12 http://127.0.0.1:8765/ --chrome-flags=--headless=new
npx --yes lighthouse@12 http://127.0.0.1:8765/ --preset=desktop --chrome-flags=--headless=new
```

## Self-audit

The mean engineering score is **8.4/10** across the 18 categories, weighted equally.

| Category | Score | Evidence and remaining opportunity |
| --- | ---: | --- |
| Visual originality | 8.5 | A purpose-built radial instrument represents the market evidence layers. The analytical views use familiar table and tab controls. |
| Colour system | 9.0 | The requested palette drives surfaces, controls, and status. Automated contrast checks passed on the tested views. |
| Typography | 8.5 | Self-hosted Satoshi, Geist and Geist Mono establish clear hierarchy and tabular numbers. Long dynamic labels can benefit from further editorial tuning. |
| Editorial layout | 8.5 | The workspace moves from a dark split hero to an ivory intake surface. Responsive captures caught and resolved an oversized headline at the widest viewport. |
| UI/UX quality | 8.5 | A visible request form, bookmarkable runs, typed issue messages, and a filterable evidence view support the main task. Broader user testing remains open. |
| 3D rendering | 8.0 | Procedural, real-time geometry supports pointer movement and an exploded view. The desktop render was verified in Chrome with software WebGL. |
| Materials and lighting | 8.0 | PBR ceramic, titanium and copper finishes use a small studio environment map and soft shadows. Physical materials are approximated in the browser. |
| Animation | 8.0 | Damped movement, Motion state transitions and a GSAP reveal respect motion settings. The decorative scene starts with explicit interaction. |
| Hover and focus | 8.0 | Actions have stable hit targets with hover, press and focus feedback. The same workflows work with touch and keyboard. |
| Glassmorphism | 8.0 | Blur is confined to the navigation and saved-run overlay, with solid surfaces for data and fallback backgrounds. |
| Responsive design | 9.0 | Six viewport widths passed layout checks. Report tables scroll inside their own region on phones. Physical-device testing remains open. |
| Functional completeness | 9.0 | The migrated fixture workflow spans intake, clarification, recovery, brief, evidence and exports. Live workflow execution remains open. |
| Backend integration | 9.0 | The API uses the existing service, graph, checkpoints and report renderers. Tests exercise concurrency, restart and read-only reports. |
| Performance | 8.0 | The initial workspace loads a compressed bundle and still. The optional Three.js scene is the heaviest chunk. Field interaction latency and device frame rates remain unmeasured. |
| Accessibility | 8.5 | Automated checks, semantic tables, chart summaries, focus management and reduced motion are implemented. A manual screen-reader audit remains open. |
| Security | 8.0 | The local HTTP boundary validates hosts, origins, JSON bodies and sizes. React renders provider text as text. The app has a single local operator. |
| Code quality | 8.5 | Typed contracts, tests, clear feature boundaries and a shared run service keep decisions in one place. API shape changes require updating the browser validators. |
| Production readiness | 8.0 | The local build, launch, exports, recovery and browser workflows are verified. Live credentials, real sample runs and shared deployment requirements remain open. |

## Operating limits

The release is ready for local fixture use. Live OpenAI and Adzuna verification and real assessment samples require configured provider credentials. The server uses loopback and a single worker process per data directory. Checkpoints can recover admitted work after its first durable write. An interruption before the first checkpoint can require resubmission. Shared access would require authentication, run ownership and an operational review.
