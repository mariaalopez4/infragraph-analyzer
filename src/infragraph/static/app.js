/* InfraGraph Analyzer — Interactive Graph Visualizer Client (v2.1) */

(function () {
  "use strict";

  const API_BASE = "/api/v1";
  const THEME_STORAGE_KEY = "infragraph-theme";

  const state = {
    cy: null,
    graphData: { nodes: [], edges: [] },
    dagreAvailable: false,
    theme: "dark",
    toastTimer: null,
  };

  // DOM references
  const dom = {
    scenarioSelect: document.getElementById("scenario-select"),
    loadScenarioBtn: document.getElementById("load-scenario-btn"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    themeIconSun: document.getElementById("theme-icon-sun"),
    themeIconMoon: document.getElementById("theme-icon-moon"),
    themeLabel: document.getElementById("theme-label"),
    healthPill: document.getElementById("health-pill"),
    healthLabel: document.getElementById("health-label"),
    nodeCount: document.getElementById("node-count"),
    edgeCount: document.getElementById("edge-count"),
    layoutSelect: document.getElementById("layout-select"),
    zoomInBtn: document.getElementById("zoom-in-btn"),
    zoomOutBtn: document.getElementById("zoom-out-btn"),
    fitGraphBtn: document.getElementById("fit-graph-btn"),
    cyContainer: document.getElementById("cy"),
    canvasEmpty: document.getElementById("canvas-empty"),
    toastBanner: document.getElementById("toast-banner"),
    attackPathForm: document.getElementById("attack-path-form"),
    startHostSelect: document.getElementById("start-host-select"),
    targetAssetSelect: document.getElementById("target-asset-select"),
    analyzeBtn: document.getElementById("analyze-btn"),
    clearPathBtn: document.getElementById("clear-path-btn"),
    hopsBadge: document.getElementById("hops-badge"),
    pathStatus: document.getElementById("path-status"),
    chokepointStrip: document.getElementById("chokepoint-strip"),
    chokepointPills: document.getElementById("chokepoint-pills"),
    attackSteps: document.getElementById("attack-steps"),
    inspectorType: document.getElementById("inspector-type"),
    inspectorEmpty: document.getElementById("inspector-empty"),
    inspectorContent: document.getElementById("inspector-content"),
    inspectorLabel: document.getElementById("inspector-label"),
    inspectorId: document.getElementById("inspector-id"),
    inspectorProps: document.getElementById("inspector-props"),
    criticalTotal: document.getElementById("critical-total"),
    criticalNodesList: document.getElementById("critical-nodes-list"),
  };

  // ---------------------------------------------------------------------------
  // HTTP & UI Helpers
  // ---------------------------------------------------------------------------

  async function apiRequest(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await response.json()
      : null;

    if (!response.ok) {
      const detail =
        payload && typeof payload.detail === "string"
          ? payload.detail
          : `Error HTTP ${response.status}`;
      throw new Error(detail);
    }

    return payload;
  }

  function showToast(message, variant = "info") {
    if (state.toastTimer) {
      window.clearTimeout(state.toastTimer);
    }
    dom.toastBanner.textContent = message;
    dom.toastBanner.className = `toast-banner toast-${variant}`;
    state.toastTimer = window.setTimeout(() => {
      dom.toastBanner.classList.add("hidden");
    }, 4500);
  }

  function formatPropertyValue(value) {
    if (typeof value === "boolean") {
      return value ? "true" : "false";
    }
    if (value === null || value === undefined || value === "") {
      return "—";
    }
    if (typeof value === "object") {
      return JSON.stringify(value);
    }
    return String(value);
  }

  // ---------------------------------------------------------------------------
  // Cytoscape Initialization & Styling
  // ---------------------------------------------------------------------------

  function registerCytoscapeExtensions() {
    if (typeof window.cytoscape !== "function") {
      throw new Error("Cytoscape.js no está disponible.");
    }
    if (typeof window.cytoscapeDagre === "function") {
      window.cytoscape.use(window.cytoscapeDagre);
      state.dagreAvailable = true;
    } else if (window.dagre) {
      state.dagreAvailable = true;
    }
  }

  function buildCytoscapeStylesheet(theme = "dark") {
    const isLight = theme === "light";
    const palette = isLight
      ? {
          nodeText: "#14171f",
          labelBg: "#f4f3ee",
          nodeBg: "#ffffff",
          nodeBorder: "#64748b",
          hostBg: "#e0f2fe",
          hostBorder: "#0284c7",
          exposedBorder: "#ea580c",
          vulnBg: "#fef3c7",
          vulnBorder: "#d97706",
          userBg: "#ede9fe",
          userBorder: "#7c3aed",
          userPrivBorder: "#6d28d9",
          assetBg: "#ffe4e6",
          assetBorder: "#e11d48",
          edgeText: "#475569",
          edgeLine: "#94a3b8",
          attack: "#dc2626",
          attackEdgeText: "#991b1b",
          chokepoint: "#d97706",
          selectedOverlay: "#0284c7",
        }
      : {
          nodeText: "#e6edf6",
          labelBg: "#0b0d11",
          nodeBg: "#151b24",
          nodeBorder: "#64748b",
          hostBg: "#102030",
          hostBorder: "#38bdf8",
          exposedBorder: "#f97316",
          vulnBg: "#2a1d0b",
          vulnBorder: "#f59e0b",
          userBg: "#1d1630",
          userBorder: "#a78bfa",
          userPrivBorder: "#c4b5fd",
          assetBg: "#2d111a",
          assetBorder: "#f43f5e",
          edgeText: "#8fa0b5",
          edgeLine: "#334155",
          attack: "#ef4444",
          attackEdgeText: "#fecaca",
          chokepoint: "#f59e0b",
          selectedOverlay: "#38bdf8",
        };

    return [
      {
        selector: "node",
        style: {
          label: "data(label)",
          "font-family": "JetBrains Mono, monospace",
          "font-size": 10.5,
          color: palette.nodeText,
          "text-valign": "bottom",
          "text-halign": "center",
          "text-margin-y": 7,
          "text-background-color": palette.labelBg,
          "text-background-opacity": 0.9,
          "text-background-padding": "2px",
          "text-background-shape": "roundrectangle",
          "background-color": palette.nodeBg,
          "border-width": 2,
          "border-color": palette.nodeBorder,
          width: 44,
          height: 44,
          "transition-property": "opacity, border-color, border-width",
          "transition-duration": "0.18s",
        },
      },
      {
        selector: 'node[type="Host"]',
        style: {
          shape: "round-rectangle",
          width: 54,
          height: 36,
          "background-color": palette.hostBg,
          "border-color": palette.hostBorder,
        },
      },
      {
        selector: 'node[type="Host"][?isExposed]',
        style: {
          "border-color": palette.exposedBorder,
          "border-style": "dashed",
          "border-width": 2.5,
        },
      },
      {
        selector: 'node[type="Vulnerability"]',
        style: {
          shape: "diamond",
          width: 46,
          height: 46,
          "background-color": palette.vulnBg,
          "border-color": palette.vulnBorder,
        },
      },
      {
        selector: 'node[type="User"]',
        style: {
          shape: "hexagon",
          width: 46,
          height: 46,
          "background-color": palette.userBg,
          "border-color": palette.userBorder,
        },
      },
      {
        selector: 'node[type="User"][?isPrivileged]',
        style: {
          "border-width": 3,
          "border-color": palette.userPrivBorder,
        },
      },
      {
        selector: 'node[type="CriticalAsset"]',
        style: {
          shape: "octagon",
          width: 54,
          height: 54,
          "background-color": palette.assetBg,
          "border-color": palette.assetBorder,
          "border-style": "double",
          "border-width": 4,
        },
      },
      {
        selector: "edge",
        style: {
          label: "data(type)",
          "font-family": "JetBrains Mono, monospace",
          "font-size": 8.5,
          color: palette.edgeText,
          "text-background-color": palette.labelBg,
          "text-background-opacity": 0.92,
          "text-background-padding": "2px",
          "text-rotation": "autorotate",
          "curve-style": "bezier",
          width: 1.8,
          "line-color": palette.edgeLine,
          "target-arrow-color": palette.edgeLine,
          "target-arrow-shape": "triangle",
          "arrow-scale": 0.95,
          "transition-property": "opacity, line-color, width",
          "transition-duration": "0.18s",
        },
      },
      {
        selector: ".dimmed",
        style: {
          opacity: isLight ? 0.28 : 0.2,
        },
      },
      {
        selector: "node.attack-node",
        style: {
          "border-color": palette.attack,
          "border-style": "solid",
          "border-width": 3.5,
          "z-index": 20,
        },
      },
      {
        selector: "node.chokepoint-node",
        style: {
          "border-color": palette.chokepoint,
          "border-style": "solid",
          "border-width": 4,
          "z-index": 25,
        },
      },
      {
        selector: "edge.attack-edge",
        style: {
          "line-color": palette.attack,
          "target-arrow-color": palette.attack,
          color: palette.attackEdgeText,
          width: 3.2,
          "z-index": 20,
        },
      },
      {
        selector: "node:selected",
        style: {
          "overlay-color": palette.selectedOverlay,
          "overlay-opacity": 0.16,
          "overlay-padding": 6,
        },
      },
    ];
  }

  function getSavedTheme() {
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (_err) {
      // Ignore storage restrictions in private browsing modes
    }
    return "dark";
  }

  function applyTheme(theme) {
    const resolved = theme === "light" ? "light" : "dark";
    state.theme = resolved;
    document.documentElement.dataset.theme = resolved;

    if (dom.themeIconSun && dom.themeIconMoon && dom.themeLabel) {
      const isLight = resolved === "light";
      dom.themeIconSun.classList.toggle("hidden", isLight);
      dom.themeIconMoon.classList.toggle("hidden", !isLight);
      dom.themeLabel.textContent = isLight ? "Oscuro" : "Claro";
    }

    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, resolved);
    } catch (_err) {
      // Ignore storage restrictions
    }

    if (state.cy) {
      state.cy.style(buildCytoscapeStylesheet(resolved)).update();
    }
  }

  function initCytoscape() {
    registerCytoscapeExtensions();

    state.cy = window.cytoscape({
      container: dom.cyContainer,
      elements: [],
      style: buildCytoscapeStylesheet(state.theme),
      minZoom: 0.3,
      maxZoom: 2.5,
      wheelSensitivity: 0.25,
    });

    state.cy.on("tap", "node", (event) => {
      inspectNodeById(event.target.id());
    });

    state.cy.on("tap", (event) => {
      if (event.target === state.cy) {
        clearInspector();
      }
    });
  }

  function getLayoutConfig(layoutName) {
    if (layoutName === "dagre" && state.dagreAvailable) {
      return {
        name: "dagre",
        rankDir: "LR",
        nodeSep: 65,
        rankSep: 110,
        edgeSep: 25,
        padding: 40,
        animate: true,
        animationDuration: 280,
      };
    }

    if (layoutName === "cose") {
      return {
        name: "cose",
        padding: 40,
        idealEdgeLength: 120,
        nodeRepulsion: 6000,
        animate: true,
        animationDuration: 300,
      };
    }

    return {
      name: "breadthfirst",
      directed: true,
      spacingFactor: 1.35,
      padding: 40,
      animate: true,
      animationDuration: 280,
    };
  }

  function applyLayout(layoutName) {
    if (!state.cy || state.cy.nodes().length === 0) {
      return;
    }
    try {
      state.cy.layout(getLayoutConfig(layoutName)).run();
    } catch (_err) {
      state.cy.layout(getLayoutConfig("breadthfirst")).run();
    }
  }

  // ---------------------------------------------------------------------------
  // Rendering: Graph, Selectors, Path Results, Inspector & Critical Nodes
  // ---------------------------------------------------------------------------

  function renderGraph(graphResponse) {
    state.graphData = graphResponse;
    dom.nodeCount.textContent = String(graphResponse.nodes.length);
    dom.edgeCount.textContent = String(graphResponse.edges.length);

    const elements = [
      ...graphResponse.nodes.map((node) => ({
        group: "nodes",
        data: {
          id: node.id,
          label: node.label,
          type: node.type,
          isExposed: Boolean(node.properties && node.properties.is_exposed),
          isPrivileged: Boolean(node.properties && node.properties.is_privileged),
          properties: node.properties || {},
        },
      })),
      ...graphResponse.edges.map((edge) => ({
        group: "edges",
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          type: edge.type,
        },
      })),
    ];

    state.cy.elements().remove();
    if (elements.length === 0) {
      dom.canvasEmpty.classList.remove("hidden");
    } else {
      dom.canvasEmpty.classList.add("hidden");
      state.cy.add(elements);
      applyLayout(dom.layoutSelect.value);
    }

    populateEntitySelectors(graphResponse.nodes);
  }

  function populateEntitySelectors(nodes) {
    const hosts = nodes
      .filter((n) => n.type === "Host")
      .sort((a, b) => {
        const aExp = Boolean(a.properties && a.properties.is_exposed);
        const bExp = Boolean(b.properties && b.properties.is_exposed);
        if (aExp !== bExp) return aExp ? -1 : 1;
        return a.id.localeCompare(b.id);
      });

    const assets = nodes
      .filter((n) => n.type === "CriticalAsset")
      .sort((a, b) => a.id.localeCompare(b.id));

    dom.startHostSelect.textContent = "";
    hosts.forEach((host) => {
      const option = document.createElement("option");
      option.value = host.id;
      const exposedTag =
        host.properties && host.properties.is_exposed ? " [EXPUESTO]" : "";
      option.textContent = `${host.id} — ${host.label}${exposedTag}`;
      dom.startHostSelect.appendChild(option);
    });

    dom.targetAssetSelect.textContent = "";
    assets.forEach((asset) => {
      const option = document.createElement("option");
      option.value = asset.id;
      option.textContent = `${asset.id} — ${asset.label}`;
      dom.targetAssetSelect.appendChild(option);
    });

    dom.analyzeBtn.disabled = hosts.length === 0 || assets.length === 0;
  }

  function clearAttackHighlight() {
    if (state.cy) {
      state.cy
        .elements()
        .removeClass("dimmed attack-node chokepoint-node attack-edge");
    }
    dom.hopsBadge.textContent = "EN ESPERA";
    dom.pathStatus.className = "result-banner result-idle";
    dom.pathStatus.textContent =
      "Selecciona un host origen y un activo crítico y pulsa Analizar ruta.";
    dom.chokepointStrip.classList.add("hidden");
    dom.chokepointPills.textContent = "";
    dom.attackSteps.textContent = "";
  }

  function highlightAttackPath(attackPath) {
    if (!state.cy) return;

    state.cy
      .elements()
      .removeClass("dimmed attack-node chokepoint-node attack-edge");

    if (!attackPath.found || attackPath.attack_vector.length === 0) {
      return;
    }

    const vectorNodeIds = new Set(attackPath.attack_vector.map((s) => s.node));
    const chokepointSet = new Set(attackPath.chokepoints || []);

    // Build exact traversal pairs (excluding the inserted entry Vulnerability step)
    const traversalNodes = attackPath.attack_vector
      .filter((step) => step.type !== "Vulnerability")
      .map((step) => step.node);

    const activeEdgePairs = new Set();
    for (let i = 0; i < traversalNodes.length - 1; i += 1) {
      const a = traversalNodes[i];
      const b = traversalNodes[i + 1];
      activeEdgePairs.add(`${a}|${b}`);
      activeEdgePairs.add(`${b}|${a}`);
    }

    // Include entry Host -> entry Vulnerability edge when present
    const entryHost = traversalNodes[0];
    attackPath.attack_vector
      .filter((step) => step.type === "Vulnerability")
      .forEach((vulnStep) => {
        if (entryHost) {
          activeEdgePairs.add(`${entryHost}|${vulnStep.node}`);
        }
      });

    state.cy.elements().addClass("dimmed");

    state.cy.nodes().forEach((cyNode) => {
      const nodeId = cyNode.id();
      if (vectorNodeIds.has(nodeId)) {
        cyNode.removeClass("dimmed");
        if (chokepointSet.has(nodeId)) {
          cyNode.addClass("chokepoint-node");
        } else {
          cyNode.addClass("attack-node");
        }
      }
    });

    state.cy.edges().forEach((cyEdge) => {
      const src = cyEdge.data("source");
      const dst = cyEdge.data("target");
      if (activeEdgePairs.has(`${src}|${dst}`)) {
        cyEdge.removeClass("dimmed").addClass("attack-edge");
      }
    });
  }

  function renderAttackPathResult(result, startHostId, targetAssetId) {
    dom.attackSteps.textContent = "";
    dom.chokepointPills.textContent = "";

    if (!result.found) {
      highlightAttackPath(result);
      dom.hopsBadge.textContent = "0 SALTOS";
      dom.pathStatus.className = "result-banner result-safe";
      dom.pathStatus.textContent =
        `Sin ruta de ataque detectada entre '${startHostId}' y ` +
        `'${targetAssetId}' (arquitectura segmentada).`;
      dom.chokepointStrip.classList.add("hidden");
      return;
    }

    highlightAttackPath(result);
    dom.hopsBadge.textContent = `${result.hops_count} SALTOS`;
    dom.pathStatus.className = "result-banner result-danger";
    dom.pathStatus.textContent =
      `Ruta crítica detectada: '${startHostId}' alcanza '${targetAssetId}' ` +
      `en ${result.hops_count} salto(s).`;

    if (result.chokepoints && result.chokepoints.length > 0) {
      dom.chokepointStrip.classList.remove("hidden");
      result.chokepoints.forEach((nodeId) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "chokepoint-pill";
        pill.textContent = nodeId;
        pill.addEventListener("click", () => focusNode(nodeId));
        dom.chokepointPills.appendChild(pill);
      });
    } else {
      dom.chokepointStrip.classList.add("hidden");
    }

    result.attack_vector.forEach((step) => {
      const li = document.createElement("li");
      li.className = "step-item";
      li.addEventListener("click", () => focusNode(step.node));

      const num = document.createElement("span");
      num.className = "step-num";
      num.textContent = String(step.step);

      const body = document.createElement("div");
      body.className = "step-body";

      const head = document.createElement("div");
      head.className = "step-head";

      const nodeName = document.createElement("span");
      nodeName.className = "step-node";
      nodeName.textContent = step.node;

      const nodeType = document.createElement("span");
      nodeType.className = "step-type";
      nodeType.textContent = step.type;

      const action = document.createElement("div");
      action.className = "step-action";
      action.textContent = step.action;

      head.append(nodeName, nodeType);
      body.append(head, action);
      li.append(num, body);
      dom.attackSteps.appendChild(li);
    });
  }

  function clearInspector() {
    dom.inspectorType.textContent = "NINGUNO";
    dom.inspectorContent.classList.add("hidden");
    dom.inspectorEmpty.classList.remove("hidden");
    dom.inspectorProps.textContent = "";
  }

  function inspectNodeById(nodeId) {
    const node = state.graphData.nodes.find((item) => item.id === nodeId);
    if (!node) {
      clearInspector();
      return;
    }

    dom.inspectorType.textContent = node.type.toUpperCase();
    dom.inspectorLabel.textContent = node.label;
    dom.inspectorId.textContent = `id: ${node.id}`;
    dom.inspectorProps.textContent = "";

    const entries = Object.entries(node.properties || {});
    if (entries.length === 0) {
      const dt = document.createElement("dt");
      dt.className = "prop-key";
      dt.textContent = "properties";
      const dd = document.createElement("dd");
      dd.className = "prop-val";
      dd.textContent = "Sin propiedades adicionales";
      dom.inspectorProps.append(dt, dd);
    } else {
      entries.forEach(([key, value]) => {
        const dt = document.createElement("dt");
        dt.className = "prop-key";
        dt.textContent = key;

        const dd = document.createElement("dd");
        dd.className = "prop-val";
        dd.textContent = formatPropertyValue(value);

        dom.inspectorProps.append(dt, dd);
      });
    }

    dom.inspectorEmpty.classList.add("hidden");
    dom.inspectorContent.classList.remove("hidden");
  }

  function focusNode(nodeId) {
    if (!state.cy) return;
    const cyNode = state.cy.getElementById(nodeId);
    if (!cyNode || cyNode.empty()) return;

    state.cy.elements().unselect();
    cyNode.select();
    state.cy.animate({
      center: { eles: cyNode },
      duration: 240,
    });
    inspectNodeById(nodeId);
  }

  function renderCriticalNodes(data) {
    dom.criticalTotal.textContent = `${data.total_analyzed} ANALIZADOS`;
    dom.criticalNodesList.textContent = "";

    if (!data.top_chokepoints || data.top_chokepoints.length === 0) {
      const empty = document.createElement("li");
      empty.className = "muted-note";
      empty.textContent = "No hay nodos críticos evaluados.";
      dom.criticalNodesList.appendChild(empty);
      return;
    }

    data.top_chokepoints.forEach((item) => {
      const li = document.createElement("li");
      li.className = "critical-item";
      li.addEventListener("click", () => focusNode(item.node_id));

      const row = document.createElement("div");
      row.className = "critical-row";

      const name = document.createElement("span");
      name.className = "critical-name";
      name.textContent = `${item.node_id} (${item.type})`;

      const score = document.createElement("span");
      score.className = "critical-score";
      score.textContent = `${item.impact_percentage.toFixed(1)}%`;

      const track = document.createElement("div");
      track.className = "impact-track";

      const fill = document.createElement("div");
      fill.className = "impact-fill";
      fill.style.width = `${Math.max(4, Math.min(item.impact_percentage, 100))}%`;
      track.appendChild(fill);

      const reason = document.createElement("div");
      reason.className = "critical-reason";
      reason.textContent = item.risk_reason;

      row.append(name, score);
      li.append(row, track, reason);
      dom.criticalNodesList.appendChild(li);
    });
  }

  // ---------------------------------------------------------------------------
  // Data Loading & Event Handlers
  // ---------------------------------------------------------------------------

  async function refreshHealth() {
    try {
      const health = await apiRequest("/health");
      if (health.neo4j_connected) {
        dom.healthPill.className = "status-pill status-ok";
        dom.healthLabel.textContent = "Neo4j OK";
      } else {
        dom.healthPill.className = "status-pill status-error";
        dom.healthLabel.textContent = "Neo4j desconectado";
      }
    } catch (_err) {
      dom.healthPill.className = "status-pill status-error";
      dom.healthLabel.textContent = "API / Neo4j offline";
    }
  }

  async function loadScenariosList() {
    const data = await apiRequest("/scenarios");
    dom.scenarioSelect.textContent = "";

    if (!data.scenarios || data.scenarios.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "Sin escenarios";
      dom.scenarioSelect.appendChild(opt);
      dom.loadScenarioBtn.disabled = true;
      return;
    }

    data.scenarios.forEach((filename) => {
      const opt = document.createElement("option");
      opt.value = filename;
      opt.textContent = filename;
      dom.scenarioSelect.appendChild(opt);
    });
    dom.loadScenarioBtn.disabled = false;
  }

  async function refreshTopologyAndMetrics() {
    const [graphData, criticalData] = await Promise.all([
      apiRequest("/graph"),
      apiRequest("/critical-nodes?limit=5"),
    ]);

    renderGraph(graphData);
    renderCriticalNodes(criticalData);
    clearAttackHighlight();
    clearInspector();
  }

  async function handleSeedScenario() {
    const selectedScenario = dom.scenarioSelect.value;
    if (!selectedScenario) return;

    dom.loadScenarioBtn.disabled = true;
    try {
      const encoded = encodeURIComponent(selectedScenario);
      const seedResult = await apiRequest(
        `/scenarios/seed?scenario_name=${encoded}`,
        { method: "POST" }
      );
      await refreshTopologyAndMetrics();
      showToast(
        `Escenario cargado: ${seedResult.scenario_name} ` +
          `(${seedResult.counts.hosts} hosts, ${seedResult.counts.relationships} relaciones).`,
        "info"
      );
    } catch (err) {
      showToast(`Error al cargar escenario: ${err.message}`, "error");
    } finally {
      dom.loadScenarioBtn.disabled = false;
    }
  }

  async function handleAnalyzeAttackPath(event) {
    event.preventDefault();
    const startHostId = dom.startHostSelect.value;
    const targetAssetId = dom.targetAssetSelect.value;
    if (!startHostId || !targetAssetId) return;

    dom.analyzeBtn.disabled = true;
    try {
      const result = await apiRequest("/attack-path", {
        method: "POST",
        body: JSON.stringify({
          start_host_id: startHostId,
          target_asset_id: targetAssetId,
        }),
      });
      renderAttackPathResult(result, startHostId, targetAssetId);
    } catch (err) {
      showToast(`Error al analizar ruta: ${err.message}`, "error");
    } finally {
      dom.analyzeBtn.disabled = false;
    }
  }

  function bindEvents() {
    if (dom.themeToggleBtn) {
      dom.themeToggleBtn.addEventListener("click", () => {
        applyTheme(state.theme === "dark" ? "light" : "dark");
      });
    }
    dom.loadScenarioBtn.addEventListener("click", handleSeedScenario);
    dom.attackPathForm.addEventListener("submit", handleAnalyzeAttackPath);
    dom.clearPathBtn.addEventListener("click", clearAttackHighlight);
    dom.layoutSelect.addEventListener("change", () => {
      applyLayout(dom.layoutSelect.value);
    });
    dom.zoomInBtn.addEventListener("click", () => {
      if (!state.cy) return;
      state.cy.zoom({
        level: state.cy.zoom() * 1.2,
        renderedPosition: {
          x: dom.cyContainer.clientWidth / 2,
          y: dom.cyContainer.clientHeight / 2,
        },
      });
    });
    dom.zoomOutBtn.addEventListener("click", () => {
      if (!state.cy) return;
      state.cy.zoom({
        level: state.cy.zoom() / 1.2,
        renderedPosition: {
          x: dom.cyContainer.clientWidth / 2,
          y: dom.cyContainer.clientHeight / 2,
        },
      });
    });
    dom.fitGraphBtn.addEventListener("click", () => {
      if (state.cy) {
        state.cy.fit(undefined, 40);
      }
    });
  }

  async function bootstrap() {
    try {
      applyTheme(getSavedTheme());
      initCytoscape();
      bindEvents();
      await refreshHealth();
      await loadScenariosList();
      await refreshTopologyAndMetrics();
    } catch (err) {
      showToast(`No se pudo inicializar el visor: ${err.message}`, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
