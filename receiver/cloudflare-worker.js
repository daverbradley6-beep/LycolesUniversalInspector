

const VERSION = "2.16.0";
const MCP_VERSION = "2025-03-26";

const MAX_BODY_BYTES = 150000;
const MAX_PARTS = 2000;
const REPORT_TTL = 60 * 60 * 24 * 30;
const DEFAULT_PART_LIMIT = 1;
const MAX_PART_BATCH = 5;
const MAX_OBJECT_RESULTS = 200;
const MIGRATION_BATCH = 20;
const MAX_DOWNLOAD_ARTIFACT_BYTES = 32 * 1024 * 1024;
const DOWNLOAD_TICKET_TTL = 60 * 30;
const DOWNLOAD_CHUNK_PARTS = 25;
const MAX_DIRECT_DOWNLOAD_PARTS = 400;
const MAX_INTEGRITY_SINGLE_REQUEST_PARTS = 400;
const DEFAULT_INTEGRITY_WINDOW_PART_LIMIT = 200;
const MAX_INTEGRITY_WINDOW_PART_LIMIT = 400;
const MAX_OBJECT_SAMPLE = 400;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store"
    }
  });
}

function rpcResult(id, result) {
  return {
    jsonrpc: "2.0",
    id,
    result
  };
}

function rpcError(id, code, message) {
  return {
    jsonrpc: "2.0",
    id,
    error: { code, message }
  };
}

function validId(value) {
  return (
    typeof value === "string" &&
    /^[a-zA-Z0-9-]{1,100}$/.test(value)
  );
}

function integer(value, fallback, min, max) {
  if (!Number.isInteger(value)) return fallback;
  return Math.max(min, Math.min(max, value));
}

function reportKey(id) {
  return "report:" + id;
}

function scanMetaKey(scanId) {
  return "scanmeta:" + scanId;
}

function scanPartKey(scanId, index) {
  return "scanpart:" + scanId + ":" + index;
}

function safeVector3(value) {
  if (!value || typeof value !== "object") {
    return null;
  }

  const { x, y, z } = value;

  if (![x, y, z].every(v =>
    typeof v === "number" &&
    Number.isFinite(v) &&
    Math.abs(v) <= 1e9
  )) {
    return null;
  }

  return { x, y, z };
}

function isPublicObjectPath(path) {
  if (typeof path !== "string") return false;

  const segments = path
    .split(/[.\[\]\/\\]+/)
    .filter(Boolean);

  if (
    segments[0] === "game" ||
    segments[0] === "DataModel"
  ) {
    segments.shift();
  }

  return (
    segments[0] === "Workspace" ||
    segments[0] === "ReplicatedStorage" ||
    segments[0] === "PlayerGui"
  );
}

// Validate finite, bounded numeric values.
function safeNumber(value) {
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    Math.abs(value) <= 1e12
  ) ? value : undefined;
}

// Prevent obvious credential and private-data fields
// from being exposed by public report endpoints.
function privateKey(key) {
  return /password|token|secret|auth|webhook|userid|chat|message/i
    .test(String(key));
}

function safeScalar(value) {
  if (typeof value === "boolean") {
    return value;
  }

  const number = safeNumber(value);
  if (number !== undefined) {
    return number;
  }

  if (typeof value === "string") {
    return value.slice(0, 100);
  }

  return undefined;
}

// Convert incoming objects into bounded, privacy-filtered
// representations suitable for public and MCP responses.
function safeObjects(report) {
  const objects = Array.isArray(report?.objects)
    ? report.objects
    : [];

  return objects
    .filter(o =>
      o &&
      typeof o.path === "string" &&
      typeof o.class === "string" &&
      isPublicObjectPath(o.path)
    )
    .map(o => {
      const result = {
        path: o.path.slice(0, 400),
        class: o.class.slice(0, 80)
      };

      const position = safeVector3(o.position);
      const size = safeVector3(o.size);

      if (position) result.position = position;
      if (size) result.size = size;

      if (typeof o.category === "string") {
        result.category = o.category.slice(0, 80);
      }

      // Dynamic observations from existing inspectors.
      if (
        o.category === "state-change" &&
        ["Value", "Enabled", "Visible"].includes(o.property)
      ) {
        result.property = o.property;

        if (
          typeof o.value === "boolean" ||
          safeNumber(o.value) !== undefined
        ) {
          result.value = o.value;
        }
      }

      if (typeof o.visible === "boolean") {
        result.visible = o.visible;
      }

      const holdDuration = safeNumber(o.holdDuration);
      if (holdDuration !== undefined) {
        result.holdDuration = holdDuration;
      }

      const maxDistance = safeNumber(
        o.maxActivationDistance
      );

      if (maxDistance !== undefined) {
        result.maxActivationDistance = maxDistance;
      }

      // Inspector v3.7: inferred gameplay categories.
      if (typeof o.inferredCategory === "string") {
        result.inferredCategory =
          o.inferredCategory.slice(0, 80);
      }

      if (
        ["class", "name-inference", "unknown"]
          .includes(o.evidence)
      ) {
        result.evidence = o.evidence;
      }

      // Inspector v3.7: bounded Roblox attributes.
      if (
        o.attributes &&
        typeof o.attributes === "object" &&
        !Array.isArray(o.attributes)
      ) {
        const attributes = Object.create(null);
        let accepted = 0;

        for (const [key, value] of Object.entries(
          o.attributes
        )) {
          if (accepted >= 24) break;
          if (privateKey(key)) continue;

          const safe = safeScalar(value);

          if (safe !== undefined) {
            attributes[key.slice(0, 60)] = safe;
            accepted++;
          }
        }

        if (accepted > 0) {
          result.attributes = attributes;
        }
      }


      // Numeric, boolean and bounded string values.
      // Permit known Battle Legends quest currency objects.
      // Continue protecting private paths elsewhere.
      const isQuestCurrency =
        o.class === "NumberValue" &&
        /^ReplicatedStorage\.shared\.catalogs\.Quests\.Story Quests\.Battle Legends\.Quests\.[123]\.(?:rewards|requirements)\.Tokens$/.test(o.path) &&
        (
          o.path.endsWith(".1.rewards.Tokens") ||
          o.path.endsWith(".2.rewards.Tokens") ||
          o.path.endsWith(".3.requirements.Tokens")
        );

      if (
        o.category !== "state-change" &&
        (isQuestCurrency || !privateKey(o.path))
      ) {
        const value = safeScalar(o.value);

        if (value !== undefined) {
          result.value = value;
        }
      }


      // NPC and Humanoid metadata.
      for (const key of [
        "health",
        "maxHealth",
        "walkSpeed"
      ]) {
        const value = safeNumber(o[key]);

        if (value !== undefined) {
          result[key] = value;
        }
      }

      // Roblox Tool metadata.
      if (
        o.tool &&
        typeof o.tool === "object"
      ) {
        result.tool = {
          requiresHandle:
            o.tool.requiresHandle === true,
          canBeDropped:
            o.tool.canBeDropped === true
        };

        if (typeof o.tool.tooltip === "string") {
          result.tool.tooltip =
            o.tool.tooltip.slice(0, 120);
        }
      }

      // ProximityPrompt and ClickDetector metadata.
      if (
        o.interaction &&
        typeof o.interaction === "object"
      ) {
        const interaction = o.interaction;
        const safe = {};

        if (
          typeof interaction.actionText === "string"
        ) {
          safe.actionText =
            interaction.actionText.slice(0, 120);
        }

        if (
          typeof interaction.objectText === "string"
        ) {
          safe.objectText =
            interaction.objectText.slice(0, 120);
        }

        if (
          typeof interaction.enabled === "boolean"
        ) {
          safe.enabled = interaction.enabled;
        }

        const duration = safeNumber(
          interaction.holdDuration
        );

        if (duration !== undefined) {
          safe.holdDuration = duration;
        }

        const distance = safeNumber(
          interaction.maxActivationDistance
        );

        if (distance !== undefined) {
          safe.maxActivationDistance = distance;
        }

        result.interaction = safe;
      }

      return result;
    });
}

function safeReport(stored) {
  const r = stored.report || {};

  return {
    receivedAt: stored.receivedAt,
    report: {
      version: r.version,
      gameName: r.gameName,
      placeId: r.placeId,
      gameId: r.gameId,
      placeVersion: r.placeVersion,
      inspectedAt: r.inspectedAt,
      scanId: r.scanId,
      partIndex: r.partIndex,
      partCount: r.partCount,
      counts: r.counts,
      groups: r.groups,
      scanStats: r.scanStats,
      objects: safeObjects(r)
    }
  };
}

// Retrieve the original stored report by its ID.
async function getStoredReport(env, id) {
  if (!validId(id)) return null;

  return env.REPORTS.get(
    reportKey(id),
    "json"
  );
}

// Retrieve a privacy-filtered report.
async function getReport(env, id) {
  const stored = await getStoredReport(env, id);

  return stored ? safeReport(stored) : null;
}

// Index an uploaded report into its scan.
// Each scan can consist of multiple numbered parts.
async function indexReport(env, id, stored) {
  const r = stored.report || {};

  const scanId = validId(r.scanId)
    ? r.scanId
    : id;

  const partIndex = integer(
    r.partIndex,
    1,
    1,
    MAX_PARTS
  );

  const partCount = integer(
    r.partCount,
    1,
    1,
    MAX_PARTS
  );

  const partKey = scanPartKey(
    scanId,
    partIndex
  );

  const metaKey = scanMetaKey(scanId);

  // Store a reference to the original report.
  // The original report remains unchanged.
  await env.REPORTS.put(
    partKey,
    JSON.stringify({
      reportId: id,
      scanId,
      partIndex,
      partCount,
      receivedAt: stored.receivedAt
    }),
    {
      expirationTtl: REPORT_TTL
    }
  );

  // Only the first part creates scan metadata. Writing the same
  // scanmeta key for every part exceeds Workers KV's per-key
  // write-rate limit during large uploads.
  // Parts can arrive out of order: part 1 will create metadata
  // whenever it arrives. Missing parts are checked via part keys.
  if (partIndex === 1) {
    const meta = {
      scanId,
      gameName: r.gameName || null,
      placeId: r.placeId,
      gameId: r.gameId,
      placeVersion: r.placeVersion,
      version: r.version,
      inspectedAt: r.inspectedAt || null,
      receivedAt: stored.receivedAt,
      expectedParts: partCount,
      // A KV counter cannot safely track concurrent uploads.
      // Use scan-part key checks for actual completeness.
      indexedParts: null
    };

    await env.REPORTS.put(
      metaKey,
      JSON.stringify(meta),
      { expirationTtl: REPORT_TTL }
    );
  }

  return {
    scanId,
    partIndex,
    partCount
  };
}

// Retrieve metadata for an indexed scan.
async function loadScanMeta(env, scanId) {
  if (!validId(scanId)) return null;

  return env.REPORTS.get(
    scanMetaKey(scanId),
    "json"
  );
}

// Retrieve an individual part of a scan.
// Returns null if its index or original report
// is missing.
async function loadPart(env, scanId, partIndex) {
  if (!validId(scanId)) return null;

  if (
    !Number.isInteger(partIndex) ||
    partIndex < 1 ||
    partIndex > MAX_PARTS
  ) {
    return null;
  }

  const reference = await env.REPORTS.get(
    scanPartKey(scanId, partIndex),
    "json"
  );

  if (
    !reference ||
    !validId(reference.reportId)
  ) {
    return null;
  }

  const stored = await getStoredReport(
    env,
    reference.reportId
  );

  if (!stored) return null;

  return {
    partIndex,
    reportId: reference.reportId,
    receivedAt: stored.receivedAt,
    report: stored.report || {}
  };
}

function partPath(index) {
  return "RawEvidence/part-" + String(index).padStart(4, "0") + ".json";
}

function utf8Bytes(text) {
  return typeof text === "string"
    ? new TextEncoder().encode(text).byteLength
    : 0;
}

function knownLimitationsFor(part) {
  const values = [];

  if (Array.isArray(part?.diagnostics?.knownLimitations)) {
    values.push(
      ...part.diagnostics.knownLimitations
        .filter(item =>
          typeof item === "string" && item
        )
    );
  }

  if (Array.isArray(part?.automationDiagnostics?.limitations)) {
    values.push(
      ...part.automationDiagnostics.limitations
        .filter(item =>
          typeof item === "string" && item
        )
    );
  }

  if (!values.length) {
    values.push(
      "Receiver reconstruction used multipart evidence only."
    );
  }

  return Array.from(new Set(values));
}

function scanMetadataDocument(meta) {
  return {
    metadata: {
      scanId: meta.scanId,
      placeId: meta.placeId,
      gameId: meta.gameId,
      placeVersion: meta.placeVersion,
      gameName: meta.gameName || null,
      version: meta.version || null,
      inspectedAt: meta.inspectedAt || null,
      receivedAt: meta.receivedAt || null,
      partCount: meta.expectedParts,
      indexedParts: meta.indexedParts ?? null
    }
  };
}

