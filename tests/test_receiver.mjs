import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(
  new URL('../receiver/cloudflare-worker.js', import.meta.url),
  'utf8'
).replace('export default {', 'globalThis.receiver = {');

const context = {
  Response,
  Request,
  URL,
  TextEncoder,
  TextDecoder,
  Date,
  Promise,
  Set,
  Map,
  Array,
  JSON,
  Number,
  String,
  RegExp,
  Object,
  Math,
  crypto,
  console
};

vm.runInNewContext(source, context);

const store = new Map();

function decodeCursor(cursor) {
  if (!cursor) return 0;
  try {
    const raw = Buffer.from(cursor, 'base64').toString('utf8');
    const parsed = Number(raw);
    return Number.isInteger(parsed) && parsed >= 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

function encodeCursor(index) {
  return Buffer.from(String(index), 'utf8').toString('base64');
}

const ioCounters = {
  gets: 0,
  puts: 0,
  lists: 0
};

const ioLimits = {
  maxGetsPerRequest: null,
  maxPutBytes: null
};

let currentRequestGetCount = 0;
let lastPutBytes = 0;

function resetIoCounters() {
  ioCounters.gets = 0;
  ioCounters.puts = 0;
  ioCounters.lists = 0;
  currentRequestGetCount = 0;
  lastPutBytes = 0;
}

function setIoLimits(limits = {}) {
  ioLimits.maxGetsPerRequest = Number.isInteger(limits.maxGetsPerRequest)
    ? limits.maxGetsPerRequest
    : null;

  ioLimits.maxPutBytes = Number.isInteger(limits.maxPutBytes)
    ? limits.maxPutBytes
    : null;
}

function snapshotIoCounters() {
  return {
    gets: ioCounters.gets,
    puts: ioCounters.puts,
    lists: ioCounters.lists
  };
}

function ioDelta(before) {
  return {
    gets: ioCounters.gets - before.gets,
    puts: ioCounters.puts - before.puts,
    lists: ioCounters.lists - before.lists
  };
}

const env = {
  INGEST_KEY: 'test-ingest-secret',
  READ_KEY: 'test-read-secret',
  REPORTS: {
    async get(key, format) {
      if (
        Number.isInteger(ioLimits.maxGetsPerRequest) &&
        currentRequestGetCount >= ioLimits.maxGetsPerRequest
      ) {
        throw new Error('simulated-subrequest-limit');
      }

      currentRequestGetCount++;
      ioCounters.gets++;

      const value = store.get(key);
      if (value == null) return null;
      if (format === 'json') return JSON.parse(value);
      return value;
    },

    async put(key, value) {
      const bytes = new TextEncoder().encode(String(value)).byteLength;
      lastPutBytes = bytes;

      if (
        Number.isInteger(ioLimits.maxPutBytes) &&
        bytes > ioLimits.maxPutBytes
      ) {
        throw new Error('simulated-kv-value-too-large');
      }

      ioCounters.puts++;
      store.set(key, value);
    },

    async list(options = {}) {
      ioCounters.lists++;

      const prefix = options.prefix || '';
      const limit = Number.isInteger(options.limit) && options.limit > 0
        ? options.limit
        : 1000;
      const start = decodeCursor(options.cursor);

      const names = [...store.keys()]
        .filter(name => name.startsWith(prefix))
        .sort((a, b) => a.localeCompare(b));

      const page = names.slice(start, start + limit);
      const next = start + page.length;
      const list_complete = next >= names.length;

      return {
        keys: page.map(name => ({ name })),
        list_complete,
        cursor: list_complete ? undefined : encodeCursor(next)
      };
    }
  }
};

async function call(path, options = {}) {
  currentRequestGetCount = 0;

  const target = /^https?:\/\//.test(path)
    ? path
    : `https://example.test${path}`;

  const req = new Request(target, {
    method: options.method || 'GET',
    headers: options.headers || {},
    body: options.body
  });

  const response = await context.receiver.fetch(req, env);
  const text = await response.text();

  let payload = null;
  try {
    payload = JSON.parse(text);
  } catch {
    payload = null;
  }

  return {
    status: response.status,
    headers: response.headers,
    text,
    payload
  };
}

async function callWithIo(path, options = {}) {
  const before = snapshotIoCounters();
  const response = await call(path, options);

  return {
    response,
    io: ioDelta(before),
    requestGets: currentRequestGetCount,
    lastPutBytes
  };
}

async function ingest(part) {
  return call('/ingest/test-ingest-secret', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(part)
  });
}

function seedScan({ scanId, partCount, payloadSize, placeId = 286090429 }) {
  const receivedAt = new Date().toISOString();
  const payload = 'X'.repeat(payloadSize);

  const meta = {
    scanId,
    gameName: 'Seeded Scan',
    placeId,
    gameId: 123456789,
    placeVersion: 77,
    version: '30.6.seeded',
    inspectedAt: receivedAt,
    receivedAt,
    expectedParts: partCount,
    indexedParts: null
  };

  store.set(`scanmeta:${scanId}`, JSON.stringify(meta));

  for (let index = 1; index <= partCount; index++) {
    const report = {
      version: '30.6.seeded',
      gameName: 'Seeded Scan',
      placeId,
      gameId: 123456789,
      placeVersion: 77,
      inspectedAt: receivedAt,
      scanId,
      partIndex: index,
      partCount,
      scanStats: index === 1 ? { recorded: partCount, complete: true, profile: 'full' } : undefined,
      objects: [{
        path: `Workspace.Seeded.Part${index}`,
        class: 'Part',
        scanOrdinal: index,
        payload
      }]
    };

    const reportId = `${scanId.toLowerCase()}-${String(index).padStart(4, '0')}`;

    store.set(
      `report:${reportId}`,
      JSON.stringify({ receivedAt, report })
    );

    store.set(
      `scanpart:${scanId}:${index}`,
      JSON.stringify({
        reportId,
        scanId,
        partIndex: index,
        partCount,
        receivedAt
      })
    );
  }
}

// 1) MCP contract preserved.
const mcpDescriptor = await call('/mcp');
assert.equal(mcpDescriptor.status, 200);
assert.equal(mcpDescriptor.payload.version, '2.16.0');
assert.equal(mcpDescriptor.payload.toolCount, 14);
assert.deepEqual(mcpDescriptor.payload.tools, [
  'get_game_mechanics',
  'get_configuration_summary',
  'get_remote_summary',
  'get_system_analysis',
  'get_scan_diagnostics',
  'get_inspector_capabilities',
  'get_gameplay_summary',
  'search_full_scan',
  'list_reports',
  'get_report',
  'list_scans',
  'find_objects',
  'get_scan_parts',
  'get_scan'
]);

const toolsList = await call('/mcp', {
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ jsonrpc: '2.0', id: 'tools-list', method: 'tools/list', params: {} })
});
assert.equal(toolsList.status, 200);
assert.equal(toolsList.payload.result.tools.length, 14);

