const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const htmlPath = path.join(__dirname, 'index.html');
const html = fs.readFileSync(htmlPath, 'utf8');

const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
assert(scriptMatch, 'Could not find <script> block in index.html');
const scriptCode = scriptMatch[1];

// Instrumented Path2D that records every point added to it
class MockPath2D {
  constructor() {
    this.ops = [];
    this.points = [];
  }
  moveTo(x, y) {
    this.ops.push({ type: 'moveTo', x, y });
    this.points.push({ x, y });
  }
  lineTo(x, y) {
    this.ops.push({ type: 'lineTo', x, y });
    this.points.push({ x, y });
  }
  quadraticCurveTo(cpx, cpy, x, y) {
    this.ops.push({ type: 'quadraticCurveTo', cpx, cpy, x, y });
    this.points.push({ x: cpx, y: cpy }, { x, y });
  }
  bezierCurveTo(cp1x, cp1y, cp2x, cp2y, x, y) {
    this.ops.push({ type: 'bezierCurveTo', cp1x, cp1y, cp2x, cp2y, x, y });
    this.points.push({ x: cp1x, y: cp1y }, { x: cp2x, y: cp2y }, { x, y });
  }
  ellipse(cx, cy, rx, ry, rot, start, end) {
    this.ops.push({ type: 'ellipse', cx, cy, rx, ry, rot, start, end });
  }
  closePath() {
    this.ops.push({ type: 'closePath' });
  }
}

function createMockCtx() {
  const calls = [];
  const fontsUsed = [];
  let currentFont = '';
  return {
    calls,
    fontsUsed,
    get font() { return currentFont; },
    set font(v) { currentFont = v; fontsUsed.push(v); },
    save() { calls.push({ fn: 'save' }); },
    restore() { calls.push({ fn: 'restore' }); },
    beginPath() { calls.push({ fn: 'beginPath' }); },
    closePath() { calls.push({ fn: 'closePath' }); },
    moveTo(x, y) { calls.push({ fn: 'moveTo', x, y }); },
    lineTo(x, y) { calls.push({ fn: 'lineTo', x, y }); },
    quadraticCurveTo(cpx, cpy, x, y) { calls.push({ fn: 'quadraticCurveTo', cpx, cpy, x, y }); },
    bezierCurveTo(a, b, c, d, e, f) { calls.push({ fn: 'bezierCurveTo', a, b, c, d, e, f }); },
    arcTo(x1, y1, x2, y2, r) { calls.push({ fn: 'arcTo', x1, y1, x2, y2, r }); },
    arc(x, y, r, s, e) { calls.push({ fn: 'arc', x, y, r, s, e }); },
    ellipse(x, y, rx, ry) { calls.push({ fn: 'ellipse', x, y, rx, ry }); },
    fill(pathObj) { calls.push({ fn: 'fill', pathObj }); },
    stroke(pathObj) { calls.push({ fn: 'stroke', pathObj }); },
    clip(pathObj) { calls.push({ fn: 'clip', pathObj }); },
    fillRect(x, y, w, h) { calls.push({ fn: 'fillRect', x, y, w, h }); },
    strokeRect(x, y, w, h) { calls.push({ fn: 'strokeRect', x, y, w, h }); },
    clearRect(x, y, w, h) { calls.push({ fn: 'clearRect', x, y, w, h }); },
    setLineDash(d) { calls.push({ fn: 'setLineDash', d }); },
    setTransform() {},
    scale() {},
    translate() {},
    fillText(text, x, y) { calls.push({ fn: 'fillText', text, x, y, font: currentFont }); },
    measureText(text) { return { width: String(text || '').length * 8.5 }; }
  };
}

const mockCanvas = {
  width: 1440,
  height: 900,
  style: {},
  attrs: {},
  setAttribute(k, v) { this.attrs[k] = v; },
  getAttribute(k) { return this.attrs[k]; },
  getContext: () => createMockCtx(),
  addEventListener: () => {}
};

const sandbox = {
  console,
  Math,
  Number,
  String,
  Boolean,
  Array,
  Object,
  Set,
  Map,
  Float64Array,
  JSON,
   Path2D: MockPath2D,
  performance: { now: () => 1234.5 },
  requestAnimationFrame: () => 1,
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  window: {
    innerWidth: 1440,
    innerHeight: 900,
    devicePixelRatio: 2,
    addEventListener: () => {},
    localStorage: {
      _store: new Map(),
      getItem(k) { return this._store.has(k) ? this._store.get(k) : null; },
      setItem(k, v) { this._store.set(k, String(v)); },
      removeItem(k) { this._store.delete(k); }
    }
  },
  document: {
    body: { classList: { toggle: () => {} } },
    getElementById: () => ({
      width: 1440,
      height: 900,
      style: {},
      children: [],
      classList: { toggle: () => {}, add: () => {}, remove: () => {}, contains: () => false },
      addEventListener: () => {},
      appendChild: () => {},
      replaceChildren() { this.children.length = 0; },
      getContext: () => createMockCtx()
    }),
    querySelectorAll: () => [],
    createElement: () => mockCanvas
  }
};

console.log('--- Excaliflow Automated Verification Suite ---');
assert(html.includes('Excaliflow') && !html.includes('AtelierFlow'), 'index.html should use Excaliflow branding everywhere');

// 1. Verify Zero Syntax or Runtime Initialization Errors
vm.createContext(sandbox);
vm.runInContext(scriptCode, sandbox);
sandbox.initStudioDOM();
const app = sandbox.window;
assert(Array.isArray(app.state.elements) && app.state.elements.length === 0, 'Initial studio should open on a clean blank canvas (no built-in templates)');
assert(!html.includes('templatesDropdown') && typeof app.loadTemplate === 'undefined', 'Templates menu and loadTemplate should be removed');
console.log('[PASS] 1. Zero syntax or runtime initialization errors (clean blank canvas loaded)');

// 2. Verify Zero-Bleed Analytical Hachure & Cross-Hatch Clipping + ctx.clip(paths.fillPath)
for (const fillStyle of ['hachure', 'cross-hatch']) {
  const ellipseEl = app.createElement('ellipse', {
    x: 120,
    y: 160,
    width: 180,
    height: 110,
    fillStyle,
    roughness: 1.75
  });
  const ellipsePaths = app.ShapeCache.generate(ellipseEl);
  assert(ellipsePaths.hachurePath.points.length > 10, `Ellipse ${fillStyle} should generate hatch points`);

  const ecx = ellipseEl.x + ellipseEl.width / 2;
  const ecy = ellipseEl.y + ellipseEl.height / 2;
  const erx = ellipseEl.width / 2;
  const ery = ellipseEl.height / 2;
  for (const pt of ellipsePaths.hachurePath.points) {
    const normDist = ((pt.x - ecx) / erx) ** 2 + ((pt.y - ecy) / ery) ** 2;
    assert(
      normDist <= 1.0001,
      `Ellipse ${fillStyle} point (${pt.x.toFixed(2)}, ${pt.y.toFixed(2)}) bled outside boundary: normDist=${normDist}`
    );
  }

  const diamondEl = app.createElement('diamond', {
    x: 340,
    y: 160,
    width: 190,
    height: 120,
    fillStyle,
    roughness: 1.75
  });
  const diamondPaths = app.ShapeCache.generate(diamondEl);
  assert(diamondPaths.hachurePath.points.length > 10, `Diamond ${fillStyle} should generate hatch points`);

  const dcx = diamondEl.x + diamondEl.width / 2;
  const dcy = diamondEl.y + diamondEl.height / 2;
  const dhw = diamondEl.width / 2;
  const dhh = diamondEl.height / 2;
  for (const pt of diamondPaths.hachurePath.points) {
    const l1Dist = Math.abs(pt.x - dcx) / dhw + Math.abs(pt.y - dcy) / dhh;
    assert(
      l1Dist <= 1.0001,
      `Diamond ${fillStyle} point (${pt.x.toFixed(2)}, ${pt.y.toFixed(2)}) bled outside boundary: l1Dist=${l1Dist}`
    );
  }

  // Verify drawStaticElement calls ctx.clip(paths.fillPath) before stroking hachurePath
  const testCtx = createMockCtx();
  const cached = app.ShapeCache.get(ellipseEl);
  app.drawStaticElement(testCtx, ellipseEl);
  const clipIdx = testCtx.calls.findIndex(c => c.fn === 'clip' && c.pathObj === cached.fillPath);
  const hachureStrokeIdx = testCtx.calls.findIndex(c => c.fn === 'stroke' && c.pathObj === cached.hachurePath);
  assert(clipIdx !== -1, 'drawStaticElement must invoke ctx.clip(paths.fillPath)');
  assert(hachureStrokeIdx > clipIdx, 'hachurePath stroke must occur after ctx.clip(paths.fillPath)');
}
console.log('[PASS] 2. Zero-bleed analytical interior clipping & double-safety ctx.clip(paths.fillPath) verified');

