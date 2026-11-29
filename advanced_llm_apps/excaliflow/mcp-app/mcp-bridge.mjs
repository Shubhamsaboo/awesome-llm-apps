import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
  applyHostFonts
} from '@modelcontextprotocol/ext-apps';

(function initExcaliFlowMcpBridge() {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  if (window.parent === window) return; // Standalone browser mode — stay completely inert

  const app = new App({ name: 'ExcaliFlow', version: '1.2.0' }, {}, { autoResize: false });
  const VALID_STREAM_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);

  let currentDiagramId = null;
  let currentRevision = 0;
  let currentTitle = 'ExcaliFlow';
  let currentOpenUrl = null;
  let userPickedSurface = false;
  let suppressSave = false;
  let saveTimer = null;
  let pulseTimer = null;
  let saveInFlight = false;
  let saveQueued = false;
  let lastSyncedModelSummary = '';
  let isConnected = false;
  let connectPromise = null;
  let isInlineMode = window.innerHeight > 0 && window.innerHeight <= 260;
  let lastStreamedSignature = '';
  let lastStreamedAt = 0;
  let hasHydratedDiagram = false;
  let sawToolLifecycle = false;

  document.body.classList.add('mcp-app-mode', 'mcp-app-loading');

  function getActiveTab() {
    if (!window.state?.tabs) return null;
    return window.state.tabs.find(t => t.id === window.state.activeTabId) || null;
  }

  function getActiveDiagramId() {
    const tab = getActiveTab();
    if (tab) return tab.mcpDiagramId ?? null;
    return currentDiagramId;
  }

  function getActiveRevision() {
    const tab = getActiveTab();
    if (tab) return Number.isInteger(tab.mcpRevision) ? tab.mcpRevision : 0;
    return currentRevision;
  }

  function setActiveTabDiagramMeta(diagramId, revision, openUrl, customSurface) {
    const tab = getActiveTab();
    if (tab) {
      tab.mcpDiagramId = diagramId ?? null;
      if (typeof revision === 'number') tab.mcpRevision = revision;
      if (openUrl !== undefined) tab.mcpOpenUrl = openUrl;
      if (typeof customSurface === 'boolean') tab.mcpCustomSurface = customSurface;
    }
    currentDiagramId = diagramId ?? null;
    if (typeof revision === 'number') currentRevision = revision;
    if (openUrl !== undefined) currentOpenUrl = openUrl;
    if (typeof customSurface === 'boolean') userPickedSurface = customSurface;
  }

  window.__excaliflowOnTabSwitch = (tab) => {
    if (!tab) return;
    currentDiagramId = tab.mcpDiagramId ?? null;
    currentRevision = Number.isInteger(tab.mcpRevision) ? tab.mcpRevision : 0;
    currentOpenUrl = tab.mcpOpenUrl ?? null;
    currentTitle = tab.name || 'ExcaliFlow';
    userPickedSurface = Boolean(tab.mcpCustomSurface);
    updateCapabilityButtons();
  };

  function showErrorBanner(message) {
    document.body.classList.remove('mcp-app-loading');
    const banner = document.getElementById('mcpErrorBanner');
    const text = document.getElementById('mcpErrorText');
    if (!banner || !text) return;
    if (!message) {
      banner.classList.remove('visible');
      return;
    }
    text.textContent = message;
    banner.classList.add('visible');
  }

  function detectInlineSurface(ctx) {
    if (ctx?.displayMode === 'fullscreen') return false;
    // Once connected, containerDimensions.maxHeight is Antigravity's authoritative inline signal (SKILL.md)
    if (isConnected) {
      return typeof ctx?.containerDimensions?.maxHeight === 'number';
    }
    if (ctx && typeof ctx.containerDimensions?.maxHeight === 'number') return true;
    return isInlineMode;
  }

  function computeDesiredInlineHeight(maxAllowed = 760) {
    const safeMax = Math.max(240, Number(maxAllowed) || 760);
    const cap = Math.min(680, safeMax);
    const floor = Math.min(380, cap);
    const els = window.state?.elements || [];
    if (els.length === 0) return Math.min(460, cap);
    const bounds = window.getDiagramExportBounds?.(20);
    const stage = document.getElementById('canvasStage');
    const vw = Math.max(400, stage?.getBoundingClientRect?.().width || window.innerWidth || 760);
    if (!bounds || !bounds.width || !bounds.height) return Math.min(500, cap);
    const aspectH = Math.round((bounds.height / Math.max(240, bounds.width)) * Math.max(280, vw - 36)) + 132;
    return Math.max(floor, Math.min(cap, aspectH));
  }

  function applyInlineHeight(ctx) {
    if (!isInlineMode) {
      document.documentElement.classList.remove('mcp-inline-mode');
      document.body.classList.remove('mcp-inline-mode');
      document.documentElement.style.removeProperty('--mcp-inline-height');
      return;
    }
    const maxH = ctx?.containerDimensions?.maxHeight || 760;
    const desiredH = computeDesiredInlineHeight(maxH);
    document.documentElement.classList.add('mcp-inline-mode');
    document.body.classList.add('mcp-inline-mode');
    document.documentElement.style.setProperty('--mcp-inline-height', `${desiredH}px`);
    if (isConnected) {
      try {
        app.sendSizeChanged?.({ height: desiredH });
      } catch {}
    }
  }

  function applySurfaceMode(ctx) {
    isInlineMode = detectInlineSurface(ctx);
    document.body.classList.add('mcp-app-mode');
    document.body.classList.toggle('mcp-inline-compact', isInlineMode);
    applyInlineHeight(ctx);

    const sb = document.getElementById('leftSidebar');
    if (sb && (isInlineMode || window.innerWidth <= 820)) {
      sb.classList.add('collapsed');
    }

    requestAnimationFrame(() => {
      window.resizeCanvases?.();
      if (window.state?.elements?.length > 0 && !window.__mcpUserCameraMoved) window.fitToScreen?.();
    });
  }

  function applyHostTheme(ctx) {
    if (!ctx) return;
    if (ctx.theme) applyDocumentTheme(ctx.theme);
    if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
    if (ctx.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts);
    if (!userPickedSurface && ctx.theme && typeof window.setCanvasBackground === 'function') {
      window.setCanvasBackground(ctx.theme === 'dark' ? '#000000' : '#faf8f4');
      window.cancelPendingWorkspaceSave?.();
    }
  }

  function setStatusPill(text, spinning = false) {
    const pill = document.getElementById('mcpStatusPill');
    const lbl = document.getElementById('mcpStatusText');
    if (!pill || !lbl) return;
    if (!text) {
      pill.classList.remove('visible');
      return;
    }
    lbl.textContent = text;
    pill.classList.toggle('spinning', Boolean(spinning));
    pill.classList.add('visible');
  }

  async function refreshSavedDiagramsDropdown() {
    if (isInlineMode || !isConnected) return;
    const caps = app.getHostCapabilities?.() || {};
    if (!caps.serverTools) return;
    const sel = document.getElementById('mcpDiagramSelect');
    if (!sel) return;
    try {
      const res = await app.callServerTool({ name: 'app_list_diagrams', arguments: {} });
      const list = res?.structuredContent?.diagrams || [];
      if (list.length === 0) {
        sel.style.display = 'none';
        return;
      }
      const activeId = getActiveDiagramId();
      sel.replaceChildren();
      for (const item of list.slice(0, 25)) {
        const opt = document.createElement('option');
        opt.value = item.diagramId;
        opt.textContent = `${item.title || item.diagramId} (${item.nodeCount})`;
        if (item.diagramId === activeId) opt.selected = true;
        sel.appendChild(opt);
      }
      sel.style.display = 'inline-block';
    } catch {}
  }

  async function loadDiagramFromServer(diagramId, opts = {}) {
    if (!isConnected && connectPromise) {
      try { await connectPromise; } catch { return false; }
    }
    if (!isConnected) return false;
    const caps = app.getHostCapabilities?.() || {};
    if (!caps.serverTools) return false;
    try {
      const res = await app.callServerTool({
        name: 'app_load_diagram',
        arguments: {
          diagramId: diagramId || undefined,
          ...(typeof opts.sinceRevision === 'number' ? { sinceRevision: opts.sinceRevision } : {})
        }
      });
      if (res?.isError) return false;
      const sc = res?.structuredContent;
      if (!sc || sc.unchanged) return false;
      applyStructuredPayload({
        ...sc,
        animateDrawIn: Boolean(opts.animateDrawIn),
        ...(Array.isArray(opts.animateElementIds) ? { animateElementIds: opts.animateElementIds } : {}),
        ...(Array.isArray(opts.pulseNodeIds) ? { pulseNodeIds: opts.pulseNodeIds } : {}),
        ...(opts.toast ? { toast: opts.toast } : {})
      });
      return true;
    } catch {
      return false;
    }
  }

  function injectMcpToolbar() {
    if (document.getElementById('mcpActionBar')) return;

    // Minimalist top-left floating title + flow toggle for clean inline gallery view
    const headerChip = document.createElement('div');
    headerChip.id = 'mcpInlineHeader';
    headerChip.className = 'glass-panel';
    headerChip.innerHTML = `
      <span class="mcp-brand-dot">E</span>
      <span id="mcpHeaderTitle" class="mcp-title-badge">ExcaliFlow</span>
      <div class="v-divider"></div>
      <button id="mcpFlowToggleBtn" class="ui-btn active" title="Toggle Live Flow">
        <span id="mcpFlowDot" class="flow-status-dot"></span>
        <span>Flow</span>
      </button>
    `;
    document.body.appendChild(headerChip);

    // Whisper-quiet floating Excalidraw-style inline micro-dock (always directly editable — zero manual Edit toggle)
    const toolDock = document.createElement('div');
    toolDock.id = 'mcpInlineToolDock';
    toolDock.className = 'glass-panel';
    toolDock.innerHTML = `
      <button class="ui-btn ui-btn-icon active" data-mcp-tool="select" title="Select & Drag (1)" aria-label="Select">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><path d="M4 4l7.07 17 2.51-7.39L21 11.07z"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="rectangle" title="Rectangle (2)" aria-label="Rectangle">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2.5"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="diamond" title="Decision Diamond (3)" aria-label="Diamond">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><polygon points="12 3 21 12 12 21 3 12"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="ellipse" title="Ellipse (4)" aria-label="Ellipse">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><ellipse cx="12" cy="12" rx="9" ry="7"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="arrow" title="Arrow Connector (5)" aria-label="Arrow">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><line x1="5" y1="19" x2="19" y2="5"/><polyline points="9 5 19 5 19 15"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="sticky" title="Sticky Note (9)" aria-label="Sticky Note">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><path d="M15.5 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8.5L15.5 3z"/><polyline points="15 3 15 9 21 9"/></svg>
      </button>
      <button class="ui-btn ui-btn-icon" data-mcp-tool="text" title="Text Label (8)" aria-label="Text">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><polyline points="4 7 4 4 20 4 20 7"/><line x1="9" y1="20" x2="15" y2="20"/><line x1="12" y1="4" x2="12" y2="20"/></svg>
      </button>
      <div class="v-divider"></div>
      <button id="mcpInlineTidyBtn" class="ui-btn ui-btn-icon" title="Tidy Flow Layout (⇧⌘L)" aria-label="Tidy Layout">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><rect x="3" y="4" width="6" height="5" rx="1"/><rect x="15" y="4" width="6" height="5" rx="1"/><rect x="9" y="15" width="6" height="5" rx="1"/><path d="M6 9v3h12V9"/><path d="M12 12v3"/></svg>
      </button>
      <button id="mcpInlineUndoBtn" class="ui-btn ui-btn-icon" title="Undo (⌘Z)" aria-label="Undo" disabled>
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>
      </button>
    `;
    document.body.appendChild(toolDock);

    // Bottom-right sleek action pill (edits & selection auto-sync to Antigravity chat — zero manual toggles)
    const bar = document.createElement('div');
    bar.id = 'mcpActionBar';
    bar.className = 'glass-panel';
    bar.innerHTML = `
      <select id="mcpDiagramSelect" title="Switch saved ExcaliFlow diagram" style="display:none"></select>
      <span id="mcpAutoSyncBadge" class="mcp-sync-badge" title="Your edits and selection automatically sync to your next chat message" style="display:none">
        <span class="mcp-sync-dot"></span>
        <span>Auto-synced</span>
      </span>
      <button id="mcpReplayBtn" class="ui-btn ui-btn-icon" title="Replay Draw-In Animation" aria-label="Replay Draw-In">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>
      </button>
      <button id="mcpSvgBtn" class="ui-btn ui-btn-icon" title="Export Animated SVG" aria-label="Export Animated SVG">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
      </button>
      <button id="mcpOpenExternalBtn" class="ui-btn primary" title="Open live diagram in standalone ExcaliFlow" style="display:none">
        <svg class="ui-icon-sm" viewBox="0 0 24 24"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
        <span>Open in ExcaliFlow</span>
      </button>
    `;
    document.body.appendChild(bar);

    const status = document.createElement('div');
    status.id = 'mcpStatusPill';
    status.className = 'glass-panel';
    status.innerHTML = '<span class="mcp-spinner"></span><span id="mcpStatusText"></span>';
    document.body.appendChild(status);

    const errBanner = document.createElement('div');
    errBanner.id = 'mcpErrorBanner';
    errBanner.className = 'glass-panel';
    errBanner.setAttribute('role', 'alert');
    errBanner.innerHTML = `
      <div id="mcpErrorText"></div>
      <button id="mcpErrorRetryBtn" class="ui-btn primary">Reload Latest Diagram</button>
    `;
    document.body.appendChild(errBanner);

    document.getElementById('mcpErrorRetryBtn')?.addEventListener('click', async () => {
      showErrorBanner('');
      const ok = await loadDiagramFromServer(getActiveDiagramId(), { animateDrawIn: false });
      if (!ok) showErrorBanner('Could not load diagram from ExcaliFlow MCP server.');
    });

    document.getElementById('mcpDiagramSelect')?.addEventListener('change', async (e) => {
      const nextId = e.target.value;
      if (nextId) await loadDiagramFromServer(nextId, { animateDrawIn: false });
    });

    const syncInlineToolHighlight = () => {
      const active = window.state?.activeTool || 'select';
      toolDock.querySelectorAll('[data-mcp-tool]').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-mcp-tool') === active);
      });
    };
    toolDock.querySelectorAll('[data-mcp-tool]').forEach(btn => {
      btn.addEventListener('click', () => {
        const t = btn.getAttribute('data-mcp-tool');
        if (t) window.setTool?.(t);
        syncInlineToolHighlight();
      });
    });
    window.addEventListener('keydown', () => setTimeout(syncInlineToolHighlight, 0));
    window.addEventListener('pointerup', () => setTimeout(syncInlineToolHighlight, 0));

    document.getElementById('mcpInlineTidyBtn')?.addEventListener('click', () => {
      window.tidyFlowLayout?.();
    });
    document.getElementById('mcpInlineUndoBtn')?.addEventListener('click', () => {
      window.undo?.();
    });

    document.getElementById('mcpFlowToggleBtn')?.addEventListener('click', () => {
      if (!window.state) return;
      window.state.flowEnabled = !window.state.flowEnabled;
      document.getElementById('mcpFlowToggleBtn')?.classList.toggle('active', window.state.flowEnabled);
      document.getElementById('mcpFlowDot')?.classList.toggle('paused', !window.state.flowEnabled);
      window.updateHeaderButtons?.({ userEdit: true });
      window.markInteractiveDirty?.();
    });

    document.getElementById('mcpReplayBtn')?.addEventListener('click', () => {
      window.playDiagramDrawIn?.();
    });

    async function downloadViaMcpHost(blob, filename) {
      const caps = app.getHostCapabilities?.() || {};
      if (!caps.downloadFile || typeof app.downloadFile !== 'function') return false;
      const mimeType = blob.type || 'application/octet-stream';
      const safeName = encodeURIComponent(String(filename || 'excaliflow-export').replace(/^\/+/, ''));
      const uri = `file:///${safeName}`;
      try {
        let resource;
        if (/^(text\/|application\/json|image\/svg\+xml)/i.test(mimeType)) {
          resource = { uri, mimeType, text: await blob.text() };
        } else {
          const buf = await blob.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = '';
          for (let i = 0; i < bytes.length; i += 0x8000) {
            binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
          }
          resource = { uri, mimeType, blob: btoa(binary) };
        }
        const res = await app.downloadFile({
          contents: [{ type: 'resource', resource }]
        });
        return !res?.isError;
      } catch {
        return false;
      }
    }

    // Route top-header PNG / Animated SVG / JSON / WebM exports through MCP Apps downloadFile inside sandboxed iframes
    window.__excaliflowDownloadBlob = (blob, filename) => {
      const caps = app.getHostCapabilities?.() || {};
      if (!caps.downloadFile || typeof app.downloadFile !== 'function') return false;
      downloadViaMcpHost(blob, filename).then(ok => {
        if (!ok) window.showToast?.('Export blocked by host — click "Open in ExcaliFlow" to download');
      });
      return true;
    };

    document.getElementById('mcpSvgBtn')?.addEventListener('click', async () => {
      const svg = window.buildAnimatedSvgString?.();
      if (!svg) return;
      const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
      const ok = await downloadViaMcpHost(blob, 'excaliflow-animated.svg');
      if (ok) {
        window.showToast?.('Exported Animated SVG (excaliflow-animated.svg)');
        return;
      }
      window.exportAnimatedSvg?.();
    });

    document.getElementById('mcpOpenExternalBtn')?.addEventListener('click', async () => {
      await openInStandaloneExcaliFlow();
    });

    document.querySelectorAll('.surface-dot[data-surface-bg]').forEach(btn => {
      btn.addEventListener('click', () => {
        userPickedSurface = true;
        const tab = getActiveTab();
        if (tab) tab.mcpCustomSurface = true;
      });
    });
  }

  function updateCapabilityButtons() {
    const caps = app.getHostCapabilities?.() || {};
    const openBtn = document.getElementById('mcpOpenExternalBtn');
    const titleEl = document.getElementById('mcpHeaderTitle');
    const flowBtn = document.getElementById('mcpFlowToggleBtn');
    const flowDot = document.getElementById('mcpFlowDot');
    const openUrl = getActiveTab()?.mcpOpenUrl || currentOpenUrl;
    if (openBtn) openBtn.style.display = (caps.openLinks && openUrl) ? 'inline-flex' : 'none';
    if (titleEl) titleEl.textContent = currentTitle || 'ExcaliFlow';
    if (flowBtn && window.state) flowBtn.classList.toggle('active', window.state.flowEnabled !== false);
    if (flowDot && window.state) flowDot.classList.toggle('paused', window.state.flowEnabled === false);
  }

  function buildDiagramSummaryForModel() {
    const els = window.state?.elements || [];
    const nodes = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
    const zones = els.filter(e => e.type === 'zone');
    const arrows = els.filter(e => e.type === 'arrow');
    const selected = Array.from(window.state?.selectedIds || []);
    const nodeMap = new Map(nodes.map(n => [n.id, n]));
    const activeId = getActiveDiagramId();

    const nodeLines = nodes.map(n => {
      const selTag = selected.includes(n.id) ? ' [SELECTED]' : '';
      const pos = Number.isFinite(n.x) && Number.isFinite(n.y) ? ` @(${Math.round(n.x)},${Math.round(n.y)})` : '';
      return `- ${n.id} (${n.type}, ${n.strokeColor}${pos}): "${String(n.text || '').replace(/\n/g, ' / ')}"${selTag}`;
    });
    const edgeLines = arrows.map(a => {
      const fromId = a.startBinding?.elementId || 'free';
      const toId = a.endBinding?.elementId || 'free';
      const fromLbl = nodeMap.get(fromId)?.text?.replace(/\n/g, ' / ') || fromId;
      const toLbl = nodeMap.get(toId)?.text?.replace(/\n/g, ' / ') || toId;
      return `- ${a.id}: ${fromId} ("${fromLbl}") -> ${toId} ("${toLbl}")`;
    });

    return [
      `ExcaliFlow Diagram: "${currentTitle}" (id: ${activeId || 'unsaved'}, rev: ${currentRevision || 1})`,
      ...(zones.length ? [`Zones: ${zones.map(z => `${z.id} ("${z.text}")`).join(', ')}`] : []),
      `Nodes (${nodes.length}):`,
      ...nodeLines,
      `Connectors (${arrows.length}):`,
      ...edgeLines
    ].join('\n');
  }

  async function autoSyncContextToChat() {
    if (!isConnected || suppressSave || !hasHydratedDiagram || !window.state) return;
    const caps = app.getHostCapabilities?.() || {};
    if (!caps.updateModelContext) return;
    const summary = buildDiagramSummaryForModel();
    if (summary === lastSyncedModelSummary) return;
    try {
      await app.updateModelContext({
        content: [{ type: 'text', text: summary }]
      });
      lastSyncedModelSummary = summary;
      const badge = document.getElementById('mcpAutoSyncBadge');
      if (badge) {
        badge.style.display = 'inline-flex';
        badge.classList.remove('pulse');
        void badge.offsetWidth;
        badge.classList.add('pulse');
      }
    } catch {}
  }

  async function openInStandaloneExcaliFlow() {
    const caps = app.getHostCapabilities?.() || {};
    let saved = null;
    try {
      saved = await persistDiagramToServer(true);
    } catch {}
    const targetUrl = saved?.openUrl || getActiveTab()?.mcpOpenUrl || currentOpenUrl;
    if (targetUrl && caps.openLinks) {
      try {
        const openRes = await app.openLink({ url: targetUrl });
        if (openRes?.isError) {
          window.showToast?.('Host blocked opening external ExcaliFlow window');
        } else {
          window.showToast?.('Opened in ExcaliFlow');
        }
      } catch {
        window.showToast?.('Could not launch ExcaliFlow window');
      }
    } else {
      window.showToast?.('Standalone bridge URL unavailable');
    }
  }

  // Single-flight coalesced save queue (prevents concurrent RPC races & Antigravity's 4-in-flight ceiling)
  async function executeSingleFlightSave() {
    if (suppressSave || !window.state || !isConnected) return null;
    if (saveInFlight) {
      saveQueued = true;
      return null;
    }
    const caps = app.getHostCapabilities?.() || {};
    let sc = null;
    let wasStaleRejected = false;
    saveInFlight = true;
    try {
      if (caps.serverTools) {
        const activeTab = getActiveTab();
        const title = (activeTab && activeTab.name) || currentTitle || 'ExcaliFlow Diagram';
        currentTitle = title;
        const activeId = getActiveDiagramId();
        const activeRev = getActiveRevision();
        const res = await app.callServerTool({
          name: 'app_save_diagram',
          arguments: {
            diagramId: activeId || undefined,
            title,
            expectedRevision: activeId && activeRev > 0 ? activeRev : undefined,
            explicitSurface: userPickedSurface,
            diagram: {
              elements: window.state.elements,
              canvasBg: userPickedSurface ? window.state.canvasBg : undefined,
              userCustomSurface: userPickedSurface,
              flowMode: window.state.flowMode,
              flowSpeed: window.state.flowSpeed,
              flowEnabled: window.state.flowEnabled
            }
          }
        });
        sc = res?.structuredContent || null;
        if (sc?.staleRejected && sc.diagramId) {
          wasStaleRejected = true;
          saveQueued = false;
          window.showToast?.('Diagram updated elsewhere — reloading latest version');
        } else if (sc?.diagramId) {
          setActiveTabDiagramMeta(sc.diagramId, sc.revision ?? activeRev + 1, sc.openUrl ?? currentOpenUrl, userPickedSurface);
        }
        updateCapabilityButtons();
        refreshSavedDiagramsDropdown().catch(() => {});
      }
    } catch {
      window.showToast?.('Could not save diagram changes to ExcaliFlow storage');
    } finally {
      saveInFlight = false;
    }

    if (wasStaleRejected && sc?.diagramId) {
      await loadDiagramFromServer(sc.diagramId, { animateDrawIn: false });
      return sc;
    }

    await autoSyncContextToChat();

    if (saveQueued) {
      saveQueued = false;
      return await executeSingleFlightSave();
    }
    return sc;
  }

  async function persistDiagramToServer(immediate = false) {
    if (suppressSave || !window.state || !hasHydratedDiagram) return null;
    if (immediate) {
      clearTimeout(saveTimer);
      saveTimer = null;
      return await executeSingleFlightSave();
    }
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      executeSingleFlightSave().catch(() => {});
    }, 350);
    return null;
  }

  // Live streaming preview as the LLM generates nodes & edges in ontoolinputpartial
  function previewPartialArgs(args) {
    if (!args || !Array.isArray(args.nodes) || !window.state) return;
    const validNodes = args.nodes
      .map(n => {
        if (!n || typeof n.id !== 'string') return null;
        const rawText = String(n.text || n.label || n.title || '').trim();
        if (!rawText) return null;
        const text = n.subtitle && !rawText.includes('\n') ? `${rawText}\n${String(n.subtitle).trim()}` : rawText;
        return { ...n, text };
      })
      .filter(Boolean);
    const validEdges = (Array.isArray(args.edges) ? args.edges : [])
      .map(e => (e ? { ...e, from: e.from || e.source, to: e.to || e.target } : null))
      .filter(e => e && e.from && e.to && e.from !== e.to);
    if (validNodes.length === 0) return;
    const sig = validNodes.map(n => `${n.id}:${n.type || ''}:${n.text.length}`).join('|') + '#' + validEdges.length;
    const now = Date.now();
    if (sig === lastStreamedSignature || (now - lastStreamedAt < 80 && validNodes.length > 1)) return;
    lastStreamedSignature = sig;
    lastStreamedAt = now;

    showErrorBanner('');
    document.body.classList.remove('mcp-app-loading');
    if (args.title) currentTitle = args.title;

    suppressSave = true;
    clearTimeout(saveTimer);
    window.cancelPendingWorkspaceSave?.();
    try {
      const palette = ['#0070f3', '#7928ca', '#10b981', '#06b6d4', '#f59e0b', '#ef4444'];
      const cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(validNodes.length))));
      const builtNodes = validNodes.map((rn, idx) => {
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        const safeType = VALID_STREAM_TYPES.has(rn.type) ? rn.type : 'rectangle';
        return window.createElement(safeType, {
          id: rn.id,
          text: rn.text,
          x: typeof rn.x === 'number' ? rn.x : 80 + col * 240,
          y: typeof rn.y === 'number' ? rn.y : 120 + row * 130,
          width: rn.width || 168,
          height: rn.height || 74,
          strokeColor: rn.color || palette[idx % palette.length],
          fillStyle: rn.fillStyle || 'solid',
          roughness: 0.42,
          strokeWidth: 2.0
        });
      });
      const nodeById = new Map(builtNodes.map(n => [n.id, n]));
      const builtEdges = [];
      for (let i = 0; i < validEdges.length; i++) {
        const re = validEdges[i];
        const s = nodeById.get(re.from);
        const t = nodeById.get(re.to);
        if (!s || !t) continue;
        const sc = { x: s.x + s.width / 2, y: s.y + s.height / 2 };
        const tc = { x: t.x + t.width / 2, y: t.y + t.height / 2 };
        const aOut = Math.atan2(tc.y - sc.y, tc.x - sc.x);
        const aIn = Math.atan2(sc.y - tc.y, sc.x - tc.x);
        builtEdges.push(window.createElement('arrow', {
          id: `stream_edge_${i}`,
          x: sc.x, y: sc.y, x2: tc.x, y2: tc.y,
          strokeColor: re.color || s.strokeColor,
          curveType: re.curveType || 'curved',
          roughness: 0.42,
          strokeWidth: 2.0,
          startBinding: { elementId: s.id, focusAngle: aOut, gap: 4 },
          endBinding: { elementId: t.id, focusAngle: aIn, gap: 4 }
        }));
      }

      window.state.elements = [...builtNodes, ...builtEdges];
      window.ShapeCache?.clear();
      if (builtNodes.length >= 2 && builtEdges.length >= 1) {
        window.tidyFlowLayout?.({ instant: true, silent: true, recordHistory: false });
      }
      applyInlineHeight(app.getHostContext?.());
      window.resizeCanvases?.();
      window.fitToScreen?.();
      updateCapabilityButtons();
      window.cancelPendingWorkspaceSave?.();
    } finally {
      suppressSave = false;
    }
  }

  function applyStructuredPayload(sc) {
    if (!sc || typeof sc !== 'object' || !window.state) return;
    showErrorBanner('');
    document.body.classList.remove('mcp-app-loading');
    lastStreamedSignature = '';

    // Trajectory 1 MiB cap fallback: fetch full diagram via app-only app_load_diagram
    if (sc.loadFromServer && sc.diagramId && !sc.diagram) {
      loadDiagramFromServer(sc.diagramId, {
        animateDrawIn: sc.animateDrawIn,
        animateElementIds: sc.animateElementIds,
        pulseNodeIds: sc.pulseNodeIds,
        toast: sc.toast
      }).then(ok => {
        if (!ok) showErrorBanner('Diagram is large and could not be fetched from ExcaliFlow storage.');
      });
      return;
    }

    suppressSave = true;
    clearTimeout(saveTimer);
    saveTimer = null;
    window.cancelPendingWorkspaceSave?.();
    try {
      if (window.state.editingId) window.commitInlineEditor?.();
      if (sc.title) currentTitle = sc.title;
      const customSurfaceFlag = Boolean(sc.diagram?.canvasBg && (sc.explicitSurface || sc.diagram?.userCustomSurface));
      setActiveTabDiagramMeta(
        sc.diagramId || getActiveDiagramId(),
        sc.revision ?? getActiveRevision(),
        sc.openUrl || getActiveTab()?.mcpOpenUrl || currentOpenUrl,
        customSurfaceFlag
      );

      const diag = sc.diagram;
      if (diag && Array.isArray(diag.elements)) {
        const sanitized = diag.elements.map(el => window.createElement(el.type || 'rectangle', el));
        window.state.elements = sanitized;
        window.state.selectedIds.clear();
        window.state.activePulses = [];
        window.state.drawInAnim = null;
        // Clear any streaming draft frames so Undo starts cleanly from the delivered diagram
        if (window.state.history) {
          window.state.history.undoStack = [];
          window.state.history.redoStack = [];
        }
        window.ShapeCache?.clear();

        if (diag.flowMode) window.state.flowMode = diag.flowMode;
        if (typeof diag.flowSpeed === 'number') window.state.flowSpeed = diag.flowSpeed;
        if (typeof diag.flowEnabled === 'boolean') window.state.flowEnabled = diag.flowEnabled;
        if (diag.canvasBg && (sc.explicitSurface || diag.userCustomSurface)) {
          userPickedSurface = true;
          window.setCanvasBackground?.(diag.canvasBg);
        } else {
          userPickedSurface = false;
          const ctx = app.getHostContext?.();
          if (ctx?.theme && typeof window.setCanvasBackground === 'function') {
            window.setCanvasBackground(ctx.theme === 'dark' ? '#000000' : '#faf8f4');
          }
        }

        const activeTab = getActiveTab();
        if (activeTab && currentTitle) activeTab.name = currentTitle;

        const ctx = app.getHostContext?.();
        window.__mcpUserCameraMoved = false;
        applyInlineHeight(ctx);
        window.syncUIWithSelection?.({ silent: true });
        const refit = () => {
          window.resizeCanvases?.();
          if (!window.__mcpUserCameraMoved) window.fitToScreen?.();
        };
        requestAnimationFrame(() => {
          refit();
          if (sc.animateDrawIn) {
            window.playDiagramDrawIn?.(Array.isArray(sc.animateElementIds) ? sc.animateElementIds : null);
          }
          setTimeout(refit, 120);
        });
      }

      clearTimeout(pulseTimer);
      pulseTimer = null;
      if (Array.isArray(sc.pulseNodeIds) && sc.pulseNodeIds.length > 0) {
        const firePulses = () => {
          for (const nid of sc.pulseNodeIds) {
            window.triggerNodePulse?.(nid);
          }
        };
        // If the diagram is drawing in right now, stagger the pulse so it ripples out right as arrows appear
        if (sc.animateDrawIn) {
          pulseTimer = setTimeout(() => {
            pulseTimer = null;
            firePulses();
          }, 650);
        } else {
          firePulses();
        }
      }
      if (sc.toast) window.showToast?.(sc.toast);
      hasHydratedDiagram = true;
      lastSyncedModelSummary = buildDiagramSummaryForModel();
      const badge = document.getElementById('mcpAutoSyncBadge');
      if (badge) badge.style.display = 'none';
      updateCapabilityButtons();
      refreshSavedDiagramsDropdown().catch(() => {});
      window.cancelPendingWorkspaceSave?.();
    } finally {
      suppressSave = false;
    }
  }

  // Register ALL handlers BEFORE app.connect() so no notification is missed
  app.ontoolinput = ({ arguments: args }) => {
    sawToolLifecycle = true;
    let label = 'Opening ExcaliFlow…';
    if (Array.isArray(args?.nodes) && args.nodes.length > 0) {
      label = args?.title ? `Sketching "${args.title}"…` : 'Drawing diagram…';
    } else if (Array.isArray(args?.nodeIds)) {
      label = 'Pulsing flow…';
    } else if (args?.addNodes || args?.updateNodes || args?.removeNodeIds || args?.addEdges) {
      label = 'Updating diagram…';
    }
    setStatusPill(label, true);
    previewPartialArgs(args);
  };

  app.ontoolinputpartial = ({ arguments: args }) => {
    sawToolLifecycle = true;
    if (args?.title) setStatusPill(`Sketching "${args.title}"…`, true);
    previewPartialArgs(args);
  };

  app.ontoolresult = (result) => {
    sawToolLifecycle = true;
    setStatusPill('');
    if (result?.isError) {
      const msg = result.content?.[0]?.text || 'ExcaliFlow tool returned an error.';
      showErrorBanner(msg);
      return;
    }
    if (result?.structuredContent) {
      applyStructuredPayload(result.structuredContent);
    } else {
      document.body.classList.remove('mcp-app-loading');
      if (!hasHydratedDiagram) {
        loadDiagramFromServer(null, { animateDrawIn: false }).then(ok => {
          if (!ok) hasHydratedDiagram = true;
        });
      }
    }
  };

  app.ontoolcancelled = () => {
    sawToolLifecycle = true;
    setStatusPill('');
    document.body.classList.remove('mcp-app-loading');
    hasHydratedDiagram = true;
  };

  app.onhostcontextchanged = (deltaCtx) => {
    const fullCtx = app.getHostContext?.() || deltaCtx;
    applyHostTheme(fullCtx);
    applySurfaceMode(fullCtx);
    updateCapabilityButtons();
  };

  // Strict separation: only real user mutations persist to server; selection changes only sync context to chat
  window.__excaliflowOnChange = (_ws, meta = {}) => {
    if (suppressSave || !hasHydratedDiagram) return;
    if (meta.userEdit) {
      persistDiagramToServer(false);
    } else if (meta.selectionOnly) {
      autoSyncContextToChat().catch(() => {});
    }
  };

  // Live pull-sync on focus/visibility so standalone browser edits & agent patches reflect in open panes
  const pullLatestIfNewer = () => {
    if (!isConnected || !hasHydratedDiagram || saveInFlight || saveTimer || saveQueued) return;
    if (window.state?.drag || window.state?.editingId) return;
    const activeId = getActiveDiagramId();
    if (!activeId) return;
    loadDiagramFromServer(activeId, { sinceRevision: getActiveRevision(), animateDrawIn: false }).catch(() => {});
  };
  window.addEventListener('focus', pullLatestIfNewer);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) pullLatestIfNewer();
  });

  // Eagerly load embedded Excalifont WOFF2 and repaint (never resize server-laid-out boxes)
  if (document.fonts) {
    document.fonts.load?.('400 16px Excalifont').catch(() => {});
    document.fonts.ready?.then(() => {
      if (window.state?.elements?.length > 0) {
        window.markStaticDirty?.(false);
        if (!window.__mcpUserCameraMoved) window.fitToScreen?.();
      }
    });
  }

  async function boot() {
    injectMcpToolbar();
    try {
      connectPromise = app.connect();
      await connectPromise;
      isConnected = true;
      const ctx = app.getHostContext?.();
      applyHostTheme(ctx);
      applySurfaceMode(ctx);
      updateCapabilityButtons();
      refreshSavedDiagramsDropdown().catch(() => {});
      // If a host mounts ui://excaliflow/app.html directly without sending ontoolinput/ontoolresult,
      // hydrate from server or unlock editing after a brief grace period.
      setTimeout(() => {
        if (!hasHydratedDiagram && !sawToolLifecycle) {
          loadDiagramFromServer(null, { animateDrawIn: false }).then(ok => {
            if (!ok) {
              document.body.classList.remove('mcp-app-loading');
              hasHydratedDiagram = true;
            }
          });
        }
      }, 1500);
    } catch (err) {
      console.warn('[ExcaliFlow MCP Bridge] connect failed:', err);
      showErrorBanner('Could not connect to MCP Apps host.');
    }
  }

  if (document.readyState === 'loading') {
    window.addEventListener('DOMContentLoaded', () => setTimeout(boot, 0));
  } else {
    setTimeout(boot, 0);
  }
})();
