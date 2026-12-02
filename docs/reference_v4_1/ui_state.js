/* Card U2. Remembers which sections are collapsed. localStorage may throw or be empty: never rely on it. */
(function (root) {
    const KEY = 'svs.collapsed.v1';

    function read() {
        try {
            const parsed = JSON.parse(root.localStorage.getItem(KEY) || '{}');
            return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
        } catch (error) { return {}; }
    }

    function isCollapsed(id, fallback) {
        const state = read();
        return Object.prototype.hasOwnProperty.call(state, id) ? state[id] === true : !!fallback;
    }

    function setCollapsed(id, collapsed) {
        try {
            const state = read();
            state[id] = !!collapsed;
            root.localStorage.setItem(KEY, JSON.stringify(state));
        } catch (error) { /* private mode / quota: the section still toggles, just not remembered */ }
    }

    /* header: a <button>; body: the element to hide. forceOpen (used while a search is active): the section is shown
     * regardless of the saved state, clicking it still toggles but nothing is saved, so clearing the search
     * brings back exactly what the person had collapsed. Returns the apply function. */
    function makeCollapsible(id, header, body, defaultCollapsed, forceOpen) {
        const apply = (collapsed, remember) => {
            body.hidden = collapsed;                              // `hidden` is never clipped by overflow rules
            header.setAttribute('aria-expanded', String(!collapsed));
            header.classList.toggle('is-collapsed', collapsed);
            if (remember) setCollapsed(id, collapsed);
        };
        header.setAttribute('aria-controls', body.id || (body.id = 'sec-' + Math.random().toString(36).slice(2, 9)));
        apply(forceOpen ? false : isCollapsed(id, defaultCollapsed), false);
        header.addEventListener('click', () => apply(header.getAttribute('aria-expanded') !== 'false', !forceOpen));
        return apply;
    }

    const api = { isCollapsed, setCollapsed, makeCollapsible };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.UiState = api;
})(typeof window !== 'undefined' ? window : globalThis);