async function inspectLegacyIntegrity(env, scanId, meta, options = {}) {
  const partCount = integer(
    meta?.expectedParts,
    0,
    0,
    MAX_PARTS
  );

  if (partCount < 1) {
    return {
      scanId,
      placeId: meta?.placeId ?? null,
      partCount,
      receivedParts: 0,
      missingParts: [],
      indexedObjects: 0,
      uniqueObjectKeys: 0,
      duplicateObjectKeys: 0,
      identityErrors: [],
      expectedObjects: null,
      complete: false,
      integrityStatus: "incomplete",
      note: "Scan metadata is missing part count information.",
      parts: []
    };
  }

  const includeBodies = options.includeBodies === true;
  const partRows = [];
  const missingParts = [];
  const identityErrors = [];
  const duplicateExamples = [];
  const seen = new Set();

  let indexedObjects = 0;
  let expectedObjects = null;
  let interactionHistoryEvents = 0;

  for (let i = 1; i <= partCount; i++) {
    const part = await loadPart(env, scanId, i);

    if (!part) {
      missingParts.push(i);
      continue;
    }

    const report = part.report || {};

    if (
      report.scanId !== scanId ||
      report.partIndex !== i ||
      report.partCount !== partCount
    ) {
      identityErrors.push(i);
    }

    if (
      expectedObjects === null &&
      report.scanStats &&
      Number.isInteger(report.scanStats.recorded)
    ) {
      expectedObjects = report.scanStats.recorded;
    }

    if (
      expectedObjects === null &&
      report.scanStats &&
      Number.isInteger(report.scanStats.recordedObjects)
    ) {
      expectedObjects = report.scanStats.recordedObjects;
    }

    if (Array.isArray(report.interactionHistoryChunk)) {
      interactionHistoryEvents += report.interactionHistoryChunk.length;
    }

    const objects = Array.isArray(report.objects)
      ? report.objects
      : [];

    for (const obj of objects) {
      indexedObjects++;

      const key =
        String(obj?.path || "") +
        "#" +
        String(obj?.scanOrdinal || "");

      if (seen.has(key)) {
        if (duplicateExamples.length < 25) {
          duplicateExamples.push(key);
        }
      } else {
        seen.add(key);
      }
    }

    if (includeBodies) {
      const body = JSON.stringify(report);

      partRows.push({
        partIndex: i,
        reportId: part.reportId,
        receivedAt: part.receivedAt,
        report,
        body
      });
    }
  }

  const duplicateObjectKeys =
    indexedObjects - seen.size;

  const hasExpectedObjects =
    Number.isInteger(expectedObjects);

  const complete =
    missingParts.length === 0 &&
    identityErrors.length === 0 &&
    duplicateObjectKeys === 0 &&
    (!hasExpectedObjects || expectedObjects === indexedObjects);

  return {
    scanId,
    placeId: meta?.placeId ?? null,
    partCount,
    receivedParts: partCount - missingParts.length,
    missingParts,
    indexedObjects,
    uniqueObjectKeys: seen.size,
    duplicateObjectKeys,
    identityErrors,
    duplicateExamples,
    expectedObjects,
    interactionHistoryEvents,
    complete,
    integrityStatus: complete
      ? "verified"
      : duplicateObjectKeys > 0
        ? "duplicates-detected"
        : "incomplete",
    note:
      "Object uniqueness uses path plus scanOrdinal; " +
      "client-visible evidence is not server proof.",
    ...(includeBodies
      ? {
          parts: partRows.sort((a, b) =>
            a.partIndex - b.partIndex
          )
        }
      : {})
  };
}

function parseIntegrityWindow(meta, url) {
  const partCount = integer(
    meta?.expectedParts,
    0,
    0,
    MAX_PARTS
  );

  if (partCount < 1) {
    return {
      partCount,
      partStart: 1,
      partEnd: 0,
      partLimit: 0,
      hasMore: false,
      nextPartStart: null
    };
  }

  const requestedStart = Math.floor(Number(
    url.searchParams.get("partStart") || 1
  ));

  const requestedLimit = Math.floor(Number(
    url.searchParams.get("partLimit") ||
      DEFAULT_INTEGRITY_WINDOW_PART_LIMIT
  ));

  const partStart = integer(
    requestedStart,
    1,
    1,
    partCount
  );

  const partLimit = integer(
    requestedLimit,
    DEFAULT_INTEGRITY_WINDOW_PART_LIMIT,
    1,
    MAX_INTEGRITY_WINDOW_PART_LIMIT
  );

  const partEnd = Math.min(
    partCount,
    partStart + partLimit - 1
  );

  return {
    partCount,
    partStart,
    partEnd,
    partLimit,
    hasMore: partEnd < partCount,
    nextPartStart:
      partEnd < partCount
        ? partEnd + 1
        : null
  };
}

async function inspectLegacyIntegrityWindow(env, scanId, meta, window) {
  const partCount = window.partCount;

  if (partCount < 1) {
    return {
      scanId,
      placeId: meta?.placeId ?? null,
      partCount,
      partStart: 1,
      partEnd: 0,
      partLimit: 0,
      hasMore: false,
      nextPartStart: null,
      receivedParts: 0,
      missingParts: [],
      indexedObjects: 0,
      uniqueObjectKeys: 0,
      duplicateObjectKeys: 0,
      identityErrors: [],
      expectedObjects: null,
      complete: false,
      integrityStatus: "incomplete",
      mode: "windowed",
      note: "Scan metadata is missing part count information."
    };
  }

  const missingParts = [];
  const identityErrors = [];
  const duplicateExamples = [];
  const seen = new Set();

  let indexedObjects = 0;
  let expectedObjects = null;

  for (let i = window.partStart; i <= window.partEnd; i++) {
    const part = await loadPart(env, scanId, i);

    if (!part) {
      missingParts.push(i);
      continue;
    }

    const report = part.report || {};

    if (
      report.scanId !== scanId ||
      report.partIndex !== i ||
      report.partCount !== partCount
    ) {
      identityErrors.push(i);
    }

    if (
      expectedObjects === null &&
      report.scanStats &&
      Number.isInteger(report.scanStats.recorded)
    ) {
      expectedObjects = report.scanStats.recorded;
    }

    if (
      expectedObjects === null &&
      report.scanStats &&
      Number.isInteger(report.scanStats.recordedObjects)
    ) {
      expectedObjects = report.scanStats.recordedObjects;
    }

    const objects = Array.isArray(report.objects)
      ? report.objects
      : [];

    for (const obj of objects) {
      indexedObjects++;

      const key =
        String(obj?.path || "") +
        "#" +
        String(obj?.scanOrdinal || "");

      if (seen.has(key)) {
        if (duplicateExamples.length < 25) {
          duplicateExamples.push(key);
        }
      } else {
        seen.add(key);
      }
    }
  }

  if (expectedObjects === null && window.partStart > 1) {
    const first = await loadPart(env, scanId, 1);
    const firstReport = first?.report || {};

    if (Number.isInteger(firstReport.scanStats?.recorded)) {
      expectedObjects = firstReport.scanStats.recorded;
    } else if (Number.isInteger(firstReport.scanStats?.recordedObjects)) {
      expectedObjects = firstReport.scanStats.recordedObjects;
    }
  }

  const duplicateObjectKeys =
    indexedObjects - seen.size;

  const complete =
    missingParts.length === 0 &&
    identityErrors.length === 0 &&
    duplicateObjectKeys === 0;

  return {
    scanId,
    placeId: meta?.placeId ?? null,
    partCount,
    partStart: window.partStart,
    partEnd: window.partEnd,
    partLimit: window.partLimit,
    hasMore: window.hasMore,
    nextPartStart: window.nextPartStart,
    receivedParts:
      window.partEnd - window.partStart + 1 -
      missingParts.length,
    missingParts,
    indexedObjects,
    uniqueObjectKeys: seen.size,
    duplicateObjectKeys,
    duplicateExamples,
    identityErrors,
    expectedObjects,
    complete,
    integrityStatus: complete
      ? "verified-window"
      : duplicateObjectKeys > 0
        ? "duplicates-detected"
        : "incomplete",
    mode: "windowed",
    note:
      "Windowed integrity limits per-request KV reads; " +
      "cross-window duplicate detection remains deferred to full evidence assembly."
  };
}

function summarizeSystems(featureEvidence, featureReadiness) {
  return Object.keys(featureEvidence)
    .sort()
    .map(systemId => ({
      systemId,
      status:
        featureEvidence[systemId]?.status ||
        "candidate-needs-verification",
      confidenceClass:
        featureEvidence[systemId]?.confidence ||
        "candidate-inferred-from-static-evidence",
      readinessRecord:
        featureReadiness &&
        typeof featureReadiness[systemId] === "object"
          ? featureReadiness[systemId]
          : {},
      note:
        "Receiver reconstruction from uploaded evidence; " +
        "server-authority remains unverified"
    }));
}

async function buildDownloadArtifact(env, scanId, meta) {
  const metadata = scanMetadataDocument(meta).metadata;

  const integrity = await inspectLegacyIntegrity(
    env,
    scanId,
    meta,
    { includeBodies: true }
  );

  if (!integrity.complete) {
    return {
      status: 409,
      payload: {
        error: "Receiver integrity incomplete",
        integrity
      }
    };
  }

  const partCount = integrity.partCount;
  const parts = integrity.parts || [];
  const first = parts[0]?.report || {};

  const objects = [];
  const featureEvidence = {};
  const featureReadiness = {};
  const classCounts = Object.create(null);
  const interactionDiagnosticsChunks = [];
  const interactionHistoryChunks = [];

  for (const part of parts) {
    const report = part.report || {};

    if (Array.isArray(report.objects)) {
      for (const obj of report.objects) {
        objects.push(obj);

        if (
          obj &&
          typeof obj.class === "string" &&
          obj.class
        ) {
          classCounts[obj.class] =
            (classCounts[obj.class] || 0) + 1;
        }
      }
    }

    if (
      report.featureEvidence &&
      typeof report.featureEvidence === "object" &&
      !Array.isArray(report.featureEvidence)
    ) {
      Object.assign(featureEvidence, report.featureEvidence);
    }

    if (
      report.featureReadiness &&
      typeof report.featureReadiness === "object" &&
      !Array.isArray(report.featureReadiness)
    ) {
      Object.assign(featureReadiness, report.featureReadiness);
    }

    if (Array.isArray(report.interactionHistoryChunk)) {
      interactionHistoryChunks.push(report.interactionHistoryChunk.length);
    }

    if (Array.isArray(report.interactionDiagnosticsChunk)) {
      interactionDiagnosticsChunks.push(report.interactionDiagnosticsChunk.length);
    }
  }

  const systems = summarizeSystems(
    featureEvidence,
    featureReadiness
  );

  const knownLimitations = knownLimitationsFor(first);

  const instructions = [
    "# Lycoles AI Report Instructions",
    "",
    "This receiver-generated package was reconstructed from uploaded multipart evidence.",
    "Do not assume server authority or hidden remotes beyond explicit evidence.",
    ""
  ].join("\n");

  const overview = [
    "# Game Overview",
    "",
    "- Place ID: " + String(metadata.placeId ?? first.placeId ?? "unknown"),
    "- Scan ID: " + String(scanId),
    "- Multipart parts: " + String(partCount),
    "- Objects indexed: " + String(objects.length),
    "- Integrity status: " + String(integrity.integrityStatus || "unknown"),
    "- Receiver note: this bundle is evidence-backed and excludes server internals",
    ""
  ].join("\n");

  const limitations = [
    "# Inspection Limitations",
    "",
    ...knownLimitations.map(item => "- " + item),
    "- Receiver integrity verifies stored multipart consistency only.",
    "- Gameplay implementation validity still requires live Roblox verification."
  ].join("\n");

  const runtimeObservations = {
    schemaVersion: "30.6.ai-report.runtime-observations.1",
    generatedAt: new Date().toISOString(),
    interactionHistoryChunks,
    interactionDiagnosticsChunks,
    note: "Full chunk payloads remain in RawEvidence/part-*.json"
  };

  const objectInventory = {
    schemaVersion: "30.6.ai-report.object-inventory.1",
    generatedAt: new Date().toISOString(),
    objectCount: objects.length,
    classCounts,
    objects
  };

  const gameplaySystems = {
    schemaVersion: "30.6.ai-report.gameplay-systems.1",
    generatedAt: new Date().toISOString(),
    systems,
    featureEvidence,
    featureReadiness
  };

  const capabilityAssessment = {
    schemaVersion: "30.6.ai-report.capability-assessment.1",
    generatedAt: new Date().toISOString(),
    readinessSummary: {
      discovered: systems.filter(x => x.readinessRecord?.discovered === true).length,
      observed: systems.filter(x => x.readinessRecord?.observed === true).length,
      observedStateChange: systems.filter(x => x.readinessRecord?.observedStateChange === true).length,
      tested: systems.filter(x => x.readinessRecord?.tested === true).length,
      implemented: systems.filter(x => x.readinessRecord?.implemented === true).length
    },
    note: "Capabilities are evidence-backed client observations only"
  };

  const files = {};
  let totalBytes = 0;

  const addFile = (filePath, body) => {
    if (typeof body !== "string") {
      throw new Error("invalid-file-body:" + filePath);
    }

    const fileBytes = utf8Bytes(body);

    if (totalBytes + fileBytes > MAX_DOWNLOAD_ARTIFACT_BYTES) {
      throw new Error(
        "artifact-too-large:" +
        filePath +
        ":" +
        String(totalBytes + fileBytes)
      );
    }

    files[filePath] = body;
    totalBytes += fileBytes;
  };

  try {
    addFile("AI_Instructions.md", instructions);
    addFile("GameOverview.md", overview);
    addFile("GameplaySystems.json", JSON.stringify(gameplaySystems));
    addFile("ObjectInventory.json", JSON.stringify(objectInventory));
    addFile("RuntimeObservations.json", JSON.stringify(runtimeObservations));
    addFile("CapabilityAssessment.json", JSON.stringify(capabilityAssessment));
    addFile("InspectionLimitations.md", limitations);
    addFile(
      "RawEvidence/manifest.json",
      JSON.stringify({
        metadata,
        integrity
      })
    );

    for (let i = 1; i <= partCount; i++) {
      const part = parts[i - 1];

      if (!part || part.partIndex !== i) {
        return {
          status: 409,
          payload: {
            error: "Scan parts missing",
            missingParts: [i]
          }
        };
      }

      addFile(partPath(i), part.body);
    }

    const fileEntries = Object.keys(files)
      .sort()
      .map(filePath => ({
        path: filePath,
        bytes: utf8Bytes(files[filePath])
      }));

    const reportManifest = {
      schemaVersion: "30.6.ai-report-package.1",
      generatedAt: new Date().toISOString(),
      inspectorVersion: first.version || "receiver-reconstruction",
      game: {
        gameName: first.gameName || null,
        placeId: metadata.placeId ?? first.placeId ?? null,
        scanId,
        inspectedAt: first.inspectedAt || null
      },
      inspection: {
        expectedParts: partCount,
        objectCount: objects.length,
        interactionHistoryChunks: interactionHistoryChunks.length,
        interactionDiagnosticsChunks: interactionDiagnosticsChunks.length,
        scanComplete: integrity.complete === true,
        scanProfile: first.scanStats?.profile || null
      },
      provenance: {
        sourceMode: "receiver-multipart-download",
        sourcePartCount: partCount
      },
      files: fileEntries,
      totalBytes,
      summaryOmissions: [
        "Reconstructed from receiver multipart evidence",
        "Server-authority outcomes remain unverified"
      ]
    };

    addFile(
      "ReportManifest.json",
      JSON.stringify(reportManifest)
    );

    return {
      status: 200,
      payload: {
        schemaVersion: "30.6.ai-report-browser-download.1",
        generatedAt: new Date().toISOString(),
        scanId,
        placeId: metadata.placeId ?? first.placeId ?? null,
        manifest: reportManifest,
        files,
        integrity
      }
    };
  } catch (error) {
    const message =
      error instanceof Error
        ? error.message
        : String(error || "unknown");

    if (message.startsWith("artifact-too-large:")) {
      return {
        status: 413,
        payload: {
          error: "Download artifact exceeds receiver response size budget",
          detail: message,
          maxArtifactBytes: MAX_DOWNLOAD_ARTIFACT_BYTES
        }
      };
    }

    return {
      status: 500,
      payload: {
        error: "Failed to build download artifact",
        detail: message
      }
    };
  }
}

