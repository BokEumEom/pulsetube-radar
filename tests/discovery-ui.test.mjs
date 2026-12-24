import assert from 'node:assert/strict';
import test from 'node:test';
import { DISCOVERY_SECTIONS, discoverySection, discoveryHref, radarHomeTab } from '../lib/discovery-sections.ts';

test('all four discovery shortcuts resolve to a matching safe section',()=>{
  assert.deepEqual(DISCOVERY_SECTIONS.map(x=>x.id),['overseas','ideas','small','categories']);
  for(const item of DISCOVERY_SECTIONS) {
    assert.equal(discoverySection(item.id),item.id);
    assert.equal(discoveryHref(item.id),'/opportunities?section='+item.id);
  }
  assert.equal(discoverySection(undefined),'overseas');
  assert.equal(discoverySection('unexpected'),'overseas');
  assert.equal(radarHomeTab('early'),'early');
  assert.equal(radarHomeTab('invalid'),'home');
});
