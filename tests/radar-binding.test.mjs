import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveRadarBinding } from '../build/radar-binding.ts';
const source='11111111-1111-4111-8111-111111111111';
const packed='22222222-2222-4222-8222-222222222222';
test('new packed variable selects the recovered DB and storage layout atomically',()=>{
 const x=resolveRadarBinding({D1_DATABASE_ID:source,RADAR_PACKED_D1_DATABASE_ID:packed});
 assert.equal(x.layout,'packed-v1');assert.equal(x.databaseId,packed);
 assert.equal(x.databaseName,'pulsetube-radar-history-packed-recovery-20261224');
});
test('legacy remains default and never connects packed schema to old database',()=>{
 const x=resolveRadarBinding({D1_DATABASE_ID:source});
 assert.equal(x.layout,'legacy');assert.equal(x.databaseId,source);
 assert.throws(()=>resolveRadarBinding({D1_DATABASE_ID:source,RADAR_PACKED_D1_DATABASE_ID:source}),/distinct/);
 assert.throws(()=>resolveRadarBinding({RADAR_PACKED_D1_DATABASE_ID:'invalid'}),/UUID/);
});
