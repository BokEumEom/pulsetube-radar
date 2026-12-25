import { readSignalValidation, type TrendRegion } from "./youtube-store";

// One market every four hours; each market twice per day. At a future
// 15-minute cadence this still limits the costly retrospective scan to six/day.
const INTERVAL = 4 * 3600;
const HORIZON_HOURS = 12;
const MARKETS: TrendRegion[] = ["KR", "US", "JP"];

export function validationRefreshRegion(scheduledAt: number): TrendRegion | null {
  if (!Number.isSafeInteger(scheduledAt) || scheduledAt < 0 || scheduledAt % INTERVAL !== 0) return null;
  return MARKETS[(scheduledAt / INTERVAL) % MARKETS.length];
}

type Validation = Awaited<ReturnType<typeof readSignalValidation>>;

export async function readValidationRollup(db: D1Database, region: TrendRegion) {
  const row = await db.prepare(
    "SELECT as_of,result_json FROM youtube_packed_validation_rollups WHERE region=?",
  ).bind(region).first<{as_of: number|null; result_json: string|null}>();
  if (!row?.result_json || row.as_of === null) {
    return {status:"gathering" as const, asOf:null, horizonHours:HORIZON_HOURS,
      observedSignals:null,top10Hits:null,top10Rate:null,risingHits:null,risingRate:null,averageLeadHours:null};
  }
  const result: Validation = JSON.parse(row.result_json);
  return {...result, status:"ready" as const, asOf:new Date(row.as_of * 1000).toISOString()};
}

export async function refreshValidationRollup(db: D1Database, region: TrendRegion, scheduledAt: number) {
  if (validationRefreshRegion(scheduledAt) !== region) return;
  // Claim this market/slot atomically, before the expensive scan. A failed
  // attempt leaves the old result intact and waits for the next slot, rather
  // than letting duplicate cron deliveries repeat the scan.
  const claim = await db.prepare(
    `INSERT INTO youtube_packed_validation_rollups(region,attempted_slot) VALUES(?,?)
     ON CONFLICT(region) DO UPDATE SET attempted_slot=excluded.attempted_slot
     WHERE attempted_slot < excluded.attempted_slot`,
  ).bind(region,scheduledAt).run();
  if (!claim.success) throw new Error("Validation rollup claim failed");
  if (claim.meta.changes !== 1) return;
  const result = await readSignalValidation(db,region,HORIZON_HOURS,true,scheduledAt);
  const saved = await db.prepare(
    `UPDATE youtube_packed_validation_rollups SET as_of=?,result_json=?
     WHERE region=? AND attempted_slot=? AND (as_of IS NULL OR as_of < ?)`,
  ).bind(scheduledAt,JSON.stringify(result),region,scheduledAt,scheduledAt).run();
  if (!saved.success) throw new Error("Validation rollup publish failed");
}
