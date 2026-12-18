# Fixes by finding

Start with the observed element, request or trace event. Choose the smallest change that addresses its cause. Use the project's supported compiler, asset pipeline and framework APIs. Recheck affected templates and devices after each change.

## Performance

| Evidence | What to investigate | Verification |
| --- | --- | --- |
| Slow first byte | Compare origin and edge timings. Look for redirects, cold starts, database calls and serial data fetches. Cache only content that is safe to share and has a correct invalidation strategy. | Check a cold and warm request. Verify personalized, localized and cart responses stay isolated. |
| Slow first contentful paint | Inspect render-blocking CSS, imports, synchronous scripts and font dependencies. Split by actual route or component usage. Preserve CSS cascade, CSP and script dependency order. | Inspect a cold-load filmstrip for blank frames, flashes, broken styles and layout shifts. |
| High LCP resource load delay | Check the actual mobile and desktop LCP candidate. Discover an image in the initial HTML where possible. Remove lazy loading from an above-fold LCP image. Use high priority sparingly. Preload only if discovery is still late, matching the chosen resource and fetch mode. | Check the request starts sooner and downloads once at each viewport. Confirm a CMS image change uses the new URL. |
| High LCP transfer duration | Match encoded dimensions to rendered sizes and display density. Use responsive sources and the existing image optimizer. Check compression and CDN caching for static assets. | Compare transferred bytes, image quality, cropping, transparency and fallback formats. |
| High LCP render delay | Trace the interval after bytes arrive. Check hydration replacing server markup, text waiting on fonts, blocking JavaScript, layout reads and overlays. Preserve requested reveals and transitions. | Confirm the element renders earlier without dropping content or changing interaction timing. |
| High TBT or slow interaction | Inspect the longest main-thread tasks, call stacks and forced layout. Split work at meaningful boundaries. Scope hydration and listeners, batch geometry reads before writes and load optional code when it is genuinely needed. | Measure first click, typing, scroll, menu and modal behavior with a cold cache. Inspect errors and verify no duplicated events. |
| CLS | Inspect individual shifts and their preceding mutations. Reserve realistic media and ad slots, use compatible font metrics, and stabilize dynamic headers, banners and skeletons. | Check late content, font swaps, routes, resize, back navigation and long translations. |
| Poor Speed Index | Inspect the filmstrip for delayed visible content, expensive painting or oversized animation layers. Look for unnecessary redraws under overlays or outside the viewport. | Compare equivalent playback times and verify regular and reduced-motion behavior. |
| Large dependency chains | Trace requested assets to their imports, tag manager or generated bundle. Remove confirmed duplicates. Use coverage across relevant routes and interactive states before removing CSS or JavaScript. | Compare bytes and requests. Exercise lazy chunks, responsive breakpoints, consent states and return visits. |

A late image request and a late paint require different fixes. If the image finished early, further compression may have little effect. Use the trace to validate the next hypothesis. Treat third-party functionality, privacy controls and revenue integrations as product requirements. Explain unavoidable costs.

## Accessibility

- Inspect the rendered accessibility tree and the exact failing state, including native controls before enhancement and custom widgets afterwards. Prefer visible labels and native semantics. Give icon-only controls meaningful translated names. Use empty alt text only for genuinely decorative images.
- Check keyboard order, focus visibility, dialog focus restoration, target spacing, landmarks, heading order, document language and zoom. Fix shared components across all variants. Never mask a failure by hiding meaningful content from assistive technology or disabling zoom.
- For contrast, examine the computed foreground, background, opacity and overlays at the failing breakpoint. When the palette is locked, use an already-approved pairing only if it complies with the requested appearance. Otherwise report the exact unresolved element and seek a design decision.

## Best practices and additional categories

- Reproduce console exceptions, failed requests, mixed content, obsolete APIs and media aspect ratio issues. Trace each to owned code, a dependency or an external provider. Fix the cause and test normal failure and recovery paths. Preserve browser protections and correct certificate checks.
- For extra categories, use the names, audit IDs and scored references in the report. For example, a missing control name can affect accessibility and an accessibility-tree audit. Fix the shared control once and verify both categories. Record unscored diagnostics separately.

## SEO and dynamic sites

1. Check the result status, redirect chain, final URL, `robots.txt`, robots meta, `X-Robots-Tag`, canonical URL, title, description and crawlable links on the actual response. Inspect both original and rendered HTML. Check differences between staging and production, including edge rewrites.
2. Keep intentional exclusion of staging, private and transactional pages. If indexing is required on a public page, find the precise source of the blocking directive. Confirm launch intent before changing indexing. A sitemap alone cannot resolve a conflicting directive.
3. Derive metadata from the authoritative route, locale and record. Keep intentional editorial overrides. Use meaningful fallbacks for missing fields, escape output for its context and keep structured data consistent with visible price, availability and selected variants. Never invent reviews, inventory or other facts.
4. Test more than one record, missing optional fields, long names and relevant filters, variants and languages. Confirm distinct canonicals where appropriate and no cross-record cache leaks. Avoid editing live data to solve a template problem.

## Adapt to the serving layer

- **Static or pre-rendered** — Fix the generator, templates and build configuration. Inspect the exported pages and production headers.
- **Server-rendered, CMS or commerce** — Check the shared layout, data queries, cache keys, image helpers and theme/plugin asset registration. Test anonymous and relevant authenticated states separately.
- **SPA or hydrated application** — Compare the initial document with the settled DOM, check hydration warnings and test direct deep links plus client navigation. Keep state and event handlers stable.
- **Proxy, CDN or platform** — Compare the origin with the public response, including cache variations, transformed assets and injected scripts. Describe external configuration changes separately if access or permission is missing.
