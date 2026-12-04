// Lycoles Universal Inspector receiver v12.0.0 — multipart ingest, integrity and payload digests.
// Cloudflare KV binding: REPORTS; secrets: INGEST_KEY, READ_KEY.
// Deploy this Worker separately; a GitHub commit does not deploy Cloudflare.
const TTL = 60 * 60 * 24 * 30;
const respond = (value, status=200) => new Response(JSON.stringify(value), {
  status, headers: {"content-type":"application/json","cache-control":"no-store"}
});
const sha256 = async value => Array.from(new Uint8Array(await crypto.subtle.digest(
  "SHA-256",typeof value==="string"?new TextEncoder().encode(value):value)))
  .map(byte=>byte.toString(16).padStart(2,"0")).join("");

const validId = s => typeof s==="string" && /^[a-zA-Z0-9_-]{8,100}$/.test(s);
async function inspect(env, scanId, partCount) {
  const rows = await Promise.all(Array.from({length:partCount},(_,i)=>
    env.REPORTS.get("scan:"+scanId+":part:"+(i+1),"json")));
  const missing = [], seen = new Set(), duplicates = [];
  let totalObjects=0, uniqueObjects=0, metadata=null, interactionEvents=0, identityErrors=[];
  rows.forEach((part,i)=>{
    if(!part) {missing.push(i+1);return;}
    if(part.scanId!==scanId || part.partIndex!==i+1 || part.partCount!==partCount)
      identityErrors.push(i+1);
    if(!metadata && part.scanStats) metadata=part;
    if(Array.isArray(part.interactionHistoryChunk)) interactionEvents+=part.interactionHistoryChunk.length;
    for(const obj of part.objects||[]) {
      totalObjects++;
      const key=String(obj.path||"")+"#"+String(obj.scanOrdinal||"");
      if(seen.has(key)) {if(duplicates.length<25) duplicates.push(key);}
      else {seen.add(key);uniqueObjects++;}
    }
  });
  const expected=metadata?.scanStats?.recorded ?? metadata?.scanStats?.recordedObjects ?? null;
  const complete=missing.length===0 && identityErrors.length===0
    && !!metadata && metadata.scanStats.complete===true
    && expected!==null && expected===totalObjects
    && uniqueObjects===totalObjects;
  return {scanId,placeId:metadata?.placeId ?? rows.find(part=>part)?.placeId ?? null,
    partCount,receivedParts:partCount-missing.length,missingParts:missing,
    indexedObjects:totalObjects,uniqueObjectKeys:uniqueObjects,duplicateObjectKeys:totalObjects-uniqueObjects,
    identityErrors,
    duplicateExamples:duplicates,expectedObjects:expected,interactionHistoryEvents:interactionEvents,
    complete,integrityStatus:!complete?"incomplete":duplicates.length?"duplicates-detected":"verified",
    note:"Object uniqueness uses path plus scanOrdinal; client-visible evidence is not server proof."};
}

const padPart = index => String(index).padStart(4, "0");
const bytes = text => (typeof text === "string"
  ? new TextEncoder().encode(text).byteLength
  : 0);
const knownLimitationsFor = part => {
  const values = [];
  if(Array.isArray(part?.diagnostics?.knownLimitations))
    values.push(...part.diagnostics.knownLimitations.filter(x=>typeof x==="string"&&x));
  if(Array.isArray(part?.automationDiagnostics?.limitations))
    values.push(...part.automationDiagnostics.limitations.filter(x=>typeof x==="string"&&x));
  if(!values.length) values.push("Receiver reconstruction used multipart evidence only.");
  return Array.from(new Set(values));
};