// 2) Existing ingestion + report/scans endpoints preserved.
const scanId = 'TESTSCAN123';
const base = {
  scanId,
  placeId: 3623096087,
  gameId: 12001,
  placeVersion: 14,
  gameName: 'Compatibility Test',
  partCount: 2
};

const part1 = {
  ...base,
  partIndex: 1,
  scanStats: { recorded: 3, complete: true, profile: 'full' },
  featureEvidence: { movement: { status: 'observed', confidence: 'observed-client-state-change' } },
  featureReadiness: { movement: { discovered: true, observed: true, observedStateChange: true } },
  objects: [
    { path: 'ReplicatedStorage.Config.Root', class: 'StringValue', scanOrdinal: 1 }
  ]
};

const part2 = {
  ...base,
  partIndex: 2,
  objects: [
    { path: 'Workspace.TestPart', class: 'Part', scanOrdinal: 2 },
    { path: 'Players.LocalPlayer.PlayerScripts.Secret', class: 'ModuleScript', scanOrdinal: 3 }
  ]
};

const ack1 = await ingest(part1);
assert.equal(ack1.status, 201);
assert.equal(ack1.payload.ok, true);
assert.equal(ack1.payload.scanId, scanId);
assert.equal(ack1.payload.partIndex, 1);
assert.match(ack1.payload.sha256, /^[a-f0-9]{64}$/);

const ack2 = await ingest(part2);
assert.equal(ack2.status, 201);
assert.equal(ack2.payload.ok, true);
assert.equal(ack2.payload.scanId, scanId);
assert.equal(ack2.payload.partIndex, 2);