function requiredAiReportFiles() {
  return [
    "AI_Instructions.md",
    "GameOverview.md",
    "GameplaySystems.json",
    "ObjectInventory.json",
    "RuntimeObservations.json",
    "CapabilityAssessment.json",
    "InspectionLimitations.md",
    "ReportManifest.json",
    "RawEvidence/manifest.json"
  ];
}

async function buildDownloadLauncherScaffold(env, scanId, meta) {
  const metadata = scanMetadataDocument(meta).metadata;
  const partCount = integer(
    meta?.expectedParts,
    0,
    1,
    MAX_PARTS
  );

  if (partCount < 1) {
    return {
      status: 409,
      payload: {
        error: "Scan metadata missing expected part count"
      }
    };
  }

  const firstPart = await loadPart(
    env,
    scanId,
    1
  );

  if (!firstPart) {
    return {
      status: 409,
      payload: {
        error: "Scan parts missing",
        missingParts: [1]
      }
    };
  }

  const first = firstPart.report || {};
  const featureEvidence =
    first.featureEvidence &&
    typeof first.featureEvidence === "object" &&
    !Array.isArray(first.featureEvidence)
      ? first.featureEvidence
      : {};

  const featureReadiness =
    first.featureReadiness &&
    typeof first.featureReadiness === "object" &&
    !Array.isArray(first.featureReadiness)
      ? first.featureReadiness
      : {};

  const systems = summarizeSystems(
    featureEvidence,
    featureReadiness
  );

  const declaredObjectCount =
    Number.isInteger(first.scanStats?.recorded)
      ? first.scanStats.recorded
      : Number.isInteger(first.scanStats?.recordedObjects)
        ? first.scanStats.recordedObjects
        : null;

  const integrity = {
    scanId,
    partCount,
    complete: null,
    integrityStatus: "deferred-to-chunk-validation",
    note:
      "Chunk endpoints validate each requested part at download time."
  };

  const fixedFiles = {
    "AI_Instructions.md": [
      "# Lycoles AI Report Instructions",
      "",
      "This receiver-generated package was reconstructed from uploaded multipart evidence.",
      "Do not assume server authority or hidden remotes beyond explicit evidence.",
      ""
    ].join("\n"),

    "GameOverview.md": [
      "# Game Overview",
      "",
      "- Place ID: " + String(metadata.placeId ?? first.placeId ?? "unknown"),
      "- Scan ID: " + String(scanId),
      "- Multipart parts: " + String(partCount),
      "- Objects indexed (declared): " + String(declaredObjectCount ?? "unknown"),
      "- Integrity status: deferred to chunk validation during launcher retrieval",
      "- Receiver note: this bundle is evidence-backed and excludes server internals",
      ""
    ].join("\n"),

    "GameplaySystems.json": JSON.stringify({
      schemaVersion: "30.6.ai-report.gameplay-systems.1",
      generatedAt: new Date().toISOString(),
      systems,
      featureEvidence,
      featureReadiness,
      note: "Detailed system confirmation is deferred to full raw-evidence retrieval."
    }),

    "ObjectInventory.json": JSON.stringify({
      schemaVersion: "30.6.ai-report.object-inventory.1",
      generatedAt: new Date().toISOString(),
      objectCount: declaredObjectCount,
      classCounts: {},
      sampleObjects: [],
      sampleObjectsTruncated: false,
      note: "Complete object records remain in RawEvidence/part-*.json"
    }),

    "RuntimeObservations.json": JSON.stringify({
      schemaVersion: "30.6.ai-report.runtime-observations.1",
      generatedAt: new Date().toISOString(),
      interactionHistoryChunks: null,
      interactionHistoryEvents: null,
      interactionDiagnosticsChunks: null,
      note: "Chunk retrieval reconstructs the complete multipart evidence set."
    }),

    "CapabilityAssessment.json": JSON.stringify({
      schemaVersion: "30.6.ai-report.capability-assessment.1",
      generatedAt: new Date().toISOString(),
      readinessSummary: {
        discovered: systems.filter(x => x.readinessRecord?.discovered === true).length,
        observed: systems.filter(x => x.readinessRecord?.observed === true).length,
        observedStateChange: systems.filter(x => x.readinessRecord?.observedStateChange === true).length,
        tested: systems.filter(x => x.readinessRecord?.tested === true).length,
        implemented: systems.filter(x => x.readinessRecord?.implemented === true).length
      },
      note: "Capabilities are evidence-backed client observations only"
    }),

    "InspectionLimitations.md": [
      "# Inspection Limitations",
      "",
      ...knownLimitationsFor(first).map(item => "- " + item),
      "- Receiver integrity verifies each chunked part during retrieval.",
      "- Gameplay implementation validity still requires live Roblox verification."
    ].join("\n"),

    "RawEvidence/manifest.json": JSON.stringify({
      metadata,
      integrity
    })
  };

  const fixedFileEntries = Object.keys(fixedFiles)
    .sort()
    .map(path => ({
      path,
      bytes: utf8Bytes(fixedFiles[path])
    }));

  const reportManifest = {
    schemaVersion: "30.6.ai-report-package.1",
    generatedAt: new Date().toISOString(),
    inspectorVersion: first.version || "receiver-reconstruction",
    game: {
      gameName: first.gameName || null,
      placeId: metadata.placeId ?? first.placeId ?? null,
      scanId,
      inspectedAt: first.inspectedAt || null
    },
    inspection: {
      expectedParts: partCount,
      objectCount: declaredObjectCount,
      interactionHistoryChunks: null,
      interactionDiagnosticsChunks: null,
      scanComplete: null,
      scanProfile: first.scanStats?.profile || null
    },
    provenance: {
      sourceMode: "receiver-multipart-download-launcher",
      sourcePartCount: partCount
    },
    files: [
      ...fixedFileEntries,
      {
        path: "RawEvidence/part-*.json",
        partCount,
        note: "Enumerated per-part files are retrieved through chunk endpoints."
      }
    ],
    totalBytes: null,
    summaryOmissions: [
      "Launcher manifest intentionally avoids high-cost full-scan recomputation.",
      "Complete RawEvidence payload is retrieved through chunk endpoints."
    ]
  };

  fixedFiles["ReportManifest.json"] = JSON.stringify(
    reportManifest
  );

  return {
    status: 200,
    metadata,
    integrity,
    partCount,
    fixedFiles,
    reportManifest
  };
}

function downloadTicketKey(token) {
  return "downloadticket:" + token;
}

function validDownloadToken(token) {
  return (
    typeof token === "string" &&
    /^[a-f0-9]{32}$/.test(token)
  );
}

function isKvWriteQuotaError(error) {
  const message =
    error instanceof Error
      ? error.message
      : String(error || "");

  const normalized = message.toLowerCase();

  return (
    normalized.includes("10048") ||
    normalized.includes("free usage limit for this operation for today") ||
    normalized.includes("kv-put-limit-exceeded") ||
    normalized.includes("kv put() limit exceeded for the day") ||
    normalized.includes("limit exceeded for the day")
  );
}

async function createDownloadLauncher(env, scanId, meta, origin) {
  const scaffold = await buildDownloadLauncherScaffold(
    env,
    scanId,
    meta
  );

  if (scaffold.status !== 200) {
    return scaffold;
  }

  const chunkCount = Math.ceil(
    scaffold.partCount / DOWNLOAD_CHUNK_PARTS
  );

  const token = crypto.randomUUID().replace(/-/g, "");
  const generatedAt = new Date().toISOString();
  const expiresAt = new Date(
    Date.now() + DOWNLOAD_TICKET_TTL * 1000
  ).toISOString();

  const chunks = [];
  for (let index = 1; index <= chunkCount; index++) {
    const partStart =
      (index - 1) * DOWNLOAD_CHUNK_PARTS + 1;
    const partEnd = Math.min(
      scaffold.partCount,
      partStart + DOWNLOAD_CHUNK_PARTS - 1
    );

    chunks.push({
      chunkIndex: index,
      partStart,
      partEnd,
      url:
        origin +
        "/public/ai-report-download/" +
        token +
        "/chunk/" +
        index
    });
  }

  const launcherManifest = {
    schemaVersion: "30.6.ai-report-browser-download-launcher-manifest.1",
    generatedAt,
    scanId,
    placeId: scaffold.metadata.placeId ?? null,
    partCount: scaffold.partCount,
    chunkPartCount: DOWNLOAD_CHUNK_PARTS,
    chunkCount,
    requiredFiles: requiredAiReportFiles(),
    fixedFiles: scaffold.fixedFiles,
    manifest: scaffold.reportManifest,
    integrity: scaffold.integrity,
    chunks
  };

  try {
    await env.REPORTS.put(
      downloadTicketKey(token),
      JSON.stringify({
        scanId,
        expiresAt,
        manifest: launcherManifest
      }),
      {
        expirationTtl: DOWNLOAD_TICKET_TTL
      }
    );
  } catch (error) {
    const message =
      error instanceof Error
        ? error.message
        : String(error || "unknown");

    if (isKvWriteQuotaError(error)) {
      return {
        status: 429,
        payload: {
          error: "Receiver write quota exceeded",
          code: "kv-write-quota-exceeded",
          detail:
            "Cloudflare KV daily write quota is exhausted for launcher ticket creation.",
          recommendation:
            "Retry after quota reset or use direct local export from the inspector."
        }
      };
    }

    return {
      status: 503,
      payload: {
        error: "Launcher ticket storage unavailable",
        code: "launcher-ticket-storage-failed",
        detail: message
      }
    };
  }

  return {
    status: 200,
    payload: {
      schemaVersion: "30.6.ai-report-browser-download-launcher.1",
      generatedAt,
      scanId,
      placeId: scaffold.metadata.placeId ?? null,
      expiresAt,
      launcherUrl:
        origin +
        "/public/ai-report-download/" +
        token,
      manifestUrl:
        origin +
        "/public/ai-report-download/" +
        token +
        "/manifest",
      chunkCount,
      detail:
        "Open launcherUrl to download complete AI report without exposing persistent receiver credentials."
    }
  };
}

async function loadDownloadTicket(env, token) {
  if (!validDownloadToken(token)) {
    return null;
  }

  const ticket = await env.REPORTS.get(
    downloadTicketKey(token),
    "json"
  );

  if (!ticket || typeof ticket !== "object") {
    return null;
  }

  if (
    typeof ticket.expiresAt === "string" &&
    Date.parse(ticket.expiresAt) <= Date.now()
  ) {
    return null;
  }

  return ticket;
}

function buildDownloadLauncherHtml(manifestUrl) {
  const encodedManifestUrl = JSON.stringify(
    manifestUrl
  );

  return `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Lycoles AI Report Download</title>
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <style>
    body { font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.5; }
  </style>
</head>
<body>
  <h1>Preparing complete AI report download...</h1>
  <p id="status">Starting launcher...</p>
  <script>
    (async () => {
      const status = document.getElementById("status");
      const manifestRes = await fetch(${encodedManifestUrl}, { cache: "no-store" });
      if (!manifestRes.ok) {
        throw new Error("manifest-http-" + manifestRes.status);
      }

      const manifest = await manifestRes.json();
      const files = Object.assign({}, manifest.fixedFiles || {});
      const chunks = Array.isArray(manifest.chunks) ? manifest.chunks : [];

      for (let index = 0; index < chunks.length; index++) {
        const chunk = chunks[index];
        status.textContent = "Downloading chunk " + (index + 1) + " of " + chunks.length + "...";

        const chunkRes = await fetch(chunk.url, { cache: "no-store" });
        if (!chunkRes.ok) {
          throw new Error("chunk-http-" + chunkRes.status + "-" + (index + 1));
        }

        const chunkPayload = await chunkRes.json();
        if (!chunkPayload || typeof chunkPayload.files !== "object") {
          throw new Error("chunk-invalid-" + (index + 1));
        }

        Object.assign(files, chunkPayload.files);
      }

      const payload = {
        schemaVersion: "30.6.ai-report-browser-download.1",
        generatedAt: new Date().toISOString(),
        scanId: manifest.scanId,
        placeId: manifest.placeId,
        manifest: manifest.manifest,
        files,
        integrity: manifest.integrity
      };

      const body = JSON.stringify(payload);
      const blob = new Blob([body], { type: "application/json" });
      const href = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = href;
      anchor.download = "Lycoles_AI_Report_" + String(manifest.scanId || "scan") + ".json";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(href);

      status.textContent = "Complete AI report downloaded.";
    })().catch((error) => {
      const status = document.getElementById("status");
      status.textContent = "Download failed: " + String(error && error.message ? error.message : error);
    });
  </script>
</body>
</html>`;
}

async function buildDownloadChunkPayload(env, ticket, chunkIndex) {
  const manifest = ticket?.manifest;

  if (!manifest || typeof manifest !== "object") {
    return {
      status: 404,
      payload: {
        error: "Not found"
      }
    };
  }

  const partCount = integer(
    manifest.partCount,
    0,
    0,
    MAX_PARTS
  );

  const chunkCount = integer(
    manifest.chunkCount,
    0,
    0,
    MAX_PARTS
  );

  if (
    !Number.isInteger(chunkIndex) ||
    chunkIndex < 1 ||
    chunkIndex > chunkCount
  ) {
    return {
      status: 400,
      payload: {
        error: "Invalid chunk index"
      }
    };
  }

  const partStart =
    (chunkIndex - 1) * DOWNLOAD_CHUNK_PARTS + 1;
  const partEnd = Math.min(
    partCount,
    partStart + DOWNLOAD_CHUNK_PARTS - 1
  );

  const scanId = manifest.scanId;
  const files = {};

  for (let i = partStart; i <= partEnd; i++) {
    const part = await loadPart(
      env,
      scanId,
      i
    );

    if (!part || part.partIndex !== i) {
      return {
        status: 409,
        payload: {
          error: "Scan parts missing",
          missingParts: [i]
        }
      };
    }

    files[partPath(i)] = JSON.stringify(
      part.report || {}
    );
  }

  return {
    status: 200,
    payload: {
      schemaVersion: "30.6.ai-report-browser-download-chunk.1",
      generatedAt: new Date().toISOString(),
      scanId,
      chunkIndex,
      chunkCount,
      partStart,
      partEnd,
      files
    }
  };
}