async function buildDownloadArtifact(env, scanId, metadata) {
  const partCount = Number(metadata?.partCount);
  if(!Number.isInteger(partCount) || partCount < 1 || partCount > 2000)
    return {status:400, payload:{error:"Invalid part count"}};

  const [integrity, partBodies] = await Promise.all([
    inspect(env, scanId, partCount),
    Promise.all(Array.from({length:partCount}, (_, i) =>
      env.REPORTS.get("scan:" + scanId + ":part:" + (i + 1))))
  ]);

  const missingParts = [];
  const parsedParts = [];
  for(let i = 0; i < partBodies.length; i++) {
    const body = partBodies[i];
    if(typeof body !== "string" || !body) {
      missingParts.push(i + 1);
      continue;
    }
    try { parsedParts.push(JSON.parse(body)); }
    catch {
      return {status:500, payload:{error:"Stored part JSON is unreadable", partIndex:i + 1}};
    }
  }

  if(missingParts.length)
    return {status:409, payload:{error:"Scan parts missing", missingParts}};
  if(!integrity?.complete)
    return {status:409, payload:{error:"Receiver integrity incomplete", integrity}};

  const first = parsedParts[0] || {};
  const objects = [];
  let interactionHistoryChunks = 0;
  let interactionDiagnosticsChunks = 0;
  const featureEvidence = {};
  const featureReadiness = {};

  for(const part of parsedParts) {
    if(Array.isArray(part.objects)) objects.push(...part.objects);
    if(Array.isArray(part.interactionHistoryChunk)) interactionHistoryChunks += 1;
    if(Array.isArray(part.interactionDiagnosticsChunk)) interactionDiagnosticsChunks += 1;
    if(part && typeof part.featureEvidence === "object" && !Array.isArray(part.featureEvidence))
      Object.assign(featureEvidence, part.featureEvidence);
    if(part && typeof part.featureReadiness === "object" && !Array.isArray(part.featureReadiness))
      Object.assign(featureReadiness, part.featureReadiness);
  }

  const systems = Object.keys(featureEvidence).sort().map(systemId => ({
    systemId,
    status: featureEvidence[systemId]?.status || "candidate-needs-verification",
    confidenceClass: featureEvidence[systemId]?.confidence || "candidate-inferred-from-static-evidence",
    readinessRecord: (featureReadiness && typeof featureReadiness[systemId] === "object")
      ? featureReadiness[systemId]
      : {},
    note: "Receiver reconstruction from uploaded evidence; server-authority remains unverified",
  }));

  const knownLimitations = knownLimitationsFor(first);
  const instructions = [
    "# Lycoles AI Report Instructions",
    "",
    "This receiver-generated package was reconstructed from uploaded multipart evidence.",
    "Do not assume server authority or hidden remotes beyond explicit evidence.",
    "",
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
    "",
  ].join("\n");
  const limitations = [
    "# Inspection Limitations",
    "",
    ...knownLimitations.map(item => "- " + item),
    "- Receiver integrity verifies stored multipart consistency only.",
    "- Gameplay implementation validity still requires live Roblox verification.",
  ].join("\n");

  const runtimeObservations = {
    schemaVersion: "30.6.ai-report.runtime-observations.1",
    generatedAt: new Date().toISOString(),
    interactionHistoryChunks,
    interactionDiagnosticsChunks,
    note: "Full chunk payloads remain in RawEvidence/part-*.json",
  };
  const objectInventory = {
    schemaVersion: "30.6.ai-report.object-inventory.1",
    generatedAt: new Date().toISOString(),
    objectCount: objects.length,
    objects,
  };
  const gameplaySystems = {
    schemaVersion: "30.6.ai-report.gameplay-systems.1",
    generatedAt: new Date().toISOString(),
    systems,
    featureEvidence,
    featureReadiness,
  };
  const capabilityAssessment = {
    schemaVersion: "30.6.ai-report.capability-assessment.1",
    generatedAt: new Date().toISOString(),
    readinessSummary: {
      discovered: systems.filter(x => x.readinessRecord?.discovered === true).length,
      observed: systems.filter(x => x.readinessRecord?.observed === true).length,
      observedStateChange: systems.filter(x => x.readinessRecord?.observedStateChange === true).length,
      tested: systems.filter(x => x.readinessRecord?.tested === true).length,
      implemented: systems.filter(x => x.readinessRecord?.implemented === true).length,
    },
    note: "Capabilities are evidence-backed client observations only",
  };

  const files = {
    "AI_Instructions.md": instructions,
    "GameOverview.md": overview,
    "GameplaySystems.json": JSON.stringify(gameplaySystems),
    "ObjectInventory.json": JSON.stringify(objectInventory),
    "RuntimeObservations.json": JSON.stringify(runtimeObservations),
    "CapabilityAssessment.json": JSON.stringify(capabilityAssessment),
    "InspectionLimitations.md": limitations,
    "RawEvidence/manifest.json": JSON.stringify({metadata, integrity}),
  };
  for(let i = 1; i <= partCount; i++)
    files["RawEvidence/part-" + padPart(i) + ".json"] = partBodies[i - 1];

  const fileEntries = Object.keys(files).sort().map(path => ({path, bytes: bytes(files[path])}));
  const totalBytes = fileEntries.reduce((sum, item) => sum + item.bytes, 0);
  const reportManifest = {
    schemaVersion: "30.6.ai-report-package.1",
    generatedAt: new Date().toISOString(),
    inspectorVersion: first.version || "receiver-reconstruction",
    game: {
      gameName: first.gameName || null,
      placeId: metadata.placeId ?? first.placeId ?? null,
      scanId,
      inspectedAt: first.inspectedAt || null,
    },
    inspection: {
      expectedParts: partCount,
      objectCount: objects.length,
      interactionHistoryChunks,
      interactionDiagnosticsChunks,
      scanComplete: integrity.complete === true,
      scanProfile: first.scanStats?.profile || null,
    },
    provenance: {
      sourceMode: "receiver-multipart-download",
      sourcePartCount: partCount,
    },
    files: fileEntries,
    totalBytes,
    summaryOmissions: [
      "Reconstructed from receiver multipart evidence",
      "Server-authority outcomes remain unverified",
    ],
  };
  files["ReportManifest.json"] = JSON.stringify(reportManifest);

  return {
    status: 200,
    payload: {
      schemaVersion: "30.6.ai-report-browser-download.1",
      generatedAt: new Date().toISOString(),
      scanId,
      placeId: metadata.placeId ?? first.placeId ?? null,
      manifest: reportManifest,
      files,
      integrity,
    },
  };
}