const reportList = await call('/reports/test-read-secret?limit=20');
assert.equal(reportList.status, 200);
assert.equal(reportList.payload.reports.length, 2);
assert.equal(reportList.payload.hasMore, false);
assert(reportList.payload.reports.includes(ack1.payload.id));
assert(reportList.payload.reports.includes(ack2.payload.id));

const rawReport = await call(`/reports/test-read-secret/${ack2.payload.id}`);
assert.equal(rawReport.status, 200);
assert.equal(rawReport.payload.report.scanId, scanId);
assert.equal(rawReport.payload.report.objects.length, 2);

const publicReport = await call(`/public/reports/${ack2.payload.id}`);
assert.equal(publicReport.status, 200);
assert.equal(publicReport.payload.report.objects.length, 1);
assert.equal(publicReport.payload.report.objects[0].path, 'Workspace.TestPart');

const publicScans = await call('/public/scans?limit=5');
assert.equal(publicScans.status, 200);
assert.equal(publicScans.payload.scans[0].scanId, scanId);

const publicScan = await call(`/public/scans/${scanId}?partStart=1&partLimit=2&limit=10`);
assert.equal(publicScan.status, 200);
assert.equal(publicScan.payload.scanId, scanId);
assert.equal(publicScan.payload.expectedParts, 2);

// 3) New additive scan endpoints under authenticated reports route.
const metadata = await call(`/reports/test-read-secret/${scanId}/metadata`);
assert.equal(metadata.status, 200);
assert.equal(metadata.payload.metadata.scanId, scanId);
assert.equal(metadata.payload.metadata.placeId, base.placeId);
assert.equal(metadata.payload.metadata.partCount, 2);

const integrity = await call(`/reports/test-read-secret/${scanId}/integrity`);
assert.equal(integrity.status, 200);
assert.equal(integrity.payload.complete, true);
assert.equal(integrity.payload.integrityStatus, 'verified');
assert.equal(integrity.payload.partCount, 2);
assert.equal(integrity.payload.receivedParts, 2);
assert.equal(integrity.payload.indexedObjects, 3);
assert.equal(integrity.payload.expectedObjects, 3);
assert.deepEqual(integrity.payload.missingParts, []);
assert.deepEqual(integrity.payload.identityErrors, []);

const manifest = await call(`/reports/test-read-secret/${scanId}/manifest`);
assert.equal(manifest.status, 200);
assert.equal(manifest.payload.metadata.scanId, scanId);
assert.equal(manifest.payload.integrity.complete, true);

const partRoute = await call(`/reports/test-read-secret/${scanId}/part-2`);
assert.equal(partRoute.status, 200);
assert.equal(partRoute.payload.partIndex, 2);
assert.equal(partRoute.payload.objects.length, 2);
assert.equal(partRoute.headers.get('x-lycoles-report-id'), ack2.payload.id);

const download = await call(`/reports/test-read-secret/${scanId}/download`);
assert.equal(download.status, 200);
assert.equal(download.payload.schemaVersion, '30.6.ai-report-browser-download.1');
assert.match(download.headers.get('content-disposition'), /Lycoles_AI_Report_TESTSCAN123\.json/);

const requiredFiles = [
  'AI_Instructions.md',
  'GameOverview.md',
  'GameplaySystems.json',
  'ObjectInventory.json',
  'RuntimeObservations.json',
  'CapabilityAssessment.json',
  'InspectionLimitations.md',
  'ReportManifest.json',
  'RawEvidence/manifest.json',
  'RawEvidence/part-0001.json',
  'RawEvidence/part-0002.json'
];

for (const filePath of requiredFiles) {
  assert.equal(typeof download.payload.files[filePath], 'string', `missing ${filePath}`);
  assert(download.payload.files[filePath].length > 0, `empty ${filePath}`);
}

assert.equal(
  JSON.parse(download.payload.files['RawEvidence/part-0001.json']).partIndex,
  1
);
assert.equal(
  JSON.parse(download.payload.files['RawEvidence/part-0002.json']).partIndex,
  2
);

