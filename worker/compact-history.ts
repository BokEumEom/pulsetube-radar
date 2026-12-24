// The packed layout is opt-in and uses a separate, verified D1 database.
// Metadata is content addressed so historical titles/tags remain faithful even
// when a video changes its metadata after the original capture.
export type RankingValue = string | number | null;
export type PackedRanking = RankingValue[];

export async function packRankingRows(values: RankingValue[][]) {
  const metadata = new Map<string, { id: string; json: string }>();
  const rows = await Promise.all(values.map(async (value) => {
    if (value.length !== 27) throw new Error("Invalid ranking column count");
    const json = JSON.stringify([value[1], ...value.slice(19)]);
    const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(json));
    const id = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, "0")).join("");
    metadata.set(id, { id, json });
    return [id, ...value.slice(2, 19)];
  }));
  return { rows, metadata: [...metadata.values()] };
}
