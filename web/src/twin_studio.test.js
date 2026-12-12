import assert from 'node:assert/strict';
import test from 'node:test';
import { twinIdFromName } from './twin_studio.js';

// Expected values come from agent/twin_registry.py sanitize_twin_id().
test('twinIdFromName matches sanitize_twin_id', () => {
  assert.equal(twinIdFromName('Mohan Sharma'), 'mohan-sharma');
  assert.equal(twinIdFromName('  --Kapil!!  '), 'kapil');
  assert.equal(twinIdFromName('Ana_María 2'), 'ana_mar-a-2');
  assert.equal(twinIdFromName('***'), 'default');
  assert.equal(twinIdFromName(''), 'default');
});