export default {
 async fetch(request,env) {
  const url=new URL(request.url), p=url.pathname.split("/").filter(Boolean);
  if(!env.REPORTS||!env.INGEST_KEY||!env.READ_KEY) return respond({error:"Receiver not configured"},503);
  if(request.method==="POST"&&p[0]==="ingest"&&p.length===2) {
   if(p[1]!==env.INGEST_KEY) return respond({error:"Unauthorized"},401);
   const bodyBytes=await request.arrayBuffer();
   if(bodyBytes.byteLength>150000) return respond({error:"Too large"},413);
   let body;try{body=new TextDecoder("utf-8",{fatal:true}).decode(bodyBytes)}
   catch{return respond({error:"Invalid UTF-8"},400)}
   let part;try{part=JSON.parse(body)}catch{return respond({error:"Invalid JSON"},400)}
   if(!part||!Number.isInteger(part.placeId)||!Array.isArray(part.objects)) return respond({error:"Invalid report"},400);
   if(!validId(part.scanId)||!Number.isInteger(part.partIndex)||!Number.isInteger(part.partCount)
      ||part.partCount<1||part.partCount>2000||part.partIndex<1||part.partIndex>part.partCount)
      return respond({error:"Invalid multipart identity"},400);
   const bodySha256=await sha256(bodyBytes);
   const id=part.scanId+":"+part.partIndex;
   const key="scan:"+part.scanId+":part:"+part.partIndex;
   const metaKey="scan:"+part.scanId+":meta";
   const previousMeta=await env.REPORTS.get(metaKey,"json");
   if(previousMeta && (previousMeta.placeId!==part.placeId || previousMeta.partCount!==part.partCount))
      return respond({error:"Conflicting scan metadata"},409);
   const meta={scanId:part.scanId,placeId:part.placeId,version:part.version,
     gameName:part.gameName,partCount:part.partCount,receivedAt:new Date().toISOString()};
   const previousBody=await env.REPORTS.get(key);
   const previous=previousBody?JSON.parse(previousBody):null;
   if(previous && (previous.placeId!==part.placeId || previous.partCount!==part.partCount))
      return respond({error:"Conflicting part identity"},409);
   if(previous) {
     if(JSON.stringify(previous)!==JSON.stringify(part))
       return respond({error:"Conflicting duplicate part"},409);
     let storedSha256=await env.REPORTS.get(key+":sha256");
     if(!storedSha256) {
       storedSha256=await sha256(previousBody);
       await env.REPORTS.put(key+":sha256",storedSha256,{expirationTtl:TTL});
     }
     if(!previousMeta) await env.REPORTS.put(metaKey,JSON.stringify(meta),{expirationTtl:TTL});
     return respond({ok:true,id,scanId:part.scanId,partIndex:part.partIndex,
       partCount:part.partCount,receivedObjects:part.objects.length,
       sha256:storedSha256,duplicate:true},200);
   }
   await env.REPORTS.put(key,body,{expirationTtl:TTL});
   await env.REPORTS.put(key+":sha256",bodySha256,{expirationTtl:TTL});
   await env.REPORTS.put(metaKey,JSON.stringify(meta),{expirationTtl:TTL});
   return respond({ok:true,id,scanId:part.scanId,partIndex:part.partIndex,
     partCount:part.partCount,receivedObjects:part.objects.length,
     sha256:bodySha256},201);
  }
  if(request.method==="GET"&&p[0]==="reports"&&p[1]===env.READ_KEY) {
   if(p.length===4 && p[3]==="metadata") {
    const meta=await env.REPORTS.get("scan:"+p[2]+":meta","json");
    return meta?respond({metadata:meta}):respond({error:"Scan not found"},404);
   }
   if(p.length===4 && p[3]==="integrity") {
    const meta=await env.REPORTS.get("scan:"+p[2]+":meta","json");
    if(!meta)return respond({error:"Scan not found"},404);
    return respond(await inspect(env,p[2],meta.partCount));
   }
   if(p.length===4 && p[3]==="manifest") {
    const meta=await env.REPORTS.get("scan:"+p[2]+":meta","json");
    if(!meta)return respond({error:"Scan not found"},404);
    return respond({metadata:meta,integrity:await inspect(env,p[2],meta.partCount)});
   }
    if(p.length===4 && p[3]==="download") {
     const meta=await env.REPORTS.get("scan:"+p[2]+":meta","json");
     if(!meta)return respond({error:"Scan not found"},404);
     const result=await buildDownloadArtifact(env,p[2],meta);
     if(result.status!==200) return respond(result.payload,result.status);
     return new Response(JSON.stringify(result.payload),{
       headers:{
         "content-type":"application/json",
         "cache-control":"no-store",
         "content-disposition":"attachment; filename=\"Lycoles_AI_Report_"+p[2]+".json\""
       }
     });
    }

   if(p.length===4 && /^part-[0-9]+$/.test(p[3])) {
    const key="scan:"+p[2]+":part:"+Number(p[3].slice(5));
    const [part,partSha256]=await Promise.all([
      env.REPORTS.get(key),env.REPORTS.get(key+":sha256")]);
    const headers={"content-type":"application/json","cache-control":"no-store"};
    if(partSha256) headers["x-lycoles-content-sha256"]=partSha256;
    return part?new Response(part,{headers}):respond({error:"Part not found"},404);
   }
   if(p.length===3) {
    const meta=await env.REPORTS.get("scan:"+p[2]+":meta","json");
    if(meta)return respond({metadata:meta,integrity:await inspect(env,p[2],meta.partCount)});
    const legacy=await env.REPORTS.get("report:"+p[2]);
    return legacy?new Response(legacy,{headers:{"content-type":"application/json"}}):respond({error:"Not found"},404);
   }
   const list=await env.REPORTS.list({prefix:"scan:",limit:1000});
   const scans=list.keys.filter(x=>x.name.endsWith(":meta")).map(x=>x.name.slice(5,-5));
   return respond({scans,hasMore:!list.list_complete});
  }
  return respond({error:"Not found"},404);
 }
};
