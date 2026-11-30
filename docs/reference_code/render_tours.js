/* Cards S2/H6: replaces renderTours() in studio/studio.js. No folder name is ever
 * placed inside HTML or an inline onclick, so names with ' " < & work. */
function renderTours(tours) {
    if (tours.length === 0) {
        toursList.innerHTML = '<p class="muted">No saved tours yet. Paste links above to create your first tour!</p>';
        return;
    }
    toursList.innerHTML = '';
    const el = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };

    tours.forEach(t => {
        const card = el('div', 'tour-item');
        const meta = el('div', 'tour-meta');
        const isYearTour = t.capture_year != null;
        meta.appendChild(el('h3', '', isYearTour ? `${t.place_name || t.name} — ${t.capture_year}` : t.name));
        if (Object.prototype.hasOwnProperty.call(t, 'state') && t.state !== 'complete') {
            meta.appendChild(el('span', 'tour-state-badge', 'Incomplete'));
        }

        const stats = el('div', 'tour-stats');
        [['Images', t.count], ['Size', `${t.size_mb} MB`]].forEach(([label, value]) => {
            const item = el('span', '', `${label}: `);
            item.appendChild(el('strong', '', String(value)));
            stats.appendChild(item);
        });
        if (t.end_lat != null && t.end_lon != null) {
            const link = el('a', '', 'View End Point on Map ↗');
            link.href = `https://www.google.com/maps/@${Number(t.end_lat)},${Number(t.end_lon)},3a,75y,0h,90t/data=!3m6!1e1!3m4!1s!2e0!7i16384!8i8192`;
            link.target = '_blank';
            link.rel = 'noopener';
            link.style.color = '#60a5fa';
            link.style.textDecoration = 'none';
            stats.appendChild(link);
        }
        meta.appendChild(stats);

        const actions = el('div', 'tour-actions');
        const button = (label, style, onClick) => {
            const node = el('button', `btn ${style} small`, label);
            node.type = 'button';
            node.addEventListener('click', onClick);
            actions.appendChild(node);
            return node;
        };
        button('Open Viewer', 'primary', () => openViewer(t.name));
        if (!isYearTour) button('Extend (+)', 'secondary', () => extendTour(t.name));   // card H5
        const trim = button('Trim (-)', 'secondary', () => openTrimModal(t.name, t.count));
        if (t.count <= 1) {
            trim.disabled = true;
            trim.title = 'Tours must keep at least one image';
        }
        button('Rename', 'secondary', () => renameTour(t.name));
        button('Delete', 'danger', () => deleteTour(t.name));

        card.append(meta, actions);
        toursList.appendChild(card);
    });
}
