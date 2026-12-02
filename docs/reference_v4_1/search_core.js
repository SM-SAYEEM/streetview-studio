/* Card U3. Pure search logic (no DOM). Works in the browser and in Node (module.exports).
 * Normalisation: NFKC, lower case, Bengali digits -> ASCII digits, collapsed spaces.
 * A query is split into words; EVERY word must appear in at least one field. */
(function (root) {
    const BENGALI_DIGITS = '০১২৩৪৫৬৭৮৯';

    function normalizeSearchText(value) {
        if (value === null || value === undefined) return '';
        return String(value)
            .normalize('NFKC')
            .replace(/[০-৯]/g, ch => String(BENGALI_DIGITS.indexOf(ch)))
            .toLocaleLowerCase()
            .replace(/[_\s]+/g, ' ')
            .trim();
    }

    /* item: {name, place_name, capture_year, note, backup_note}. Missing fields are fine. */
    function searchHaystack(item) {
        return normalizeSearchText([
            item.place_name, item.name, item.capture_year, item.note, item.backup_note
        ].filter(v => v !== null && v !== undefined && v !== '').join(' \n '));
    }

    function matchesQuery(item, query) {
        const words = normalizeSearchText(query).split(' ').filter(Boolean);
        if (words.length === 0) return true;
        const haystack = searchHaystack(item);
        return words.every(word => haystack.includes(word));
    }

    /* Filter a flat list; used for local tours AND offloaded catalog entries. */
    function filterItems(items, query) {
        return items.filter(item => matchesQuery(item, query));
    }

    const api = { normalizeSearchText, searchHaystack, matchesQuery, filterItems };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.SearchCore = api;
})(typeof window !== 'undefined' ? window : globalThis);
