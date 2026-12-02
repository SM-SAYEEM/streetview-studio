const assert = require('assert');
const S = require('./search_core.js');
const tours = [
  { name: 'Village_Road__2022', place_name: 'Village Road', capture_year: 2022, note: 'from school to bridge' },
  { name: 'Village_Road__2024', place_name: 'Village Road', capture_year: 2024, note: '' },
  { name: 'ভাঙ্গা_রোড__2022', place_name: 'ভাঙ্গা রোড', capture_year: 2022, note: 'গ্রামের রাস্তা', backup_note: 'Google Drive/Archive' },
  { name: 'Old_Legacy_Road' },
];
const names = q => S.filterItems(tours, q).map(t => t.name);
assert.deepStrictEqual(names(''), tours.map(t => t.name));
assert.deepStrictEqual(names('2022'), ['Village_Road__2022', 'ভাঙ্গা_রোড__2022']);
assert.deepStrictEqual(names('২০২২'), ['Village_Road__2022', 'ভাঙ্গা_রোড__2022']);          // Bengali digits
assert.deepStrictEqual(names('VILLAGE 2024'), ['Village_Road__2024']);                       // all words, case-insensitive
assert.deepStrictEqual(names('village_road'), ['Village_Road__2022', 'Village_Road__2024']); // underscore == space
assert.deepStrictEqual(names('school bridge'), ['Village_Road__2022']);                      // route note
assert.deepStrictEqual(names('ভাঙ্গা'), ['ভাঙ্গা_রোড__2022']);                                // Bengali text
assert.deepStrictEqual(names('google drive'), ['ভাঙ্গা_রোড__2022']);                          // backup note
assert.deepStrictEqual(names('legacy'), ['Old_Legacy_Road']);                                // item without optional fields
assert.deepStrictEqual(names('nothing matches'), []);
assert.strictEqual(S.normalizeSearchText(null), '');
assert.strictEqual(S.normalizeSearchText('  A__b  '), 'a b');
// combining-mark form and precomposed form of the same Bengali text must agree
const nfd = 'ড়'.normalize('NFD'), nfc = 'ড়'.normalize('NFC');
assert.strictEqual(S.normalizeSearchText(nfd), S.normalizeSearchText(nfc));
console.log('search_core.js: all assertions passed');