// 3. Verify 1-Click Unselected Arrow Endpoint Grabbing, Perimeter Sliding (focusAngle) & Cross-Shape Rebinding
app.state.elements = [];
app.state.selectedIds.clear();
app.state.zoom = 1;

const boxA = app.createElement('rectangle', { id: 'node_A', x: 100, y: 200, width: 140, height: 80, text: 'Node A' });
const boxB = app.createElement('rectangle', { id: 'node_B', x: 420, y: 200, width: 140, height: 80, text: 'Node B' });
const boxC = app.createElement('ellipse',   { id: 'node_C', x: 420, y: 380, width: 150, height: 90, text: 'Node C' });
const arrowAB = app.createElement('arrow', {
  id: 'arrow_AB',
  x: 240,
  y: 240,
  x2: 420,
  y2: 240,
  startBinding: { elementId: 'node_A', focusAngle: 0, gap: 4 },
  endBinding: { elementId: 'node_B', focusAngle: Math.PI, gap: 4 }
});
app.state.elements.push(boxA, boxB, boxC, arrowAB);

// Ensure arrowAB is NOT selected initially
assert(!app.state.selectedIds.has('arrow_AB'), 'Arrow should start unselected');
const geomAB = app.getArrowGeometry(arrowAB);
const hitEnd = app.hitTestArrowHandle(geomAB.p1.x + 6, geomAB.p1.y - 4);
assert(hitEnd && hitEnd.elementId === 'arrow_AB' && hitEnd.handle === 'end', 'hitTestArrowHandle must grab unselected arrow endpoint');

// Verify computeBindingForShape & getBindingBoundaryPoint slide across top and bottom perimeters
const topPt = { x: boxB.x + boxB.width / 2, y: boxB.y - 2 };
const bindTop = app.computeBindingForShape(boxB, topPt);
assert(Math.abs(bindTop.focusAngle - (-Math.PI / 2)) < 0.05, 'Top perimeter focusAngle should be ~ -PI/2');
const boundTopPt = app.getBindingBoundaryPoint(boxB, bindTop, geomAB.p0, 4);
assert(Math.abs(boundTopPt.y - (boxB.y - 4)) < 1.5, 'Boundary point should lie on top edge of boxB');

const bottomPt = { x: boxB.x + boxB.width / 2, y: boxB.y + boxB.height + 2 };
const bindBottom = app.computeBindingForShape(boxB, bottomPt);
assert(Math.abs(bindBottom.focusAngle - (Math.PI / 2)) < 0.05, 'Bottom perimeter focusAngle should be ~ +PI/2');
const boundBottomPt = app.getBindingBoundaryPoint(boxB, bindBottom, geomAB.p0, 4);
assert(Math.abs(boundBottomPt.y - (boxB.y + boxB.height + 4)) < 1.5, 'Boundary point should lie on bottom edge of boxB');

// Drag arrowAB's end handle from boxB across to boxC
app.setTool('select');
app.pointerDownWorld(geomAB.p1.x, geomAB.p1.y);
app.pointerMoveWorld(boxC.x + 8, boxC.y + boxC.height / 2);
app.pointerUpWorld(boxC.x + 8, boxC.y + boxC.height / 2);
assert.strictEqual(arrowAB.endBinding?.elementId, 'node_C', 'Dragging arrow endpoint onto Node C must rebind endBinding.elementId');
console.log('[PASS] 3. 1-click unselected arrow endpoint grabbing, perimeter sliding (focusAngle), and cross-shape rebinding verified');

// 4. Verify Direct Bound-Arrow Middle Drag in Select Mode Updates arrow.curveOffset
arrowAB.curveOffset = 0;
const currentGeom = app.getArrowGeometry(arrowAB);
const midPt = currentGeom.curveHandlePt;
app.state.selectedIds.clear(); // Even without prior selection, clicking & dragging bound arrow shaft in Select mode bends curve
app.pointerDownWorld(midPt.x, midPt.y);
app.pointerMoveWorld(midPt.x - 50, midPt.y + 50);
app.pointerUpWorld(midPt.x - 50, midPt.y + 50);
assert(Math.abs(arrowAB.curveOffset) > 40, `Expected arrow.curveOffset to update when dragging middle shaft, got ${arrowAB.curveOffset}`);

// Verify Straight, Elbow (including L-bend arrowhead angle & 1:1 handle tracking), and Curved switching
app.state.selectedIds.clear();
app.state.selectedIds.add(arrowAB.id);
app.applyStyleProperty('curveType', 'straight');
assert.strictEqual(arrowAB.curveType, 'straight', 'Arrow should switch to straight');
assert.strictEqual(arrowAB.curveOffset, 0, 'Switching to straight must reset curveOffset to 0');

app.applyStyleProperty('curveType', 'elbow');
assert.strictEqual(arrowAB.curveType, 'elbow', 'Arrow should switch to elbow');
assert.strictEqual(arrowAB.curveOffset, 0, 'Switching to elbow must reset curveOffset to 0');

// Drag elbow handle to x = 460 and verify 1:1 horizontal tracking (not inverted)
const elbowGeom0 = app.getArrowGeometry(arrowAB);
const verticalElbowHandle = app.getElbowSegmentHandles(elbowGeom0).find(h => h.axis === 'x');
assert(verticalElbowHandle, 'Elbow route must expose its vertical segment handle');
app.pointerDownWorld(verticalElbowHandle.point.x, verticalElbowHandle.point.y);
app.pointerMoveWorld(460, verticalElbowHandle.point.y);
app.pointerUpWorld(460, verticalElbowHandle.point.y);
const elbowGeomDragged = app.getArrowGeometry(arrowAB);
// Segment positions record the drag; obstacle avoidance can detour around a requested segment that crosses a block.
assert(arrowAB.elbowPoints.some(p => Math.abs(p.x - 460) < 2), 'Elbow segment adjustment must record cursor X (460)');
assert(!elbowGeomDragged.routingBlocked, 'A manual adjustment must keep a valid obstacle-free route');

// Drag elbow handle to align with p1.x (forming a 90-degree L-bend going right then straight down)
app.pointerDownWorld(elbowGeomDragged.curveHandlePt.x, elbowGeomDragged.curveHandlePt.y);
app.pointerMoveWorld(elbowGeomDragged.p1.x, elbowGeomDragged.curveHandlePt.y);
app.pointerUpWorld(elbowGeomDragged.p1.x, elbowGeomDragged.curveHandlePt.y);
const lBendGeom = app.getArrowGeometry(arrowAB);
// Routing now preserves the manually attached endpoint and can add bends instead of forcing the old three-point route.
assert(lBendGeom.waypoints.length >= 2 && !lBendGeom.routingBlocked, 'Aligned segment adjustments must keep a valid elbow route');
const finalElbowSegment = lBendGeom.waypoints.slice(-2);
assert(Math.abs(lBendGeom.tipAngle - Math.atan2(finalElbowSegment[1].y - finalElbowSegment[0].y,
  finalElbowSegment[1].x - finalElbowSegment[0].x)) < 0.01, 'Elbow arrowhead must follow the final routed segment');

// Verify dragging elbow handle over startShape (User Task Spec scenario) exits bottom instead of cutting backwards through the shape
app.applyStyleProperty('curveType', 'elbow');
const gBefore = app.getArrowGeometry(arrowAB);
app.pointerDownWorld(gBefore.curveHandlePt.x, gBefore.curveHandlePt.y);
app.pointerMoveWorld(boxA.x + boxA.width / 2, gBefore.curveHandlePt.y);
app.pointerUpWorld(boxA.x + boxA.width / 2, gBefore.curveHandlePt.y);
const gOverStart = app.getArrowGeometry(arrowAB);
// Obstacle avoidance takes priority over an adjustment placed over the source block.
assert(!gOverStart.routingBlocked, 'An adjustment over the source must route around the source');
for (const wp of gOverStart.waypoints) {
  const insideBoxA = wp.x > boxA.x + 2 && wp.x < boxA.x + boxA.width - 2 && wp.y > boxA.y + 2 && wp.y < boxA.y + boxA.height - 2;
  assert(!insideBoxA, `Elbow waypoint (${wp.x}, ${wp.y}) must never cut through interior of startShape`);
}

// Verify Clean (0), Artist (0.85), and Cartoon (1.75) sloppiness produce clearly distinct multi-pass geometry & apply globally when unselected
const cleanRect = app.ShapeCache.generate(app.createElement('rectangle', { x: 0, y: 0, width: 140, height: 70, roughness: 0 }));
const artistRect = app.ShapeCache.generate(app.createElement('rectangle', { x: 0, y: 0, width: 140, height: 70, roughness: 0.85 }));
const cartoonRect = app.ShapeCache.generate(app.createElement('rectangle', { x: 0, y: 0, width: 140, height: 70, roughness: 1.75 }));
assert(cleanRect.strokePath.ops.length < artistRect.strokePath.ops.length, 'Artist rectangle must have more sketch passes than Clean');
assert(artistRect.strokePath.ops.length < cartoonRect.strokePath.ops.length, 'Cartoon rectangle must have more sketch passes than Artist');
app.state.selectedIds.clear();
app.applyStyleProperty('roughness', 1.75);
assert.strictEqual(boxA.roughness, 1.75, 'Clicking Cartoon with no selection must apply roughness=1.75 to existing canvas shapes');

