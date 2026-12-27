import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { before, after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'excaliflow-identities-'));
const client = new Client({ name: 'element-identity-tests', version: '1.0.0' });
const transport = new StdioClientTransport({
  command: process.execPath,
  args: [fileURLToPath(new URL('./server.mjs', import.meta.url)), `--data_dir=${dataDir}`],
  stderr: 'pipe'
});

before(async () => client.connect(transport));
after(async () => {
  await client.close();
  fs.rmSync(dataDir, { recursive: true, force: true });
});

async function call(name, args) {
  const response = await client.callTool({ name, arguments: args });
  assert.notEqual(response.isError, true, JSON.stringify(response.content));
  return response.structuredContent;
}

const nodes = [
  { id: 'a', text: 'Entry', x: 0, y: 0 },
  { id: 'b', text: 'Worker', x: 400, y: 0 },
  { id: 'c', text: 'Store', x: 800, y: 0 }
];

test('draws and reloads distinct nodes, zones and connectors when supplied IDs collide', async () => {
  const drawn = await call('draw_diagram', {
    nodes: [{ ...nodes[0], id: 'shared' }, { ...nodes[1], id: 'shared_2' }, nodes[2]],
    zones: [
      { id: 'shared', label: 'Workers', nodeIds: ['shared_2'] },
      { id: 'shared', label: 'Storage', nodeIds: ['c'] }
    ],
    edges: [
      { id: 'shared', from: 'shared', to: 'shared_2' },
      { id: 'shared', from: 'shared_2', to: 'c' }
    ]
  });
  const elements = drawn.diagram.elements;
  assert.equal(elements.length, 7, 'every requested element is retained');
  const byId = new Map(elements.map(element => [element.id, element]));
  assert.equal(byId.size, elements.length, 'rendering by ID must not replace a node with a zone or connector');
  assert.equal(byId.get('shared').text, 'Entry');
  assert.equal(byId.get('shared_2').text, 'Worker');
  for (const edge of elements.filter(element => element.type === 'arrow')) {
    assert.equal(byId.get(edge.startBinding.elementId).type, 'rectangle');
    assert.equal(byId.get(edge.endBinding.elementId).type, 'rectangle');
  }
  const loaded = await call('app_load_diagram', { diagramId: drawn.diagramId });
  assert.deepEqual(loaded.diagram.elements, elements);
});

test('removing a newly added connector preserves the existing connector with its requested ID', async () => {
  const drawn = await call('draw_diagram', {
    nodes,
    edges: [{ id: 'link', from: 'a', to: 'b' }]
  });
  const original = drawn.diagram.elements.find(element => element.id === 'link');
  const patched = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    addEdges: [{ id: 'link', from: 'b', to: 'c' }]
  });
  const added = patched.diagram.elements.find(element => element.type === 'arrow' && element.startBinding.elementId === 'b');
  assert.ok(added, 'the requested connector is added');
  assert.deepEqual(patched.animateElementIds, [added.id]);
  const removed = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    removeEdgeIds: [added.id]
  });
  assert.deepEqual(removed.diagram.elements.find(element => element.id === original.id), original,
    'removing the new connector must not remove the original connector');
  assert.equal(removed.diagram.elements.filter(element => element.type === 'arrow').length, 1);
});

test('zones added in one patch cannot share IDs with nodes, existing zones or each other', async () => {
  const drawn = await call('draw_diagram', {
    nodes,
    zones: [{ id: 'group', label: 'Entry group', nodeIds: ['a'] }]
  });
  const patched = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    addZones: [
      { id: 'group', label: 'Workers', nodeIds: ['b'] },
      { id: 'group', label: 'Storage', nodeIds: ['c'] },
      { id: 'a', label: 'New group', nodeIds: ['b', 'c'] }
    ],
    addEdges: [{ id: 'group', from: 'a', to: 'b' }]
  });
  const newGroup = patched.diagram.elements.find(element => element.text === 'New group');
  const removed = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    removeZoneIds: [newGroup.id]
  });
  assert.equal(removed.diagram.elements.find(element => element.id === 'a')?.type, 'rectangle',
    'removing a new zone must not remove its namesake node');
  const ids = patched.diagram.elements.map(element => element.id);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(new Set(patched.animateElementIds).size, 4);
  assert.ok(patched.animateElementIds.every(id => !drawn.diagram.elements.some(element => element.id === id)));
});

