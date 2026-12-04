import assert from 'assert';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { execFileSync } from 'child_process';
import { fileURLToPath } from 'url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'excaliflow-mcp-test-'));

async function run() {
  console.log('--- ExcaliFlow MCP App End-to-End Verification ---');
  const transport = new StdioClientTransport({
    command: 'node',
    args: [path.join(__dirname, 'server.mjs'), `--data_dir=${tmpDataDir}`],
    stderr: 'pipe'
  });

  const client = new Client({ name: 'excaliflow-verifier', version: '1.0.0' }, { capabilities: {} });
  await client.connect(transport);

  // 1. Verify tools/list & Antigravity MCP App _meta entrypoints
  const { tools } = await client.listTools();
  const byName = new Map(tools.map(t => [t.name, t]));
  for (const reqTool of ['open_excaliflow', 'draw_diagram', 'patch_diagram', 'pulse_flow', 'app_save_diagram', 'app_list_diagrams']) {
    assert(byName.has(reqTool), `Missing expected MCP tool: ${reqTool}`);
  }
  const openMeta = byName.get('open_excaliflow')._meta;
  assert.strictEqual(openMeta?.ui?.resourceUri, 'ui://excaliflow/app.html', 'open_excaliflow must declare ui:// resourceUri');
  const entrypoints = openMeta?.['com.google.antigravity/ui']?.entrypoints || [];
  assert(entrypoints.some(e => e.type === 'aux_pane' && e.title === 'ExcaliFlow'), 'Must declare aux_pane entrypoint');
  assert(entrypoints.some(e => e.type === 'global' && e.title === 'ExcaliFlow'), 'Must declare global sidebar entrypoint');
  assert.deepStrictEqual(byName.get('app_save_diagram')._meta?.ui?.visibility, ['app'], 'app_save_diagram must be app-only');
  console.log('[PASS] 1. MCP tools & Antigravity aux_pane/global/app-only _meta verified');

  // 2. Verify UI resource returns single-file HTML with MIME text/html;profile=mcp-app
  const { resources } = await client.listResources();
  const appRes = resources.find(r => r.uri === 'ui://excaliflow/app.html');
  assert(appRes, 'ui://excaliflow/app.html resource must be listed');
  assert.strictEqual(appRes.mimeType, 'text/html;profile=mcp-app', 'Resource MIME type must be text/html;profile=mcp-app');
  const readRes = await client.readResource({ uri: 'ui://excaliflow/app.html' });
  const html = readRes.contents?.[0]?.text || '';
  assert(html.includes('Excaliflow') && html.includes('mcpActionBar') && html.length < 10 * 1024 * 1024, 'Bundled MCP App HTML must be non-empty, include bridge UI, and stay well under 10 MiB');
  console.log(`[PASS] 2. ui://excaliflow/app.html verified (${(Buffer.byteLength(html) / 1024).toFixed(1)} KiB)`);

  // 3. Verify open_excaliflow works with empty {} args (required for + menu & sidebar entrypoints)
  const emptyOpen = await client.callTool({ name: 'open_excaliflow', arguments: {} });
  assert(Array.isArray(emptyOpen.structuredContent?.diagram?.elements), 'open_excaliflow({}) must return a valid blank canvas diagram');
  assert(emptyOpen.structuredContent?.openUrl?.startsWith('http://127.0.0.1:'), 'Must return live localhost openUrl');
  console.log('[PASS] 3. open_excaliflow({}) entrypoint launch verified');

  // 4. Verify draw_diagram (inline animated draw-in), zones & automatic layered layout
  const drawn = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Live Agent MCP Flow',
      direction: 'LR',
      nodes: [
        { id: 'n1', text: 'Antigravity\nPrompt', type: 'ellipse', color: '#0070f3' },
        { id: 'n2', text: 'MCP Tool\nRouter', type: 'diamond', color: '#7928ca' },
        { id: 'n3', text: 'ExcaliFlow\nCanvas', type: 'rectangle', color: '#10b981' }
      ],
      edges: [
        { from: 'n1', to: 'n2' },
        { from: 'n2', to: 'n3', label: 'routed' }
      ],
      zones: [
        { id: 'z1', label: 'Runtime Layer', nodeIds: ['n2', 'n3'], color: '#7928ca' }
      ]
    }
  });
  const scDraw = drawn.structuredContent;
  assert.strictEqual(scDraw.animateDrawIn, true, 'draw_diagram must trigger animated draw-in');
  assert.strictEqual(scDraw.diagram.elements.length, 6, '1 zone + 3 nodes + 2 arrows = 6 elements');
  assert(scDraw.diagram.elements[0].type === 'zone', 'Zone backdrop must be ordered behind nodes');
  const n1 = scDraw.diagram.elements.find(e => e.id === 'n1');
  const n2 = scDraw.diagram.elements.find(e => e.id === 'n2');
  const n3 = scDraw.diagram.elements.find(e => e.id === 'n3');
  assert(n1.x < n2.x && n2.x < n3.x, 'Auto-layout must arrange nodes left-to-right by depth');
  const drawnArrows = scDraw.diagram.elements.filter(e => e.type === 'arrow');
  assert.strictEqual(drawnArrows.find(e => e.endBinding.elementId === 'n3').label, 'routed', 'Edge labels must reach the arrow');
  assert.strictEqual(drawnArrows.find(e => e.endBinding.elementId === 'n2').label, '', 'Unlabeled edges stay unlabeled');
  console.log('[PASS] 4. draw_diagram auto-layout, zones, edge labels & animated draw-in verified');

  // 5. Verify patch_diagram & pulse_flow live updates
  const patched = await client.callTool({
    name: 'patch_diagram',
    arguments: {
      diagramId: scDraw.diagramId,
      addNodes: [{ id: 'n4', text: 'Animated SVG\nExport', type: 'rectangle', color: '#f59e0b' }],
      addEdges: [{ from: 'n3', to: 'n4' }]
    }
  });
  assert.strictEqual(patched.structuredContent.diagram.elements.length, 8, 'Patch must add 1 node + 1 arrow');
  assert.strictEqual(patched.structuredContent.animateElementIds.length, 2, 'Patch must animate only newly added items');

  const pulsed = await client.callTool({
    name: 'pulse_flow',
    arguments: { diagramId: scDraw.diagramId, nodeIds: ['n1'], message: 'Request wave' }
  });
  assert.deepStrictEqual(pulsed.structuredContent.pulseNodeIds, ['n1'], 'pulse_flow must pass pulseNodeIds');
  console.log('[PASS] 5. patch_diagram incremental animation & pulse_flow verified');

  // 6. Verify app-only save/list & standalone HTTP bridge GET/PUT round-trip
  const openUrl = patched.structuredContent.openUrl;
  const pageRes = await fetch(openUrl);
  assert.strictEqual(pageRes.status, 200, 'Standalone bridge URL must serve index.html (200)');
  const pageText = await pageRes.text();
  assert(pageText.includes('Excaliflow'), 'Bridge root must serve ExcaliFlow HTML');

  const apiUrl = new URL(`/api/diagram/${scDraw.diagramId}`, openUrl).toString();
  const apiGet = await fetch(apiUrl);
  assert.strictEqual(apiGet.status, 200, 'GET /api/diagram/:id must return 200');
  const apiJson = await apiGet.json();
  assert.strictEqual(apiJson.diagram.elements.length, 8, 'Bridge API must return latest patched diagram');

  const apiPut = await fetch(apiUrl, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: 'Edited in Browser', diagram: apiJson.diagram })
  });
  assert.strictEqual(apiPut.status, 200, 'PUT /api/diagram/:id must persist standalone edits');

  const listed = await client.callTool({ name: 'app_list_diagrams', arguments: {} });
  assert(listed.structuredContent.diagrams.some(d => d.diagramId === scDraw.diagramId && d.title === 'Edited in Browser'), 'Standalone PUT edit must reflect in MCP server storage');
  console.log('[PASS] 6. Standalone "Open in ExcaliFlow" HTTP bridge & 2-way persistence verified');

  // 7. General Multi-Topology Stress Test (8 distinct archetypes: zero node overlaps, zero zone overlaps,
  //    zero outer-arrow collisions, bidirectional bowing, same-layer siblings, auto-aspect LR<->TB, isolated stickies, TB patch)
  const boxesOverlap = (a, b, pad = 0) =>
    a.x - pad < b.x + b.width &&
    a.x + a.width + pad > b.x &&
    a.y - pad < b.y + b.height &&
    a.y + a.height + pad > b.y;

  const verifyDiagramInvariants = (label, elements) => {
    const nodes = elements.filter(e => e.type !== 'arrow' && e.type !== 'zone');
    const zones = elements.filter(e => e.type === 'zone');
    const arrows = elements.filter(e => e.type === 'arrow');
    const nodeMap = new Map(nodes.map(n => [n.id, n]));

    // 7a. Zero node-vs-node overlap
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        assert(!boxesOverlap(nodes[i], nodes[j], 2), `[${label}] Nodes ${nodes[i].id} and ${nodes[j].id} overlap`);
      }
    }
    // 7b. Zero zone-vs-zone overlap
    for (let i = 0; i < zones.length; i++) {
      for (let j = i + 1; j < zones.length; j++) {
        assert(!boxesOverlap(zones[i], zones[j], 0), `[${label}] Zones ${zones[i].id} and ${zones[j].id} overlap`);
      }
    }
    // 7c. Refined stroke roughness on all generated elements
    for (const el of [...nodes, ...arrows]) {
      assert((el.roughness ?? 0) <= 0.5, `[${label}] Element ${el.id} roughness ${el.roughness} exceeds smooth gallery threshold`);
    }
    // 7d. Zero outer-routed feedback/skip curves intersecting non-endpoint boxes
    for (const arr of arrows) {
      if (!arr.startBinding?.lockSide) continue;
      const fromEl = nodeMap.get(arr.startBinding.elementId);
      const toEl = nodeMap.get(arr.endBinding?.elementId);
      if (!fromEl || !toEl) continue;
      const sidePt = (el, side) => {
        const cx = el.x + el.width / 2, cy = el.y + el.height / 2;
        if (side === 'right') return { x: el.x + el.width + 5, y: cy };
        if (side === 'left') return { x: el.x - 5, y: cy };
        if (side === 'bottom') return { x: cx, y: el.y + el.height + 5 };
        return { x: cx, y: el.y - 5 };
      };
      const p0 = sidePt(fromEl, arr.startBinding.side);
      const p1 = sidePt(toEl, arr.endBinding.side);
      const dx = p1.x - p0.x, dy = p1.y - p0.y;
      const len = Math.hypot(dx, dy) || 1;
      const cpx = (p0.x + p1.x) / 2 + (-dy / len) * (arr.curveOffset || 0);
      const cpy = (p0.y + p1.y) / 2 + (dx / len) * (arr.curveOffset || 0);
      const others = nodes.filter(n => n.id !== fromEl.id && n.id !== toEl.id);
      for (let s = 1; s < 24; s++) {
        const t = s / 24, mt = 1 - t;
        const x = mt * mt * p0.x + 2 * mt * t * cpx + t * t * p1.x;
        const y = mt * mt * p0.y + 2 * mt * t * cpy + t * t * p1.y;
        for (const box of others) {
          assert(!(x > box.x && x < box.x + box.width && y > box.y && y < box.y + box.height),
            `[${label}] Routed arrow ${arr.id} intersects node ${box.id} at (${Math.round(x)}, ${Math.round(y)})`);
        }
      }
    }
  };

  // Topology A: 7-node ReAct loop with 2 feedback cycles & bad cross-diagram zone
  const reactRes = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'ReAct Loop Stress Test',
      direction: 'LR',
      nodes: [
        { id: 'goal', type: 'ellipse', text: 'User Goal\nPrompt & constraints', color: '#0070f3' },
        { id: 'llm', type: 'rectangle', text: 'LLM Reasoning Core\nPlan, think & decide', color: '#7928ca', fillStyle: 'hachure' },
        { id: 'decide', type: 'diamond', text: 'Need a Tool?\nAct or finish', color: '#7928ca' },
        { id: 'tool', type: 'rectangle', text: 'Tool Execution\nAPIs, code & DB', color: '#10b981' },
        { id: 'final', type: 'ellipse', text: 'Final Output\nVerified result', color: '#10b981' },
        { id: 'obs', type: 'rectangle', text: 'Observe & Reflect\nVerify & update', color: '#f59e0b' },
        { id: 'mem', type: 'ellipse', text: 'Memory & Context\nHistory + RAG', color: '#06b6d4' }
      ],
      edges: [
        { from: 'goal', to: 'llm' }, { from: 'llm', to: 'decide' },
        { from: 'decide', to: 'tool' }, { from: 'decide', to: 'final' },
        { from: 'tool', to: 'obs' }, { from: 'obs', to: 'llm' },
        { from: 'obs', to: 'mem' }, { from: 'mem', to: 'llm' }
      ],
      zones: [
        { id: 'z_bad', label: 'Bad Span', nodeIds: ['goal', 'mem'], color: '#0070f3' },
        { id: 'z_core', label: 'Reasoning Core', nodeIds: ['llm', 'decide'], color: '#7928ca' }
      ]
    }
  });
  verifyDiagramInvariants('ReAct Loop', reactRes.structuredContent.diagram.elements);
  assert(!reactRes.structuredContent.diagram.elements.some(e => e.id === 'z_bad'), 'Cross-diagram bad zone must be rejected');

  // Topology B: 1->6 Hub-and-Spoke Star (TB requested -> auto-switches to LR so row doesn't stretch >1200px)
  const starRes = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Event Bus Fan-Out',
      direction: 'TB',
      nodes: [
        { id: 'bus', type: 'diamond', text: 'Event Bus\nKafka Core', color: '#7928ca' },
        { id: 's1', text: 'Billing Service\nInvoices', color: '#0070f3' },
        { id: 's2', text: 'Email Worker\nNotifications', color: '#10b981' },
        { id: 's3', text: 'Analytics\nClickHouse', color: '#06b6d4' },
        { id: 's4', text: 'Audit Log\nImmutable S3', color: '#f59e0b' },
        { id: 's5', text: 'Search Index\nOpenSearch', color: '#ef4444' },
        { id: 's6', text: 'Fraud Engine\nRisk Score', color: '#7928ca' }
      ],
      edges: ['s1', 's2', 's3', 's4', 's5', 's6'].map(id => ({ from: 'bus', to: id }))
    }
  });
  verifyDiagramInvariants('Star Hub-and-Spoke', starRes.structuredContent.diagram.elements);
  const busNode = starRes.structuredContent.diagram.elements.find(e => e.id === 'bus');
  const s1Node = starRes.structuredContent.diagram.elements.find(e => e.id === 's1');
  assert(busNode.x < s1Node.x, 'Wide 1->6 star must auto-switch to LR for readable aspect ratio');

  // Topology C: 4-Node Pure Cycle (no zero-inDegree root)
  const cycleRes = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'CI/CD Continuous Cycle',
      nodes: [
        { id: 'plan', text: 'Plan\nSpec & Design' },
        { id: 'build', text: 'Build\nCompile & Test' },
        { id: 'ship', text: 'Deploy\nCanary Rollout' },
        { id: 'learn', text: 'Observe\nMetrics & Alerts' }
      ],
      edges: [
        { from: 'plan', to: 'build' }, { from: 'build', to: 'ship' },
        { from: 'ship', to: 'learn' }, { from: 'learn', to: 'plan' }
      ]
    }
  });
  verifyDiagramInvariants('Pure Cycle', cycleRes.structuredContent.diagram.elements);

  // Topology D: Bidirectional Request/Response pairs + Same-Layer Sibling Edge + Isolated Sticky Note
  const bidirRes = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Auth Handshake & Notes',
      direction: 'TB',
      nodes: [
        { id: 'web', type: 'ellipse', text: 'Web App\nBrowser' },
        { id: 'auth', text: 'Auth Service\nOAuth2 JWT' },
        { id: 'cache', type: 'ellipse', text: 'Redis Cache\nSession TTL' },
        { id: 'note', type: 'sticky', text: 'SLA Target: p99 under 40ms with automatic failover' }
      ],
      edges: [
        { from: 'web', to: 'auth' },
        { from: 'auth', to: 'web' },
        { from: 'web', to: 'cache' },
        { from: 'auth', to: 'cache' }
      ]
    }
  });
  const bidirEls = bidirRes.structuredContent.diagram.elements;
  verifyDiagramInvariants('Bidirectional + Sibling + Sticky', bidirEls);
  const webToAuth = bidirEls.find(e => e.type === 'arrow' && e.startBinding?.elementId === 'web' && e.endBinding?.elementId === 'auth');
  const authToWeb = bidirEls.find(e => e.type === 'arrow' && e.startBinding?.elementId === 'auth' && e.endBinding?.elementId === 'web');
  assert(webToAuth && authToWeb && !authToWeb.startBinding.lockSide && webToAuth.curveOffset >= 24 && authToWeb.curveOffset >= 24,
    'Adjacent bidirectional pair must bow symmetrically apart rather than overlapping or jumping to outer gutter');
  const noteEl = bidirEls.find(e => e.id === 'note');
  const authEl = bidirEls.find(e => e.id === 'auth');
  assert(noteEl.y > authEl.y + authEl.height, 'Isolated sticky note must sit neatly below connected graph');
  assert(noteEl.text.includes('\n'), 'Long single-line label must auto-wrap cleanly onto 2 lines');

  // Topology E: Patch onto TB diagram places new node cleanly below (not far right!) with smooth roughness
  const tbPatched = await client.callTool({
    name: 'patch_diagram',
    arguments: {
      diagramId: reactRes.structuredContent.diagramId,
      addNodes: [{ id: 'audit', text: 'Audit Sink\nCompliance Log', color: '#171717' }],
      addEdges: [{ from: 'mem', to: 'audit' }]
    }
  });
  verifyDiagramInvariants('TB Patched', tbPatched.structuredContent.diagram.elements);
  const memAfter = tbPatched.structuredContent.diagram.elements.find(e => e.id === 'mem');
  const auditAfter = tbPatched.structuredContent.diagram.elements.find(e => e.id === 'audit');
  assert(auditAfter.y > memAfter.y + memAfter.height, 'Patching a TB diagram must place new nodes below existing tiers');
  console.log('[PASS] 7. Multi-topology stress test (ReAct loop, 1->6 Star, Pure Cycle, Bidirectional, Siblings, Isolated Stickies, TB Patch) verified');

  // 8. Round 1 EGM Regression Suite (strict ID lookup, non-ASCII safeId, lenient schema normalization,
  //    heterogeneous multi-node patch, adjacent same-layer zones, same-row skip edge, parallel multi-edges,
  //    app_load_diagram revision check, resources/read _meta.ui, offline font-only bundle, HTTP 404/413)
  assert(readRes.contents?.[0]?._meta?.ui?.prefersBorder === false, 'resources/read contents[0] must include _meta.ui');
  assert(html.includes('data:font/woff2;base64,') && !html.includes('https://esm.sh/@excalidraw'), 'Bundled HTML must inline Excalifont without remote esm.sh @font-face override');

  const missingPatch = await client.callTool({ name: 'patch_diagram', arguments: { diagramId: 'does_not_exist_xyz', removeNodeIds: ['n1'] } });
  assert.strictEqual(missingPatch.isError, true, 'patch_diagram with missing explicit diagramId must return isError: true');

  const missingPulse = await client.callTool({ name: 'pulse_flow', arguments: { diagramId: scDraw.diagramId, nodeIds: ['nonexistent_node'] } });
  assert.strictEqual(missingPulse.isError, true, 'pulse_flow with only unknown nodeIds must return isError: true');

  const missingHttp = await fetch(new URL('/api/diagram/nonexistent_xyz_404', openUrl).toString());
  assert.strictEqual(missingHttp.status, 404, 'GET /api/diagram/:missing must return 404 instead of unrelated diagram');

  const tooBigPut = await fetch(apiUrl, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: 'x'.repeat(1024 * 1024 + 64) });
  assert.strictEqual(tooBigPut.status, 413, 'PUT /api/diagram/:id > 1 MiB must return 413');

  // Non-ASCII safeId collision prevention
  const cjkA = await client.callTool({ name: 'draw_diagram', arguments: { diagramId: '設計1', title: 'Design A', nodes: [{ id: 'a', text: '日本語ノード' }] } });
  const cjkB = await client.callTool({ name: 'draw_diagram', arguments: { diagramId: '構成1', title: 'Design B', nodes: [{ id: 'b', text: '構成ノード' }] } });
  assert.notStrictEqual(cjkA.structuredContent.diagramId, cjkB.structuredContent.diagramId, 'Distinct non-ASCII IDs must never collide in safeId');

  // Lenient alias/color normalization + adjacent same-layer zones + same-row skip edge + parallel multi-edges
  const advRes = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Edge Case Showcase',
      direction: 'TB',
      nodes: [
        { id: 'r', type: 'box', text: 'Entry', color: '#0070F3' },
        { id: 'a', type: 'service', text: 'Service A\nPrimary', color: 'purple' },
        { id: 'b', type: 'database', text: 'Service B\nReplica', color: '#3b82f6' },
        { id: 'c', type: 'note', text: 'Service C\nAudit', color: 'amber' }
      ],
      edges: [
        { from: 'r', to: 'a' },
        { from: 'r', to: 'a', strokeStyle: 'dashed' },
        { from: 'r', to: 'b' },
        { from: 'r', to: 'c' },
        { from: 'a', to: 'c' }
      ],
      zones: [
        { id: 'z_a', label: 'Zone A', nodeIds: ['a'] },
        { id: 'z_c', label: 'Zone C', nodeIds: ['c'] }
      ]
    }
  });
  const advEls = advRes.structuredContent.diagram.elements;
  verifyDiagramInvariants('Edge Case Showcase', advEls);
  assert.strictEqual(advEls.filter(e => e.type === 'zone').length, 2, 'Adjacent same-layer zones must BOTH render without overlapping/dropping');
  const parallelRA = advEls.filter(e => e.type === 'arrow' && e.startBinding?.elementId === 'r' && e.endBinding?.elementId === 'a');
  assert.strictEqual(parallelRA.length, 2, 'Parallel multi-edges must both exist');
  assert(Math.abs(parallelRA[0].curveOffset - parallelRA[1].curveOffset) >= 50, 'Parallel multi-edges must separate cleanly');
  const advText = advRes.content?.[0]?.text || '';
  assert(advText.includes('Nodes:') && advText.includes('Edges:') && advText.includes('Zones:'), 'Tool content must expose node, edge, and zone IDs for follow-up agent turns');

  // Heterogeneous 3-node multi-add patch must have ZERO overlaps
  const multiPatch = await client.callTool({
    name: 'patch_diagram',
    arguments: {
      diagramId: advRes.structuredContent.diagramId,
      addNodes: [
        { id: 'm1', type: 'rectangle', text: 'Short' },
        { id: 'm2', type: 'diamond', text: 'Very Wide Decision\nLong Subtitle Here' },
        { id: 'm3', type: 'rectangle', text: 'Tiny' }
      ],
      addEdges: [{ from: 'a', to: 'm1' }]
    }
  });
  verifyDiagramInvariants('Heterogeneous Multi-Node Patch', multiPatch.structuredContent.diagram.elements);

  // app_load_diagram revision check
  const rev = multiPatch.structuredContent.revision;
  const unchangedLoad = await client.callTool({ name: 'app_load_diagram', arguments: { diagramId: advRes.structuredContent.diagramId, sinceRevision: rev } });
  assert.strictEqual(unchangedLoad.structuredContent.unchanged, true, 'app_load_diagram with current sinceRevision must report unchanged');
  const freshLoad = await client.callTool({ name: 'app_load_diagram', arguments: { diagramId: advRes.structuredContent.diagramId, sinceRevision: rev - 1 } });
  assert(Array.isArray(freshLoad.structuredContent.diagram?.elements), 'app_load_diagram with older sinceRevision must return full diagram');
  console.log('[PASS] 8. Round 1 EGM regression suite (strict IDs, non-ASCII safeId, lenient schemas, multi-node patch, same-layer zones, same-row skip, parallel edges, app_load_diagram, offline font, HTTP 404/413) verified');

  // 9. Portable Antigravity plugin installer & generic MCP config printer
  const tmpPluginsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'excaliflow-plugin-test-'));
  try {
    const installerPath = path.resolve(__dirname, 'plugin', 'install-antigravity.mjs');
    execFileSync(process.execPath, [installerPath, `--plugin-dir=${tmpPluginsDir}`, '--skip-build'], { encoding: 'utf8' });
    const installedDir = path.join(tmpPluginsDir, 'excaliflow');
    const pJson = JSON.parse(fs.readFileSync(path.join(installedDir, 'plugin.json'), 'utf8'));
    const mJson = JSON.parse(fs.readFileSync(path.join(installedDir, 'mcp_config.json'), 'utf8'));
    assert.strictEqual(pJson.name, 'excaliflow', 'Installed plugin.json must declare excaliflow');
    assert(fs.existsSync(path.join(installedDir, 'assets', 'logo.svg')), 'Installed plugin must include assets/logo.svg');
    assert(fs.existsSync(mJson.mcpServers?.excaliflow?.command), 'mcp_config command must point to an existing Node binary');
    assert(fs.existsSync(mJson.mcpServers?.excaliflow?.args?.[0]), 'mcp_config args[0] must point to server.mjs');
    assert.strictEqual(mJson.mcpServers?.excaliflow?.args?.[1], '--data_dir=${PLUGIN_DATA}', 'mcp_config must wire PLUGIN_DATA');

    const printed = execFileSync(process.execPath, [installerPath, '--print-config', '--skip-build'], { encoding: 'utf8' });
    const jsonMatch = printed.match(/\{[\s\S]*\}/);
    assert(jsonMatch, '--print-config must output a valid JSON config block');
    const parsedPrinted = JSON.parse(jsonMatch[0]);
    assert(fs.existsSync(parsedPrinted.mcpServers?.excaliflow?.args?.[0]), '--print-config must point to server.mjs');

    execFileSync(process.execPath, [installerPath, '--uninstall', `--plugin-dir=${tmpPluginsDir}`], { encoding: 'utf8' });
    assert(!fs.existsSync(installedDir), '--uninstall must remove installed plugin directory');

    // Safety guard: empty --plugin-dir= must fail, and --uninstall must refuse dirs without plugin.json
    let emptyDirFailed = false;
    try {
      execFileSync(process.execPath, [installerPath, '--plugin-dir='], { stdio: 'pipe' });
    } catch {
      emptyDirFailed = true;
    }
    assert(emptyDirFailed, 'Empty --plugin-dir= must exit non-zero');

    const decoyDir = path.join(tmpPluginsDir, 'excaliflow');
    fs.mkdirSync(decoyDir, { recursive: true });
    let decoyRefused = false;
    try {
      execFileSync(process.execPath, [installerPath, '--uninstall', `--plugin-dir=${tmpPluginsDir}`], { stdio: 'pipe' });
    } catch {
      decoyRefused = true;
    }
    assert(decoyRefused && fs.existsSync(decoyDir), '--uninstall must refuse to remove directories missing plugin.json');
  } finally {
    fs.rmSync(tmpPluginsDir, { recursive: true, force: true });
  }
  console.log('[PASS] 9. Portable Antigravity plugin installer, --print-config, --uninstall & safety guards verified');

  // 10. Round 2 EGM regression suite: explicit open_excaliflow updates lastActiveDiagramId, HTTP 409/403 guards
  const diagA = await client.callTool({
    name: 'draw_diagram',
    arguments: { title: 'Diag A', nodes: [{ id: 'a1', text: 'Node A1' }], edges: [] }
  });
  const diagB = await client.callTool({
    name: 'draw_diagram',
    arguments: { title: 'Diag B', nodes: [{ id: 'b1', text: 'Node B1' }], edges: [] }
  });
  const idA = diagA.structuredContent.diagramId;
  const idB = diagB.structuredContent.diagramId;
  assert.notStrictEqual(idA, idB, 'Distinct titles should produce distinct diagram IDs');

  // Re-open A explicitly, then patch WITHOUT diagramId — must patch A (not B)
  await client.callTool({ name: 'open_excaliflow', arguments: { diagramId: idA } });
  const patchedA = await client.callTool({
    name: 'patch_diagram',
    arguments: { addNodes: [{ id: 'a2', text: 'Node A2' }] }
  });
  assert.strictEqual(patchedA.structuredContent.diagramId, idA, 'patch_diagram without diagramId must target explicitly reopened Diagram A');

  // HTTP bridge 409 optimistic concurrency & 403 cross-origin write guard
  const bridgeUrlA = new URL(patchedA.structuredContent.openUrl);
  const apiUrlA = `${bridgeUrlA.origin}/api/diagram/${encodeURIComponent(idA)}`;
  const stalePut = await fetch(apiUrlA, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title: 'Stale Write',
      expectedRevision: 1,
      diagram: { elements: [] }
    })
  });
  assert.strictEqual(stalePut.status, 409, 'PUT /api/diagram/:id with stale expectedRevision must return 409');
  const staleJson = await stalePut.json();
  assert.strictEqual(staleJson.staleRejected, true, '409 response must flag staleRejected: true');

  const crossOriginPut = await fetch(apiUrlA, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
    body: JSON.stringify({ title: 'Evil', diagram: { elements: [] } })
  });
  assert.strictEqual(crossOriginPut.status, 403, 'Cross-origin PUT to localhost bridge must be rejected with 403');
  console.log('[PASS] 10. Round 2 EGM regression suite (explicit open lastActive routing, HTTP 409 concurrency, HTTP 403 origin guard) verified');

  // 11. Single-window draw+pulse & messy cross-LLM prompt resilience suite
  const messyDraw = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Messy Random Prompt',
      direction: 'vertical',
      flowMode: 'glow',
      flowSpeed: 99,
      nodes: [
        { id: 'u', label: 'User', subtitle: 'Random Prompt', type: 'actor', color: 'sky', width: 0 },
        { id: 'r', title: 'Query Router', text: 'Query Router\nLine 2\nLine 3\nLine 4 overflow\nLine 5 overflow', type: 'gateway', fillStyle: 'sketch', color: 'emerald' },
        { id: 'db', label: 'Vector Store', type: 'database', color: 'teal' }
      ],
      edges: [
        { source: 'u', target: 'Query Router', curveType: 'orthogonal', strokeStyle: 'dash', label: 'ignored-extra-field' },
        { from: 'r', to: 'Vector Store', curveType: 'smooth' },
        { from: 'u', to: 'u' }
      ],
      zones: [
        { title: 'Empty Zone', nodeIds: [] },
        { text: 'Data Layer', nodeIds: ['Vector Store'] }
      ],
      pulseNodeIds: ['User'],
      pulseMessage: 'Query pulsing!'
    }
  });
  assert(!messyDraw.isError, 'Messy cross-LLM draw_diagram must succeed without Zod error');
  assert.deepStrictEqual(messyDraw.structuredContent.pulseNodeIds, ['u'], 'draw_diagram must resolve fuzzy pulseNodeIds ["User"] -> ["u"] in a single call');
  assert.strictEqual(messyDraw.structuredContent.animateDrawIn, true, 'draw_diagram with pulseNodeIds must still animate draw-in');
  assert.strictEqual(messyDraw.structuredContent.diagram.flowMode, 'neon', 'flowMode alias "glow" must normalize to "neon"');
  assert.strictEqual(messyDraw.structuredContent.diagram.flowSpeed, 5, 'Out-of-range flowSpeed 99 must clamp to 5.0');
  const messyRouter = messyDraw.structuredContent.diagram.elements.find(e => e.id === 'r');
  assert(messyRouter && messyRouter.text.split('\n').length <= 3, 'Verbose 5-line node text must cap cleanly at <=3 lines');
  verifyDiagramInvariants('Messy Random Prompt', messyDraw.structuredContent.diagram.elements);

  // patch_diagram with surface change, direction relayout, fuzzy updateNodes by title, and single-call pulseNodeIds
  const patchedMessy = await client.callTool({
    name: 'patch_diagram',
    arguments: {
      diagramId: messyDraw.structuredContent.diagramId,
      surface: 'dark',
      direction: 'horizontal',
      updateNodes: [{ id: 'Vector Store', color: 'amber', subtitle: 'HNSW Index' }],
      pulseNodeIds: ['Query Router']
    }
  });
  assert(!patchedMessy.isError, 'patch_diagram with surface + direction + fuzzy updateNodes + pulseNodeIds must succeed');
  assert.strictEqual(patchedMessy.structuredContent.diagram.canvasBg, '#000000', 'patch_diagram surface "dark" must map to #000000');
  assert.deepStrictEqual(patchedMessy.structuredContent.pulseNodeIds, ['r'], 'patch_diagram must resolve fuzzy pulseNodeIds ["Query Router"] -> ["r"]');
  verifyDiagramInvariants('Patched Messy Relayout', patchedMessy.structuredContent.diagram.elements);

  // Empty/blank draw_diagram must not crash
  const blankDraw = await client.callTool({ name: 'draw_diagram', arguments: { nodes: [] } });
  assert(!blankDraw.isError && Array.isArray(blankDraw.structuredContent.diagram.elements), 'draw_diagram with empty nodes[] must cleanly create a blank canvas');
  console.log('[PASS] 11. Single-window draw/patch+pulse & messy cross-LLM prompt resilience (aliases, passthrough, fuzzy node matching, relayout, surface patch, blank canvas) verified');

  // 12. Sequence diagrams and the black-and-white palette
  const seq = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      title: 'Appeal with human fallback',
      participants: [
        { id: 'creator', text: 'Creator', type: 'ellipse' },
        { id: 'agent', text: 'LLM Agent' },
        { id: 'ops', text: 'Ops Reviewer' }
      ],
      messages: [
        { from: 'creator', to: 'agent', label: 'submit appeal' },
        { from: 'agent', to: 'agent', label: 'check evidence' },
        { from: 'agent', to: 'ops', label: 'low confidence' },
        { from: 'ops', to: 'agent', label: 'decision + reason', reply: true },
        { from: 'agent', to: 'creator', label: 'result', reply: true },
        { from: 'agent', to: 'nobody', label: 'dropped' }
      ]
    }
  });
  assert(!seq.isError, 'Sequence draw_diagram must succeed');
  const seqEls = seq.structuredContent.diagram.elements;
  const heads = seqEls.filter(e => e.type !== 'arrow');
  assert.strictEqual(heads.length, 3, 'One header box per participant');
  assert(heads.every(h => h.y === heads[0].y && h.height === heads[0].height), 'Participant headers share one row and height');
  assert(heads[0].x < heads[1].x && heads[1].x < heads[2].x, 'Participants are laid out left to right in order');
  const lifes = seqEls.filter(e => e.id.startsWith('life_'));
  assert.strictEqual(lifes.length, 3, 'One lifeline per participant');
  assert(lifes.every(l => l.endArrowhead === null && l.strokeStyle === 'dashed' && l.flowEnabled === false), 'Lifelines are dashed plain lines without flow');
  const msgs = seqEls.filter(e => e.id.startsWith('msg_'));
  assert.strictEqual(msgs.length, 5, 'Messages to unknown participants are skipped');
  assert(/unknown participant/.test(seq.content[0].text), 'Skipped messages are reported as warnings');
  for (let i = 1; i < msgs.length; i++) assert(msgs[i].y > msgs[i - 1].y, 'Messages run top to bottom in order');
  assert.deepStrictEqual(msgs.map(m => m.label), ['submit appeal', 'check evidence', 'low confidence', 'decision + reason', 'result'], 'Message labels reach the arrows');
  assert.deepStrictEqual(msgs.map(m => m.strokeStyle), ['solid', 'solid', 'solid', 'dashed', 'dashed'], 'Replies are dashed');
  assert(msgs[1].x === msgs[1].x2 && msgs[1].y2 > msgs[1].y && msgs[1].curveOffset !== 0, 'A self-call is drawn as a loop on its own lifeline');
  const center = id => { const h = heads.find(n => n.id === id); return h.x + h.width / 2; };
  assert.strictEqual(msgs[0].x, center('creator'));
  assert.strictEqual(msgs[0].x2, center('agent'), 'Messages run between lifeline centers');
  const lastMsgY = Math.max(...msgs.map(m => Math.max(m.y, m.y2)));
  assert(lifes.every(l => l.y2 >= lastMsgY), 'Lifelines reach below the last message');
  const labelRoom = (a, b) => Math.abs(center(b) - center(a));
  assert(labelRoom('agent', 'ops') > 'low confidence'.length * 7, 'Columns leave room for message labels');

  const mono = await client.callTool({
    name: 'draw_diagram',
    arguments: {
      palette: 'mono',
      nodes: [{ id: 'a', text: 'Start', type: 'ellipse', color: '#0070f3' }, { id: 'b', text: 'OK?', type: 'diamond', color: '#ef4444' }],
      edges: [{ from: 'a', to: 'b', label: 'check' }],
      zones: [{ id: 'z', label: 'Layer', nodeIds: ['a'] }]
    }
  });
  assert(mono.structuredContent.diagram.elements.every(e => e.strokeColor === '#171717'), 'palette: mono inks every element in one color');
  const monoSeq = await client.callTool({ name: 'draw_diagram', arguments: { palette: 'mono', participants: [{ id: 'x' }, { id: 'y' }], messages: [{ from: 'x', to: 'y', label: 'ping' }] } });
  assert(monoSeq.structuredContent.diagram.elements.every(e => e.strokeColor === '#171717'), 'palette: mono applies to sequence diagrams too');
  console.log('[PASS] 12. Sequence diagrams (headers, lifelines, ordered messages, self-call loops, dashed replies) and black-and-white palette verified');

  await client.close();
  fs.rmSync(tmpDataDir, { recursive: true, force: true });
  console.log('\nALL EXCALIFLOW MCP APP CHECKS PASSED SUCCESSFULLY!');
}

run().catch(err => {
  console.error(err);
  fs.rmSync(tmpDataDir, { recursive: true, force: true });
  process.exit(1);
});
