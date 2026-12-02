/* Card U1. The "⋯" actions menu. The popup is appended to <body> (a portal) because
 * .card uses backdrop-filter, which breaks position:fixed for anything inside it.
 *
 *   attachActionsMenu(buttonEl, () => [{label, onSelect, danger, disabled, title, separatorBefore}])
 *
 * Keyboard: Enter/Space/ArrowDown open; Up/Down/Home/End move; Escape closes and returns focus;
 * Tab closes. Outside press, scroll and resize close it. At <=640px it becomes a bottom sheet. */
(function (root) {
    let openMenu = null;

    function closeMenu(returnFocus) {
        if (!openMenu) return;
        const { popup, button, cleanup } = openMenu;
        openMenu = null;
        cleanup();
        popup.remove();
        button.setAttribute('aria-expanded', 'false');
        if (returnFocus) button.focus();
    }

    function place(popup, button) {
        const sheet = root.matchMedia('(max-width: 640px)').matches;
        popup.classList.toggle('actions-sheet', sheet);
        popup.style.maxHeight = '';
        if (sheet) { popup.style.left = popup.style.top = popup.style.visibility = ''; return; }
        const a = button.getBoundingClientRect();
        popup.style.visibility = 'hidden';
        popup.style.left = '0px'; popup.style.top = '0px';
        const w = popup.offsetWidth, h = popup.offsetHeight, vw = root.innerWidth, vh = root.innerHeight;
        const left = Math.min(Math.max(8, a.right - w), vw - w - 8);
        const below = vh - a.bottom - 14, above = a.top - 14;          // free space on each side of the button
        let top;
        if (h <= below) top = a.bottom + 6;                            // fits below
        else if (h <= above) top = a.top - h - 6;                      // flip above
        else {                                                         // fits neither: use the roomier side and scroll inside the menu
            const useAbove = above > below, room = Math.max(120, useAbove ? above : below);
            popup.style.maxHeight = room + 'px'; popup.style.overflowY = 'auto';
            top = useAbove ? Math.max(8, a.top - Math.min(h, room) - 6) : a.bottom + 6;
        }
        popup.style.left = left + 'px'; popup.style.top = top + 'px'; popup.style.visibility = '';
    }

    function openFor(button, getItems) {
        closeMenu(false);
        const items = getItems();
        const popup = document.createElement('div');
        popup.className = 'actions-menu';
        popup.setAttribute('role', 'menu');
        const buttons = [];
        items.forEach(item => {
            if (item.separatorBefore) {
                const hr = document.createElement('div'); hr.className = 'actions-separator'; hr.setAttribute('role', 'separator');
                popup.appendChild(hr);
            }
            const el = document.createElement('button');
            el.type = 'button'; el.setAttribute('role', 'menuitem'); el.textContent = item.label;   // textContent: names are data
            el.className = 'actions-item' + (item.danger ? ' danger' : '');
            if (item.title) el.title = item.title;
            if (item.disabled) { el.setAttribute('aria-disabled', 'true'); el.classList.add('is-disabled'); }
            else {
                buttons.push(el);
                el.addEventListener('click', () => { closeMenu(true); item.onSelect(); });
            }
            popup.appendChild(el);
        });
        document.body.appendChild(popup);
        place(popup, button);
        button.setAttribute('aria-expanded', 'true');

        const focusAt = index => { if (buttons.length) buttons[(index + buttons.length) % buttons.length].focus(); };
        const onKey = event => {
            const index = buttons.indexOf(document.activeElement);
            if (event.key === 'Escape') { event.preventDefault(); closeMenu(true); }
            else if (event.key === 'ArrowDown') { event.preventDefault(); focusAt(index + 1); }
            else if (event.key === 'ArrowUp') { event.preventDefault(); focusAt(index < 0 ? -1 : index - 1); }
            else if (event.key === 'Home') { event.preventDefault(); focusAt(0); }
            else if (event.key === 'End') { event.preventDefault(); focusAt(-1); }
            else if (event.key === 'Tab') closeMenu(false);
        };
        const onPress = event => { if (!popup.contains(event.target) && !button.contains(event.target)) closeMenu(false); };
        const onAway = () => closeMenu(false);
        const onScroll = event => { if (!popup.contains(event.target)) closeMenu(false); };   // scrolling INSIDE the menu must not close it
        popup.addEventListener('keydown', onKey);
        document.addEventListener('pointerdown', onPress, true);
        root.addEventListener('resize', onAway);
        root.addEventListener('scroll', onScroll, true);
        openMenu = { popup, button, cleanup: () => {
            document.removeEventListener('pointerdown', onPress, true);
            root.removeEventListener('resize', onAway);
            root.removeEventListener('scroll', onScroll, true);
        } };
        focusAt(0);
    }

    function attachActionsMenu(button, getItems) {
        button.setAttribute('aria-haspopup', 'menu');
        button.setAttribute('aria-expanded', 'false');
        button.addEventListener('click', () => {
            if (openMenu && openMenu.button === button) closeMenu(true); else openFor(button, getItems);
        });
        button.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown') { event.preventDefault(); openFor(button, getItems); }
        });
    }

    root.attachActionsMenu = attachActionsMenu;
    root.closeActionsMenu = () => closeMenu(false);
})(window);