test('nonconflicting supplied IDs and existing node bindings survive a patch and reload', async () => {
  const drawn = await call('draw_diagram', {
    nodes,
    edges: [{ id: 'first-link', from: 'a', to: 'b' }],
    zones: [{ id: 'entry-group', label: 'Entry', nodeIds: ['a'] }]
  });
  const patched = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    addNodes: [{ id: 'd', text: 'Archive', x: 1200, y: 0 }],
    addEdges: [{ id: 'next-link', from: 'c', to: 'd' }],
    addZones: [{ id: 'archive-group', label: 'Archive', nodeIds: ['d'] }]
  });
  assert.deepEqual(patched.animateElementIds, ['d', 'archive-group', 'next-link']);
  const loaded = await call('app_load_diagram', { diagramId: drawn.diagramId });
  assert.deepEqual(loaded.diagram.elements, patched.diagram.elements);
  const edge = loaded.diagram.elements.find(element => element.id === 'next-link');
  assert.equal(edge.startBinding.elementId, 'c');
  assert.equal(edge.endBinding.elementId, 'd');
  assert.equal(loaded.diagram.elements.find(element => element.id === 'a').text, 'Entry');
});

test('a renamed added node keeps existing bindings and resolves a new endpoint by its title', async () => {
  const drawn = await call('draw_diagram', {
    nodes: [...nodes, { id: 'a_2', text: 'Reserved suffix', x: 1200, y: 0 }],
    edges: [{ id: 'original-link', from: 'a', to: 'b' }]
  });
  const patched = await call('patch_diagram', {
    diagramId: drawn.diagramId,
    addNodes: [{ id: 'a', text: 'Archive', x: 1600, y: 0 }],
    addEdges: [{ id: 'archive-link', from: 'a', to: 'Archive' }],
    addZones: [{ id: 'archive-zone', label: 'New group', nodeIds: ['Archive'] }]
  });
  const elements = patched.diagram.elements;
  const archive = elements.find(element => element.text === 'Archive');
  assert.equal(archive.id, 'a_3', 'node allocation skips the occupied suffix');
  assert.deepEqual(elements.find(element => element.id === 'original-link'),
    drawn.diagram.elements.find(element => element.id === 'original-link'));
  const edge = elements.find(element => element.id === 'archive-link');
  assert.equal(edge.startBinding.elementId, 'a');
  assert.equal(edge.endBinding.elementId, archive.id);
  assert.deepEqual(elements.find(element => element.id === 'archive-zone').memberIds, [archive.id]);
});

test('manual elbow adjustments survive saves, incremental patches, and browser sync until explicit relayout', async () => {
  const drawn = await call('draw_diagram', {
    nodes,
    edges: [{ id: 'elbow', from: 'a', to: 'c', curveType: 'elbow' }]
  });
  const diagram = structuredClone(drawn.diagram);
  const arrow = diagram.elements.find(element => element.id === 'elbow');
  const points = [{ x: 250, y: -160 }, { x: 750, y: -160 }];
  arrow.elbowPoints = points;
  diagram.canvasBg = '#000000';
  const saved = await call('app_save_diagram', {
    diagramId: drawn.diagramId, expectedRevision: drawn.revision, diagram
  });
  assert.equal(saved.staleRejected, false);
  const loaded = await call('app_load_diagram', { diagramId: drawn.diagramId });
  assert.deepEqual(loaded.diagram.elements.find(element => element.id === 'elbow').elbowPoints, points);
  const patched = await call('patch_diagram', {
    diagramId: drawn.diagramId, updateNodes: [{ id: 'b', text: 'Renamed Worker' }]
  });
  assert.deepEqual(patched.diagram.elements.find(element => element.id === 'elbow').elbowPoints, points);

  const url = new URL(`/api/diagram/${drawn.diagramId}`, loaded.openUrl);
  const browserRecord = await (await fetch(url)).json();
  assert.deepEqual(browserRecord.diagram.elements.find(element => element.id === 'elbow').elbowPoints, points);
  const browserPoints = [{ x: 250, y: -240 }, { x: 750, y: -240 }];
  browserRecord.diagram.elements.find(element => element.id === 'elbow').elbowPoints = browserPoints;
  const response = await fetch(url, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expectedRevision: browserRecord.revision, diagram: browserRecord.diagram })
  });
  assert.equal(response.status, 200);
  const synced = await call('app_load_diagram', { diagramId: drawn.diagramId });
  assert.deepEqual(synced.diagram.elements.find(element => element.id === 'elbow').elbowPoints, browserPoints);

  // Explicit relayout rebuilds the edge without the previous layout's bend coordinates.
  const relaid = await call('patch_diagram', { diagramId: drawn.diagramId, direction: 'TB' });
  const rebuilt = relaid.diagram.elements.find(element => element.id === 'elbow');
  assert.equal(rebuilt.curveType, 'elbow');
  assert.deepEqual(rebuilt.elbowPoints ?? [], []);
});