async function listReports(env, options = {}) {

  const limit = integer(
    options.limit,
    100,
    1,
    1000
  );

  const page = await env.REPORTS.list({
    prefix: "report:",
    limit,
    ...(options.cursor
      ? { cursor: options.cursor }
      : {})
  });

  return {
    reports: page.keys.map(k =>
      k.name.slice("report:".length)
    ),
    nextCursor: page.list_complete
      ? null
      : page.cursor,
    hasMore: !page.list_complete
  };
}

// List indexed scans with metadata.
// The indexedParts count is advisory only.
async function listScans(env, options = {}) {
  const limit = integer(
    options.limit,
    100,
    1,
    1000
  );

  const page = await env.REPORTS.list({
    prefix: "scanmeta:",
    limit,
    ...(options.cursor
      ? { cursor: options.cursor }
      : {})
  });

  const scans = [];

  for (const key of page.keys) {
    const meta = await env.REPORTS.get(
      key.name,
      "json"
    );

    if (!meta) continue;

    scans.push({
      scanId: meta.scanId,
      gameName: meta.gameName,
      placeId: meta.placeId,
      version: meta.version,
      inspectedAt: meta.inspectedAt,
      receivedAt: meta.receivedAt,
      expectedParts: meta.expectedParts,
      indexedParts: meta.indexedParts,

      // An exact completeness result requires
      // checking every expected scan-part key.
      complete: null,
      completenessVerified: false
    });
  }

  scans.sort((a, b) =>
    (b.receivedAt || "").localeCompare(
      a.receivedAt || ""
    )
  );

  return {
    scans,
    nextCursor: page.list_complete
      ? null
      : page.cursor,
    hasMore: !page.list_complete
  };
}

// Retrieve a bounded batch of indexed scan parts.
// Never assume that a scan is complete merely
// because indexedParts equals expectedParts.
async function getScanParts(
  env,
  scanId,
  options = {}
) {
  const meta = await loadScanMeta(env, scanId);

  if (!meta) return null;

  const partStart = integer(
    options.partStart,
    DEFAULT_PART_LIMIT,
    1,
    MAX_PARTS
  );

  const partLimit = integer(
    options.partLimit,
    DEFAULT_PART_LIMIT,
    1,
    MAX_PART_BATCH
  );

  const parts = [];
  const missingParts = [];

  const end = Math.min(
    meta.expectedParts,
    partStart + partLimit - 1
  );

  for (let i = partStart; i <= end; i++) {
    const part = await loadPart(
      env,
      scanId,
      i
    );

    if (!part) {
      missingParts.push(i);
      continue;
    }

    parts.push({
      partIndex: i,
      reportId: part.reportId,
      receivedAt: part.receivedAt,
      counts: part.report.counts || {},
      groups: part.report.groups || {},
      scanStats: part.report.scanStats || null,
      objects: safeObjects(part.report)
    });
  }

  const nextPartStart =
    end < meta.expectedParts
      ? end + 1
      : null;

  // The batch is complete when all requested
  // part indexes have corresponding records.
  const batchComplete =
    missingParts.length === 0 &&
    parts.length === Math.max(
      0,
      end - partStart + 1
    );

  // Full-scan completeness can only be confirmed
  // when this batch covers the entire scan.
  const completeScanVerified =
    partStart === 1 &&
    end === meta.expectedParts &&
    batchComplete;

  return {
    scanId,
    gameName: meta.gameName,
    expectedParts: meta.expectedParts,
    partStart,
    partLimit,
    parts,
    missingParts,
    nextPartStart,
    batchComplete,
    complete: completeScanVerified,
    completeScanVerified
  };
}

const ROBLOX_CLASS_GROUPS = {
  BasePart: [
    "Part",
    "MeshPart",
    "UnionOperation",
    "NegateOperation",
    "TrussPart",
    "WedgePart",
    "CornerWedgePart",
    "Seat",
    "VehicleSeat",
    "SpawnLocation"
  ],

  GuiObject: [
    "Frame",
    "ScrollingFrame",
    "CanvasGroup",
    "TextLabel",
    "TextButton",
    "TextBox",
    "ImageLabel",
    "ImageButton",
    "ViewportFrame",
    "VideoFrame"
  ],

  GuiBase2d: [
    "ScreenGui",
    "BillboardGui",
    "SurfaceGui",
    "Frame",
    "ScrollingFrame",
    "CanvasGroup",
    "TextLabel",
    "TextButton",
    "TextBox",
    "ImageLabel",
    "ImageButton",
    "ViewportFrame",
    "VideoFrame"
  ],

  LuaSourceContainer: [
    "ModuleScript",
    "LocalScript",
    "Script"
  ],

  PVInstance: [
    "Model",
    "Part",
    "MeshPart",
    "UnionOperation",
    "NegateOperation",
    "TrussPart",
    "WedgePart",
    "CornerWedgePart",
    "Seat",
    "VehicleSeat",
    "SpawnLocation"
  ]
};

// Match an exact Roblox class or a supported
// superclass group, without case sensitivity.
function matchesRobloxClass(
  actualClass,
  requestedClass
) {
  if (!requestedClass) return true;

  const actual = actualClass.toLowerCase();
  const requested = requestedClass.toLowerCase();

  if (actual === requested) return true;

  const group = Object.entries(
    ROBLOX_CLASS_GROUPS
  ).find(([name]) =>
    name.toLowerCase() === requested
  );

  return group
    ? group[1].some(name =>
        name.toLowerCase() === actual
      )
    : false;
}

// Search indexed, privacy-filtered Roblox objects.
// Supports:
// - Path/name substring matching
// - Roblox class filtering
// - Spatial proximity and radius
// - Deduplication within the selected part batch
// - Result and scan-part pagination
async function findObjects(env, args) {
  const meta = await loadScanMeta(
    env,
    args.scanId
  );

  if (!meta) return null;

  const partStart = integer(
    args.partStart,
    1,
    1,
    MAX_PARTS
  );

  const partLimit = integer(
    args.partLimit,
    3,
    1,
    MAX_PART_BATCH
  );

  const limit = integer(
    args.limit,
    50,
    1,
    MAX_OBJECT_RESULTS
  );

  const offset = integer(
    args.offset,
    0,
    0,
    100000000
  );

  const query =
    typeof args.query === "string"
      ? args.query.toLowerCase().slice(0, 120)
      : "";

  const className =
    typeof args.className === "string"
      ? args.className.slice(0, 80)
      : "";

  const near = safeVector3(args.near);

  const radius =
    typeof args.radius === "number" &&
    Number.isFinite(args.radius)
      ? Math.max(
          0,
          Math.min(args.radius, 1e6)
        )
      : null;

  const seen = new Set();
  const missingParts = [];
  const matched = [];

  const end = Math.min(
    meta.expectedParts,
    partStart + partLimit - 1
  );

  for (
    let i = partStart;
    i <= end;
    i++
  ) {
    const part = await loadPart(
      env,
      args.scanId,
      i
    );

    if (!part) {
      missingParts.push(i);
      continue;
    }

    for (
      const obj of safeObjects(part.report)
    ) {
      const key =
        obj.path + "\u0000" + obj.class;

      if (seen.has(key)) continue;
      seen.add(key);

      // Match the object path.
      if (
        query &&
        !obj.path.toLowerCase().includes(query)
      ) {
        continue;
      }

      // Match an exact class or class group.
      if (
        className &&
        !matchesRobloxClass(
          obj.class,
          className
        )
      ) {
        continue;
      }

      let result = obj;

      // Calculate distance in Roblox studs.
      if (near) {
        if (!obj.position) continue;

        const distance = Math.hypot(
          obj.position.x - near.x,
          obj.position.y - near.y,
          obj.position.z - near.z
        );

        if (
          radius !== null &&
          distance > radius
        ) {
          continue;
        }

        result = {
          ...obj,
          distance:
            Math.round(distance * 100) / 100
        };
      }

      matched.push(result);
    }
  }

  // Nearest objects appear first for spatial
  // searches. Tie-breakers make ordering stable.
  if (near) {
    matched.sort((a, b) =>
      a.distance - b.distance ||
      a.path.localeCompare(b.path) ||
      a.class.localeCompare(b.class)
    );
  }

  const totalMatches = matched.length;

  const objects = matched.slice(
    offset,
    offset + limit
  );

  const nextOffset =
    offset + objects.length < totalMatches
      ? offset + objects.length
      : null;

  return {
    scanId: args.scanId,
    searchedPartStart: partStart,
    searchedPartEnd: end,
    expectedParts: meta.expectedParts,
    missingParts,
    offset,
    limit,
    totalMatches,
    returned: objects.length,
    resultsTruncated:
      nextOffset !== null,
    nextOffset,
    nextPartStart:
      end < meta.expectedParts
        ? end + 1
        : null,
    searchComplete: (
      partStart === 1 &&
      end === meta.expectedParts &&
      missingParts.length === 0
    ),
    objects
  };
}

async function searchFullScan(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;

  const query = typeof args.query === "string"
    ? args.query.toLowerCase().slice(0, 120)
    : "";

  const className = typeof args.className === "string"
    ? args.className.slice(0, 80)
    : "";

  const limit = integer(args.limit, 100, 1, 200);
  const offset = integer(args.offset, 0, 0, 100000000);

  const objects = [];
  const missingParts = [];
  const seen = new Set();

  let totalMatches = 0;
  let scannedObjects = 0;

  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);

    if (!part) {
      missingParts.push(i);
      continue;
    }

    for (const obj of safeObjects(part.report)) {
      scannedObjects++;

      if (query && !obj.path.toLowerCase().includes(query)) {
        continue;
      }

      if (
        className &&
        !matchesRobloxClass(obj.class, className)
      ) {
        continue;
      }

      const key = obj.path + "\u0000" + obj.class;

      if (seen.has(key)) continue;
      seen.add(key);

      if (
        totalMatches >= offset &&
        objects.length < limit
      ) {
        objects.push(obj);
      }

      totalMatches++;
    }
  }

  return {
    scanId: args.scanId,
    gameName: meta.gameName,
    expectedParts: meta.expectedParts,
    scannedParts: meta.expectedParts - missingParts.length,
    missingParts,
    scannedObjects,
    totalMatches,
    returned: objects.length,
    offset,
    limit,
    nextOffset:
      offset + objects.length < totalMatches
        ? offset + objects.length
        : null,
    complete: missingParts.length === 0,
    objects
  };
}

async function getConfigurationSummary(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;

  const limit = integer(args.limit, 20, 1, 100);

  const valueClasses = new Set([
    "IntValue",
    "NumberValue",
    "BoolValue",
    "StringValue"
  ]);

  const categories = {
    training: /train|strength|gym|weight|treadmill|bench|deadlift|squat/i,
    rebirth: /rebirth|ascension|ascend|prestige/i,
    pets: /pet(?!ition)|egg|hatch|enchant|crystal/i,
    shops: /shop|store|purchase|price|cost|stock|medal/i,
    bosses: /boss|raid|brawl/i,
    travel: /teleport|portal|travel|area/i,
    quests: /quest|mission|task/i,
    clans: /clan/i,
    rewards: /reward|gift|chest|wheel/i,
    powerUps: /powerup|boost|ultimate/i,
    characters: /character|playersize|speedsize|damage/i,
    mounts: /mount/i,
    passes: /pass|pack/i
  };

  const groups = Object.fromEntries(
    [...Object.keys(categories), "other"].map(name => [
      name,
      {
        count: 0,
        examples: []
      }
    ])
  );

  const countsByClass = {
    IntValue: 0,
    NumberValue: 0,
    BoolValue: 0,
    StringValue: 0
  };

  const missingParts = [];
  const seen = new Set();
  let totalValues = 0;

  let valuesWithData = 0;
  const missingValueObjects = [];


  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);

    if (!part) {
      missingParts.push(i);
      continue;
    }

    for (const obj of safeObjects(part.report)) {
      if (!valueClasses.has(obj.class)) continue;

      const path = String(obj.path || "");
      const key = path + "\u0000" + obj.class;

      if (seen.has(key)) continue;
      seen.add(key);

      totalValues++;
      countsByClass[obj.class]++;

      const hasValue = obj.value !== undefined;

      if (hasValue) {
        valuesWithData++;
      } else {
        missingValueObjects.push({
          name: path.split(".").pop(),
          path,
          class: obj.class
        });
      }


      const matchedCategories = Object.keys(categories).filter(
        name => categories[name].test(path)
      );

      const category = matchedCategories[0] || "other";
      const group = groups[category];
      group.count++;

      if (group.examples.length < limit) {
        group.examples.push({
          name: path.split(".").pop(),
          path,
          class: obj.class,
          ...(hasValue ? { value: obj.value } : {}),
          matchedCategories
        });
      }
    }
  }

  return {
    scanId: args.scanId,
    gameName: meta.gameName,
    version: meta.version,
    expectedParts: meta.expectedParts,
    scannedParts: meta.expectedParts - missingParts.length,
    missingParts,
    complete: missingParts.length === 0,
    totalValues,
    valuesWithData,
    valuesWithoutData: totalValues - valuesWithData,
    missingValueObjects,

    countsByClass,
    groups,
    limitPerGroup: limit,
    caveat:
      "Values are extracted from client-visible scan records. " +
      "Categories are inferred from object paths. " +
      "A recorded value does not establish actual runtime " +
      "rewards, prices, requirements or server-side behaviour."
  };
}