// Switching from elbow (curveOffset=0) to curved should apply a visible curveOffset
app.state.selectedIds.add(arrowAB.id);
app.applyStyleProperty('curveType', 'straight');
app.applyStyleProperty('curveType', 'curved');
assert(Math.abs(arrowAB.curveOffset) >= 20, `Switching to curved from 0 offset should apply default curveOffset, got ${arrowAB.curveOffset}`);
console.log('[PASS] 4. Direct bound-arrow middle shaft drag + Straight, Elbow (no shape-cutting, L-bend & 1:1 handle), Curved, and Clean/Artist/Cartoon verified');

// 5. Verify Excalidraw Font Families (Excalifont/Virgil, Assistant/Nunito, Cascadia), Unbroken Arrows (no text/gaps), Tool Lock (Q), Laser Pointer (K), Number Shortcuts (1-9, 0), and triggerNodePulse
const fontTestCtx = createMockCtx();
for (const [fam, expectedSubstrs] of [
  ['hand', ['Excalifont', 'Virgil', 'Patrick Hand']],
  ['sans', ['Assistant', 'Nunito', 'Geist']],
  ['code', ['Cascadia', 'Geist Mono']]
]) {
  const fNode = app.createElement('rectangle', { x: 50, y: 50, width: 120, height: 60, text: 'Hello', fontFamily: fam });
  app.drawElementText(fontTestCtx, fNode, { forExport: true });
  const lastFont = fontTestCtx.fontsUsed[fontTestCtx.fontsUsed.length - 1];
  for (const sub of expectedSubstrs) {
    assert(lastFont.includes(sub), `Font family '${fam}' should include '${sub}', got '${lastFont}'`);
  }
}

// Verify arrows never render text or create gaps in between arrows
const arrowWithText = app.createElement('arrow', { x: 100, y: 100, x2: 300, y2: 100, text: 'ShouldNotRender' });
const arrowGeomCheck = app.getArrowGeometry(arrowWithText);
assert.strictEqual(arrowGeomCheck.labelBox, null, 'Arrows must not have labelBox');
assert.strictEqual(arrowGeomCheck.gapStartDist, -1, 'Arrows must not cut gaps in between shafts');
const arrowTextCtx = createMockCtx();
app.drawElementText(arrowTextCtx, arrowWithText, { forExport: true });
assert.strictEqual(arrowTextCtx.calls.filter(c => c.fn === 'fillText').length, 0, 'drawElementText must never write text on arrows');

// Tool Lock ('Q')
assert.strictEqual(app.state.toolLocked, false, 'Tool lock starts false');
app.handleKeyDown({ key: 'q' });
assert.strictEqual(app.state.toolLocked, true, 'Pressing Q should enable toolLock');
app.handleKeyDown({ key: 'q' });
assert.strictEqual(app.state.toolLocked, false, 'Pressing Q again should disable toolLock');

// Laser Pointer ('K')
app.handleKeyDown({ key: 'k' });
assert.strictEqual(app.state.activeTool, 'laser', 'Pressing K should select laser tool');
app.pointerDownWorld(200, 200);
app.pointerMoveWorld(240, 220);
app.pointerUpWorld(240, 220);
assert(app.state.laserPoints.length >= 2, 'Laser tool drag should record glowing trail points');

// Number shortcuts (1-9, 0)
const expectedNumberTools = {
  '1': 'select',
  '2': 'rectangle',
  '3': 'diamond',
  '4': 'ellipse',
  '5': 'arrow',
  '6': 'arrow',
  '7': 'freedraw',
  '8': 'text',
  '9': 'sticky',
  '0': 'eraser'
};
for (const [numKey, expectedTool] of Object.entries(expectedNumberTools)) {
  app.handleKeyDown({ key: numKey });
  assert.strictEqual(app.state.activeTool, expectedTool, `Shortcut '${numKey}' should activate '${expectedTool}'`);
}

// triggerNodePulse
const prevPulseCount = app.state.activePulses.length;
const spawned = app.triggerNodePulse('node_A');
assert(spawned > 0 && app.state.activePulses.length > prevPulseCount, 'triggerNodePulse should spawn active burst packets along outgoing arrows');
assert(html.includes('<span>Excaliflow</span>') && !html.includes('AtelierFlow'), 'Brand name must be Excaliflow everywhere');
console.log('[PASS] 5. Font families (Hand/Sans/Code), Tool Lock (Q), Laser Pointer (K), shortcuts (1-9, 0), and triggerNodePulse verified');

// 6. Verify Port-Wire Drag to Empty Canvas, Undo Stack Click Integrity & Subgraph Cloning
app.setTool('select');
app.state.selectedIds.clear();
app.state.selectedIds.add('node_A');
app.state.history.undoStack = [];

// Undo a duplicate, then click the original without moving it.
const beforeDuplicate = JSON.stringify(app.state.elements);
app.handleKeyDown({ key: 'd', ctrlKey: true });
const duplicatedScene = JSON.stringify(app.state.elements);
assert.notStrictEqual(duplicatedScene, beforeDuplicate);
app.undo();
assert.strictEqual(JSON.stringify(app.state.elements), beforeDuplicate);
const undoCountBeforeClick = app.state.history.undoStack.length;
app.pointerDownWorld(boxA.x + 20, boxA.y + 20);
app.pointerUpWorld(boxA.x + 20, boxA.y + 20);
assert.strictEqual(app.state.history.undoStack.length, undoCountBeforeClick, 'Clicking a node without moving must not leave a no-op snapshot on undoStack');
assert(app.state.selectedIds.has(boxA.id), 'The click should select the original node');
app.redo();
assert.strictEqual(JSON.stringify(app.state.elements), duplicatedScene, 'Redo after selection must restore the duplicate');

// A real drag after Undo starts a new history branch and is itself undoable.
app.undo();
app.pointerDownWorld(boxA.x + 20, boxA.y + 20);
app.pointerMoveWorld(boxA.x + 70, boxA.y + 50);
app.pointerUpWorld(boxA.x + 70, boxA.y + 50);
assert.notStrictEqual(JSON.stringify(app.state.elements), beforeDuplicate);
assert.strictEqual(app.state.history.redoStack.length, 0, 'A new drag must invalidate Redo');
app.undo();
assert.strictEqual(JSON.stringify(app.state.elements), beforeDuplicate, 'One Undo should revert the entire drag');

// Drag from node_A right quick-connect port onto empty canvas (800, 500)
app.state.selectedIds.add(boxA.id);
const rightPortX = boxA.x + boxA.width + 18;
const rightPortY = boxA.y + boxA.height / 2;
const elemCountBeforeWire = app.state.elements.length;
app.pointerDownWorld(rightPortX, rightPortY);
app.pointerMoveWorld(800, 500);
app.pointerUpWorld(800, 500);
assert.strictEqual(app.state.elements.length, elemCountBeforeWire + 2, 'Dragging port-wire onto empty canvas must create a connected node + arrow');

// Clone subgraph and verify internal bindings remap
const cloned = app.cloneElementsWithBindings([boxA, boxC, arrowAB], 40, 40);
assert.strictEqual(cloned.length, 3, 'Should clone 3 elements');
const clonedArrow = cloned.find(c => c.type === 'arrow');
assert(clonedArrow.startBinding.elementId !== 'node_A' && clonedArrow.endBinding.elementId !== 'node_C', 'Cloned arrow bindings must remap to cloned node IDs');
console.log('[PASS] 6. Port-wire drag to empty canvas, selection and drag history, and subgraph binding clone verified');

// 7. Verify Untrusted JSON Import Validation, Excalidraw points[] Arrow Import, and server.js Security Guards
const importedOk = app.importExcalidrawJson(JSON.stringify({
  elements: [
    { id: 'imp_box', type: 'rectangle', x: 100, y: 100, width: 140, height: 70, text: 'Valid' },
    { id: 'imp_bad', type: 'script_injection', x: 0, y: 0, width: 50, height: 50 },
    { id: 'imp_arr', type: 'arrow', x: 300, y: 200, points: [[0, 0], [-120, 60]] }
  ],
  appState: {
    flowMode: 'invalid_mode_xyz',
    flowSpeed: 9999
  }
}));
assert.strictEqual(importedOk, true, 'importExcalidrawJson should succeed on valid JSON payload');
assert.strictEqual(app.state.elements.length, 2, 'Untrusted element types must be filtered out on import');
const impArr = app.state.elements.find(e => e.id === 'imp_arr');
assert.strictEqual(impArr.x2, 180, 'Excalidraw arrow points[[0,0],[-120,60]] must resolve x2 = x - 120');
assert.strictEqual(impArr.y2, 260, 'Excalidraw arrow points[[0,0],[-120,60]] must resolve y2 = y + 60');
assert.notStrictEqual(app.state.flowMode, 'invalid_mode_xyz', 'Invalid flowMode must be rejected');
assert.strictEqual(app.state.flowSpeed, 5, 'Out-of-bounds flowSpeed must be clamped to <= 5.0');