// 4) Tokenized launcher route should avoid exposing persistent read key.
const launcherSmall = await call(`/reports/test-read-secret/${scanId}/download?launcher=1`);
assert.equal(launcherSmall.status, 200);
assert.equal(launcherSmall.payload.schemaVersion, '30.6.ai-report-browser-download-launcher.1');
assert.equal(launcherSmall.payload.scanId, scanId);
assert(!launcherSmall.payload.launcherUrl.includes('test-read-secret'));
assert(!launcherSmall.payload.manifestUrl.includes('test-read-secret'));

const launcherSmallManifest = await call(launcherSmall.payload.manifestUrl);

const launcherHtml = await call(launcherSmall.payload.launcherUrl);
assert.equal(launcherHtml.status, 200);
assert.equal(launcherHtml.payload, null);
assert.equal(launcherHtml.text.includes('Preparing complete AI report download'), true);
assert.equal(launcherHtml.text.includes('test-read-secret'), false);

assert.equal(launcherSmallManifest.status, 200);
assert.equal(
  launcherSmallManifest.payload.schemaVersion,
  '30.6.ai-report-browser-download-launcher-manifest.1'
);
assert.equal(launcherSmallManifest.payload.partCount, 2);
assert.equal(launcherSmallManifest.payload.chunks.length, 1);

const launcherSmallChunk = await call(launcherSmallManifest.payload.chunks[0].url);
assert.equal(launcherSmallChunk.status, 200);
assert.equal(
  launcherSmallChunk.payload.schemaVersion,
  '30.6.ai-report-browser-download-chunk.1'
);
assert.equal(
  Object.keys(launcherSmallChunk.payload.files).length,
  2
);


const invalidLauncherToken = await call('/public/ai-report-download/not-a-valid-token/manifest');
assert.equal(invalidLauncherToken.status, 404);

// 5) Realistically sized multipart success (~13MB artifact).
seedScan({
  scanId: 'LARGE-SUCCESS-SCAN',
  partCount: 120,
  payloadSize: 55000
});

const largeSuccess = await call('/reports/test-read-secret/LARGE-SUCCESS-SCAN/download');
assert.equal(largeSuccess.status, 200);
assert.equal(largeSuccess.payload.integrity.complete, true);
assert.equal(largeSuccess.payload.manifest.inspection.expectedParts, 120);
assert.equal(
  Object.keys(largeSuccess.payload.files).filter(path => path.startsWith('RawEvidence/part-')).length,
  120
);

// 6) Over-limit payload should still provide complete-export launcher fallback.
seedScan({
  scanId: 'LARGE-OVERLIMIT-SCAN',
  partCount: 260,
  payloadSize: 132000
});

const largeOverLimit = await call('/reports/test-read-secret/LARGE-OVERLIMIT-SCAN/download');
assert.equal(largeOverLimit.status, 200);
assert.equal(
  largeOverLimit.payload.schemaVersion,
  '30.6.ai-report-browser-download-launcher.1'
);
assert(!largeOverLimit.payload.launcherUrl.includes('test-read-secret'));

const largeOverLimitManifest = await call(largeOverLimit.payload.manifestUrl);
assert.equal(largeOverLimitManifest.status, 200);
assert.equal(largeOverLimitManifest.payload.partCount, 260);
assert(largeOverLimitManifest.payload.chunkCount > 1);
assert.equal(
  largeOverLimitManifest.payload.requiredFiles.includes('ReportManifest.json'),
  true
);

const firstLargeChunk = await call(largeOverLimitManifest.payload.chunks[0].url);
assert.equal(firstLargeChunk.status, 200);
assert.equal(firstLargeChunk.payload.partStart, 1);
assert.equal(
  Object.keys(firstLargeChunk.payload.files).length,
  25
);

// 7) Realistic-scale scan should avoid single oversized integrity/download invocation.
seedScan({
  scanId: 'REALISTIC-SCALE-SCAN',
  partCount: 1200,
  payloadSize: 240
});

setIoLimits({
  maxGetsPerRequest: 1000,
  maxPutBytes: 131072
});

resetIoCounters();

const realisticIntegrity = await callWithIo('/reports/test-read-secret/REALISTIC-SCALE-SCAN/integrity');
assert.equal(realisticIntegrity.response.status, 413);
assert.equal(realisticIntegrity.response.payload.integrityStatus, 'window-required');
assert.equal(realisticIntegrity.io.gets, 1);