async function getRemoteSummary(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;

  const limit = integer(args.limit, 200, 1, 500);


  const categories = {
    training: /train|strength|gym|machine|weight|treadmill/i,
    rebirth: /rebirth|ascension|ascend|prestige/i,
    pets: /pet(?!ition)|egg|hatch|enchant|crystal/i,
    shops: /shop|store|purchase|stock|medal/i,
    bosses: /boss|raid|brawl/i,
    travel: /teleport|portal|travel|area/i,
    quests: /quest|mission|task/i,
    clans: /clan/i,
    rewards: /reward|gift|chest|wheel|code/i,
    trading: /trad|exchange/i,
    social: /chat|announcement/i,
    powerUps: /powerup|boost|ultimate/i,
    characters: /damage|speedsize|character|playersize/i,
    mounts: /mount/i,
    passes: /pass|pack/i,
    interface: /cutscene|updatelog|onboarding/i,
    utilities: /servertime|rejoinserver/i,
    analytics: /analytics|observability|fps|ping|device|focusstate|menustate|abtest|fastflag/i,
    internal: /__ReplicatorInternal|conch_networking|UserGenerated|packages\.Net/i
  };



  const priority = [
    "analytics",
    "internal",
    "bosses",
    "rebirth",
    "pets",
    "training",
    "travel",
    "quests",
    "clans",
    "shops",
    "trading",
    "rewards",
    "social",
    "powerUps",
    "characters",
    "mounts",
    "passes",
    "interface",
    "utilities"
  ];


  const remoteClasses = new Set([
    "RemoteEvent",
    "RemoteFunction",
    "UnreliableRemoteEvent"
  ]);

  const groups = Object.fromEntries(
    [...priority, "unclassified"].map(name => [
      name,
      {
        count: 0,
        remotes: []
      }
    ])
  );

  const countsByClass = {
    RemoteEvent: 0,
    RemoteFunction: 0,
    UnreliableRemoteEvent: 0
  };

  const missingParts = [];
  const seen = new Set();
  let totalRemotes = 0;

  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);

    if (!part) {
      missingParts.push(i);
      continue;
    }

    for (const obj of safeObjects(part.report)) {
      if (!remoteClasses.has(obj.class)) continue;

      const path = String(obj.path || "");
      const key = path + "\u0000" + obj.class;

      if (seen.has(key)) continue;
      seen.add(key);

      totalRemotes++;
      countsByClass[obj.class]++;

      const name = path.split(".").pop();


      const matchedCategories = priority.filter(
        category =>
          categories[category] instanceof RegExp &&
          categories[category].test(path)
      );


      const category =
        matchedCategories[0] || "unclassified";

      groups[category].count++;

      if (groups[category].remotes.length < limit) {
        groups[category].remotes.push({
          name,
          path,
          class: obj.class,
          category,
          matchedCategories
        });
      }
    }
  }

  return {
    scanId: args.scanId,
    gameName: meta.gameName,
    version: meta.version,
    expectedParts: meta.expectedParts,
    scannedParts: meta.expectedParts - missingParts.length,
    missingParts,
    complete: missingParts.length === 0,
    totalRemotes,
    countsByClass,
    groups,
    limitPerGroup: limit,
    caveat:
      "Remote categories are inferred from object names and paths. " +
      "Each remote is assigned one primary category. " +
      "Matched categories may overlap. " +
      "Remote arguments, direction of use and server-side " +
      "validation cannot be established from this scan."
  };
}

async function getGameMechanics(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;
  const limit = integer(args.limit, 20, 1, 200);
  const offset = integer(args.offset, 0, 0, 100000000);
  const sourceFilter = ["all", "catalog", "runtime", "workspace", "other"].includes(args.sourceFilter) ? args.sourceFilter : "all";
  const systemFilter = ["all", "progression", "quests", "economy", "rewards", "training", "pets"].includes(args.systemFilter) ? args.systemFilter : "all";
  const query = typeof args.query === "string" ? args.query.toLowerCase().slice(0, 120) : "";
  const includeValues = args.includeValues !== false;
  const valueClasses = new Set(["IntValue", "NumberValue", "BoolValue", "StringValue"]);
  const patterns = {
    progression: /level|xp|experience|rebirth|prestige|ascend|multiplier|upgrade/i,
    quests: /quest|mission|objective|requirement|task/i,
    economy: /price|cost|currency|coin|gem|cash|gold|purchase|shop|token/i,
    rewards: /reward|prize|bonus|gift|drop|payout/i,
    training: /train|strength|speed|gym|weight|damage|power/i,
    pets: /pet|egg|hatch|rarity|petEnchant|enchantPet|enchantments/i
  };
  const systems = Object.fromEntries(Object.keys(patterns).map(name => [name, {total: 0, examples: []}]));
  const missingParts = [], seen = new Set(), relationships = new Map();
  const countsByClass = {IntValue: 0, NumberValue: 0, BoolValue: 0, StringValue: 0};
  const valueSourceCounts = {catalog: 0, runtime: 0, workspace: 0, other: 0};
  const valueExamples = [];
  let matchingValueCount = 0;
  const numericStats = Object.fromEntries(Object.keys(patterns).map(name => [name, {count: 0, min: null, max: null, sum: 0}]));
  let totalValues = 0, excludedFromClassification = 0;
  const sourceOf = path => path.startsWith("ReplicatedStorage.shared.catalogs.") ? "catalog" : path.startsWith("ReplicatedStorage.shared.runtime.") ? "runtime" : path.startsWith("Workspace.") ? "workspace" : "other";
  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);
    if (!part) { missingParts.push(i); continue; }
    for (const obj of safeObjects(part.report)) {
      if (!valueClasses.has(obj.class)) continue;
      const key = obj.path + "\u0000" + obj.class;
      if (seen.has(key)) continue;
      seen.add(key);
      if (obj.value === undefined) continue;
      totalValues++;
      countsByClass[obj.class]++;
      const sourceType = sourceOf(obj.path);
      valueSourceCounts[sourceType]++;
      const valueName = obj.path.split(".").pop();
      const isAssetIdentifier = /^(assetid|animationid|imageid|soundid|textureid|iconid|thumbnailid|meshid|badgeid)$/i.test(valueName) || /(?:^|\.)(?:animations|images|sounds|textures|icons|thumbnails|badgeIds|gamepassIds|productIds)\./i.test(obj.path);
      const isAssetReference = typeof obj.value === "string" && /^rbxasset(id)?:\/\//i.test(obj.value);
      const classificationText = obj.path.split(".").slice(-4).join(".");
      const isUIConfiguration = /(?:^|\.)(?:ui|gui|interfaces)\./i.test(obj.path);
      const isEmptyStringValue = obj.class === "StringValue" && typeof obj.value === "string" && obj.value.trim() === "";
      const isAnimationSelector = /^(whichAnims|animationSelector|animationName|animationType)$/i.test(valueName);
      const excluded = isAssetIdentifier || isAssetReference || isUIConfiguration || isEmptyStringValue || isAnimationSelector;
      if (excluded) excludedFromClassification++;
      const matchedSystems = excluded ? [] : Object.keys(patterns).filter(name => patterns[name].test(classificationText));
      for (const name of matchedSystems) {
        const system = systems[name]; system.total++;
        if (system.examples.length < limit) system.examples.push({path: obj.path, class: obj.class, value: obj.value, evidence: "observed"});
        if (typeof obj.value === "number") {
          const stat = numericStats[name]; stat.count++; stat.sum += obj.value;
          stat.min = stat.min === null ? obj.value : Math.min(stat.min, obj.value);
          stat.max = stat.max === null ? obj.value : Math.max(stat.max, obj.value);
        }
      }
      if (includeValues && (sourceFilter === "all" || sourceFilter === sourceType) && (systemFilter === "all" || matchedSystems.includes(systemFilter)) && (!query || obj.path.toLowerCase().includes(query))) {
        matchingValueCount++;
        if (valueExamples.length < limit) valueExamples.push({path: obj.path, class: obj.class, value: obj.value, sourceType, matchedSystems, evidence: "observed"});
      }
      const parentPath = obj.path.includes(".") ? obj.path.slice(0, obj.path.lastIndexOf(".")) : obj.path;
      if (!relationships.has(parentPath)) relationships.set(parentPath, []);
      relationships.get(parentPath).push({name: valueName, value: obj.value, class: obj.class});
    }
  }
  const inferredRelationships = [];
  const relationshipSignatures = new Map();
  const allSourceCounts = {catalog: 0, runtime: 0, workspace: 0, other: 0};
  const allDuplicateCounts = {unique: 0, duplicates: 0};
  const relationshipSystemCounts = Object.fromEntries(Object.keys(patterns).map(k => [k, 0]));
  let totalMatchingRelationships = 0;
  for (const [parentPath, values] of relationships) {
    if (/(?:^|\.)(?:badgeIds|gamepassIds|productIds|animations|images|sounds|textures|icons|thumbnails|ui|gui|interfaces)(?:\.|$)/i.test(parentPath)) continue;
    if (values.length < 2) continue;
    const relevant = values.filter(item => /cost|price|requirement|reward|level|xp|strength|coin|gem|token/i.test(item.name));
    if (relevant.length < 2) continue;
    const signature = JSON.stringify(relevant.slice(0, 20).map(item => [item.name, item.class, item.value]).sort((a,b) => JSON.stringify(a).localeCompare(JSON.stringify(b))));
    const matchingRelationship = relationshipSignatures.get(signature) || null;
    if (!matchingRelationship) relationshipSignatures.set(signature, parentPath);
    const sourceType = sourceOf(parentPath);
    allSourceCounts[sourceType]++;
    allDuplicateCounts[matchingRelationship ? "duplicates" : "unique"]++;
    const matchedSystems = Object.keys(patterns).filter(name => patterns[name].test(parentPath.split(".").slice(-4).join(".")));
    for (const name of matchedSystems) relationshipSystemCounts[name]++;
    if (sourceFilter !== "all" && sourceType !== sourceFilter) continue;
    if (systemFilter !== "all" && !matchedSystems.includes(systemFilter)) continue;
    if (query && !parentPath.toLowerCase().includes(query) && !relevant.some(v => v.name.toLowerCase().includes(query))) continue;
    const index = totalMatchingRelationships++;
    if (index < offset || inferredRelationships.length >= limit) continue;
    inferredRelationships.push({
      parentPath, duplicateOf: matchingRelationship, isDuplicate: matchingRelationship !== null,
      sourceType, matchedSystems, values: relevant.slice(0, 20), evidence: "inferred",
      explanation: sourceType === "catalog"
        ? "Related catalog values share a parent object. Their gameplay relationship is not confirmed."
        : sourceType === "runtime"
          ? "Related runtime values share a parent object. These may represent previews or dynamic state; their gameplay relationship is not confirmed."
          : sourceType === "workspace"
            ? "Related Workspace values share a parent object. These may represent world instances or current state; their gameplay relationship is not confirmed."
            : "Related values share a parent object. Their gameplay relationship is not confirmed."
    });
  }
  const bySource = {catalog: 0, runtime: 0, workspace: 0, other: 0};
  for (const r of inferredRelationships) bySource[r.sourceType]++;
  const duplicates = inferredRelationships.filter(r => r.isDuplicate).length;
  const numericSummary = Object.fromEntries(Object.entries(numericStats).map(([name, s]) => [name, {count: s.count, min: s.min, max: s.max, mean: s.count ? s.sum / s.count : null}]));
  return {
    scanId: args.scanId, gameName: meta.gameName, version: meta.version,
    workerDiagnostics: {workerVersion: VERSION, mcpToolCount: tools.length, mcpToolNames: tools.map(t => t.name), schemaDiscovery: "MCP tools/list; reconnect the client if its registered tool list is stale"},
    expectedParts: meta.expectedParts, scannedParts: meta.expectedParts - missingParts.length,
    missingParts, complete: missingParts.length === 0, totalValues, systems,
    inferredRelationships, relationshipCountReturned: inferredRelationships.length,
    relationshipSummary: {total: inferredRelationships.length, unique: inferredRelationships.length - duplicates, duplicates, bySource},
    relationshipTotals: {all: allDuplicateCounts.unique + allDuplicateCounts.duplicates, ...allDuplicateCounts, bySource: allSourceCounts, bySystem: relationshipSystemCounts},
    filters: {sourceFilter, systemFilter, query, offset, limit},
    totalMatchingRelationships, nextOffset: offset + inferredRelationships.length < totalMatchingRelationships ? offset + inferredRelationships.length : null,
    valueAnalysis: {countsByClass, bySource: valueSourceCounts, excludedFromClassification, numericSummary, examples: valueExamples, matchingValueCount, examplesLimited: matchingValueCount > valueExamples.length},
    caveat: "Observed values come from privacy-filtered client-visible configuration. Inferred relationships indicate shared parent paths, not verified formulas or server-side rules. Relationship totals and value analysis are scan-wide; returned relationships are filtered and paginated. Numeric summaries are descriptive, not gameplay formulas."
  };
}