// Test server.js request handling & security guards in-memory
const server = require('./server.js');
function runMockReq(method, url, body) {
  let statusCode = 200;
  let headers = {};
  let resBody = '';
  const req = { method, url };
  if (body !== undefined) req.body = body;
  const res = {
    writeHead(code, hdrs) { statusCode = code; headers = hdrs || {}; },
    end(chunk) { if (chunk) resBody += Buffer.isBuffer(chunk) ? chunk.toString('utf8') : String(chunk); }
  };
  server.emit('request', req, res);
  return new Promise(resolve => setTimeout(() => resolve({ statusCode, headers, body: resBody }), 25));
}

(async () => {
  const postRes = await runMockReq('POST', '/index.html');
  assert.strictEqual(postRes.statusCode, 405, 'POST requests must be rejected with 405');

  const badUriRes = await runMockReq('GET', '/%E0%A4%A');
  assert.strictEqual(badUriRes.statusCode, 400, 'Malformed URI encoding must return 400');

  const travRes = await runMockReq('GET', '/../package.json');
  assert.strictEqual(travRes.statusCode, 403, 'Path traversal outside ROOT must return 403');

  const headRes = await runMockReq('HEAD', '/');
  assert.strictEqual(headRes.statusCode, 200, 'HEAD / must return 200');
  assert.strictEqual(headRes.body, '', 'HEAD / response must have empty body');
  assert(Number(headRes.headers['Content-Length']) > 1000, 'HEAD / must include Content-Length');

  console.log('[PASS] 7. Untrusted JSON import validation, Excalidraw arrow points[] import, and server.js security verified');

  // 8. Verify Multi-Canvas Tabs, Fork/Duplicate, Shortcuts, LocalStorage Auto-Save & Multi-Tab JSON
  assert(app.state.tabs.length >= 1, 'Workspace should initialize with at least 1 tab');
  const firstTabId = app.state.activeTabId;
  app.renameCanvasTab(firstTabId, 'System Overview');
  assert.strictEqual(app.state.tabs[0].name, 'System Overview', 'renameCanvasTab should update tab name');
  const firstTabElemCount = app.state.elements.length;

  // Create a second blank tab and add a node in dark mode
  const secondTab = app.createCanvasTab({ name: 'Worker Subflow', canvasBg: '#000000' });
  assert.strictEqual(app.state.tabs.length, 2, 'createCanvasTab should add a second tab');
  assert.strictEqual(app.state.activeTabId, secondTab.id, 'New tab should become active');
  assert.strictEqual(app.state.elements.length, 0, 'New blank tab should start with 0 elements');
  assert.strictEqual(app.state.canvasBg, '#000000', 'New tab should apply its canvasBg');
  app.quickAddShape('diamond');
  assert.strictEqual(app.state.elements.length, 1, 'Adding a shape on Tab 2 should populate Tab 2');

  // Duplicate / Fork Tab 2 -> Tab 3
  const forkedTab = app.duplicateCanvasTab(secondTab.id);
  assert.strictEqual(app.state.tabs.length, 3, 'duplicateCanvasTab should create a third tab');
  assert.strictEqual(app.state.activeTabId, forkedTab.id, 'Forked tab should become active');
  assert.strictEqual(app.state.elements.length, 1, 'Forked tab should have cloned element');
  assert.notStrictEqual(app.state.elements[0].id, secondTab.elements[0].id, 'Forked tab elements must have distinct IDs');

  // Mutate forked tab and verify Tab 2 and Tab 1 are untouched
  app.quickAddShape('rectangle');
  assert.strictEqual(app.state.elements.length, 2, 'Forked tab now has 2 elements');

  // Switch back to Tab 1 via Alt+1 shortcut
  app.handleKeyDown({ key: '1', altKey: true });
  assert.strictEqual(app.state.activeTabId, firstTabId, 'Alt+1 should switch back to Tab 1');
  assert.strictEqual(app.state.elements.length, firstTabElemCount, 'Tab 1 should retain its original elements');

  // Switch to Tab 2 and verify it still has 1 element and dark background
  app.switchCanvasTab(secondTab.id);
  assert.strictEqual(app.state.elements.length, 1, 'Tab 2 must remain isolated from Tab 3 edits');
  assert.strictEqual(app.state.canvasBg, '#000000', 'Tab 2 should restore its dark canvas background');

  // Step forward and backward between canvases via stepCanvasTab / Alt+] / Alt+[
  app.handleKeyDown({ key: ']', altKey: true });
  assert.strictEqual(app.state.activeTabId, forkedTab.id, 'Alt+] should step forward to Tab 3');
  app.handleKeyDown({ key: '[', altKey: true });
  assert.strictEqual(app.state.activeTabId, secondTab.id, 'Alt+[ should step back to Tab 2');

  // Verify localStorage persistence & reload
  app.saveWorkspaceToStorage();
  const savedRaw = sandbox.window.localStorage.getItem(app.WORKSPACE_STORAGE_KEY);
  assert(savedRaw && savedRaw.includes('Worker Subflow'), 'localStorage should persist multi-tab workspace JSON');

  // Close Tab 3 and then restore from savedRaw via importExcalidrawJson
  app.closeCanvasTab(forkedTab.id);
  assert.strictEqual(app.state.tabs.length, 2, 'closeCanvasTab should remove Tab 3');
  const restoredOk = app.importExcalidrawJson(savedRaw);
  assert.strictEqual(restoredOk, true, 'importExcalidrawJson should restore multi-tab workspace JSON');
  assert.strictEqual(app.state.tabs.length, 3, 'Restoring workspace JSON should bring back all 3 tabs');
  console.log('[PASS] 8. Multi-canvas tabs (create, switch, fork/duplicate, rename, close, Alt+1..9, localStorage & multi-tab JSON) verified');

  // 9. Verify Phase 1: 2 Studio Surfaces (Warm White & Dark Black), Dot Grid (G), Pure Arrow Geometry, Dirty-Flagged Idle RAF & QuotaExceededError Guard
  assert.strictEqual(app.STUDIO_SURFACES.length, 2, 'Studio should expose exactly 2 surfaces (Warm White & Dark Black)');
  assert.strictEqual(app.isDarkSurface('#faf8f4'), false, 'Warm White must be light surface');
  assert.strictEqual(app.isDarkSurface('#000000'), true, 'Dark Black must be dark surface');
  assert.strictEqual(app.normalizeCanvasSurface('#ffffff'), '#faf8f4', 'Legacy #ffffff must normalize to Warm White');
  assert.strictEqual(app.normalizeCanvasSurface('#0f1117'), '#000000', 'Legacy #0f1117 must normalize to Dark Black');

  const darkTab = app.createCanvasTab({ name: 'Dark Check', canvasBg: '#000000', showGrid: true });
  assert.strictEqual(app.state.canvasBg, '#000000', 'createCanvasTab must preserve Dark Black surface');
  assert.strictEqual(app.state.showGrid, true, 'Dot grid should start ON');
  app.handleKeyDown({ key: 'g' });
  assert.strictEqual(app.state.showGrid, false, 'Pressing G must toggle dot grid OFF');
  app.handleKeyDown({ key: 'g' });
  assert.strictEqual(app.state.showGrid, true, 'Pressing G again must toggle dot grid ON');

  // Verify getArrowGeometry is pure (does not mutate el.x/y/x2/y2 or binding angles)
  const pNode1 = app.createElement('rectangle', { id: 'pure_1', x: 500, y: 100, width: 120, height: 60 });
  const pNode2 = app.createElement('rectangle', { id: 'pure_2', x: 100, y: 100, width: 120, height: 60 });
  const pArr = app.createElement('arrow', {
    id: 'pure_arr',
    x: 11,
    y: 22,
    x2: 33,
    y2: 44,
    startBinding: { elementId: 'pure_1', focusAngle: 0, gap: 4 },
    endBinding: { elementId: 'pure_2', focusAngle: Math.PI, gap: 4 }
  });
  app.state.elements = [pNode1, pNode2, pArr];
  const pureGeom = app.getArrowGeometry(pArr);
  assert(pureGeom && pureGeom.totalLen > 50, 'getArrowGeometry must still compute valid geometry');
  assert.strictEqual(pArr.x, 11, 'getArrowGeometry must not mutate el.x');
  assert.strictEqual(pArr.y, 22, 'getArrowGeometry must not mutate el.y');
  assert.strictEqual(pArr.x2, 33, 'getArrowGeometry must not mutate el.x2');
  assert.strictEqual(pArr.y2, 44, 'getArrowGeometry must not mutate el.y2');
  assert.strictEqual(pArr.startBinding.focusAngle, 0, 'getArrowGeometry must not mutate startBinding.focusAngle');

  // Verify dirty-flagged static canvas & idle RAF sleep
  app.state.flowEnabled = false;
  app.state.activePulses = [];
  app.state.nodeArrivalEnergy.clear();
  app.state.laserPoints = [];
  app.state.drag = null;
  app.markStaticDirty(true);
  const beforeStatic = app.renderState.staticRepaintCount;
  app.renderState.tickFn(2000);
  assert.strictEqual(app.renderState.staticRepaintCount, beforeStatic + 1, 'Dirty static canvas must paint once');
  assert.strictEqual(app.renderState.staticDirty, false, 'staticDirty must clear after repaint');
  assert.strictEqual(app.renderState.rafId, null, 'RAF must sleep when flow is paused and canvas is idle');

  // Interactive-only update must NOT repaint static canvas
  app.markInteractiveDirty();
  app.renderState.tickFn(2016);
  assert.strictEqual(app.renderState.staticRepaintCount, beforeStatic + 1, 'Interactive-only repaint must not repaint static canvas');

  // Verify QuotaExceededError handling in saveWorkspaceToStorage
  const origSetItem = sandbox.window.localStorage.setItem;
  sandbox.window.localStorage.setItem = () => {
    const e = new Error('Storage full');
    e.name = 'QuotaExceededError';
    throw e;
  };
  assert.strictEqual(app.saveWorkspaceToStorage(), false, 'saveWorkspaceToStorage must return false safely on QuotaExceededError');
  sandbox.window.localStorage.setItem = origSetItem;
  console.log('[PASS] 9. 4 Studio Surfaces, Dot Grid (G), Pure Arrow Geometry, Dirty-Flagged Idle RAF & QuotaExceededError guard verified');

  // 10. Verify Phase 2: Magnetic Snap Guides, Multi-Select Align/Distribute, Z-Order & Tidy Flow Auto-Layout
  app.state.elements = [];
  app.state.selectedIds.clear();
  const m1 = app.createElement('rectangle', { id: 'm_1', x: 50,  y: 260, width: 120, height: 60, text: 'Root' });
  const m2 = app.createElement('rectangle', { id: 'm_2', x: 500, y: 120, width: 120, height: 60, text: 'Branch A' });
  const m3 = app.createElement('rectangle', { id: 'm_3', x: 240, y: 40,  width: 120, height: 60, text: 'Branch B' });
  const ma1 = app.createElement('arrow', {
    id: 'ma_1', x: 110, y: 290, x2: 560, y2: 150,
    startBinding: { elementId: 'm_1', focusAngle: 0, gap: 4 },
    endBinding: { elementId: 'm_2', focusAngle: Math.PI, gap: 4 }
  });
  const ma2 = app.createElement('arrow', {
    id: 'ma_2', x: 110, y: 290, x2: 300, y2: 70,
    startBinding: { elementId: 'm_1', focusAngle: 0, gap: 4 },
    endBinding: { elementId: 'm_3', focusAngle: Math.PI, gap: 4 }
  });
  app.state.elements.push(m1, m2, m3, ma1, ma2);

  // Magnetic snap guide check
  const snapRes = app.computeSnapGuides({ x: 53, y: 400, width: 120, height: 60 }, new Set(['m_2']));
  assert.strictEqual(snapRes.snapDx, -3, 'computeSnapGuides should magnetically snap left edge from 53 to 50');
  assert(snapRes.guides.some(g => g.axis === 'x' && g.pos === 50), 'computeSnapGuides should emit vertical alignment guide at x=50');

  // Multi-select Align & Distribute
  app.state.selectedIds = new Set(['m_1', 'm_2', 'm_3']);
  assert.strictEqual(app.alignSelectedNodes('top'), true, 'alignSelectedNodes(top) should succeed');
  assert(m1.y === m2.y && m2.y === m3.y, 'Align Top must equalize Y coordinates of all selected nodes');
  assert.strictEqual(app.distributeSelectedNodes('horizontal'), true, 'distributeSelectedNodes(horizontal) should succeed');
  const sortedX = [m1, m2, m3].sort((a, b) => a.x - b.x);
  const gap1 = sortedX[1].x - (sortedX[0].x + sortedX[0].width);
  const gap2 = sortedX[2].x - (sortedX[1].x + sortedX[1].width);
  assert(Math.abs(gap1 - gap2) < 0.5, `Horizontal distribute must produce equal gaps (${gap1} vs ${gap2})`);

  // Z-order reorder
  app.state.selectedIds = new Set(['m_1']);
  app.reorderSelection('front');
  assert.strictEqual(app.state.elements[app.state.elements.length - 1].id, 'm_1', 'reorderSelection(front) must move element to top');
  app.reorderSelection('back');
  assert.strictEqual(app.state.elements[0].id, 'm_1', 'reorderSelection(back) must move element to bottom');

  // Tidy Flow Auto-Layout (instant mode for deterministic verification)
  assert.strictEqual(app.tidyFlowLayout({ instant: true }), true, 'tidyFlowLayout should succeed');
  assert(m1.x < m2.x && m1.x < m3.x, 'Tidy Flow must place root layer to the left of downstream branches');
  assert(Math.abs(m2.x - m3.x) < 2, 'Tidy Flow must align sibling branches into the same column');
  assert(Math.abs(m2.y - m3.y) >= 100, 'Tidy Flow must separate sibling branches vertically without overlap');
  console.log('[PASS] 10. Phase 2: Magnetic snap guides, Align/Distribute, Z-order & Tidy Flow auto-layout verified');

  // 11. Verify Phase 3: Self-Contained Animated SVG Export (zero JS, clipped hachure, SMIL <animateMotion>)
  app.state.flowEnabled = true;
  app.setCanvasBackground('#000000');
  const svgOut = app.buildAnimatedSvgString();
  assert(svgOut.startsWith('<svg xmlns="http://www.w3.org/2000/svg"'), 'SVG export must emit valid root <svg>');
  assert(!svgOut.includes('<script'), 'Animated SVG must contain zero <script> tags');
  assert(svgOut.includes('fill="#000000"'), 'Animated SVG must preserve Dark Black studio surface background');
  assert(svgOut.includes('<clipPath id="ef_clip_'), 'Animated SVG must include <clipPath> for zero-bleed hachure fills');
  assert(svgOut.includes('<animateMotion ') && svgOut.includes('<mpath href="#ef_arrow_'), 'Animated SVG must include declarative SMIL <animateMotion> particles');
  assert(svgOut.includes('Root') && svgOut.includes('Branch A'), 'Animated SVG must include diagram text labels');
  console.log('[PASS] 11. Phase 3: Self-contained Animated SVG export (clipped hachure, SMIL <animateMotion>, zero JS) verified');

  // 12. Verify Phase 4: server.js AI Proxy Endpoints & Frontend Ghost Tab State Machine
  const aiStatusRes = await runMockReq('GET', '/api/ai-status');
  assert.strictEqual(aiStatusRes.statusCode, 200, 'GET /api/ai-status must return 200');
  const aiStatusJson = JSON.parse(aiStatusRes.body);
  assert.strictEqual(typeof aiStatusJson.available, 'boolean', '/api/ai-status must return boolean available flag');

  const badSuggestRes = await runMockReq('POST', '/api/suggest-next', '{not-json');
  assert.strictEqual(badSuggestRes.statusCode, 400, 'POST /api/suggest-next with invalid JSON must return 400');

  const missingNodeRes = await runMockReq('POST', '/api/suggest-next', JSON.stringify({}));
  assert.strictEqual(missingNodeRes.statusCode, 400, 'POST /api/suggest-next without sourceNode must return 400');

  // Verify Ghost Tab UI state machine (show -> Shift+Tab cycle -> Tab accept -> Esc dismiss -> offline Tab fallback)
  app.state.selectedIds = new Set(['m_2']);
  const shown = app.showGhostCandidates('m_2', [
    { text: 'Cache Layer\nRedis', type: 'ellipse', color: '#06b6d4' },
    { text: 'Retry Queue\nDLQ', type: 'rectangle', color: '#f59e0b' },
    { text: 'Metrics Sink', type: 'diamond', color: '#10b981' }
  ]);
  assert.strictEqual(shown, true, 'showGhostCandidates must populate active ghost');
  assert.strictEqual(app.state.ghost.index, 0, 'Ghost starts at candidate 0');
  app.handleKeyDown({ key: 'Tab', shiftKey: true });
  assert.strictEqual(app.state.ghost.index, 1, 'Shift+Tab must cycle to candidate 1');
  const countBeforeAccept = app.state.elements.length;
  app.handleKeyDown({ key: 'Tab', shiftKey: false });
  assert.strictEqual(app.state.ghost, null, 'Tab accept must clear active ghost');
  assert.strictEqual(app.state.elements.length, countBeforeAccept + 2, 'Tab accept must materialize node + bound arrow');
  const acceptedNode = app.state.elements.find(e => e.text === 'Retry Queue\nDLQ');
  assert(acceptedNode && acceptedNode.strokeColor === '#f59e0b', 'Accepted ghost node must preserve suggested text & color');

  // Verify Escape dismisses ghost without clearing selection
  app.state.selectedIds = new Set([acceptedNode.id]);
  app.showGhostCandidates(acceptedNode.id, [{ text: 'Alerting', type: 'rectangle', color: '#ef4444' }]);
  app.handleKeyDown({ key: 'Escape' });
  assert.strictEqual(app.state.ghost, null, 'Escape must dismiss ghost');
  assert.strictEqual(app.state.selectedIds.has(acceptedNode.id), true, 'Escape dismissing ghost must keep node selected');

  // Verify offline Tab fallback still chains cleanly
  app.state.ai.serverAvailable = false;
  app.state.ai.byokProvider = 'none';
  const countBeforeOfflineTab = app.state.elements.length;
  app.handleKeyDown({ key: 'Tab', shiftKey: false });
  assert.strictEqual(app.state.elements.length, countBeforeOfflineTab + 2, 'Offline Tab must gracefully fall back to instant node chaining');
  console.log('[PASS] 12. Phase 4: server.js AI proxy guards & Ghost Tab state machine (cycle, accept, Esc, offline fallback) verified');

  // 13. Verify elbow routing, segment editing, persistence, and export using the existing studio sandbox.
  // Reuse the initialized app, canvas mocks, storage, and interaction methods from the checks above.
  function createElbowFixture({ fixed = true } = {}) {
    app.createCanvasTab({ name: 'Elbow routing', zoom: 1 });
    app.setTool('select');
    const start = app.createElement('rectangle', { id: 'start', x: 100, y: 40, width: 300, height: 100 });
    const middle = app.createElement('rectangle', { id: 'middle', x: 100, y: 230, width: 300, height: 120 });
    const end = app.createElement('rectangle', { id: 'end', x: 100, y: 450, width: 300, height: 100 });
    const arrow = app.createElement('arrow', { id: 'route', curveType: 'elbow',
      startBinding: { elementId: start.id, side: 'bottom', focusAngle: Math.PI / 2, lockSide: fixed },
      endBinding: { elementId: end.id, side: 'top', focusAngle: -Math.PI / 2, lockSide: fixed } });
    app.state.elements = [start, middle, end, arrow];
    app.state.selectedIds = new Set([arrow.id]);
    return { start, middle, end, arrow };
  }

  function elbowSegmentIntersectsBlock(a, b, block, padding = 0) {
    const left = block.x - padding, right = block.x + block.width + padding;
    const top = block.y - padding, bottom = block.y + block.height + padding;
    return Math.abs(a.y - b.y) < 1e-5
      ? a.y > top + 1e-5 && a.y < bottom - 1e-5 && Math.max(a.x, b.x) > left + 1e-5 && Math.min(a.x, b.x) < right - 1e-5
      : a.x > left + 1e-5 && a.x < right - 1e-5 && Math.max(a.y, b.y) > top + 1e-5 && Math.min(a.y, b.y) < bottom - 1e-5;
  }

  function assertElbowRoute(arrow) {
    const geometry = app.getArrowGeometry(arrow);
    assert.strictEqual(geometry.routingBlocked, false, 'Elbow route must be available');
    for (let i = 1; i < geometry.waypoints.length; i++) {
      const a = geometry.waypoints[i - 1], b = geometry.waypoints[i];
      assert(Math.abs(a.x - b.x) < 1e-5 || Math.abs(a.y - b.y) < 1e-5, 'Elbow segments must remain orthogonal');
      for (const block of app.state.elements.filter(el => ['rectangle', 'ellipse', 'diamond', 'sticky'].includes(el.type))) {
        assert(!elbowSegmentIntersectsBlock(a, b, block), `Segment ${i} must not pass through ${block.id}`);
        if (block.id !== arrow.startBinding?.elementId && block.id !== arrow.endBinding?.elementId) {
          assert(!elbowSegmentIntersectsBlock(a, b, block, 24), `Segment ${i} must preserve obstacle clearance`);
        }
      }
    }
    return geometry;
  }

  function dragElbowSegment(arrow, index, x, y) {
    const handle = app.getElbowSegmentHandles(app.getArrowGeometry(arrow))[index];
    app.pointerDownWorld(handle.point.x, handle.point.y);
    assert.strictEqual(app.state.drag?.handle, `segment:${index}`, 'Segment midpoint must select its own handle');
    app.pointerMoveWorld(x, y);
    app.pointerUpWorld(x, y);
  }

  // 13a. Route around the middle block with extra bends and fixed endpoint attachments.
  {
    const { arrow, start, end } = createElbowFixture();
    const geometry = assertElbowRoute(arrow);
    assert(geometry.waypoints.length >= 6, 'Fixed bottom/top endpoints require more than the old four waypoints');
    assert(Math.abs(geometry.p0.y - (start.y + start.height + 4)) < 1e-5);
    assert(Math.abs(geometry.p1.y - (end.y - 4)) < 1e-5);
    assert(Math.abs(geometry.tipAngle - Math.PI / 2) < 1e-5);
    assert(geometry.samples.length > geometry.waypoints.length);
  }

  // 13b. Choose automatic attachment sides and keep the route stable when a distant block moves.
  {
    const { arrow } = createElbowFixture({ fixed: false });
    const geometry = assertElbowRoute(arrow);
    assert(Math.abs(geometry.p0.x - 96) < 1e-5 || Math.abs(geometry.p0.x - 404) < 1e-5);
    const distant = app.createElement('rectangle', { id: 'distant', x: 1000, y: 900, width: 100, height: 60 });
    app.state.elements.push(distant);
    assert.deepStrictEqual(app.getArrowGeometry(arrow).waypoints, geometry.waypoints);
    distant.x += 1;
    assert.deepStrictEqual(app.getArrowGeometry(arrow).waypoints, geometry.waypoints);
  }

  // 13c. Expose a drag handle at every segment midpoint, including short endpoint segments.
  {
    const { arrow } = createElbowFixture();
    const handles = app.getElbowSegmentHandles(assertElbowRoute(arrow));
    for (const handle of handles) {
      assert.strictEqual(app.hitTestArrowHandle(handle.point.x, handle.point.y)?.handle, `segment:${handle.index}`);
    }
  }

  // 13d. Preserve a dragged segment through undo and redo, then clear it with Reset route.
  {
    const { arrow } = createElbowFixture();
    const geometry = assertElbowRoute(arrow);
    const handle = app.getElbowSegmentHandles(geometry).find(h => h.axis === 'x' && h.index > 0 && h.index < geometry.waypoints.length - 2);
    const targetX = handle.point.x + (handle.point.x < 250 ? -60 : 60);
    dragElbowSegment(arrow, handle.index, targetX, handle.point.y);
    assert(arrow.elbowPoints.length > 0);
    const adjusted = assertElbowRoute(arrow);
    assert(adjusted.waypoints.some((p, i, points) => i && Math.abs(p.x - targetX) < 1e-5 && Math.abs(points[i - 1].x - targetX) < 1e-5));
    const saved = JSON.stringify(arrow.elbowPoints);
    app.undo();
    assert.strictEqual(app.state.elements.find(el => el.id === arrow.id).elbowPoints.length, 0);
    app.redo();
    const restored = app.state.elements.find(el => el.id === arrow.id);
    assert.strictEqual(JSON.stringify(restored.elbowPoints), saved);
    app.state.selectedIds = new Set([arrow.id]);
    app.resetElbowRoute();
    assert.strictEqual(restored.elbowPoints.length, 0);
    assertElbowRoute(restored);
  }

  // 13e. Add bends when the user drags an elbow arrow that initially has one straight segment.
  {
    createElbowFixture();
    const a = app.createElement('rectangle', { id: 'a', x: 0, y: 0, width: 100, height: 100 });
    const b = app.createElement('rectangle', { id: 'b', x: 400, y: 0, width: 100, height: 100 });
    const arrow = app.createElement('arrow', { id: 'single', curveType: 'elbow',
      startBinding: { elementId: a.id, side: 'right', focusAngle: 0, lockSide: true },
      endBinding: { elementId: b.id, side: 'left', focusAngle: Math.PI, lockSide: true } });
    app.state.elements = [a, b, arrow];
    app.state.selectedIds = new Set([arrow.id]);
    const geometry = assertElbowRoute(arrow);
    assert.strictEqual(geometry.waypoints.length, 2);
    const handle = app.getElbowSegmentHandles(geometry)[0];
    dragElbowSegment(arrow, 0, handle.point.x, handle.point.y + 50);
    assert(assertElbowRoute(arrow).waypoints.length >= 6);
  }

  // 13f. Reroute when a moving block obstructs a manual adjustment or an endpoint node moves.
  {
    const { arrow, middle, end } = createElbowFixture();
    const geometry = assertElbowRoute(arrow);
    const handle = app.getElbowSegmentHandles(geometry).find(h => h.axis === 'x' && h.index > 0 && h.index < geometry.waypoints.length - 2);
    dragElbowSegment(arrow, handle.index, handle.point.x - 80, handle.point.y);
    middle.x = handle.point.x - 110;
    assertElbowRoute(arrow);
    end.x += 400;
    assertElbowRoute(arrow);
  }

  // 13g. Preserve manual adjustments through workspace reload, translated duplication, and JSON import.
  {
    const { arrow } = createElbowFixture();
    arrow.elbowPoints = [{ x: 20, y: 180 }, { x: 20, y: 400 }];
    assertElbowRoute(arrow);
    const workspace = JSON.parse(JSON.stringify(app.serializeWorkspace()));
    assert(app.saveWorkspaceToStorage(), 'Manual route workspace must save to the existing mock storage');
    app.state.elements = [];
    assert(app.loadWorkspaceFromStorage(), 'Manual route workspace must reload from storage');
    const loaded = app.state.elements.find(el => el.id === arrow.id);
    assert.strictEqual(JSON.stringify(loaded.elbowPoints), JSON.stringify(arrow.elbowPoints));
    const clones = app.cloneElementsWithBindings([...app.state.elements], 800, 0);
    const clone = clones.find(el => el.type === 'arrow');
    assert.strictEqual(clone.elbowPoints[0].x, loaded.elbowPoints[0].x + 800);
    assertElbowRoute(clone);
    assert(app.importExcalidrawJson(JSON.stringify(workspace)));
    assert.strictEqual(JSON.stringify(app.state.elements.find(el => el.id === arrow.id).elbowPoints), JSON.stringify(arrow.elbowPoints));
  }

  // 13h. Allow routes through zones, text, freehand strokes, and other arrows.
  {
    const { arrow, middle } = createElbowFixture();
    const middleIndex = app.state.elements.indexOf(middle);
    for (const type of ['zone', 'text', 'freedraw', 'arrow']) {
      app.state.elements[middleIndex] = app.createElement(type, { id: middle.id, x: middle.x, y: middle.y, width: middle.width, height: middle.height });
      const geometry = app.getArrowGeometry(arrow);
      assert.strictEqual(geometry.routingBlocked, false);
      assert.strictEqual(geometry.waypoints.length, 2, `${type} must not force a detour`);
    }
  }

  // 13i. Report overlapping blocks without detaching endpoints, then recover when the overlap is removed.
  {
    const { arrow, start, middle } = createElbowFixture();
    middle.x = start.x - 10; middle.y = start.y - 10;
    middle.width = start.width + 20; middle.height = start.height + 20;
    const geometry = app.getArrowGeometry(arrow);
    assert.strictEqual(geometry.routingBlocked, true);
    assert(geometry.waypoints.length >= 2);
    assert.strictEqual(arrow.startBinding.elementId, start.id);
    middle.x += 1000;
    assertElbowRoute(arrow);
  }

  // 13j. Include every routed bend in SVG motion paths and scene export bounds.
  {
    const { arrow } = createElbowFixture();
    arrow.elbowPoints = [{ x: -150, y: 180 }, { x: -150, y: 400 }];
    const geometry = assertElbowRoute(arrow);
    const bounds = app.getDiagramExportBounds(48);
    for (const point of geometry.waypoints) {
      assert(point.x >= bounds.x && point.x <= bounds.x + bounds.width);
      assert(point.y >= bounds.y && point.y <= bounds.y + bounds.height);
    }
    const svg = app.buildAnimatedSvgString();
    assert(svg.includes('<animateMotion'));
    const motionPath = svg.match(/<path id="ef_arrow_[^"]+" d="([^"]+)"/);
    assert(motionPath, 'SVG must include the routed motion path');
    assert((motionPath[1].match(/Q/g) || []).length >= geometry.waypoints.length - 2);
  }

  // 13k. Reject malformed stored route points before calculating geometry.
  {
    app.createCanvasTab({ name: 'Stored elbow points', zoom: 1 });
    const arrow = app.createElement('arrow', { curveType: 'elbow', x: 0, y: 0, x2: 200, y2: 100,
      elbowPoints: [null, { x: Infinity, y: 1 }, { x: '2', y: 3 }, { x: 50, y: 50 }] });
    assert.strictEqual(arrow.elbowPoints.length, 1);
    app.state.elements = [arrow];
    assertElbowRoute(arrow);
  }

  // 13l. Avoid all four block shapes and preserve ellipse and diamond endpoint attachments.
  {
    for (const type of ['rectangle', 'ellipse', 'diamond', 'sticky']) {
      const { arrow, start, middle, end } = createElbowFixture();
      middle.type = type;
      start.type = 'ellipse';
      end.type = 'diamond';
      const geometry = assertElbowRoute(arrow);
      assert(Math.abs(geometry.p0.y - (start.y + start.height + 4)) < 1e-5);
      assert(Math.abs(geometry.p1.y - (end.y - 4)) < 1e-5);
    }
  }

  // 13m. Translate manual route preferences when both connected nodes move as a group.
  {
    const { arrow, start, middle, end } = createElbowFixture();
    arrow.elbowPoints = [{ x: 20, y: 180 }, { x: 20, y: 400 }];
    const before = JSON.parse(JSON.stringify(arrow.elbowPoints));
    app.state.selectedIds = new Set([start.id, middle.id, end.id]);
    app.pointerDownWorld(start.x + 50, start.y + 50);
    assert.strictEqual(app.state.drag?.mode, 'move');
    app.pointerMoveWorld(start.x + 550, start.y + 150, { altKey: true });
    app.pointerUpWorld(650, 240);
    assert.strictEqual(arrow.elbowPoints[0].x, before[0].x + 500);
    assert.strictEqual(arrow.elbowPoints[0].y, before[0].y + 100);
    assertElbowRoute(arrow);
  }

  // 13n. Keep facing ports straight across narrow gaps for locked, edge-snapped, and automatic bindings.
  {
    const { start, end, arrow } = createElbowFixture();
    app.state.elements = [start, end, arrow];
    for (const binding of [{ lockSide: true }, { coreCenter: false }, { coreCenter: true }]) {
      for (const gap of [8, 20, 40, 47, 48]) {
        const shaftLength = gap === 8 ? 4 : gap - 8;
        end.x = start.x;
        end.y = start.y + start.height + gap;
        arrow.startBinding = { elementId: start.id, side: 'bottom', focusAngle: Math.PI / 2, ...binding };
        arrow.endBinding = { elementId: end.id, side: 'top', focusAngle: -Math.PI / 2, ...binding };
        const vertical = assertElbowRoute(arrow);
        assert.strictEqual(vertical.waypoints.length, 2);
        assert.strictEqual(vertical.p1.y - vertical.p0.y, shaftLength);

        end.x = start.x - end.width - gap;
        end.y = start.y;
        arrow.startBinding = { elementId: start.id, side: 'left', focusAngle: Math.PI, ...binding };
        arrow.endBinding = { elementId: end.id, side: 'right', focusAngle: 0, ...binding };
        const horizontal = assertElbowRoute(arrow);
        assert.strictEqual(horizontal.waypoints.length, 2);
        assert.strictEqual(horizontal.p0.x - horizontal.p1.x, shaftLength);
      }
    }
  }

  // 13o. Shorten a cached detour when its obstacle moves away or is deleted, without moving either endpoint.
  for (const fixed of [true, false]) {
    const { arrow, middle } = createElbowFixture({ fixed });
    assert(assertElbowRoute(arrow).waypoints.length > 2);
    middle.x += 700;
    assert.strictEqual(assertElbowRoute(arrow).waypoints.length, 2);
    middle.x -= 700;
    assert(assertElbowRoute(arrow).waypoints.length > 2);
    app.state.elements = app.state.elements.filter(el => el !== middle);
    assert.strictEqual(assertElbowRoute(arrow).waypoints.length, 2);
  }

  // 13p. Drag a node onto the original shaft and split the elbow into two connected arrows on release.
  {
    const { start, middle, end, arrow } = createElbowFixture();
    Object.assign(middle, { x: 600, y: 250, width: 80, height: 80 });
    assert.strictEqual(assertElbowRoute(arrow).waypoints.length, 2);
    app.pointerDownWorld(640, 290);
    app.pointerMoveWorld(250, 290);
    assert.strictEqual(app.state.splitTargetArrowId, arrow.id);
    assert.strictEqual(app.getArrowGeometry(arrow).waypoints.length, 2, 'The split preview must stay under the dragged node');
    app.pointerUpWorld(250, 290);
    const arrows = app.state.elements.filter(el => el.type === 'arrow');
    assert.strictEqual(arrows.length, 2);
    assert.strictEqual(arrow.startBinding.elementId, start.id);
    assert.strictEqual(arrow.endBinding.elementId, middle.id);
    assert.strictEqual(arrows[1].startBinding.elementId, middle.id);
    assert.strictEqual(arrows[1].endBinding.elementId, end.id);
    arrows.forEach(assertElbowRoute);
  }

  // 13q. Reattach either endpoint to a different node and discard bends from the old connection.
  for (const handle of ['start', 'end']) {
    const { arrow, middle } = createElbowFixture();
    arrow.elbowPoints = [{ x: 20, y: 180 }, { x: 20, y: 400 }];
    const geometry = assertElbowRoute(arrow);
    const point = handle === 'start' ? geometry.p0 : geometry.p1;
    const y = handle === 'start' ? middle.y + middle.height : middle.y;
    app.pointerDownWorld(point.x, point.y);
    assert.strictEqual(app.state.drag?.handle, handle);
    app.pointerMoveWorld(250, y);
    app.pointerUpWorld(250, y);
    assert.strictEqual(arrow[handle + 'Binding'].elementId, middle.id);
    assert.strictEqual(arrow.elbowPoints.length, 0);
    assert.strictEqual(assertElbowRoute(arrow).waypoints.length, 2);
  }

  // 13r. Route through 200 scattered obstacles within the search limit. Use a fixed seed instead of a timing threshold.
  {
    const { start, end, arrow } = createElbowFixture();
    Object.assign(start, { x: 0, y: 0 });
    Object.assign(end, { x: 1900, y: 1950 });
    const random = app.mulberry32(2);
    const blocks = Array.from({ length: 200 }, (_, i) => app.createElement('rectangle', {
      id: 'obstacle-' + i, x: random() * 2150, y: 200 + random() * 1550, width: 65, height: 40
    }));
    app.state.elements = [start, end, arrow, ...blocks];
    assertElbowRoute(arrow);
  }

  // 13s. Drag a short shaft sideways and verify the rendered segment follows the pointer after release.
  for (const fixed of [true, false]) {
    const { start, end, arrow } = createElbowFixture({ fixed });
    app.state.elements = [start, end, arrow];
    for (const gap of [8, 12, 20, 40, 48, 60]) {
      end.y = start.y + start.height + gap;
      const straight = assertElbowRoute(arrow);
      assert.strictEqual(straight.waypoints.length, 2);
      const handle = app.getElbowSegmentHandles(straight)[0];
      const targetX = handle.point.x + 50;
      dragElbowSegment(arrow, 0, targetX, handle.point.y);
      const adjusted = assertElbowRoute(arrow);
      assert.deepStrictEqual(adjusted.p0, straight.p0);
      assert.deepStrictEqual(adjusted.p1, straight.p1);
      assert(app.getElbowSegmentHandles(adjusted).some(h => h.axis === 'x' && h.point.x === targetX),
        `The dragged shaft must remain visible at x=${targetX} across a ${gap}px gap`);
      app.resetElbowRoute();
      assert.deepStrictEqual(assertElbowRoute(arrow).waypoints, straight.waypoints);
    }
  }

  // 13t. Moving a locked attachment along a blocked edge must update the cached fallback endpoint.
  for (const isStart of [true, false]) {
    const { start, middle, end, arrow } = createElbowFixture();
    middle.y = isStart ? start.y + start.height : end.y - middle.height;
    const endpoint = isStart ? 'p0' : 'p1';
    const binding = isStart ? arrow.startBinding : arrow.endBinding;
    const before = app.getArrowGeometry(arrow);
    assert.strictEqual(before.routingBlocked, true);
    binding.focusAngle = isStart ? 1.2 : -1.2;
    const after = app.getArrowGeometry(arrow);
    assert.strictEqual(after.routingBlocked, true);
    assert.notStrictEqual(after[endpoint].x, before[endpoint].x);
    assert.deepStrictEqual(after[endpoint], app.getArrowGeometry({ ...arrow })[endpoint]);
  }
  console.log('[PASS] 13. Elbow routing: 20 checks for obstacles, segment handles, persistence, group movement, splitting, and SVG export verified');

  // 14. Optional arrow labels: drawn as a pill at the midpoint, editable, exported, and imported
  const lblA = app.createElement('rectangle', { id: 'lbl_a', x: 0, y: 0, width: 140, height: 70, text: 'Confident?' });
  const lblB = app.createElement('rectangle', { id: 'lbl_b', x: 400, y: 0, width: 140, height: 70, text: 'Auto' });
  const lblArrow = app.createElement('arrow', { id: 'lbl_ab', x: 140, y: 35, x2: 400, y2: 35, label: 'yes',
    startBinding: { elementId: 'lbl_a' }, endBinding: { elementId: 'lbl_b' } });
  assert.strictEqual(lblArrow.label, 'yes', 'Arrows accept an optional label');
  assert.strictEqual(lblArrow.text, '', 'Arrow text stays empty; the label is a separate field');
  assert.strictEqual(app.createElement('arrow', { x: 0, y: 0, x2: 10, y2: 0 }).label, '', 'Arrows are unlabeled by default');
  assert.strictEqual(lblA.label, undefined, 'Only arrows carry a label');
  const lblTextCtx = createMockCtx();
  app.drawElementText(lblTextCtx, lblArrow, { forExport: true });
  assert.strictEqual(lblTextCtx.calls.filter(c => c.fn === 'fillText').length, 0, 'drawElementText still never writes on arrows');
  const lblCtx = createMockCtx();
  app.renderScenePasses(lblCtx, 0, { elements: [lblA, lblB, lblArrow], forExport: true });
  const lblWrites = lblCtx.calls.filter(c => c.fn === 'fillText' && c.text === 'yes');
  assert.strictEqual(lblWrites.length, 1, 'The scene renderer draws the arrow label once');
  const lblGeom = app.getArrowGeometry(lblArrow);
  assert(Math.abs(lblWrites[0].x - lblGeom.labelPt.x) < 1, 'The label sits on the arrow midpoint');
  assert.strictEqual(lblGeom.gapStartDist, -1, 'Labels never cut a gap in the arrow shaft');
  assert(app.buildAnimatedSvgString({ elements: [lblA, lblB, lblArrow] }).includes('>yes</text>'), 'Animated SVG export includes arrow labels');

  // Excalidraw files bind arrow text as a separate text element; it becomes the arrow's label
  const exScene = { type: 'excalidraw', elements: [
    { id: 'ex_a', type: 'rectangle', x: 0, y: 0, width: 120, height: 60 },
    { id: 'ex_b', type: 'rectangle', x: 300, y: 0, width: 120, height: 60 },
    { id: 'ex_ab', type: 'arrow', x: 120, y: 30, points: [[0, 0], [180, 0]], boundElements: [{ type: 'text', id: 'ex_lbl' }] },
    { id: 'ex_lbl', type: 'text', x: 200, y: 20, width: 20, height: 20, text: 'no', containerId: 'ex_ab' }
  ] };
  assert(app.importExcalidrawJson(JSON.stringify(exScene)), 'Excalidraw scene with a bound arrow label imports');
  assert.strictEqual(app.state.elements.find(e => e.id === 'ex_ab').label, 'no', 'Bound arrow text imports as the arrow label');
  assert(!app.state.elements.some(e => e.id === 'ex_lbl'), 'The bound text is not duplicated as a loose text element');
  app.importExcalidrawJson(JSON.stringify({ elements: app.state.elements }));
  assert.strictEqual(app.state.elements.find(e => e.id === 'ex_ab').label, 'no', 'Labels survive a save and reload');
  console.log('[PASS] 14. Optional arrow labels: midpoint pill, unbroken shaft, SVG export, Excalidraw import, and round trip verified');

  // 15. Plain lines: endArrowhead null draws no arrowhead (lifelines, associations); default stays an arrow
  assert.strictEqual(app.createElement('arrow', { x: 0, y: 0, x2: 100, y2: 0 }).endArrowhead, 'arrow', 'Arrows keep their arrowhead by default');
  const plain = app.createElement('arrow', { id: 'plain_1', x: 0, y: 0, x2: 200, y2: 0, endArrowhead: null, strokeStyle: 'dashed' });
  assert.strictEqual(plain.endArrowhead, null, 'endArrowhead: null is kept');
  assert.strictEqual(app.createElement('arrow', { x: 0, y: 0, x2: 1, y2: 0, endArrowhead: 'none' }).endArrowhead, null, "endArrowhead: 'none' is accepted");
  const headed = app.createElement('arrow', { id: 'headed_1', x: 0, y: 0, x2: 200, y2: 0, strokeStyle: 'dashed' });
  const strokes = el => {
    const c = createMockCtx();
    app.renderScenePasses(c, 0, { elements: [el], forExport: true });
    return c.calls.filter(x => x.fn === 'stroke').length;
  };
  assert(strokes(plain) < strokes(headed), 'A plain line draws fewer strokes than the same arrow with a head');
  const svgPaths = el => (app.buildAnimatedSvgString({ elements: [el] }).match(/<path /g) || []).length;
  assert(svgPaths(plain) < svgPaths(headed), 'Animated SVG export omits the arrowhead of a plain line');
  assert(app.importExcalidrawJson(JSON.stringify({ elements: [{ id: 'ex_line', type: 'line', x: 0, y: 0, points: [[0, 0], [100, 0]], endArrowhead: null }] })));
  assert.strictEqual(app.state.elements.find(e => e.id === 'ex_line').endArrowhead, null, 'Imported Excalidraw lines stay plain lines');
  console.log('[PASS] 15. Plain lines without arrowheads (canvas, SVG export, Excalidraw import) verified');

  console.log('\nALL EXCALIFLOW VERIFICATION CHECKS PASSED SUCCESSFULLY!');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
