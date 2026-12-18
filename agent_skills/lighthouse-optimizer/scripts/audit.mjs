#!/usr/bin/env node
// Only "run" starts an explicitly chosen CLI. JSON analysis is offline.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const help = `node audit.mjs run URL --out NEW_DIR [--cli FILE] [--device both|mobile|desktop] [--runs 3]
node audit.mjs report FILE_OR_DIR
node audit.mjs compare BEFORE AFTER

Run with a trusted Lighthouse CLI JavaScript entry point (--cli or LIGHTHOUSE_CLI)
and Chrome. Use a fresh parent directory outside the project for private reports.
Report and compare read local Lighthouse or PageSpeed API JSON, one route at a time.
All commands write JSON to stdout. Progress and errors go to stderr.`;

const metricIds = {
  FCP_ms: 'first-contentful-paint', LCP_ms: 'largest-contentful-paint',
  TBT_ms: 'total-blocking-time', CLS: 'cumulative-layout-shift', SI_ms: 'speed-index',
};
const fail = message => { throw new Error(message); };
const sorted = xs => [...xs].sort();
const fingerprint = value => createHash('sha256').update(JSON.stringify(value,
  (_, v) => v && typeof v === 'object' && !Array.isArray(v)
    ? Object.fromEntries(sorted(Object.keys(v)).map(k => [k, v[k]])) : v
)).digest('hex');

function webUrl(value) {
  let url;
  try { url = new URL(value); } catch { fail('Expected an absolute HTTP(S) URL.'); }
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password)
    fail('Use HTTP(S) without embedded credentials.');
  return url.href;
}

function readReport(file) {
  let data;
  try { data = JSON.parse(readFileSync(file, 'utf8').replace(/^\uFEFF/, '')); }
  catch { fail('Cannot read report JSON. Check the file and its encoding.'); }
  const r = data?.lighthouseResult ?? data;
  if (r?.runtimeError) fail('Lighthouse reported a runtime error. Inspect the original report.');
  const c = r?.configSettings;
  const device = c?.formFactor;
  if (!['desktop', 'mobile'].includes(device) || !r.lighthouseVersion ||
      !r.audits || !Object.keys(r.categories ?? {}).length)
    fail('Expected a Lighthouse navigation report or a PageSpeed API response.');
  const requested = webUrl(r.requestedUrl);
  const final = webUrl(r.finalDisplayedUrl || r.finalUrl || r.mainDocumentUrl);
  const status = r.audits['http-status-code'];
  if (status?.score === 0 || status?.scoreDisplayMode === 'error')
    fail('The audited page returned an HTTP error. Check the destination.');
  const categories = Object.keys(r.categories);
  const scores = Object.fromEntries(categories.map(id => {
    const score = r.categories[id]?.score;
    if (!Array.isArray(r.categories[id]?.auditRefs)) fail('Missing category audit references.');
    if (score !== null && !(Number.isFinite(score) && score >= 0 && score <= 1))
      fail('Invalid category score.');
    return [id, score === null ? null : Number((score * 100).toPrecision(12))];
  }));
  const metrics = Object.fromEntries(Object.entries(metricIds).map(([key, id]) => {
    const n = r.audits[id]?.numericValue;
    return [key, Number.isFinite(n) ? n : null];
  }));
  const issues = [];
  for (const id of categories) {
    for (const ref of r.categories[id].auditRefs ?? []) {
      if (!(ref.weight > 0)) continue;
      const audit = r.audits[ref.id];
      if (!audit || audit.scoreDisplayMode === 'error')
        issues.push({ category: id, id: ref.id, error: true });
      else if (Number.isFinite(audit.score) && audit.score < 1)
        issues.push({ category: id, id: ref.id, weight: ref.weight, score: audit.score });
    }
  }
  // Hash settings and route identity. Never echo URLs, cookies, headers or page content.
  const settings = ['throttlingMethod', 'throttling', 'screenEmulation', 'emulatedUserAgent',
    'locale', 'disableStorageReset', 'clearStorageTypes', 'blockedUrlPatterns', 'extraHeaders',
    'onlyAudits', 'skipAudits', 'onlyCategories', 'channel', 'usePassiveGathering',
    'ignoreStatusCode', 'precomputedLanternData', 'maxWaitForLoad', 'maxWaitForFcp'];
  const signature = fingerprint([requested, final, device, r.lighthouseVersion,
    r.environment?.hostUserAgent, sorted(categories), settings.map(k => c[k])]);
  const review = [];
  if (c.onlyCategories?.length || c.onlyAudits?.length || c.skipAudits?.length) review.push('filtered audits');
  if (c.blockedUrlPatterns?.length) review.push('blocked requests');
  if (c.disableStorageReset) review.push('retained storage');
  if (c.extraHeaders && Object.keys(c.extraHeaders).length) review.push('custom headers');
  if (c.ignoreStatusCode) review.push('ignored HTTP status');
  const crawl = r.audits['is-crawlable']?.score;
  const time = Date.parse(r.fetchTime);
  return { device, signature, route: fingerprint(requested), review,
    version: r.lighthouseVersion, changedDestination: requested !== final,
    fetchTime: Number.isFinite(time) ? new Date(time).toISOString() : null,
    crawlCheck: crawl === 1 ? 'pass' : crawl === 0 ? 'fail' : 'unknown',
    warnings: r.runWarnings?.length ?? 0, scores, metrics, issues };
}

function stats(series) {
  if (series.some(x => x === null)) return { median: null, runs: series };
  const ordered = [...series].sort((a, b) => a - b);
  const mid = Math.floor(series.length / 2);
  const median = series.length % 2 ? ordered[mid] : (ordered[mid - 1] + ordered[mid]) / 2;
  return { median, min: ordered[0], max: ordered.at(-1), runs: series };
}

function summarize(runs) {
  const first = runs[0];
  if (runs.some(r => r.signature !== first.signature))
    fail('Incompatible runs. Check URLs, redirects, profiles, versions, categories and settings.');
  const aggregate = field => Object.fromEntries(Object.keys(first[field])
    .map(key => [key, stats(runs.map(r => r[field][key]))]));
  const problems = new Map();
  for (const run of runs) for (const issue of run.issues) {
    const key = JSON.stringify([issue.category, issue.id]);
    const item = problems.get(key) ?? { category: issue.category, id: issue.id, failures: 0, errors: 0 };
    if (issue.error) item.errors++;
    else {
      item.failures++;
      item.weight = issue.weight;
      item.lowestScore = Math.min(item.lowestScore ?? 1, issue.score);
    }
    problems.set(key, item);
  }
  return { version: first.version, count: runs.length, changedDestination: first.changedDestination,
    fetchTimes: runs.map(r => r.fetchTime), crawlChecks: runs.map(r => r.crawlCheck),
    settingsToReview: [...new Set(runs.flatMap(r => r.review))],
    warningsPerRun: runs.map(r => r.warnings), scores: aggregate('scores'),
    metrics: aggregate('metrics'), weightedAuditsToReview: [...problems.values()] };
}

function collect(path) {
  const files = statSync(path).isDirectory()
    ? sorted(readdirSync(path).filter(f => f.endsWith('.json'))).map(f => join(path, f))
    : [path];
  if (!files.length) fail('No JSON reports found.');
  const manifest = join(path, '.audit-plan');
  if (existsSync(manifest)) {
    const { devices, count } = JSON.parse(readFileSync(manifest, 'utf8'));
    if (files.length !== count * devices.length) fail('Incomplete or mixed run directory.');
    const names = new Set(files);
    for (let i = 1; i <= count; i++) for (const d of devices) {
      if (!names.has(join(path, runName(d, i) + '.report.json'))) fail('Missing a planned run.');
    }
  }
  const runs = files.map(readReport);
  if (runs.some(r => r.route !== runs[0].route))
    fail('Mixed requested URLs. Use a separate directory per route.');
  const groups = {};
  for (const run of runs) (groups[run.device] ??= []).push(run);
  return groups;
}

function results(groups) {
  return Object.fromEntries(Object.entries(groups).map(([k, runs]) => [k, summarize(runs)]));
}

function compare(before, after) {
  const a = results(before), b = results(after);
  if (sorted(Object.keys(a)).join() !== sorted(Object.keys(b)).join())
    fail('Different sets of device profiles.');
  return Object.fromEntries(Object.keys(a).map(device => {
    if (before[device][0].signature !== after[device][0].signature)
      fail('Incompatible ' + device + ' reports. Compare each environment separately.');
    const delta = field => Object.fromEntries(Object.entries(a[device][field]).map(([key, x]) => {
      const y = b[device][field][key];
      return [key, x.median === null || y.median === null ? null : +(y.median - x.median).toFixed(5)];
    }));
    return [device, { before: a[device], after: b[device],
      sampleCountsDiffer: a[device].count !== b[device].count,
      medianChange: { scores: delta('scores'), metrics: delta('metrics') } }];
  }));
}

const runName = (device, i) => device + '-' + String(i).padStart(4, '0');

function run(target, options) {
  const url = webUrl(target);
  const cli = options.cli || process.env.LIGHTHOUSE_CLI;
  if (!cli || !statSync(cli).isFile()) fail('Supply --cli with a trusted Lighthouse CLI JavaScript file.');
  const count = Number(options.runs ?? 3);
  if (!Number.isSafeInteger(count) || count < 1) fail('--runs must be a positive integer.');
  const device = options.device ?? 'both';
  if (!['both', 'mobile', 'desktop'].includes(device)) fail('Invalid --device.');
  const devices = device === 'both' ? ['mobile', 'desktop'] : [device];
  if (!options.out) fail('--out must name a new directory.');
  const dir = resolve(options.out);
  mkdirSync(dir, { mode: 0o700 });
  writeFileSync(join(dir, '.audit-plan'), JSON.stringify({ devices, count }), { flag: 'wx' });
  const groups = {};
  for (let i = 1; i <= count; i++) for (const d of devices) {
    const base = runName(d, i);
    console.error('Measuring ' + d + ' ' + i + '/' + count);
    const args = [resolve(cli), url, '--quiet', '--output=json', '--output=html',
      '--output-path=' + base, '--chrome-flags=--headless'];
    if (d === 'desktop') args.push('--preset=desktop');
    const proc = spawnSync(process.execPath, args, { cwd: dir, stdio: 'inherit', shell: false, windowsHide: true });
    if (proc.error || proc.status !== 0) fail('Lighthouse failed. Inspect stderr and the partial run directory.');
    const report = readReport(join(dir, base + '.report.json'));
    if (report.device !== d) fail('Unexpected form factor in report.');
    (groups[d] ??= []).push(report);
  }
  return results(groups);
}

function main() {
  const [action, ...args] = process.argv.slice(2);
  if (!action || action === '--help' || action === 'help') return console.log(help);
  const options = action === 'run' ? Object.fromEntries(['out', 'cli', 'runs', 'device']
    .map(k => [k, { type: 'string' }])) : {};
  const { positionals, values } = parseArgs({ args, options, allowPositionals: true });
  if (action === 'run' && positionals.length === 1) return run(positionals[0], values);
  if (action === 'report' && positionals.length === 1) return results(collect(positionals[0]));
  if (action === 'compare' && positionals.length === 2)
    return compare(collect(positionals[0]), collect(positionals[1]));
  fail(help);
}

try {
  const output = main();
  if (output) console.log(JSON.stringify(output, null, 2));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