// Consolidated read-only gameplay discovery. Every value is privacy-filtered
// by safeObjects; associations are structural hints, never confirmed logic.
async function getSystemAnalysis(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;
  const limit = integer(args.limit, 30, 1, 100);
  const offset = integer(args.offset, 0, 0, 100000000);
  const system = ["all", "progression", "quests", "economy", "rewards", "training", "pets", "travel", "bosses", "shops"].includes(args.system) ? args.system : "all";
  const source = ["all", "catalog", "runtime", "workspace", "other"].includes(args.source) ? args.source : "all";
  const query = typeof args.query === "string" ? args.query.trim().toLowerCase().slice(0, 120) : "";
  const includeRemotes = args.includeRemotes !== false;
  const summaryOnly = args.summaryOnly === true;
  const minValues = integer(args.minValues, 0, 0, 100000);
  const minRemotes = integer(args.minRemotes, 0, 0, 100000);
  const patterns = {
    progression: /level|xp|experience|rebirth|prestige|ascend|upgrade|multiplier/i,
    quests: /quest|mission|objective|requirement|task/i,
    economy: /price|cost|currency|coin|gem|cash|gold|token/i,
    rewards: /reward|prize|bonus|gift|drop|payout/i,
    training: /train|strength|speed|gym|weight|damage|power|agility|durability|repTime/i,
    pets: /pet|egg|hatch|rarity|enchant|perk/i,
    travel: /teleport|portal|travel|area|world/i,
    bosses: /boss|raid|brawl/i,
    shops: /shop|store|purchase|merchant|stock/i
  };
  const valueClasses = new Set(["IntValue", "NumberValue", "BoolValue", "StringValue"]);
  const remoteClasses = new Set(["RemoteEvent", "RemoteFunction", "UnreliableRemoteEvent"]);
  const sourceOf = path => path.startsWith("ReplicatedStorage.shared.catalogs.") ? "catalog"
    : path.startsWith("ReplicatedStorage.shared.runtime.") ? "runtime"
    : path.startsWith("Workspace.") ? "workspace" : "other";
  const grouped = new Map(), seen = new Set(), missingParts = [];
  const totals = {uniqueValues: 0, uniqueRemotes: 0, entities: 0, matchedEntities: 0,
    bySystem: Object.fromEntries(Object.keys(patterns).map(k => [k, 0])),
    bySource: {catalog: 0, runtime: 0, workspace: 0, other: 0}};
  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);
    if (!part) {missingParts.push(i); continue;}
    for (const obj of safeObjects(part.report)) {
      const isValue = valueClasses.has(obj.class) && obj.value !== undefined;
      const isRemote = includeRemotes && remoteClasses.has(obj.class);
      if (!isValue && !isRemote) continue;
      const key = obj.path + "\u0000" + obj.class;
      if (seen.has(key)) continue;
      seen.add(key);
      if (isValue) totals.uniqueValues++;
      else totals.uniqueRemotes++;
      const parent = obj.path.includes(".") ? obj.path.slice(0, obj.path.lastIndexOf(".")) : obj.path;
      if (!grouped.has(parent)) grouped.set(parent, {parentPath: parent, sourceType: sourceOf(parent), values: [], remotes: []});
      const entity = grouped.get(parent);
      const name = obj.path.split(".").pop();
      if (isValue) entity.values.push({name, class: obj.class, value: obj.value, evidence: "observed"});
      else entity.remotes.push({name, path: obj.path, class: obj.class, evidence: "observed"});
    }
  }
  const results = [];
  const matched = [];
  for (const entity of grouped.values()) {
    if (!entity.values.length && !entity.remotes.length) continue;
    totals.entities++;
    const tail = entity.parentPath.split(".").slice(-4).join(".");
    const names = entity.values.map(v => v.name).concat(entity.remotes.map(r => r.name)).join(".");
    const systems = Object.keys(patterns).filter(k => patterns[k].test(tail) || patterns[k].test(names));
    for (const k of systems) totals.bySystem[k]++;
    totals.bySource[entity.sourceType]++;
    if (entity.values.length < minValues || entity.remotes.length < minRemotes) continue;
    if (system !== "all" && !systems.includes(system)) continue;
    if (source !== "all" && entity.sourceType !== source) continue;
    if (query && !entity.parentPath.toLowerCase().includes(query) && !names.toLowerCase().includes(query)) continue;
    totals.matchedEntities++;
    matched.push({...entity, matchedSystems: systems});
  }
  // Deterministic ordering supports offset-based pagination and comparisons.
  matched.sort((a,b) => a.parentPath.localeCompare(b.parentPath));
  const selected = summaryOnly ? [] : matched.slice(offset, offset + limit);
  for (const entity of selected) {
    const numbers = entity.values.filter(v => typeof v.value === "number");
    const comparisonFields = entity.values.filter(v => /cost|price|requirement|reward|gain|multiplier|level|xp|rarity|strength|speed|chance|rate|time/i.test(v.name));
    results.push({
      parentPath: entity.parentPath, sourceType: entity.sourceType, matchedSystems: entity.matchedSystems,
      valueCount: entity.values.length, remoteCount: entity.remotes.length,
      values: entity.values.slice(0, 60), valuesTruncated: entity.values.length > 60,
      remotes: entity.remotes.slice(0, 20), remotesTruncated: entity.remotes.length > 20,
      comparisonFields: comparisonFields.slice(0, 30),
      numericFieldCount: numbers.length,
      evidence: "observed-values-inferred-grouping",
      caveat: "Shared parent path does not prove a gameplay formula, dependency, or remote invocation."
    });
  }
  return {
    scanId: args.scanId, gameName: meta.gameName, version: meta.version,
    expectedParts: meta.expectedParts, scannedParts: meta.expectedParts - missingParts.length,
    missingParts, complete: missingParts.length === 0,
    filters: {system, source, query, includeRemotes, summaryOnly, minValues, minRemotes, offset, limit},
    totals, returned: results.length, nextOffset: summaryOnly ? null : offset + results.length < totals.matchedEntities ? offset + results.length : null,
    entities: results,
    caveat: "Read-only analysis of privacy-filtered, client-visible scan data. Category matching and grouping are heuristic. No script source, server-side rules, or remote arguments are inferred."
  };
}

// Read-only, bounded integrity report for troubleshooting scans without exposing raw data.
async function getScanDiagnostics(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;
  const classes = {}, sourceCounts = {catalog: 0, runtime: 0, workspace: 0, other: 0};
  const seen = new Set(), missingParts = [];
  let scannedObjects = 0, duplicateObjects = 0, valuesWithData = 0, valuesWithoutData = 0;
  const valueClasses = new Set(["IntValue", "NumberValue", "BoolValue", "StringValue"]);
  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(env, args.scanId, i);
    if (!part) { missingParts.push(i); continue; }
    for (const obj of safeObjects(part.report)) {
      scannedObjects++;
      const key = obj.path + "\u0000" + obj.class;
      if (seen.has(key)) { duplicateObjects++; continue; }
      seen.add(key);
      classes[obj.class] = (classes[obj.class] || 0) + 1;
      const path = obj.path;
      const src = path.startsWith("ReplicatedStorage.shared.catalogs.") ? "catalog"
        : path.startsWith("ReplicatedStorage.shared.runtime.") ? "runtime"
        : path.startsWith("Workspace.") ? "workspace" : "other";
      sourceCounts[src]++;
      if (valueClasses.has(obj.class)) {
        if (obj.value === undefined) valuesWithoutData++;
        else valuesWithData++;
      }
    }
  }
  return {
    scanId: args.scanId, gameName: meta.gameName, workerVersion: VERSION,
    expectedParts: meta.expectedParts, scannedParts: meta.expectedParts - missingParts.length,
    missingParts, complete: missingParts.length === 0,
    scannedObjects, uniqueObjects: seen.size, duplicateObjects,
    valuesWithData, valuesWithoutData, countsByClass: classes, countsBySource: sourceCounts,
    caveat: "Privacy-filtered client-visible objects only. Duplicate means identical path and class, not necessarily duplicate source data."
  };
}

function getInspectorCapabilities() {
  return {
    workerVersion: VERSION, protocolVersion: MCP_VERSION,
    registeredToolCount: tools.length,
    registeredTools: tools.map(t => ({name: t.name, inputSchema: t.inputSchema})),
    connectorNote: "The Worker advertises tools through MCP tools/list. An already-connected client may cache an older tool schema; reconnect or refresh the client integration to discover additions."
  };
}

async function getGameplaySummary(env, args) {
  const meta = await loadScanMeta(env, args.scanId);
  if (!meta) return null;

  const maxExamples = integer(args.maxExamples, 12, 1, 30);

  const categories = {
    training: /train|strength|gym|weight|treadmill|bench press|deadlift|squat/i,
    rebirth: /rebirth|ascend|prestige/i,
    pets: /pet|egg|hatch|enchant/i,
    shops: /shop|store|purchase|merchant/i,
    bosses: /boss|raid/i,
    travel: /teleport|portal|travel|area/i,
    quests: /quest|mission|task/i,
    leaderboards: /leaderboard|ranking|leaderstats/i
  };

  const summary = Object.fromEntries(
    Object.keys(categories).map(name => [
      name,
      {
        matchingObjects: 0,
        controllers: [],
        remotes: [],
        configurationValues: [],
        worldObjects: []
      }
    ])
  );

  const totals = {
    scannedObjects: 0,
    uniqueObjects: 0,
    controllers: 0,
    remotes: 0,
    configurationValues: 0
  };

  const missingParts = [];
  const seen = new Set();

  const valueClasses = new Set([
    "IntValue",
    "NumberValue",
    "BoolValue",
    "StringValue"
  ]);

  const remoteClasses = new Set([
    "RemoteEvent",
    "RemoteFunction",
    "UnreliableRemoteEvent"
  ]);

  function addExample(list, obj) {
    if (list.length >= maxExamples) return;

    list.push({
      path: obj.path,
      class: obj.class,
      ...(obj.value !== undefined
        ? { value: obj.value }
        : {})
    });
  }

  for (let i = 1; i <= meta.expectedParts; i++) {
    const part = await loadPart(
      env,
      args.scanId,
      i
    );

    if (!part) {
      missingParts.push(i);
      continue;
    }

    for (const obj of safeObjects(part.report)) {
      totals.scannedObjects++;

      const key = obj.path + "\u0000" + obj.class;

      if (seen.has(key)) continue;
      seen.add(key);

      totals.uniqueObjects++;

      const isController =
        obj.class === "ModuleScript" &&
        /controller|manager|service/i.test(obj.path);

      const isRemote = remoteClasses.has(obj.class);
      const isValue = valueClasses.has(obj.class);

      if (isController) totals.controllers++;
      if (isRemote) totals.remotes++;
      if (isValue) totals.configurationValues++;

      for (const [name, pattern] of Object.entries(categories)) {
        if (!pattern.test(obj.path)) continue;

        const bucket = summary[name];
        bucket.matchingObjects++;

        if (isController) {
          addExample(bucket.controllers, obj);
        } else if (isRemote) {
          addExample(bucket.remotes, obj);
        } else if (isValue) {
          addExample(bucket.configurationValues, obj);
        } else {
          addExample(bucket.worldObjects, obj);
        }
      }
    }
  }

  return {
    scanId: args.scanId,
    gameName: meta.gameName,
    version: meta.version,
    expectedParts: meta.expectedParts,
    scannedParts: meta.expectedParts - missingParts.length,
    missingParts,
    complete: missingParts.length === 0,
    totals,
    categories: summary,
    caveat:
      "Categories are inferred from object paths. " +
      "Examples are capped. Client-visible metadata " +
      "does not establish server-side behavior or " +
      "expose script source."
  };
}

// Retrieve an indexed Roblox inspection scan.
//
// This function provides:
// - Scan identification and metadata
// - Bounded retrieval of scan parts
// - Privacy-filtered Roblox objects
// - Per-part summaries
// - Missing-part detection
// - Object pagination
// - Continuation across scan parts
//
// Signature:
// getScan(env, scanId, options = {})
//
// This signature is used consistently by the
// MCP handler and HTTP routes in later sections.

async function getScan(
  env,
  scanId,
  options = {}
) {
  const meta = await loadScanMeta(
    env,
    scanId
  );

  if (!meta) return null;

  const partStart = integer(
    options.partStart,
    1,
    1,
    MAX_PARTS
  );

  const partLimit = integer(
    options.partLimit,
    2,
    1,
    MAX_PART_BATCH
  );

  const limit = integer(
    options.limit,
    500,
    1,
    2000
  );

  const offset = integer(
    options.offset,
    0,
    0,
    100000000
  );

  const objects = [];
  const missingParts = [];
  const partSummaries = [];

  let totalObjects = 0;

  const end = Math.min(
    meta.expectedParts,
    partStart + partLimit - 1
  );

  // Read only the requested scan-part batch.
  for (
    let i = partStart;
    i <= end;
    i++
  ) {
    const part = await loadPart(
      env,
      scanId,
      i
    );

    if (!part) {
      missingParts.push(i);
      continue;
    }

    const safe = safeObjects(
      part.report
    );

    totalObjects += safe.length;

    partSummaries.push({
      partIndex: i,
      reportId: part.reportId,
      receivedAt: part.receivedAt,
      objectCount: safe.length,
      scanStats:
        part.report.scanStats || null
    });

    objects.push(...safe);
  }

  // Paginate objects within this part batch.
  const paginatedObjects = objects.slice(
    offset,
    offset + limit
  );

  const nextOffset =
    offset + paginatedObjects.length <
    objects.length
      ? offset + paginatedObjects.length
      : null;

  // The next part batch should only be requested
  // after all object pages in this batch have
  // been retrieved.
  const nextPartStart =
    end < meta.expectedParts
      ? end + 1
      : null;

  // Verify whether this batch covers the entire
  // expected scan and contains no missing parts.
  const completeScanVerified = (
    partStart === 1 &&
    end === meta.expectedParts &&
    missingParts.length === 0 &&
    partSummaries.length ===
      meta.expectedParts
  );

  return {
    scanId,

    // Game metadata
    gameName: meta.gameName,
    placeId: meta.placeId,
    gameId: meta.gameId,
    placeVersion: meta.placeVersion,
    version: meta.version,
    inspectedAt: meta.inspectedAt,
    receivedAt: meta.receivedAt,

    // Scan indexing
    expectedParts: meta.expectedParts,
    indexedParts: meta.indexedParts,

    // Requested part batch
    partStart,
    partLimit,
    partEnd: end,
    partSummaries,
    missingParts,

    // Object pagination
    totalObjects,
    offset,
    limit,
    returnedObjects:
      paginatedObjects.length,
    objects: paginatedObjects,
    nextOffset,
    nextPartStart,

    // Completeness refers to the presence
    // of all expected parts, not whether
    // every object page has been retrieved.
    complete: completeScanVerified,
    completenessVerified:
      completeScanVerified,

    // Indicates whether additional object
    // pages or scan-part batches remain.
    hasMoreObjects:
      nextOffset !== null,
    hasMoreParts:
      nextPartStart !== null
  };
}

// Migrate previously stored reports into the
// indexed scan structure.
//
// Uses cursor pagination to avoid processing
// the entire KV namespace in one request.
//
// Existing original reports are preserved.

async function migrateReports(env, options = {}) {
  const limit = integer(
    options.limit,
    MIGRATION_BATCH,
    1,
    50
  );

  const page = await env.REPORTS.list({
    prefix: "report:",
    limit,
    ...(options.cursor
      ? { cursor: options.cursor }
      : {})
  });

  let processed = 0;
  let indexed = 0;
  let failed = 0;

  for (const key of page.keys) {
    const id = key.name.slice(
      "report:".length
    );

    processed++;

    try {
      const stored = await getStoredReport(
        env,
        id
      );

      if (
        !stored ||
        !stored.report
      ) {
        failed++;
        continue;
      }

      await indexReport(
        env,
        id,
        stored
      );

      indexed++;
    } catch {
      failed++;
    }
  }

  return {
    processed,
    indexed,
    failed,

    nextCursor: page.list_complete
      ? null
      : page.cursor,

    finished: page.list_complete
  };
}