const realisticIntegrityWindow1 = await callWithIo(
  '/reports/test-read-secret/REALISTIC-SCALE-SCAN/integrity?window=1&partStart=1&partLimit=200'
);
assert.equal(realisticIntegrityWindow1.response.status, 200);
assert.equal(realisticIntegrityWindow1.response.payload.mode, 'windowed');
assert.equal(realisticIntegrityWindow1.response.payload.partStart, 1);
assert.equal(realisticIntegrityWindow1.response.payload.partEnd, 200);
assert.equal(realisticIntegrityWindow1.response.payload.hasMore, true);
assert.equal(realisticIntegrityWindow1.response.payload.integrityStatus, 'verified-window');
assert.equal(realisticIntegrityWindow1.io.gets, 401);

const realisticIntegrityWindow2 = await callWithIo(
  '/reports/test-read-secret/REALISTIC-SCALE-SCAN/integrity?window=1&partStart=801&partLimit=400'
);
assert.equal(realisticIntegrityWindow2.response.status, 200);
assert.equal(realisticIntegrityWindow2.response.payload.mode, 'windowed');
assert.equal(realisticIntegrityWindow2.response.payload.partStart, 801);
assert.equal(realisticIntegrityWindow2.response.payload.partEnd, 1200);
assert.equal(realisticIntegrityWindow2.response.payload.hasMore, false);
assert.equal(realisticIntegrityWindow2.io.gets, 803);

const realisticDownload = await callWithIo('/reports/test-read-secret/REALISTIC-SCALE-SCAN/download');
assert.equal(realisticDownload.response.status, 200);
assert.equal(
  realisticDownload.response.payload.schemaVersion,
  '30.6.ai-report-browser-download-launcher.1'
);
assert.equal(realisticDownload.io.gets, 3);
assert.equal(realisticDownload.io.puts, 1);
assert(realisticDownload.lastPutBytes > 0);
assert(realisticDownload.lastPutBytes <= 131072);

const realisticManifest = await callWithIo(realisticDownload.response.payload.manifestUrl);
assert.equal(realisticManifest.response.status, 200);
assert.equal(realisticManifest.response.payload.partCount, 1200);
assert.equal(realisticManifest.response.payload.chunkCount, 48);
assert.equal(realisticManifest.io.gets, 1);

let totalChunkGets = 0;
for (const chunk of realisticManifest.response.payload.chunks) {
  const chunkResult = await callWithIo(chunk.url);
  assert.equal(chunkResult.response.status, 200);
  assert(chunkResult.requestGets <= 51);
  totalChunkGets += chunkResult.io.gets;
}
assert.equal(totalChunkGets, 2448);

// 8) Launcher ticket write-quota failures should return actionable 429 details.
const originalPut = env.REPORTS.put;
env.REPORTS.put = async () => {
  throw new Error('KV put() limit exceeded for the day.');
};

const quotaBlockedDownload = await call('/reports/test-read-secret/REALISTIC-SCALE-SCAN/download?launcher=1');
assert.equal(quotaBlockedDownload.status, 429);
assert.equal(quotaBlockedDownload.payload.error, 'Receiver write quota exceeded');
assert.equal(quotaBlockedDownload.payload.code, 'kv-write-quota-exceeded');
assert.match(quotaBlockedDownload.payload.recommendation, /quota reset|local export/i);

env.REPORTS.put = originalPut;

// 9) Ingest write amplification should remain bounded and formulaic.
const measuredScanId = 'FORMULA-INGEST-SCAN';
const measuredPartCount = 8;

setIoLimits({});
resetIoCounters();

for (let index = 1; index <= measuredPartCount; index++) {
  const ack = await ingest({
    scanId: measuredScanId,
    placeId: 286090429,
    gameId: 998877,
    placeVersion: 1,
    gameName: 'Formula Scan',
    partCount: measuredPartCount,
    partIndex: index,
    scanStats: index === 1
      ? { recorded: measuredPartCount, complete: true, profile: 'full' }
      : undefined,
    objects: [{
      path: `Workspace.Formula.Part${index}`,
      class: 'Part',
      scanOrdinal: index
    }]
  });

  assert.equal(ack.status, 201);
}

const ingestIo = snapshotIoCounters();
assert.equal(ingestIo.puts, (measuredPartCount * 2) + 1);

console.log('PASS receiver v2.16 compatibility, launcher fallback, scale limits, and KV IO regressions');
