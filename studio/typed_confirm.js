/* Card U5. Type-to-confirm dialog. The Confirm button stays disabled until the exact phrase is typed.
 * The SERVER checks the phrase again (card A4); this is only the user-facing gate.
 *
 *   const r = await askTypedConfirm({ title, lines: ['text', ...], phrase: 'DELETE TOUR',
 *                                     confirmLabel: 'Delete permanently', withNote: 'Where is your backup? (optional)' });
 *   r = { confirmed: true|false, note: '...' }                                                             */
(function (root) {
    function askTypedConfirm(options) {
        return new Promise(resolve => {
            const previous = document.activeElement;
            const backdrop = document.createElement('div');
            backdrop.className = 'modal-backdrop typed-confirm-backdrop';
            const card = document.createElement('div');
            card.className = 'card modal-card typed-confirm';
            card.setAttribute('role', 'alertdialog');
            card.setAttribute('aria-modal', 'true');
            const heading = document.createElement('h2');
            heading.id = 'typed-confirm-title'; heading.textContent = options.title;
            card.setAttribute('aria-labelledby', heading.id);
            card.appendChild(heading);
            (options.lines || []).forEach(text => {
                const p = document.createElement('p'); p.className = 'typed-confirm-line'; p.textContent = text; card.appendChild(p);
            });
            let noteInput = null;
            if (options.withNote) {
                const label = document.createElement('label'); label.className = 'typed-confirm-label'; label.textContent = options.withNote;
                noteInput = document.createElement('input'); noteInput.type = 'text'; noteInput.maxLength = 1000; noteInput.autocomplete = 'off';
                noteInput.value = typeof options.noteValue === 'string' ? options.noteValue : '';
                label.appendChild(noteInput); card.appendChild(label);
            }
            const label = document.createElement('label'); label.className = 'typed-confirm-label';
            label.textContent = `Type ${options.phrase} to continue`;
            const input = document.createElement('input');
            input.type = 'text'; input.autocomplete = 'off'; input.spellcheck = false;
            input.setAttribute('autocapitalize', 'characters'); input.setAttribute('autocorrect', 'off');
            label.appendChild(input); card.appendChild(label);
            const actions = document.createElement('div'); actions.className = 'modal-actions';
            const cancel = document.createElement('button'); cancel.type = 'button'; cancel.className = 'btn secondary'; cancel.textContent = 'Cancel';
            const confirm = document.createElement('button'); confirm.type = 'button'; confirm.className = 'btn danger'; confirm.textContent = options.confirmLabel || 'Confirm';
            confirm.disabled = true;
            actions.append(cancel, confirm); card.appendChild(actions);
            backdrop.appendChild(card); document.body.appendChild(backdrop);

            const matches = () => input.value.trim() === options.phrase;      // exact, case-sensitive; only edge spaces forgiven
            const finish = confirmed => {
                const result = { confirmed, note: noteInput ? noteInput.value.trim() : '' };
                backdrop.remove(); document.removeEventListener('keydown', onKey, true);
                if (previous && previous.focus) previous.focus();
                resolve(result);
            };
            const onKey = event => {
                if (event.key === 'Escape') { event.preventDefault(); finish(false); }
                else if (event.key === 'Enter' && document.activeElement === input && matches()) { event.preventDefault(); finish(true); }
                else if (event.key === 'Tab') {                                   // keep focus inside the dialog
                    const focusable = [...card.querySelectorAll('input, button:not(:disabled)')];
                    const first = focusable[0], last = focusable[focusable.length - 1];
                    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
                    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
                }
            };
            input.addEventListener('input', () => { confirm.disabled = !matches(); });
            cancel.addEventListener('click', () => finish(false));
            confirm.addEventListener('click', () => { if (matches()) finish(true); });
            backdrop.addEventListener('pointerdown', event => { if (event.target === backdrop) finish(false); });
            document.addEventListener('keydown', onKey, true);
            (noteInput || input).focus();
        });
    }
    root.askTypedConfirm = askTypedConfirm;
})(window);