// Read-only integrity audit for a Roblox scan.
//
// Checks:
// - Expected multipart count
// - Existing scan-part references
// - Missing scan-part indexes
// - Invalid report identifiers
// - Missing original reports
// - Mismatched scan IDs or part indexes
// - Original reports that may not be indexed
//
// This function does not write or delete
// Cloudflare KV records.
//
// Original report discovery is paginated.
// Continue using nextCursor until finished=true.

async function auditScan(env, options = {}) {
  const scanId = options.scanId;

  if (!validId(scanId)) {
    return {
      error: "Invalid scanId"
    };
  }

  const limit = integer(
    options.limit,
    100,
    1,
    1000
  );

  const meta = await loadScanMeta(
    env,
    scanId
  );

  const expectedParts = integer(
    meta?.expectedParts,
    0,
    0,
    MAX_PARTS
  );

  const indexed = [];
  const missingIndex = [];
  const brokenIndex = [];

  // Verify every expected scan-part reference.
  for (
    let i = 1;
    i <= expectedParts;
    i++
  ) {
    const ref = await env.REPORTS.get(
      scanPartKey(scanId, i),
      "json"
    );

    if (!ref) {
      missingIndex.push(i);
      continue;
    }

    if (!validId(ref.reportId)) {
      brokenIndex.push({
        partIndex: i,
        reason: "invalid_report_id"
      });

      continue;
    }

    const stored = await getStoredReport(
      env,
      ref.reportId
    );

    if (
      !stored ||
      stored.report?.scanId !== scanId ||
      stored.report?.partIndex !== i
    ) {
      brokenIndex.push({
        partIndex: i,
        reportId: ref.reportId,
        reason:
          "missing_or_mismatched_original"
      });

      continue;
    }

    indexed.push({
      partIndex: i,
      reportId: ref.reportId
    });
  }

  // Search original reports using paginated
  // Cloudflare KV listing.
  const page = await env.REPORTS.list({
    prefix: "report:",
    limit,
    ...(options.cursor
      ? { cursor: options.cursor }
      : {})
  });

  const originals = [];
  let unreadable = 0;

  for (const key of page.keys) {
    const reportId = key.name.slice(
      "report:".length
    );

    try {
      const stored = await getStoredReport(
        env,
        reportId
      );

      if (
        stored?.report?.scanId === scanId
      ) {
        originals.push({
          reportId,

          partIndex:
            stored.report.partIndex ?? null,

          partCount:
            stored.report.partCount ?? null,

          receivedAt:
            stored.receivedAt ?? null
        });
      }
    } catch {
      unreadable++;
    }
  }

  // This verifies indexed references for
  // the expected scan-part range.
  const indexedPartsVerified = (
    meta !== null &&
    expectedParts > 0 &&
    missingIndex.length === 0 &&
    brokenIndex.length === 0 &&
    indexed.length === expectedParts
  );

  return {
    scanId,
    expectedParts,

    metadataIndexedParts:
      meta?.indexedParts ?? null,

    validIndexedParts: indexed,
    missingIndex,
    brokenIndex,

    indexedPartsVerified,

    // Only originals in the current KV page.
    originalsInThisPage: originals,

    reportKeysChecked:
      page.keys.length,

    unreadableReportsInThisPage:
      unreadable,

    nextCursor: page.list_complete
      ? null
      : page.cursor,

    finished: page.list_complete,

    note:
      "Indexed-part verification checks all " +
      "expected part references. Original " +
      "report discovery is complete only " +
      "after finished=true. Accumulate " +
      "originalsInThisPage across all pages."
  };
}

// MCP tool definitions.
//
// These tools allow connected MCP clients to
// discover and analyse inspection reports.
//
// All retrieved objects pass through the
// privacy-filtering functions defined earlier.





