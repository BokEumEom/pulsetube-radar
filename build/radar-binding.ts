type Config = { D1_DATABASE_ID?: string; D1_DATABASE_NAME?: string; RADAR_PACKED_D1_DATABASE_ID?: string };
export function resolveRadarBinding(env:Config) {
 const legacyId=env.D1_DATABASE_ID?.trim();
 const packedId=env.RADAR_PACKED_D1_DATABASE_ID?.trim();
 if(packedId) {
  if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(packedId)) throw new Error('Packed database UUID is invalid');
  if(legacyId?.toLowerCase()===packedId.toLowerCase()) throw new Error('Packed and legacy database IDs must be distinct');
  return {layout:'packed-v1' as const,databaseId:packedId,databaseName:'pulsetube-radar-history-packed-recovery-20261224'};
 }
 return {layout:'legacy' as const,databaseId:legacyId,databaseName:env.D1_DATABASE_NAME?.trim()||'pulsetube-radar-history'};
}
