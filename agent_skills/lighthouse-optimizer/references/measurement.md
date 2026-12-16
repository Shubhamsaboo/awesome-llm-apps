# Collect comparable evidence

## Pick an input

- **URL or project** — Choose a stable HTTP(S) endpoint under the user's control or within their authorized test scope. Use the repository's documented production build and preview flow. With a hosted report, reproduce its route and distinguish deployment differences from code changes. Test a representative page before expanding to a route matrix.
- **PageSpeed Insights link** — Read both requested tabs and capture the URL actually audited, timestamp, profile and engine version. Separate the lab report from historical field data and distinguish URL data from origin data. If the page cannot be read, use supplied JSON, screenshots or an authorized local run and disclose the gap. Never submit a private URL, credentials or pre-release content to an external service without permission.
- **JSON** — The helper reads Lighthouse JSON and PageSpeed API responses containing `lighthouseResult`. A PageSpeed share link is a report viewer. Do not run a site audit against that viewer. For HTML or screenshots, inspect them as evidence and leave missing metrics unknown.
- **Authenticated or stateful flow** — Use an authorized test account and the project's existing browser harness or DevTools session with the intended state. The bundled CLI flow starts fresh browser runs. Do not put secrets in command lines, report paths, commits or shared artifacts.

## Optional command-line helper

Run [audit.mjs](../scripts/audit.mjs) with Node.js supporting `node:util.parseArgs`. Resolve the script relative to this skill, regardless of the project working directory. Offline reporting needs only Node. Live measurement also needs a trusted Lighthouse CLI installation, a compatible version of Node and Chrome or Chromium. Set `CHROME_PATH` if discovery fails.

Use the project's pinned Lighthouse version when available. Otherwise, when dependency installation is authorized, install a compatible release in a private tools directory outside the repository. For example, run `npm install --prefix ./audit-tools --no-save --no-audit --no-fund lighthouse` in an empty scratch directory. Keep that version for the whole comparison. Check the selected package's `bin` entry for the path to the CLI JavaScript file. Supply that file via `--cli` or the `LIGHTHOUSE_CLI` environment variable. Avoid command wrappers such as `.cmd`.

The examples below assume the current directory is the private scratch directory, a copy of the skill is in `./lighthouse-optimizer`, and the preview is already running. Substitute the actual script path, CLI file and route. Each run needs a **new** output directory under an existing parent. Quote paths and URLs.

```sh
node ./lighthouse-optimizer/scripts/audit.mjs run "http://127.0.0.1:8080/" --cli "./audit-tools/node_modules/lighthouse/cli/index.js" --out "./before"
# Rebuild the improved version and serve the same route again.
node ./lighthouse-optimizer/scripts/audit.mjs run "http://127.0.0.1:8080/" --cli "./audit-tools/node_modules/lighthouse/cli/index.js" --out "./after"
node ./lighthouse-optimizer/scripts/audit.mjs compare "./before" "./after"
node ./lighthouse-optimizer/scripts/audit.mjs report "./before/mobile-0001.report.json"
```

- `run` defaults to three sequential runs per profile, alternating mobile defaults and the desktop preset. Use `--device mobile` or `--device desktop` for one profile and `--runs 1` for a quick diagnostic. Keep the requested final sample size or explain limitations. A run saves HTML and JSON plus a small hidden file recording the expected set. Respect the site's load budget.
- `report` accepts one file or a directory of JSON reports. Keep unrelated files and JSON summaries outside these folders. An interrupted batch can be investigated file by file. Do not pass a partial batch off as complete.
- `compare` shows after minus before for each median. Category scores are on a 0–100 scale. Durations are milliseconds and CLS is unitless. Lower timing and shift values are better. A missing metric yields a null median. Weighted failure counts identify recurring issues. Individual audit scores in the diagnostics use Lighthouse's 0–1 scale.
- The helper checks route, profile, browser and measurement settings reported in each file. It cannot prove equivalent hardware, application state, build, cache or data. Review `warningsPerRun`, `settingsToReview`, destination changes and differing sample counts. Check coverage before claiming success. If settings differ, report the results separately or rerun under matched conditions. Keep raw reports private because they may contain screenshots, headers and user data.

## Manual measurement and interpretation

Use Lighthouse in DevTools or the project's existing runner when the helper does not fit. Keep navigation mode, profile, throttling, storage reset, browser version, build mode and target state comparable. Run on a quiet machine with a cold browser cache and a consistent server state. Preserve the standard audit categories. Keep a site's normal consent behavior and third-party traffic.

Record FCP, LCP, Speed Index, TBT and CLS when available, plus the scored category values in each run. Use the median and show the spread. If a proposed gain is smaller than run-to-run variation, interleave comparable before/after builds and inspect traces before claiming a win. Distinguish simulated timings from observed trace timings. For interactions, inspect the actual user flow and field INP where available. Lab TBT cannot establish a field INP result.

Use `fetchTimes` to spot stale samples. Each `crawlChecks` entry is the result of the `is-crawlable` audit. A pass does not establish that a search engine has indexed the URL. If the result conflicts with the intended indexing policy, check the original response, deployment and date.

For a specific failing audit, find its ID in `categories[category].auditRefs`, then inspect `audits[id]` for its score mode, explanation, details, selectors and resources. Look at the exact run corresponding to a bad result. Diagnostic savings can overlap and cannot be added directly to predict a score.