const tools = [

  {
    name: "get_game_mechanics",
    description:
      "Analyse client-visible configuration values to identify " +
      "potential progression, quest, economy and gameplay mechanics. " +
      "Distinguishes observed values from inferred relationships.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 200
        },
        offset: {type: "integer", minimum: 0},
        sourceFilter: {type: "string", enum: ["all", "catalog", "runtime", "workspace", "other"]},
        systemFilter: {type: "string", enum: ["all", "progression", "quests", "economy", "rewards", "training", "pets"]},
        query: {type: "string", maxLength: 120},
        includeValues: {type: "boolean"}
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },

  {
    name: "get_configuration_summary",
    description:
      "Analyse configuration values across every indexed scan part, " +
      "grouping IntValue, NumberValue, BoolValue and StringValue " +
      "objects by inferred gameplay system.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 100
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },
  {
    name: "get_remote_summary",

    description:
      "Analyse all indexed scan parts and classify RemoteEvents, " +
      "RemoteFunctions and UnreliableRemoteEvents by inferred " +
      "gameplay system, analytics or internal networking.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 500
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },
  {
    name: "get_system_analysis",
    description: "Group client-visible gameplay values and remote names by parent object for comparison, with filters and pagination. Does not infer server-side behavior.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {type: "string"},
        system: {type: "string", enum: ["all", "progression", "quests", "economy", "rewards", "training", "pets", "travel", "bosses", "shops"]},
        source: {type: "string", enum: ["all", "catalog", "runtime", "workspace", "other"]},
        query: {type: "string", maxLength: 120},
        offset: {type: "integer", minimum: 0},
        limit: {type: "integer", minimum: 1, maximum: 100},
        includeRemotes: {type: "boolean"},
        summaryOnly: {type: "boolean"},
        minValues: {type: "integer", minimum: 0},
        minRemotes: {type: "integer", minimum: 0}
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },
  {
    name: "get_scan_diagnostics",
    description: "Check every indexed part for missing parts, duplicate paths, class counts and privacy-filtered value coverage.",
    inputSchema: {type: "object", properties: {scanId: {type: "string"}}, required: ["scanId"], additionalProperties: false}
  },
  {
    name: "get_inspector_capabilities",
    description: "Return the current Worker version and complete registered MCP tool input schemas to diagnose stale connector discovery.",
    inputSchema: {type: "object", properties: {}, additionalProperties: false}
  },
  {
    name: "get_gameplay_summary",

    description:
      "Summarize gameplay systems across every indexed scan part, " +
      "grouping controllers, remotes, values and world objects " +
      "by inferred gameplay category.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },
        maxExamples: {
          type: "integer",
          minimum: 1,
          maximum: 30
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },
  {
    name: "search_full_scan",

    description:
      "Search all parts of a Roblox inspection. " +
      "Returns deduplicated matches with pagination.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },
        query: {
          type: "string"
        },
        className: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 200
        },
        offset: {
          type: "integer",
          minimum: 0
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },

  {
    name: "list_reports",

    description:
      "List inspection report IDs with cursor pagination.",
    inputSchema: {
      type: "object",
      properties: {
        cursor: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 1000
        }
      },
      additionalProperties: false
    }
  },

  {
    name: "get_report",
    description:
      "Retrieve an individual privacy-filtered inspection report.",
    inputSchema: {
      type: "object",
      properties: {
        id: {
          type: "string"
        }
      },
      required: ["id"],
      additionalProperties: false
    }
  },

  {
    name: "list_scans",
    description:
      "List indexed Roblox inspection scans with metadata and cursor pagination.",
    inputSchema: {
      type: "object",
      properties: {
        cursor: {
          type: "string"
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 1000
        }
      },
      additionalProperties: false
    }
  },

  {
    name: "find_objects",
    description:
      "Search client-visible Roblox objects in indexed scan parts. " +
      "Supports path substring matching, Roblox class filters, " +
      "spatial proximity, radius filtering and pagination. " +
      "Use nextOffset to retrieve remaining matches within a batch. " +
      "Use nextPartStart to continue searching subsequent scan parts.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },

        query: {
          type: "string",
          description:
            "Case-insensitive substring to match against object paths."
        },

        className: {
          type: "string",
          description:
            "Exact Roblox class or supported superclass group."
        },

        near: {
          type: "object",
          description:
            "Position used for spatial searching, in Roblox studs.",
          properties: {
            x: {
              type: "number"
            },
            y: {
              type: "number"
            },
            z: {
              type: "number"
            }
          },
          required: [
            "x",
            "y",
            "z"
          ],
          additionalProperties: false
        },

        radius: {
          type: "number",
          minimum: 0,
          description:
            "Maximum distance from near, in studs."
        },

        limit: {
          type: "integer",
          minimum: 1,
          maximum: 200
        },

        offset: {
          type: "integer",
          minimum: 0
        },

        partStart: {
          type: "integer",
          minimum: 1
        },

        partLimit: {
          type: "integer",
          minimum: 1,
          maximum: 5
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },

  {
    name: "get_scan_parts",
    description:
      "Retrieve selected indexed scan parts, including " +
      "privacy-filtered objects, counts, groups and scan statistics. " +
      "Returns missing part indexes and the next part cursor.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },

        partStart: {
          type: "integer",
          minimum: 1
        },

        partLimit: {
          type: "integer",
          minimum: 1,
          maximum: 5
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  },

  {
    name: "get_scan",
    description:
      "Retrieve a bounded batch of Roblox inspection objects " +
      "with scan metadata, per-part summaries, missing-part " +
      "detection and object pagination. " +
      "Use nextOffset for additional objects in the same part batch. " +
      "Use nextPartStart for subsequent scan parts.",
    inputSchema: {
      type: "object",
      properties: {
        scanId: {
          type: "string"
        },

        partStart: {
          type: "integer",
          minimum: 1
        },

        partLimit: {
          type: "integer",
          minimum: 1,
          maximum: 5
        },

        offset: {
          type: "integer",
          minimum: 0
        },

        limit: {
          type: "integer",
          minimum: 1,
          maximum: 2000
        }
      },
      required: ["scanId"],
      additionalProperties: false
    }
  }
];

// MCP Streamable HTTP request handler.
//
// Supports:
// - MCP initialization
// - Protocol notifications
// - Ping requests
// - Tool discovery
// - Tool execution
// - Structured JSON-RPC responses
// - Error handling
//
// Authentication is enforced before this
// function is called by the HTTP router
// in the following section.

async function handleMcp(request, env) {
  if (request.method === "GET") {
    return json({
      name: "Lycoles Universal Inspector MCP",
      status: "ready",
      transport: "Streamable HTTP",
      version: VERSION,
      toolCount: tools.length,
      tools: tools.map(t => t.name),
      toolDiscovery: "POST /mcp with JSON-RPC tools/list; refresh/reconnect client to update cached schemas"
    });
  }

  if (request.method !== "POST") {
    return json({
      error: "Method not allowed"
    }, 405);
  }

  let rpc;

  try {
    rpc = await request.json();
  } catch {
    return json(
      rpcError(
        null,
        -32700,
        "Invalid JSON"
      ),
      400
    );
  }

  if (
    !rpc ||
    typeof rpc !== "object" ||
    Array.isArray(rpc) ||
    rpc.jsonrpc !== "2.0" ||
    typeof rpc.method !== "string"
  ) {
    return json(
      rpcError(
        rpc?.id ?? null,
        -32600,
        "Invalid request"
      ),
      400
    );
  }

  // MCP notifications do not require a
  // JSON-RPC response.
  if (rpc.id === undefined) {
    return new Response(null, {
      status: 202
    });
  }

  const id = rpc.id;

  // Initialize the MCP connection.
  if (rpc.method === "initialize") {
    return json(
      rpcResult(id, {
        protocolVersion: MCP_VERSION,

        capabilities: {
          tools: {
            listChanged: true
          }
        },

        serverInfo: {
          name: "lycoles-universal-inspector",
          version: VERSION
        }
      })
    );
  }

  // MCP connectivity check.
  if (rpc.method === "ping") {
    return json(
      rpcResult(id, {})
    );
  }

  // Advertise available MCP tools.
  if (rpc.method === "tools/list") {
    return json(
      rpcResult(id, {
        tools
      })
    );
  }

  // Execute a requested MCP tool.
  if (rpc.method === "tools/call") {
    const params = rpc.params || {};
    const args = params.arguments || {};

    let result;

    try {
      switch (params.name) {
        case "list_reports":
          result = await listReports(
            env,
            args
          );
          break;

        case "get_report":
          result = await getReport(
            env,
            args.id
          );
          break;

        case "list_scans":
          result = await listScans(
            env,
            args
          );
          break;


        case "get_configuration_summary":
          result = await getConfigurationSummary(
            env,
            args
          );
          break;

        case "get_remote_summary":
          result = await getRemoteSummary(
            env,
            args
          );
          break;

case "get_game_mechanics":
  result = await getGameMechanics(
    env,
    args
  );
  break;

case "get_system_analysis":
  result = await getSystemAnalysis(env, args);
  break;

case "get_scan_diagnostics":
  result = await getScanDiagnostics(env, args);
  break;

case "get_inspector_capabilities":
  result = getInspectorCapabilities();
  break;

case "get_gameplay_summary":
  result = await getGameplaySummary(
    env,
    args
  );
  break;

        case "search_full_scan":
          result = await searchFullScan(
            env,
            args
          );
          break;

        case "find_objects":
          result = await findObjects(
            env,
            args
          );
          break;


        case "get_scan_parts":
          result = await getScanParts(
            env,
            args.scanId,
            args
          );
          break;

        case "get_scan":
          result = await getScan(
            env,
            args.scanId,
            args
          );
          break;

        default:
          return json(
            rpcError(
              id,
              -32602,
              "Unknown tool"
            )
          );
      }
} catch (error) {
  console.error("MCP tool execution error", {
    tool: params.name,
    message: error instanceof Error ? error.message : String(error),
    stack: error instanceof Error ? error.stack : undefined
  });
      // Do not expose internal exception details
      // or potentially sensitive KV information.
      return json(
        rpcResult(id, {
          content: [{
            type: "text",
            text: "Tool execution failed"
          }],
          isError: true
        })
      );
    }

    // Missing report or scan.
    if (result === null) {
      return json(
        rpcResult(id, {
          content: [{
            type: "text",
            text: "Report or scan not found"
          }],
          isError: true
        })
      );
    }

    // Return both text and structured content
    // for compatibility with MCP clients.
    return json(
      rpcResult(id, {
        content: [{
          type: "text",
          text: JSON.stringify(result)
        }],

        structuredContent: result,

        isError: false
      })
    );
  }

  // Unsupported JSON-RPC method.
  return json(
    rpcError(
      id,
      -32601,
      "Method not found"
    )
  );
}

// Main Cloudflare Worker HTTP handler.
//
// Routes implemented in this section:
// - /mcp
// - /ingest/:ingestKey
// - /admin/migrate
// - /admin/audit-scan
//
// Additional report retrieval routes follow
// in Part 10.

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    const parts = url.pathname
      .split("/")
      .filter(Boolean);

    // Validate required Cloudflare bindings.
    if (
      !env.REPORTS ||
      !env.INGEST_KEY ||
      !env.READ_KEY
    ) {
      return json({
        error: "Receiver not configured"
      }, 503);
    }

    try {

      // -------------------------------------
      // Public read-only MCP endpoint
      // -------------------------------------

      if (
        parts[0] === "mcp" &&
        parts.length === 1
      ) {
        return await handleMcp(
          request,
          env
        );
      }


      // -------------------------------------
      // Roblox inspection report ingestion
      // -------------------------------------

      if (
        request.method === "POST" &&
        parts[0] === "ingest" &&
        parts.length === 2
      ) {
        if (parts[1] !== env.INGEST_KEY) {
          return json({
            error: "Unauthorized"
          }, 401);
        }

        // Reject oversized requests before
        // parsing when Content-Length exists.
        const declaredLength = Number(
          request.headers.get("content-length") || 0
        );

        if (
          !Number.isFinite(declaredLength) ||
          declaredLength > MAX_BODY_BYTES
        ) {
          return json({
            error: "Too large"
          }, 413);
        }

        // Read the request body with a hard
        // size limit independent of the header.
        //
        // This prevents accepting oversized
        // reports when Content-Length is absent.
        const body = await request.text();

        if (
          new TextEncoder().encode(body).length >
          MAX_BODY_BYTES
        ) {
          return json({
            error: "Too large"
          }, 413);
        }

        let report;

        try {
          report = JSON.parse(body);
        } catch {
          return json({
            error: "Invalid JSON"
          }, 400);
        }

        // Validate the minimum report structure.
        if (
          !report ||
          typeof report !== "object" ||
          Array.isArray(report) ||
          !Number.isInteger(report.placeId) ||
          !Array.isArray(report.objects)
        ) {
          return json({
            error: "Invalid report"
          }, 400);
        }

        // Validate multipart scan metadata.
        if (report.scanId !== undefined) {
          if (
            !validId(report.scanId) ||
            !Number.isInteger(report.partIndex) ||
            !Number.isInteger(report.partCount) ||
            report.partCount < 1 ||
            report.partCount > MAX_PARTS ||
            report.partIndex < 1 ||
            report.partIndex > report.partCount
          ) {
            return json({
              error: "Invalid multipart metadata"
            }, 400);
          }
        }

        // Assign a unique report identifier.
        const id =
          Date.now().toString(36) +
          "-" +
          crypto.randomUUID();

        const stored = {
          receivedAt:
            new Date().toISOString(),
          report
        };

        // Preserve the original report in KV.
        await env.REPORTS.put(
          reportKey(id),
          JSON.stringify(stored),
          {
            expirationTtl: REPORT_TTL
          }
        );

        // Index this report as a scan part.
const indexed = await indexReport(
  env,
  id,
  stored
);

// Calculate SHA-256 of the original uploaded JSON body.
const hashBuffer = await crypto.subtle.digest(
  "SHA-256",
  new TextEncoder().encode(body)
);

const sha256 = Array.from(
  new Uint8Array(hashBuffer),
  byte => byte.toString(16).padStart(2, "0")
).join("");

// Return the acknowledgement expected by Lycoles.
return json({
  ok: true,
  id,
  ...indexed,
  sha256
}, 201);
      }

      // -------------------------------------
      // Administrative report migration
      // -------------------------------------

      if (
        request.method === "POST" &&
        url.pathname === "/admin/migrate"
      ) {
        if (
          request.headers.get("X-Read-Key") !==
          env.READ_KEY
        ) {
          return json({
            error: "Unauthorized"
          }, 401);
        }

        let options = {};

        try {
          options = await request.json();
        } catch {
          options = {};
        }

        if (
          !options ||
          typeof options !== "object" ||
          Array.isArray(options) ||
          (
            options.cursor !== undefined &&
            typeof options.cursor !== "string"
          )
        ) {
          return json({
            error: "Invalid migration options"
          }, 400);
        }

        return json(
          await migrateReports(
            env,
            options
          )
        );
      }

      // -------------------------------------
      // Read-only scan integrity audit
      // -------------------------------------

      if (
        request.method === "POST" &&
        url.pathname === "/admin/audit-scan"
      ) {
        if (
          request.headers.get("X-Read-Key") !==
          env.READ_KEY
        ) {
          return json({
            error: "Unauthorized"
          }, 401);
        }

        let options;

        try {
          options = await request.json();
        } catch {
          return json({
            error: "Invalid JSON"
          }, 400);
        }

        if (
          !options ||
          typeof options !== "object" ||
          Array.isArray(options) ||
          !validId(options.scanId) ||
          (
            options.cursor !== undefined &&
            typeof options.cursor !== "string"
          )
        ) {
          return json({
            error: "Invalid scanId or cursor"
          }, 400);
        }

        return json(
          await auditScan(
            env,
            options
          )
        );
      }

      // Part 10 continues here.

      // -------------------------------------
      // Public tokenized AI report download
      // -------------------------------------

      if (
        request.method === "GET" &&
        parts[0] === "public" &&
        parts[1] === "ai-report-download" &&
        parts.length >= 3
      ) {
        const token = parts[2];
        const ticket = await loadDownloadTicket(
          env,
          token
        );

        if (!ticket) {
          return json({
            error: "Not found"
          }, 404);
        }

        if (parts.length === 3) {
          const manifestUrl =
            url.origin +
            "/public/ai-report-download/" +
            token +
            "/manifest";

          return new Response(
            buildDownloadLauncherHtml(manifestUrl),
            {
              status: 200,
              headers: {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store"
              }
            }
          );
        }

        if (
          parts.length === 4 &&
          parts[3] === "manifest"
        ) {
          return json(ticket.manifest);
        }

        if (
          parts.length === 5 &&
          parts[3] === "chunk"
        ) {
          const chunkIndex = Number(parts[4]);
          const chunkPayload =
            await buildDownloadChunkPayload(
              env,
              ticket,
              chunkIndex
            );

          return json(
            chunkPayload.payload,
            chunkPayload.status
          );
        }
      }

      // -------------------------------------
      // Public privacy-filtered report routes
      // -------------------------------------

      if (
        request.method === "GET" &&
        parts[0] === "public" &&
        parts[1] === "reports"
      ) {

        // GET /public/reports
        // List report IDs with cursor pagination.
        if (parts.length === 2) {
          return json(
            await listReports(env, {
              cursor:
                url.searchParams.get("cursor") ||
                undefined,

              limit: Number(
                url.searchParams.get("limit") || 100
              )
            })
          );
        }

        // GET /public/reports/:id
        // Retrieve a privacy-filtered report.
        if (parts.length === 3) {
          const result = await getReport(
            env,
            parts[2]
          );

          return result
            ? json(result)
            : json({
                error: "Not found"
              }, 404);
        }
      }

      // -------------------------------------
      // Public privacy-filtered scan routes
      // -------------------------------------

      if (
        request.method === "GET" &&
        parts[0] === "public" &&
        parts[1] === "scans"
      ) {

        // GET /public/scans
        // List indexed Roblox inspection scans.
        if (parts.length === 2) {
          return json(
            await listScans(env, {
              cursor:
                url.searchParams.get("cursor") ||
                undefined,

              limit: Number(
                url.searchParams.get("limit") || 100
              )
            })
          );
        }

        // GET /public/scans/:scanId
        // Retrieve paginated scan data.
        if (parts.length === 3) {
          const result = await getScan(
            env,
            parts[2],
            {
              partStart: Number(
                url.searchParams.get("partStart") || 1
              ),

              partLimit: Number(
                url.searchParams.get("partLimit") || 2
              ),

              offset: Number(
                url.searchParams.get("offset") || 0
              ),

              limit: Number(
                url.searchParams.get("limit") || 100
              )
            }
          );

          return result
            ? json(result)
            : json({
                error: "Not found"
              }, 404);
        }
      }

      // -------------------------------------
      // Authenticated original report retrieval
      // -------------------------------------

      // Preserve the existing raw-report route:
      //
      // GET /reports/:readKey
      // GET /reports/:readKey/:reportId
      //
      // These endpoints expose original reports,
      // not privacy-filtered representations.

      if (
        request.method === "GET" &&
        parts[0] === "reports" &&
        parts[1] === env.READ_KEY
      ) {
        if (
          parts.length === 4 &&
          validId(parts[2])
        ) {
          const scanId = parts[2];
          const action = parts[3];

          const meta = await loadScanMeta(
            env,
            scanId
          );

          if (!meta) {
            return json({
              error: "Not found"
            }, 404);
          }

          const metadataDoc = scanMetadataDocument(meta);

          if (action === "metadata") {
            return json(metadataDoc);
          }

          if (action === "integrity") {
            const expectedParts = integer(
              meta?.expectedParts,
              0,
              0,
              MAX_PARTS
            );

            const windowRequested =
              url.searchParams.get("window") === "1" ||
              url.searchParams.has("partStart") ||
              url.searchParams.has("partLimit");

            if (windowRequested) {
              const window = parseIntegrityWindow(
                meta,
                url
              );

              return json(
                await inspectLegacyIntegrityWindow(
                  env,
                  scanId,
                  meta,
                  window
                )
              );
            }

            if (
              expectedParts >
              MAX_INTEGRITY_SINGLE_REQUEST_PARTS
            ) {
              const window = parseIntegrityWindow(
                meta,
                url
              );

              return json({
                error:
                  "Integrity request exceeds single-request read budget",
                integrityStatus: "window-required",
                mode: "window-required",
                partCount: expectedParts,
                recommendedPartLimit:
                  DEFAULT_INTEGRITY_WINDOW_PART_LIMIT,
                window,
                note:
                  "Use ?window=1 with partStart/partLimit to audit large scans without a single oversized invocation."
              }, 413);
            }

            const integrity =
              await inspectLegacyIntegrity(
                env,
                scanId,
                meta
              );

            return json(integrity);
          }

          if (action === "manifest") {
            const expectedParts = integer(
              meta?.expectedParts,
              0,
              0,
              MAX_PARTS
            );

            const integrity =
              expectedParts >
              MAX_INTEGRITY_SINGLE_REQUEST_PARTS
                ? {
                    scanId,
                    placeId: meta?.placeId ?? null,
                    partCount: expectedParts,
                    complete: null,
                    integrityStatus: "window-required",
                    mode: "window-required",
                    recommendedPartLimit:
                      DEFAULT_INTEGRITY_WINDOW_PART_LIMIT,
                    note:
                      "Use /integrity?window=1 with partStart/partLimit for large scans."
                  }
                : await inspectLegacyIntegrity(
                    env,
                    scanId,
                    meta
                  );

            return json({
              metadata: metadataDoc.metadata,
              integrity
            });
          }

          if (action === "download") {
            const launcherMode =
              url.searchParams.get("launcher") === "1";

            const expectedParts = integer(
              meta?.expectedParts,
              0,
              0,
              MAX_PARTS
            );

            if (
              launcherMode ||
              expectedParts >
                MAX_DIRECT_DOWNLOAD_PARTS
            ) {
              const launcher =
                await createDownloadLauncher(
                  env,
                  scanId,
                  meta,
                  url.origin
                );

              return json(
                launcher.payload,
                launcher.status
              );
            }

            const built =
              await buildDownloadArtifact(
                env,
                scanId,
                meta
              );

            if (built.status === 413) {
              const launcher =
                await createDownloadLauncher(
                  env,
                  scanId,
                  meta,
                  url.origin
                );

              if (launcher.status === 200) {
                return json(
                  launcher.payload,
                  200
                );
              }
            }

            if (built.status !== 200) {
              return json(
                built.payload,
                built.status
              );
            }

            return new Response(
              JSON.stringify(built.payload),
              {
                status: 200,
                headers: {
                  "Content-Type": "application/json; charset=utf-8",
                  "Cache-Control": "no-store",
                  "Content-Disposition":
                    "attachment; filename=\"Lycoles_AI_Report_" +
                    scanId +
                    ".json\""
                }
              }
            );
          }

          const match =
            action.match(/^part-(\d+)$/);

          if (match) {
            const partIndex = Number(match[1]);

            const part = await loadPart(
              env,
              scanId,
              partIndex
            );

            if (!part) {
              return json({
                error: "Not found"
              }, 404);
            }

            return new Response(
              JSON.stringify(
                part.report || {}
              ),
              {
                status: 200,
                headers: {
                  "Content-Type": "application/json; charset=utf-8",
                  "Cache-Control": "no-store",
                  "X-Lycoles-Report-Id":
                    part.reportId || ""
                }
              }
            );
          }
        }

        // Retrieve one original report.
        if (parts.length === 3) {
          if (!validId(parts[2])) {
            return json({
              error: "Invalid report ID"
            }, 400);
          }

          const stored = await env.REPORTS.get(
            reportKey(parts[2])
          );

          return stored
            ? new Response(stored, {
                headers: {
                  "Content-Type": "application/json",
                  "Cache-Control": "no-store"
                }
              })
            : json({
                error: "Not found"
              }, 404);
        }

        // List original report identifiers.
        if (parts.length === 2) {
          return json(
            await listReports(env, {
              cursor:
                url.searchParams.get("cursor") ||
                undefined,

              limit: Number(
                url.searchParams.get("limit") || 100
              )
            })
          );
        }
      }

      // -------------------------------------
      // Unknown endpoint
      // -------------------------------------

      return json({
        error: "Not found"
      }, 404);

    } catch (error) {
      console.error("Worker operation failed:", error);

      return json({
        error: "Internal error",
        message: "Operation could not be completed"
      }, 500);
    }
  }
};