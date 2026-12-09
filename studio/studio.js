const btnScan = document.getElementById('btn-scan');
const btnDownload = document.getElementById('btn-download');
const btnRefresh = document.getElementById('btn-refresh');
const scanResult = document.getElementById('scan-result');
const scanSummary = document.getElementById('scan-summary');
const downloadLimit = document.getElementById('download-limit');
const yearCards = document.getElementById('year-cards');
const routePreviewCanvas = document.getElementById('route-preview-canvas');
const routePreviewRotation = document.getElementById('route-preview-rotation');
const routePreviewRotationValue = document.getElementById('route-preview-rotation-value');
const routePreviewReset = document.getElementById('route-preview-reset');
const routeGapList = document.getElementById('route-gap-list');
const routePreviewSelection = document.getElementById('route-preview-selection');
const viaPointLinks = document.getElementById('via-point-links');
const yearSelectionSummary = document.getElementById('year-selection-summary');
const btnDownloadYears = document.getElementById('btn-download-years');
const historyDownloadResults = document.getElementById('history-download-results');
const progressBox = document.getElementById('progress-box');
const progressText = document.getElementById('progress-text');
const progressPercent = document.getElementById('progress-percent');
const progressFill = document.getElementById('progress-fill');
const btnCancel = document.getElementById('btn-cancel');
const toursList = document.getElementById('tours-list');
const librarySearch = document.getElementById('library-search');
const libraryCount = document.getElementById('library-count');
const catalogStatusLine = document.getElementById('catalog-status');
const catalogImportButton = document.getElementById('catalog-import-button');
const catalogImportFile = document.getElementById('catalog-import-file');
const catalogImportResult = document.getElementById('catalog-import-result');
const catalogDamagedWarning = document.getElementById('catalog-damaged-warning');
const catalogRepairButton = document.getElementById('catalog-repair-button');
const scanQuality = document.getElementById('scan-quality');
const scanQualityWarning = document.getElementById('scan-quality-warning');

let bgSlides = [];
let bgIndex = 0;
let bgInterval = null;
let extendingTourName = "";
let trimmingTourName = "";
let trimmingTourCount = 0;
let bgSlideIntervalMs = 8000;
let statusPollTimer = null;
let downloadWasActive = false;
let activeDefaultZoomLevel = 5;
let historyScanResult = null;
let routePreviewView = { zoom: 1, panX: 0, panY: 0, rotation: 0 };
let routePreviewDrag = null;
let activeJob = false;
let availableDiskBytes = null;
let seenFinishedTours = new Set();
let libraryQuery = '';
let catalogSyncChecked = false;
let settingsReadyPromise = Promise.resolve();
let savedToursOnDisk = [];
let savedToursOffloaded = [];
let updateContext = null;
let updateDownloadInProgress = false;
const tourVerificationResults = new Map();

const zoomQualityNames = {
    3: 'Medium',
    4: 'High',
    5: 'Ultra'
};

window.addEventListener('DOMContentLoaded', () => {
    UiState.makeCollapsible(
        'section:saved-tours',
        document.getElementById('saved-tours-toggle'),
        document.getElementById('saved-tours-body'),
        false
    );
    librarySearch.addEventListener('input', event => {
        if (!event.isComposing) updateLibraryQuery(librarySearch.value);
    });
    librarySearch.addEventListener('compositionend', () => {
        updateLibraryQuery(librarySearch.value);
    });
    librarySearch.addEventListener('keydown', event => {
        if (event.key === 'Escape' && librarySearch.value) {
            event.preventDefault();
            librarySearch.value = '';
            updateLibraryQuery('');
        }
    });
    catalogImportButton.addEventListener('click', () => catalogImportFile.click());
    catalogImportFile.addEventListener('change', () => {
        const file = catalogImportFile.files && catalogImportFile.files[0];
        catalogImportFile.value = '';
        if (file) importCatalogFile(file);
    });
    catalogRepairButton.addEventListener('click', repairCatalog);
    settingsReadyPromise = loadSettings();
    loadTours();
    refreshServerStatus();
    statusPollTimer = setInterval(refreshServerStatus, 1500);
});

btnRefresh.addEventListener('click', loadTours);
document.getElementById('btn-add-via').addEventListener('click', () => addViaPointRow());
viaPointLinks.addEventListener('input', invalidateHistoryScan);
viaPointLinks.addEventListener('click', event => {
    const removeButton = event.target.closest('.btn-remove-via');
    if (!removeButton) return;
    removeButton.closest('.via-point-row').remove();
    renumberViaPointRows();
    invalidateHistoryScan();
});
window.addEventListener('resize', renderRoutePreview);
routePreviewRotation.addEventListener('input', () => {
    routePreviewView.rotation = Number(routePreviewRotation.value) * Math.PI / 180;
    routePreviewRotationValue.value = `${routePreviewRotation.value}°`;
    renderRoutePreview();
});
routePreviewReset.addEventListener('click', resetRoutePreviewView);
routePreviewCanvas.addEventListener('wheel', event => {
    if (!historyScanResult || !historyScanResult.route || historyScanResult.route.length === 0) return;
    event.preventDefault();
    const bounds = routePreviewCanvas.getBoundingClientRect();
    const cursorX = event.clientX - bounds.left;
    const cursorY = event.clientY - bounds.top;
    const centerX = bounds.width / 2;
    const centerY = bounds.height / 2;
    const zoomFactor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
    const nextZoom = Math.max(0.5, Math.min(8, routePreviewView.zoom * zoomFactor));
    const appliedFactor = nextZoom / routePreviewView.zoom;
    routePreviewView.panX = cursorX - centerX -
        appliedFactor * (cursorX - centerX - routePreviewView.panX);
    routePreviewView.panY = cursorY - centerY -
        appliedFactor * (cursorY - centerY - routePreviewView.panY);
    routePreviewView.zoom = nextZoom;
    renderRoutePreview();
}, { passive: false });
routePreviewCanvas.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    routePreviewDrag = {
        pointerId: event.pointerId,
        clientX: event.clientX,
        clientY: event.clientY
    };
    routePreviewCanvas.setPointerCapture(event.pointerId);
});
routePreviewCanvas.addEventListener('pointermove', event => {
    if (!routePreviewDrag || routePreviewDrag.pointerId !== event.pointerId) return;
    routePreviewView.panX += event.clientX - routePreviewDrag.clientX;
    routePreviewView.panY += event.clientY - routePreviewDrag.clientY;
    routePreviewDrag.clientX = event.clientX;
    routePreviewDrag.clientY = event.clientY;
    renderRoutePreview();
});
const stopRoutePreviewDrag = event => {
    if (routePreviewDrag && routePreviewDrag.pointerId === event.pointerId) {
        routePreviewDrag = null;
    }
};
routePreviewCanvas.addEventListener('pointerup', stopRoutePreviewDrag);
routePreviewCanvas.addEventListener('pointercancel', stopRoutePreviewDrag);
renumberViaPointRows();

btnScan.addEventListener('click', async () => {
    const name = document.getElementById('tour-name').value.trim();
    const startLink = document.getElementById('start-link').value.trim();
    const routeLinks = getHistoryRouteLinks();

    if (!name) {
        alert("Please enter an archive / place name.");
        return;
    }
    if (!startLink || !routeLinks.endLink) {
        alert("Please paste a Start Google Maps link and either an End or Via Point link.");
        return;
    }

    btnScan.disabled = true;
    document.getElementById('start-link').disabled = true;
    document.getElementById('end-link').disabled = true;
    document.getElementById('btn-add-via').disabled = true;
    viaPointLinks.querySelectorAll('input, button').forEach(input => { input.disabled = true; });
    btnScan.innerText = "Scanning historical years...";
    historyScanResult = null;
    yearCards.replaceChildren();
    scanSummary.replaceChildren();
    scanResult.classList.add('hidden');
    updateYearDownloadControls();
    progressBox.classList.remove('hidden');
    progressText.innerText = "Starting historical scan...";
    progressPercent.innerText = "0%";
    progressFill.style.width = "0%";

    try {
        const res = await fetch('/api/history/scan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                start_link: startLink,
                end_link: routeLinks.endLink,
                via_links: routeLinks.viaLinks,
                note: document.getElementById('route-note').value.trim(),
                ...(updateContext ? { reference_place_key: updateContext.place_key } : {})
            })
        });
        const data = await readJsonResponse(res);

        if (!res.ok || !data.ok) {
            throw new Error(data.error || `Historical scan request failed (HTTP ${res.status}).`);
        }
        downloadWasActive = true;
        btnCancel.disabled = false;
        await waitForHistoryScan();
    } catch (err) {
        progressText.innerText = `Historical scan failed: ${err.message}`;
        alert(`Historical scan failed: ${err.message}`);
    } finally {
        btnScan.disabled = false;
        document.getElementById('start-link').disabled = false;
        document.getElementById('end-link').disabled = false;
        document.getElementById('btn-add-via').disabled = false;
        viaPointLinks.querySelectorAll('input, button').forEach(input => { input.disabled = false; });
        btnScan.innerText = "1. Scan & Check Historical Years";
    }
});

btnDownload.addEventListener('click', async () => {
    const name = document.getElementById('tour-name').value.trim() || "New_Road_Tour";
    const startLink = document.getElementById('start-link').value.trim();
    const endLink = document.getElementById('end-link').value.trim();
    const limit = parseInt(downloadLimit.value, 10) || 50;

    btnDownload.disabled = true;

    try {
        const res = await fetch('/api/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                start_link: startLink,
                end_link: endLink,
                limit,
                note: document.getElementById('route-note').value.trim()
            })
        });
        const data = await readJsonResponse(res);

        if (!res.ok || !data.ok) {
            throw new Error(data.error || `Could not start current imagery download (HTTP ${res.status}).`);
        }
        startProgressPolling();
    } catch (err) {
        alert(err.message);
    }
});

btnDownloadYears.addEventListener('click', async () => {
    if (!historyScanResult || !historyScanResult.scan_id ||
        !Array.isArray(historyScanResult.route) || historyScanResult.route.length === 0) {
        return;
    }
    const years = getSelectedYears();
    if (years.length === 0) return;

    if (historyScanResult.destination_reached !== true &&
        !confirm("The destination was not reached during this scan. The selected years may cover only part of the route. Download anyway?")) {
        return;
    }

    btnDownloadYears.disabled = true;
    try {
        const name = document.getElementById('tour-name').value.trim();
        await requestHistoryDownload(years, name);
        seenFinishedTours = new Set();
        historyDownloadResults.replaceChildren();
        historyDownloadResults.classList.remove('hidden');
        startProgressPolling();
    } catch (err) {
        alert(err.message);
        updateYearDownloadControls();
    }
});

async function requestHistoryDownload(years, name, conflictMode) {
    const isUpdate = Boolean(updateContext);
    const request = async (archiveName, mode) => {
        const routeLinks = getHistoryRouteLinks();
        const payload = {
            scan_id: historyScanResult.scan_id,
            years,
            name: archiveName,
            start_link: document.getElementById('start-link').value.trim(),
            end_link: routeLinks.endLink,
            via_links: routeLinks.viaLinks,
            note: document.getElementById('route-note').value.trim()
        };
        if (isUpdate) payload.mode = 'add_new_years';
        else if (mode) payload.conflict_mode = mode;
        const response = await fetch('/api/history/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        return { response, data: await readJsonResponse(response) };
    };

    let { response, data } = await request(
        isUpdate ? updateContext.place_name : name,
        isUpdate ? undefined : conflictMode
    );
    if (!isUpdate && response.status === 409 && Array.isArray(data.existing)) {
        const details = Array.isArray(data.details) ? data.details : [];
        const canResume = details.length > 0 && details.every(item => item.can_resume === true);
        const options = canResume
            ? 'Type "resume", "redo", or "new" (anything else cancels).'
            : 'Type "redo" or "new" (anything else cancels).';
        const choice = prompt(
            `These year folders already exist:\n${data.existing.join("\n")}\n\n` +
            `${canResume ? 'Resume incomplete plans, ' : ''}` +
            'or choose "Redo (Backup Old)" to preserve them under a timestamped backup name, ' +
            `or "new" to choose another archive name.\n${options}`,
            'cancel'
        );
        if (!choice) throw new Error("Historical download cancelled; existing folders were left untouched.");
        const action = choice.trim().toLowerCase();
        if (action === 'redo' && conflictMode !== 'redo_backup') {
            ({ response, data } = await request(name, 'redo_backup'));
        } else if (action === 'resume' && canResume && conflictMode !== 'resume') {
            ({ response, data } = await request(name, 'resume'));
        } else if (action === 'new') {
            const newName = prompt("Enter a different archive / place name:", name);
            if (!newName || !newName.trim()) {
                throw new Error("Historical download cancelled; existing folders were left untouched.");
            }
            ({ response, data } = await request(newName.trim(), undefined));
        } else {
            throw new Error("No valid conflict action was selected; existing folders were left untouched.");
        }
    }

    if (!response.ok || !data.ok) {
        throw new Error(data.error || `Could not start historical download (HTTP ${response.status}).`);
    }
    if (isUpdate) updateDownloadInProgress = true;
}

document.getElementById('start-link').addEventListener('input', invalidateHistoryScan);
document.getElementById('end-link').addEventListener('input', invalidateHistoryScan);

function getHistoryRouteLinks() {
    const viaLinks = Array.from(viaPointLinks.querySelectorAll('input.via-point-link'))
        .map(input => input.value.trim())
        .filter(Boolean);
    let endLink = document.getElementById('end-link').value.trim();
    if (!endLink && viaLinks.length > 0) {
        endLink = viaLinks.pop();
    }
    return { endLink, viaLinks };
}

function resetRoutePreviewView() {
    routePreviewView = { zoom: 1, panX: 0, panY: 0, rotation: 0 };
    routePreviewRotation.value = '0';
    routePreviewRotationValue.value = '0°';
    renderRoutePreview();
}

function invalidateHistoryScan() {
    if (updateContext) updateContext = null;
    if (!historyScanResult) return;
    historyScanResult = null;
    yearCards.replaceChildren();
    scanSummary.replaceChildren();
    routeGapList.replaceChildren();
    routePreviewSelection.textContent = "The route preview will appear after the next scan.";
    scanResult.classList.add('hidden');
    updateYearDownloadControls();
}

function addViaPointRow(value = '') {
    const row = document.createElement('div');
    row.className = 'via-point-row';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'via-point-link';
    input.placeholder = 'Paste a Google Maps Street View URL';
    input.value = value;
    row.appendChild(input);

    const removeButton = document.createElement('button');
    removeButton.type = 'button';
    removeButton.className = 'btn secondary small btn-remove-via';
    removeButton.textContent = 'Remove';
    row.appendChild(removeButton);
    viaPointLinks.appendChild(row);
    renumberViaPointRows();
    input.focus();
}

function renumberViaPointRows() {
    viaPointLinks.querySelectorAll('.via-point-row').forEach((row, index) => {
        const input = row.querySelector('input.via-point-link');
        const number = index + 1;
        input.placeholder = `Via point ${number} — paste a Google Maps Street View URL`;
        input.setAttribute('aria-label', `Via point ${number} Google Maps Street View URL`);
        row.querySelector('.btn-remove-via')
            .setAttribute('aria-label', `Remove via point ${number}`);
    });
}

async function readJsonResponse(response) {
    const body = await response.text();
    try {
        return body ? JSON.parse(body) : {};
    } catch (error) {
        throw new Error(`Server returned an invalid response (HTTP ${response.status}).`);
    }
}

async function waitForHistoryScan() {
    let status;
    do {
        await new Promise(resolve => setTimeout(resolve, 700));
        const res = await fetch('/api/status', { cache: 'no-store' });
        if (!res.ok) throw new Error(`Scan progress request failed (HTTP ${res.status}).`);
        status = await res.json();
        if (status.kind !== 'history_scan' && !status.active) {
            throw new Error(status.error || status.message || "Historical scan stopped before returning a result.");
        }

        if (status.kind === 'history_scan') {
            const total = Number(status.total) || 0;
            const current = Number(status.current) || 0;
            const percent = total > 0 ? Math.floor(current * 100 / total) : 0;
            progressText.innerText = status.message || "Scanning historical years...";
            progressPercent.innerText = `${percent}%`;
            progressFill.style.width = `${percent}%`;
            updateProgressCounts(status.counts, total);
        }
    } while (status.active);

    if (status.error) throw new Error(status.error);
    const scanId = status.result && status.result.scan_id;
    if (!scanId) throw new Error(status.message || "The scan finished without a result ID.");

    const resultResponse = await fetch(`/api/history/result?scan_id=${encodeURIComponent(scanId)}`, {
        cache: 'no-store'
    });
    const result = await readJsonResponse(resultResponse);
    if (!resultResponse.ok || !result.scan_id) {
        throw new Error(result.error || `Could not load scan result (HTTP ${resultResponse.status}).`);
    }
    renderHistoryScan(result);
}

function getSelectedYears() {
    return Array.from(yearCards.querySelectorAll('input.year-select:checked'))
        .map(input => Number(input.value))
        .filter(Number.isInteger);
}

function updateYearDownloadControls() {
    const selected = getSelectedYears();
    const hasRoute = Boolean(historyScanResult &&
        Array.isArray(historyScanResult.route) && historyScanResult.route.length > 0);
    const routeChangeConfirmed = !yearCards.querySelector('.route-change-confirm') ||
        yearCards.querySelector('.route-change-confirm').checked;
    btnDownloadYears.disabled = activeJob || !hasRoute || selected.length === 0 ||
        !routeChangeConfirmed;

    if (selected.length === 0) {
        yearSelectionSummary.textContent = "Select one or more years to estimate the combined size.";
        return;
    }
    const years = (Array.isArray(historyScanResult.years) ? historyScanResult.years : [])
        .filter(year => selected.includes(Number(year.year)));
    const combinedEstimate = years.reduce((sum, year) => {
        const estimate = Number(year.est_mb);
        return sum + (Number.isFinite(estimate) ? estimate : 0);
    }, 0);
    const freeSpace = Number.isFinite(availableDiskBytes)
        ? ` Free disk space: ${(availableDiskBytes / 1000000).toFixed(1)} MB.`
        : "";
    yearSelectionSummary.textContent =
        `Combined Est. Size: ${combinedEstimate.toFixed(1)} MB (${selected.length} ${selected.length === 1 ? 'year' : 'years'} selected).${freeSpace}`;
}

function renderHistoryScan(result) {
    historyScanResult = result;
    const hasRoute = Array.isArray(result.route) && result.route.length > 0;
    const years = Array.isArray(result.years) ? result.years : [];
    const lookupFailures = Array.isArray(result.lookup_failures) ? result.lookup_failures : [];
    const undated = Array.isArray(result.undated) ? result.undated : [];
    updateScanQuality();

    const summaryItems = [
        ["Destination reached", `${result.destination_reached === true ? "Yes" : "No"} — ${result.stop_reason || "unknown"}`],
        ["Route positions", formatCount(result.positions_total)],
        ["Approx. route length", formatDistance(result.route_length_m)],
        ["Lookup failures", `${lookupFailures.length}${lookupFailures.length ? ` — ${formatLookupFailures(lookupFailures)}` : ""}`],
        ["Undated captures", `${undated.length}${undated.length ? ` — ${undated.join(", ")}` : ""}`],
        ["Third-party captures skipped", formatCount(result.third_party_skipped)]
    ];
    summaryItems.forEach(([label, value]) => {
        const item = document.createElement('div');
        item.className = 'scan-summary-item';
        const heading = document.createElement('strong');
        heading.textContent = label;
        const detail = document.createElement('span');
        detail.textContent = value;
        item.append(heading, detail);
        scanSummary.appendChild(item);
    });

    yearCards.replaceChildren();
    const referenceSimilarity = result.reference && result.reference.similarity;
    if (referenceSimilarity && referenceSimilarity.status === 'changed') {
        const warning = document.createElement('p');
        warning.className = 'route-change-warning';
        const share = Number(referenceSimilarity.share_within_tolerance);
        const percent = Number.isFinite(share) ? Math.round(share * 100) : 0;
        warning.textContent =
            `The new scan follows a different road than your saved route (${percent} % of your saved points are within 12 m).`;
        const confirmLabel = document.createElement('label');
        confirmLabel.className = 'route-change-confirm-label';
        const confirmInput = document.createElement('input');
        confirmInput.type = 'checkbox';
        confirmInput.className = 'route-change-confirm';
        confirmInput.addEventListener('change', updateYearDownloadControls);
        const confirmText = document.createElement('span');
        confirmText.textContent = 'I understand, continue';
        confirmLabel.append(confirmInput, confirmText);
        yearCards.append(warning, confirmLabel);
    }

    const yearIsArchived = year => {
        if (!updateContext) return false;
        const yearKey = String(year);
        return Object.prototype.hasOwnProperty.call(updateContext.years_on_disk || {}, yearKey) ||
            Object.prototype.hasOwnProperty.call(updateContext.years_offloaded || {}, yearKey);
    };
    if (updateContext && years.length > 0 && !years.some(year => !yearIsArchived(year.year))) {
        const empty = document.createElement('p');
        empty.className = 'muted';
        empty.textContent = 'No new capture years since your last archive.';
        yearCards.appendChild(empty);
        const done = document.createElement('button');
        done.type = 'button';
        done.className = 'btn secondary small';
        done.textContent = 'Done';
        done.addEventListener('click', finishPlaceUpdate);
        yearCards.appendChild(done);
    }
    if (years.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'muted';
        empty.textContent = updateContext
            ? 'No new capture years since your last archive.'
            : (result.message || (undated.length
                ? "No dated capture years were found."
                : "No historical capture years were found along this route."));
        yearCards.appendChild(empty);
        if (updateContext) {
            const done = document.createElement('button');
            done.type = 'button';
            done.className = 'btn secondary small';
            done.textContent = 'Done';
            done.addEventListener('click', finishPlaceUpdate);
            yearCards.appendChild(done);
        }
    } else {
        years.forEach(year => yearCards.appendChild(createYearCard(year, result)));
    }
    if (undated.length > 0) {
        const undatedRow = document.createElement('div');
        undatedRow.className = 'year-card undated-row';
        const undatedContent = document.createElement('div');
        undatedContent.className = 'year-card-content';
        const undatedHeading = document.createElement('div');
        undatedHeading.className = 'year-card-heading';
        const undatedTitle = document.createElement('strong');
        undatedTitle.textContent = `${undated.length} undated capture${undated.length === 1 ? "" : "s"}`;
        const undatedBadge = document.createElement('span');
        undatedBadge.className = 'year-status status-undated';
        undatedBadge.textContent = "Undated";
        undatedHeading.append(undatedTitle, undatedBadge);
        undatedContent.appendChild(undatedHeading);
        const undatedIds = document.createElement('p');
        undatedIds.textContent = undated.join(", ");
        undatedContent.appendChild(undatedIds);
        undatedRow.appendChild(undatedContent);
        yearCards.appendChild(undatedRow);
    }

    if (!hasRoute) {
        btnDownloadYears.disabled = true;
        yearSelectionSummary.textContent = "No route was returned by this scan; selected-year download is unavailable.";
    } else {
        updateYearDownloadControls();
    }
    scanResult.classList.remove('hidden');
    renderRoutePreview();
    progressText.innerText = result.message || "Historical scan complete.";
    progressPercent.innerText = "100%";
    progressFill.style.width = "100%";
    if (updateContext) {
        scanResult.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}

function renderRoutePreview() {
    if (!routePreviewCanvas) return;
    const context = routePreviewCanvas.getContext('2d');
    if (!context) return;
    const pixelRatio = window.devicePixelRatio || 1;
    const width = routePreviewCanvas.clientWidth || 900;
    const height = routePreviewCanvas.clientHeight || 240;
    const pixelWidth = Math.round(width * pixelRatio);
    const pixelHeight = Math.round(height * pixelRatio);
    if (routePreviewCanvas.width !== pixelWidth || routePreviewCanvas.height !== pixelHeight) {
        routePreviewCanvas.width = pixelWidth;
        routePreviewCanvas.height = pixelHeight;
    }
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);
    routeGapList.replaceChildren();

    const route = historyScanResult && Array.isArray(historyScanResult.route)
        ? historyScanResult.route
        : [];
    if (route.length === 0) {
        routePreviewSelection.textContent = "No route is available to preview.";
        return;
    }

    const points = route.map((point, index) => ({
        routeIndex: Number.isInteger(point.route_index) ? point.route_index : index,
        lat: Number(point.lat),
        lon: Number(point.lon)
    })).filter(point => Number.isFinite(point.lat) && Number.isFinite(point.lon));
    if (points.length === 0) {
        routePreviewSelection.textContent = "No valid route coordinates are available to preview.";
        return;
    }

    const padding = 28;
    const bounds = points.reduce((current, point) => ({
        minLon: Math.min(current.minLon, point.lon),
        maxLon: Math.max(current.maxLon, point.lon),
        minLat: Math.min(current.minLat, point.lat),
        maxLat: Math.max(current.maxLat, point.lat)
    }), {
        minLon: points[0].lon,
        maxLon: points[0].lon,
        minLat: points[0].lat,
        maxLat: points[0].lat
    });
    const { minLon, maxLon, minLat, maxLat } = bounds;
    const spanX = Math.max(maxLon - minLon, 0.00001);
    const spanY = Math.max(maxLat - minLat, 0.00001);
    const scale = Math.min(
        (width - padding * 2) / spanX,
        (height - padding * 2) / spanY
    );
    const drawnWidth = spanX * scale;
    const drawnHeight = spanY * scale;
    const offsetX = (width - drawnWidth) / 2;
    const offsetY = (height - drawnHeight) / 2;
    const baseProject = point => ({
        x: offsetX + (point.lon - minLon) * scale,
        y: height - offsetY - (point.lat - minLat) * scale
    });
    const project = point => {
        const base = baseProject(point);
        const dx = base.x - width / 2;
        const dy = base.y - height / 2;
        const cosine = Math.cos(routePreviewView.rotation);
        const sine = Math.sin(routePreviewView.rotation);
        return {
            x: width / 2 + routePreviewView.panX +
                routePreviewView.zoom * (dx * cosine - dy * sine),
            y: height / 2 + routePreviewView.panY +
                routePreviewView.zoom * (dx * sine + dy * cosine)
        };
    };
    const projected = new Map(points.map(point => [point.routeIndex, project(point)]));
    const years = Array.isArray(historyScanResult.years) ? historyScanResult.years : [];
    const selectedYears = getSelectedYears()
        .map(year => years.find(item => Number(item.year) === year))
        .filter(Boolean);

    if (points.length > 1) {
        context.beginPath();
        points.forEach((point, index) => {
            const position = project(point);
            if (index === 0) context.moveTo(position.x, position.y);
            else context.lineTo(position.x, position.y);
        });
        context.strokeStyle = '#60a5fa';
        context.lineWidth = 3;
        context.lineJoin = 'round';
        context.lineCap = 'round';
        context.stroke();
    }

    const labelTarget = Math.max(8, Math.min(80, Math.round(50 * routePreviewView.zoom)));
    const labelStride = Math.max(1, Math.ceil(points.length / labelTarget));
    points.forEach((point, index) => {
        const position = project(point);
        context.beginPath();
        context.arc(position.x, position.y, points.length > 160 ? 1.8 : 2.7, 0, Math.PI * 2);
        context.fillStyle = '#bfdbfe';
        context.fill();
        if (index > 0 && (index % labelStride === 0 || index === points.length - 1)) {
            context.fillStyle = '#94a3b8';
            context.font = '10px sans-serif';
            context.fillText(String(index + 1), position.x + 4, position.y - 4);
        }
    });

    selectedYears.forEach(year => {
        (Array.isArray(year.large_gaps) ? year.large_gaps : []).forEach(gap => {
            const from = projected.get(Number(gap.after_route_index));
            const to = projected.get(Number(gap.before_route_index));
            if (!from || !to || Number(gap.meters) <= 30) return;
            context.beginPath();
            context.setLineDash([6, 5]);
            context.moveTo(from.x, from.y);
            context.lineTo(to.x, to.y);
            context.strokeStyle = '#fbbf24';
            context.lineWidth = 2.5;
            context.stroke();
            context.setLineDash([]);

            const item = document.createElement('li');
            item.textContent =
                `${year.year}: gap between route positions ${Number(gap.after_route_index) + 1} and ${Number(gap.before_route_index) + 1} — ${formatDistance(gap.meters)}`;
            routeGapList.appendChild(item);
        });

        const missing = Array.isArray(year.missing_route_indices)
            ? year.missing_route_indices
            : [];
        missing.forEach(index => {
            const point = projected.get(Number(index));
            if (!point) return;
            context.beginPath();
            context.arc(point.x, point.y, 5, 0, Math.PI * 2);
            context.fillStyle = '#ef4444';
            context.fill();
            context.strokeStyle = '#fee2e2';
            context.lineWidth = 1.5;
            context.stroke();
        });
        if (missing.length > 0) {
            const item = document.createElement('li');
            item.textContent = `${year.year}: missing route positions ${formatPositions(missing)}`;
            routeGapList.appendChild(item);
        }
    });

    const start = project(points[0]);
    context.beginPath();
    context.arc(start.x, start.y, 7, 0, Math.PI * 2);
    context.fillStyle = '#34d399';
    context.fill();
    context.strokeStyle = '#ecfdf5';
    context.lineWidth = 2;
    context.stroke();
    context.fillStyle = '#ecfdf5';
    context.font = 'bold 11px sans-serif';
    context.fillText('Start', start.x + 9, start.y - 8);

    const end = project(points[points.length - 1]);
    context.beginPath();
    context.arc(end.x, end.y, 7, 0, Math.PI * 2);
    context.fillStyle = '#f97373';
    context.fill();
    context.strokeStyle = '#fff1f2';
    context.lineWidth = 2;
    context.stroke();
    context.fillStyle = '#fff1f2';
    context.fillText('End', end.x + 9, end.y - 8);

    routePreviewSelection.textContent = selectedYears.length
        ? `Showing missing positions and gaps for ${selectedYears.map(year => year.year).join(", ")}.`
        : "Select a capture year to show missing positions and large gaps.";
    if (selectedYears.length > 0 && routeGapList.childElementCount === 0) {
        const item = document.createElement('li');
        item.textContent = "No missing positions or gaps over 30 m in the selected year(s).";
        item.className = 'route-gap-none';
        routeGapList.appendChild(item);
    }
}

function createYearCard(year, result) {
    const yearKey = String(year.year);
    const savedOnDisk = Boolean(updateContext &&
        Object.prototype.hasOwnProperty.call(updateContext.years_on_disk || {}, yearKey));
    const offloaded = Boolean(updateContext &&
        Object.prototype.hasOwnProperty.call(updateContext.years_offloaded || {}, yearKey));
    const archived = savedOnDisk || offloaded;
    const card = document.createElement(archived ? 'div' : 'label');
    card.className = `year-card${archived ? ' year-archived' : ''}`;
    const sequence = Array.isArray(year.sequence) ? year.sequence : [];
    const missingIndices = Array.isArray(year.missing_route_indices) ? year.missing_route_indices : [];
    const largeGaps = Array.isArray(year.large_gaps) ? year.large_gaps : [];
    const alternates = Array.isArray(year.alternates) ? year.alternates : [];
    const positionsTotal = Number(year.positions_total) || Number(result.positions_total) || 0;
    const positionsCovered = Number(year.positions_covered) || 0;
    const percentByCount = positionsTotal > 0
        ? Math.floor(positionsCovered * 100 / positionsTotal)
        : 0;
    const monthNames = Array.isArray(year.months)
        ? year.months.map(monthName).filter(Boolean)
        : [];
    const precision = Array.isArray(year.precision) && year.precision.length
        ? year.precision.join(", ")
        : "unknown";
    const missingPositions = missingIndices.length
        ? `Missing: ${missingIndices.length} (${formatPositions(missingIndices)})`
        : "Missing: 0";
    const gapsDetail = largeGaps.length
        ? largeGaps.map(gap => {
            const after = Number(gap.after_route_index);
            const before = Number(gap.before_route_index);
            const positions = Number.isFinite(after) && Number.isFinite(before)
                ? `after position ${after + 1} to ${before + 1}`
                : "between captures";
            return `${positions}: ${formatDistance(gap.meters)}`;
        }).join("; ")
        : "No large gaps";
    const status = displayYearStatus(year, result);

    let checkbox = null;
    if (!archived) {
        checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'year-select';
        checkbox.value = yearKey;
        checkbox.disabled = sequence.length === 0;
        checkbox.setAttribute('aria-label', `Select ${year.year}`);
        checkbox.addEventListener('change', () => {
            card.classList.toggle('year-selected', checkbox.checked);
            updateYearDownloadControls();
            renderRoutePreview();
        });
    }

    const content = document.createElement('div');
    content.className = 'year-card-content';
    const heading = document.createElement('div');
    heading.className = 'year-card-heading';
    const title = document.createElement('strong');
    title.textContent = `${year.year}${monthNames.length ? ` (${monthNames.join(", ")})` : ""}`;
    const badge = document.createElement('span');
    badge.className = `year-status status-${status.toLowerCase().replace(/ /g, '-')}`;
    badge.textContent = status;
    heading.append(title, badge);
    content.appendChild(heading);
    if (archived) {
        const archivedStatus = document.createElement('p');
        archivedStatus.className = 'year-archive-status';
        if (offloaded) {
            archivedStatus.textContent = 'Offloaded ☁ already archived';
        } else {
            const saved = updateContext.years_on_disk[yearKey];
            const incomplete = saved && ['incomplete', 'downloading', 'cancelled'].includes(saved.state);
            archivedStatus.textContent = incomplete
                ? 'Saved — incomplete, use Resume / Repair'
                : 'Saved on disk ✓';
        }
        content.appendChild(archivedStatus);
    }

    const details = [
        `Date precision: ${precision}`,
        `${positionsCovered} of ${positionsTotal} route positions (${percentByCount}%, by count)`,
        `Distance coverage: ${year.percent_by_distance !== null && Number.isFinite(Number(year.percent_by_distance)) ? `${Math.floor(Number(year.percent_by_distance))}% of route distance` : "not available"}`,
        missingPositions,
        `Largest gap: ${formatDistance(year.largest_gap_m)}; ${gapsDetail}`,
        `Extra captures: ${alternates.length}`,
        `Estimated size: ${formatSize(year.est_mb)}`
    ];
    details.forEach(text => {
        const detail = document.createElement('p');
        detail.textContent = text;
        content.appendChild(detail);
    });
    if (checkbox) card.append(checkbox, content);
    else card.appendChild(content);
    return card;
}

function finishPlaceUpdate() {
    updateContext = null;
    historyScanResult = null;
    yearCards.replaceChildren();
    scanSummary.replaceChildren();
    scanResult.classList.add('hidden');
    updateYearDownloadControls();
}

function displayYearStatus(year, result) {
    if (result.destination_reached !== true || year.status === 'scan_incomplete') {
        return "Scan incomplete";
    }
    if (year.status === 'not_found') return "Not found";
    const missing = Array.isArray(year.missing_route_indices) ? year.missing_route_indices : [];
    const gaps = Array.isArray(year.large_gaps) ? year.large_gaps : [];
    const covered = Number(year.positions_covered) || 0;
    const total = Number(year.positions_total) || Number(result.positions_total) || 0;
    if (year.status === 'complete' && total > 0 && missing.length === 0 && gaps.length === 0 && covered === total) {
        return "Complete";
    }
    return "Partial";
}

function formatLookupFailures(failures) {
    return failures.map(failure => {
        const positions = Array.isArray(failure.route_indices)
            ? formatPositions(failure.route_indices)
            : "unknown";
        return `${failure.id || "unknown ID"} at positions ${positions}`;
    }).join("; ");
}

function formatPositions(indices) {
    return indices.map(index => Number.isInteger(Number(index)) ? Number(index) + 1 : index).join(", ");
}

function formatCount(value) {
    const count = Number(value);
    return Number.isFinite(count) ? String(count) : "0";
}

function formatDistance(value) {
    const distance = Number(value);
    if (!Number.isFinite(distance)) return "not available";
    return distance >= 1000 ? `${(distance / 1000).toFixed(2)} km` : `${distance.toFixed(1)} m`;
}

function formatSize(value) {
    const size = Number(value);
    return Number.isFinite(size) ? `${size.toFixed(1)} MB` : "unknown";
}

function monthName(month) {
    const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const number = Number(month);
    return Number.isInteger(number) && number >= 1 && number <= 12 ? names[number - 1] : "";
}

function startProgressPolling() {
    progressBox.classList.remove('hidden');
    downloadWasActive = true;
    btnCancel.disabled = false;
    refreshServerStatus();
}

btnCancel.addEventListener('click', async () => {
    btnCancel.disabled = true;
    try {
        const res = await fetch('/api/cancel', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
            btnCancel.disabled = false;
            alert(data.error || "Could not cancel the running job.");
            return;
        }
        progressText.innerText = data.message;
    } catch (err) {
        btnCancel.disabled = false;
        alert("Server error while cancelling the job.");
    }
});

function updateProgressCounts(counts, total) {
    const count = (name) => {
        const value = Number(counts && counts[name]);
        return Number.isFinite(value) ? value : 0;
    };
    const done = count('done');
    const unavailable = count('unavailable');
    const failed = count('failed');
    const skipped = count('skipped');
    const remaining = Math.max(0, Number(total || 0) - done - unavailable - failed - skipped);

    document.getElementById('count-done').innerText = done;
    document.getElementById('count-unavailable').innerText = unavailable;
    document.getElementById('count-failed').innerText = failed;
    document.getElementById('count-skipped').innerText = skipped;
    document.getElementById('count-remaining').innerText = remaining;
}

function setEngineStatus(state) {
    const pill = document.getElementById('engine-status');
    pill.classList.remove('status-ready', 'status-downloading', 'status-offline');
    if (state === 'downloading') {
        pill.innerText = "Downloading...";
        pill.classList.add('status-downloading');
    } else if (state === 'offline') {
        pill.innerText = "Server Offline";
        pill.classList.add('status-offline');
    } else {
        pill.innerText = "Engine Ready";
        pill.classList.add('status-ready');
    }
}

async function refreshServerStatus() {
    try {
        const res = await fetch('/api/status', { cache: 'no-store' });
        if (!res.ok) throw new Error(`Status request failed: ${res.status}`);
        const st = await res.json();
        activeJob = Boolean(st.active);
        availableDiskBytes = st.free_bytes !== null && Number.isFinite(Number(st.free_bytes))
            ? Number(st.free_bytes)
            : null;
        if (st.kind === 'verify' && st.result && typeof st.tour_name === 'string') {
            const previous = tourVerificationResults.get(st.tour_name);
            if (JSON.stringify(previous) !== JSON.stringify(st.result)) {
                tourVerificationResults.set(st.tour_name, st.result);
                loadTours();
            }
        }
        setEngineStatus(st.active ? 'downloading' : 'ready');
        updateProgressCounts(st.counts, st.total);
        updateYearDownloadControls();
        if ((st.kind === 'history_download' || st.kind === 'history_resume') &&
            st.result && st.result.years) {
            renderHistoryDownloadResults(st.result, st.kind === 'history_resume');
            (Array.isArray(st.finished_tours) ? st.finished_tours : []).forEach(name => {
                if (!seenFinishedTours.has(name)) {
                    seenFinishedTours.add(name);
                    loadTours();
                }
            });
        }

        if (st.active) {
            downloadWasActive = true;
            progressBox.classList.remove('hidden');
            const pct = st.total > 0 ? Math.round((st.current / st.total) * 100) : 0;
            progressText.innerText = st.message;
            progressPercent.innerText = pct + "%";
            progressFill.style.width = pct + "%";
            btnDownload.disabled = true;
            btnDownloadYears.disabled = true;
            btnCancel.disabled = Boolean(st.cancel_requested);
        } else {
            btnDownload.disabled = false;
            btnCancel.disabled = true;
            let finishedUpdate = false;
            if (updateDownloadInProgress && st.kind === 'history_download') {
                updateDownloadInProgress = false;
                updateContext = null;
                finishedUpdate = true;
            }
            updateYearDownloadControls();
            if (downloadWasActive) {
                downloadWasActive = false;
                progressBox.classList.remove('hidden');
                const pct = st.total > 0 ? Math.round((st.current / st.total) * 100) : 0;
                progressText.innerText = st.error ? `Failed: ${st.error}` : st.message;
                progressPercent.innerText = pct + "%";
                progressFill.style.width = pct + "%";
                if (!finishedUpdate) loadTours();
            } else if (finishedUpdate) {
                loadTours();
            }
        }
    } catch (err) {
        setEngineStatus('offline');
    }
}

function renderHistoryDownloadResults(result, isResume = false) {
    const years = result.years || {};
    const entries = Object.entries(years).sort((a, b) => Number(a[0]) - Number(b[0]));
    historyDownloadResults.replaceChildren();
    historyDownloadResults.classList.remove('hidden');

    const heading = document.createElement('h3');
    heading.textContent = isResume
        ? 'Historical Resume Results'
        : 'Historical Download Results';
    historyDownloadResults.appendChild(heading);
    if (entries.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'muted';
        empty.textContent = 'No year downloads were started.';
        historyDownloadResults.appendChild(empty);
        return;
    }

    entries.forEach(([year, details]) => {
        const row = document.createElement('div');
        row.className = 'history-download-result-row';
        const summary = document.createElement('div');
        const title = document.createElement('strong');
        title.textContent = `${year} — ${details.state || 'queued'}`;
        const counts = document.createElement('p');
        counts.textContent =
            `${details.done || 0}/${details.total || 0} saved; ` +
            `${details.unavailable || 0} unavailable; ${details.failed || 0} failed; ` +
            `${details.skipped || 0} skipped`;
        const folder = document.createElement('p');
        folder.textContent = `Folder: ${details.folder || 'not created'}`;
        const start = details.start || {};
        const end = details.end || {};
        const location = document.createElement('p');
        location.textContent = start.lat !== null && start.lat !== undefined &&
            start.lon !== null && start.lon !== undefined &&
            end.lat !== null && end.lat !== undefined &&
            end.lon !== null && end.lon !== undefined &&
            Number.isFinite(Number(start.lat)) && Number.isFinite(Number(start.lon)) &&
            Number.isFinite(Number(end.lat)) && Number.isFinite(Number(end.lon))
            ? `Route: ${Number(start.lat).toFixed(5)}, ${Number(start.lon).toFixed(5)} → ` +
              `${Number(end.lat).toFixed(5)}, ${Number(end.lon).toFixed(5)}`
            : 'Route coordinates unavailable.';
        summary.append(title, counts, folder, location);
        row.appendChild(summary);
        if (details.folder && Number(details.done) > 0) {
            const openButton = document.createElement('button');
            openButton.type = 'button';
            openButton.className = 'btn primary small';
            openButton.textContent = 'Open in Viewer';
            openButton.addEventListener('click', () => openViewer(details.folder));
            row.appendChild(openButton);
        }
        historyDownloadResults.appendChild(row);
    });
}

async function loadTours() {
    try {
        const res = await fetch('/api/tours');
        const data = await readJsonResponse(res);
        if (!res.ok) throw new Error(data.error || `Could not load tours (HTTP ${res.status}).`);
        const tours = Array.isArray(data.tours) ? data.tours : [];
        const offloaded = Array.isArray(data.offloaded) ? data.offloaded : [];
        const catalog = data.catalog || { state: 'missing', count: 0, dirty: false };
        await settingsReadyPromise;
        savedToursOnDisk = tours;
        savedToursOffloaded = offloaded;
        renderCatalogTools(catalog, offloaded);
        if (!catalogSyncChecked) {
            catalogSyncChecked = true;
            if (catalog.dirty && catalog.state !== 'damaged') {
                await settingsReadyPromise;
                if (!document.body.classList.contains('read-only')) {
                    try {
                        const syncResponse = await fetch('/api/catalog/sync', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({})
                        });
                        const syncData = await readJsonResponse(syncResponse);
                        if (syncResponse.ok && syncData.ok) {
                            await loadTours();
                            return;
                        }
                        console.warn("Could not sync the tour catalog.", syncData.error || syncResponse.status);
                    } catch (error) {
                        console.warn("Could not sync the tour catalog.", error);
                    }
                }
            }
        }
        renderTours(tours, offloaded);
        setupDynamicBackground(tours);
    } catch (err) {
        toursList.replaceChildren();
        const message = document.createElement('p');
        message.className = 'muted';
        message.textContent = 'Failed to load tours.';
        toursList.appendChild(message);
    }
}

function renderCatalogTools(catalog, offloaded) {
    const count = Number.isFinite(Number(catalog.count)) ? Number(catalog.count) : 0;
    catalogStatusLine.textContent = `Catalog: ${count} tours, ${offloaded.length} offloaded`;
    catalogDamagedWarning.classList.toggle('hidden', catalog.state !== 'damaged');
    const readOnly = document.body.classList.contains('read-only');
    catalogImportButton.hidden = readOnly;
    catalogRepairButton.hidden = readOnly;
}

function updateLibraryQuery(query) {
    libraryQuery = query;
    renderTours(savedToursOnDisk, savedToursOffloaded);
}

function clearLibrarySearch() {
    librarySearch.value = '';
    updateLibraryQuery('');
    librarySearch.focus();
}

function importCatalogFile(file) {
    if (file.size > 5 * 1024 * 1024) {
        alert('Catalog files must be no larger than 5 MB.');
        return;
    }

    const reader = new FileReader();
    reader.onerror = () => alert('Could not read the selected catalog file.');
    reader.onload = async () => {
        let documentData;
        try {
            documentData = JSON.parse(String(reader.result));
        } catch (error) {
            alert(`Invalid catalog JSON: ${error.message}`);
            return;
        }

        try {
            const response = await fetch('/api/catalog/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ document: documentData })
            });
            const data = await readJsonResponse(response);
            if (!response.ok || !data.ok) {
                throw new Error(data.error || `Catalog import failed (HTTP ${response.status}).`);
            }
            const summary = `Added ${data.added}, kept ${data.kept_local} local, skipped ${data.skipped}`;
            catalogImportResult.textContent = summary;
            alert(summary);
            await loadTours();
        } catch (error) {
            alert(error.message || 'Could not import catalog.');
        }
    };
    reader.readAsText(file);
}

async function repairCatalog() {
    catalogRepairButton.disabled = true;
    let repaired = false;
    try {
        const repairResponse = await fetch('/api/catalog/repair', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'move_aside' })
        });
        const repairData = await readJsonResponse(repairResponse);
        if (!repairResponse.ok || !repairData.ok) {
            throw new Error(repairData.error || `Catalog repair failed (HTTP ${repairResponse.status}).`);
        }
        repaired = true;
        const syncResponse = await fetch('/api/catalog/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        const syncData = await readJsonResponse(syncResponse);
        if (!syncResponse.ok || !syncData.ok) {
            throw new Error(syncData.error || `Catalog sync failed (HTTP ${syncResponse.status}).`);
        }
        catalogSyncChecked = true;
    } catch (error) {
        alert(error.message || 'Could not repair catalog.');
    } finally {
        if (repaired) await loadTours();
        catalogRepairButton.disabled = false;
    }
}

// ডাইনামিক ব্যাকগ্রাউন্ড স্লাইডশো (সেভ করা ট্যুরগুলোর ছবি থেকে অটোমেটিক চলবে)
async function setupDynamicBackground(tours) {
    let rawSlides = [];
    try {
        const res = await fetch('/api/backgrounds');
        const data = await res.json();
        if (data.images && data.images.length > 0) {
            rawSlides = data.images;
        }
    } catch (e) {}

    if (rawSlides.length === 0) {
        tours.forEach(t => {
            if (t.count >= 1) rawSlides.push(`/tours/${encodeURIComponent(t.name)}/pano_001.jpg`);
            if (t.count >= 15) rawSlides.push(`/tours/${encodeURIComponent(t.name)}/pano_015.jpg`);
        });
    }

    const bgLayer = document.getElementById('dynamic-bg-layer');
    if (!bgLayer || rawSlides.length === 0) return;

    // শুধু যেসব ছবি ব্রাউজারে সঠিকভাবে লোড হবে, সেগুলোই স্লাইডশোতে নেবে (কালো স্ক্রিন প্রতিরোধ)
    const validUrls = [];
    rawSlides.forEach(src => {
        const encoded = src.startsWith('/tours/') ? src : encodeURI(src);
        const img = new Image();
        img.onload = () => {
            validUrls.push(encoded);
            if (validUrls.length === 1) {
                bgLayer.style.backgroundImage = `url("${validUrls[0]}")`;
            }
        };
        img.src = encoded;
    });

    if (bgInterval) clearInterval(bgInterval);
    bgInterval = setInterval(() => {
        if (validUrls.length > 1) {
            bgIndex = (bgIndex + 1) % validUrls.length;
            bgLayer.style.backgroundImage = `url("${validUrls[bgIndex]}")`;
        }
    }, bgSlideIntervalMs);
}

function renderTours(tours, offloaded = []) {
    const readOnly = document.body.classList.contains('read-only');
    const items = [
        ...tours.map(tour => ({ ...tour, offloaded: false })),
        ...offloaded.map(entry => ({ ...entry, name: entry.key, offloaded: true }))
    ];
    const filteredItems = SearchCore.filterItems(items, libraryQuery);
    libraryCount.textContent = `${filteredItems.length} of ${items.length}`;
    toursList.replaceChildren();
    const el = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };

    if (filteredItems.length === 0) {
        const message = el(
            'p',
            'muted',
            libraryQuery.trim()
                ? 'No matching tours.'
                : 'No saved tours yet. Paste links above to create your first tour!'
        );
        toursList.appendChild(message);
        if (libraryQuery.trim()) {
            const clearButton = el('button', 'btn secondary small', 'Clear search');
            clearButton.type = 'button';
            clearButton.addEventListener('click', clearLibrarySearch);
            toursList.appendChild(clearButton);
        }
        return;
    }

    const placeGroups = new Map();
    filteredItems.forEach(tour => {
        if (tour.capture_year == null) return;
        const placeKey = typeof tour.place_key === 'string' && tour.place_key
            ? tour.place_key
            : null;
        if (!placeKey) return;
        const label = typeof tour.place_name === 'string' && tour.place_name.trim()
            ? tour.place_name.trim()
            : String(tour.name || tour.key || '').replace(/__\d{4}$/, '').replace(/_/g, ' ').trim();
        const group = placeGroups.get(placeKey) || { label, count: 0 };
        group.count += 1;
        placeGroups.set(placeKey, group);
    });
    const placeGroupCards = new Map();

    filteredItems.forEach(t => {
        const isYearTour = t.capture_year != null;
        const isOffloaded = Boolean(t.offloaded);
        const fallbackName = t.name || t.key;
        const placeKey = typeof t.place_key === 'string' && t.place_key
            ? t.place_key
            : null;
        let cardContainer = toursList;
        const placeGroup = isYearTour && placeKey ? placeGroups.get(placeKey) : null;
        if (placeGroup && placeGroup.count > 1) {
            if (!placeGroupCards.has(placeKey)) {
                const group = el('section', 'tour-place-group');
                const groupHeader = el('div', 'tour-place-header');
                const heading = el(
                    'button',
                    'tour-place-heading section-toggle',
                    `${placeGroup.label} (${placeGroup.count} years)`
                );
                heading.type = 'button';
                if (!readOnly) {
                    const updateButton = el('button', 'btn secondary small', 'Update');
                    updateButton.type = 'button';
                    updateButton.title = 'Update / Check New Years for this place';
                    updateButton.addEventListener('click', () => checkNewYears(t));
                    groupHeader.append(heading, updateButton);
                } else {
                    groupHeader.appendChild(heading);
                }
                const cards = el('div', 'tour-place-grid');
                group.append(groupHeader, cards);
                toursList.appendChild(group);
                UiState.makeCollapsible(
                    `place:${placeKey}`,
                    heading,
                    cards,
                    false,
                    Boolean(libraryQuery.trim())
                );
                placeGroupCards.set(placeKey, cards);
            }
            cardContainer = placeGroupCards.get(placeKey);
        }

        const card = el('div', `tour-item${isOffloaded ? ' is-offloaded' : ''}`);
        const meta = el('div', 'tour-meta');
        const verification = isOffloaded ? null : tourVerificationResults.get(t.name);
        const isIncomplete = !isOffloaded && (
            t.incomplete === true ||
            (Object.prototype.hasOwnProperty.call(t, 'state') && t.state !== 'complete') ||
            (verification && verification.resumable)
        );
        const cardTitle = isYearTour
            ? `${t.place_name || fallbackName} — ${t.capture_year}`
            : (isOffloaded ? t.key : (t.place_name || t.name));
        meta.appendChild(el('h3', '', cardTitle));
        if (isOffloaded) {
            meta.appendChild(el('span', 'badge-offloaded', 'Offloaded / Not on Disk'));
        }
        if (isIncomplete) {
            meta.appendChild(el('span', 'tour-state-badge', 'Incomplete'));
        }

        const stats = el('div', 'tour-stats');
        const imageCount = isOffloaded ? t.image_count : t.count;
        const sizeMb = isOffloaded
            ? (Number.isFinite(t.size_bytes) ? `${(t.size_bytes / (1024 * 1024)).toFixed(1)} MB` : 'Unknown')
            : `${t.size_mb} MB`;
        [['Images', imageCount == null ? 'Unknown' : imageCount], ['Size', sizeMb]].forEach(([label, value]) => {
            const item = el('span', '', `${label}: `);
            item.appendChild(el('strong', '', String(value)));
            stats.appendChild(item);
        });
        if (Number.isInteger(t.zoom_level)) {
            stats.appendChild(el('span', 'tour-quality-indicator', `Z${t.zoom_level}`));
        }
        if (t.has_view_copies === true || t.view_copies_complete === true) {
            stats.appendChild(el('span', 'tour-copy-indicator', '8K Copy ✓'));
        }
        if (!isOffloaded && typeof t.backup_note === 'string' && t.backup_note.trim()) {
            stats.appendChild(el('span', 'badge-backed-up', 'Backed up ✓'));
        }
        if (!isOffloaded && t.end_lat != null && t.end_lon != null) {
            const link = el('a', '', 'View End Point on Map ↗');
            link.href = `https://www.google.com/maps/@${Number(t.end_lat)},${Number(t.end_lon)},3a,75y,0h,90t/data=!3m6!1e1!3m4!1s!2e0!7i16384!8i8192`;
            link.target = '_blank';
            link.rel = 'noopener';
            link.style.color = '#60a5fa';
            link.style.textDecoration = 'none';
            stats.appendChild(link);
        }
        meta.appendChild(stats);
        if (typeof t.note === 'string' && t.note.trim()) {
            meta.appendChild(el('div', 'tour-note', `Note: ${t.note.trim()}`));
        }
        if (!isOffloaded && typeof t.backup_note === 'string' && t.backup_note.trim()) {
            meta.appendChild(el('div', 'tour-note', `Backup: ${t.backup_note.trim()}`));
        }
        if (isOffloaded) {
            if (t.backup_note) meta.appendChild(el('p', 'offloaded-detail', `Backup: ${t.backup_note}`));
            if (t.offloaded_at) meta.appendChild(el('p', 'offloaded-detail', `Offloaded ${t.offloaded_at}`));
            if (typeof t.fingerprint === 'string' && t.fingerprint) {
                meta.appendChild(el('p', 'offloaded-detail', `Fingerprint: ${t.fingerprint.slice(0, 8)}`));
            }
        }

        const actions = el('div', 'tour-actions');
        const button = (label, style, onClick) => {
            const node = el('button', `btn ${style} small`, label);
            node.type = 'button';
            node.addEventListener('click', onClick);
            actions.appendChild(node);
            return node;
        };
        if (!readOnly && isIncomplete) {
            const resumeButton = button(
                'Resume / Repair',
                'secondary',
                () => resumeHistoryTour(t.name, resumeButton)
            );
            resumeButton.disabled = activeJob;
        }
        const moreButton = readOnly ? null : el('button', 'btn small secondary actions-more', '⋯');
        if (moreButton) {
            moreButton.type = 'button';
            moreButton.setAttribute('aria-label', `More actions for ${fallbackName}`);
            actions.appendChild(moreButton);
        }
        if (isOffloaded) {
            const viewerButton = button('Open Viewer', 'primary', () => {});
            viewerButton.disabled = true;
            viewerButton.title = 'Not on this disk';
        } else {
            button('Open Viewer', 'primary', () => openViewer(t.name));
        }
        if (moreButton) {
            attachActionsMenu(moreButton, () => buildMenuItems(t, activeJob, moreButton));
        }

        card.append(meta, actions);
        if (verification) {
            const result = el(
                'div',
                `verify-result ${verification.healthy ? 'verify-result-success' : 'verify-result-error'}`
            );
            if (verification.cancelled) {
                result.appendChild(el(
                    'p', '',
                    `Verification cancelled after ${verification.checked_images} of ${verification.image_count} images.`
                ));
            } else if (verification.healthy) {
                result.appendChild(el(
                    'p', '',
                    `Verified: All ${verification.image_count} images and metadata are healthy`
                ));
            } else {
                result.appendChild(el(
                    'p', 'verify-result-heading',
                    `Verification found ${(verification.issues || []).length} issue(s):`
                ));
                const issueList = el('ul', 'verify-issues');
                (verification.issues || []).forEach(issue => {
                    issueList.appendChild(el('li', '', `${issue.file}: ${issue.message}`));
                });
                result.appendChild(issueList);
            }
            if (verification.resumable) {
                result.appendChild(el(
                    'p', 'verify-resume-hint',
                    'This tour is resumable. Use the separate “Resume / Repair” button to repair it.'
                ));
            }
            card.appendChild(result);
        }
        cardContainer.appendChild(card);
    });
}

function buildMenuItems(t, currentJobActive, moreButton) {
    if (t.offloaded) {
        const notOnDisk = { disabled: true, title: 'Not on this disk' };
        const items = [
            { label: 'Verify', ...notOnDisk },
            { label: 'Make View Copies', ...notOnDisk },
            { label: 'Extend (+)', ...notOnDisk },
            { label: 'Trim (−)', ...notOnDisk },
            { label: 'Folder', ...notOnDisk },
            { label: 'Rename', ...notOnDisk },
            {
                label: 'Edit route note…',
                onSelect: () => editRouteNote(t)
            },
            {
                label: 'Edit backup note…',
                onSelect: () => editBackupNote(t)
            },
            {
                label: 'Remove from Catalog',
                danger: true,
                separatorBefore: true,
                onSelect: () => requestRemoval(t)
            }
        ];
        if (t.capture_year != null) {
            items.splice(items.length - 1, 0, {
                label: 'Update / Check New Years',
                onSelect: () => checkNewYears(t)
            });
        }
        return items;
    }

    const hasViewCopies = Boolean(t.has_view_copies);
    const needsViewCopies = Boolean(t.needs_view_copies);
    const viewCopyReady = !hasViewCopies && !needsViewCopies;
    const items = [
        {
            label: 'Verify',
            disabled: currentJobActive,
            onSelect: () => verifyTour(t.name, moreButton)
        },
        {
            label: hasViewCopies ? 'Delete View Copies' : (needsViewCopies ? 'Make View Copies' : '8K Ready'),
            disabled: viewCopyReady,
            title: viewCopyReady ? 'All master images are 8192px wide or smaller.' : undefined,
            onSelect: () => toggleViewCopies(t.name, moreButton, hasViewCopies)
        }
    ];
    if (t.capture_year == null) {
        items.push({
            label: 'Extend (+)',
            onSelect: () => extendTour(t.name)
        });
    }
    items.push(
        {
            label: 'Trim (−)',
            disabled: t.count <= 1,
            title: t.count <= 1 ? 'Tours must keep at least one image' : undefined,
            onSelect: () => openTrimModal(t.name, t.count)
        },
        {
            label: 'Folder',
            onSelect: () => openTourFolder(t.name, moreButton)
        },
        {
            label: 'Rename',
            onSelect: () => {
                const sourceName = typeof t.place_name === 'string' && t.place_name.trim()
                    ? t.place_name
                    : t.displayName || t.name || t.key || '';
                const displayName = String(sourceName)
                    .replace(/__\d{4}$/, '')
                    .replace(/_/g, ' ')
                    .trim();
                renameTour(t.name, displayName);
            }
        }
    );
    items.push({
        label: 'Edit route note…',
        onSelect: () => editRouteNote(t)
    });
    items.push({
        label: 'Edit backup note…',
        onSelect: () => editBackupNote(t)
    });
    if (t.capture_year != null) {
        items.push({
            label: 'Update / Check New Years',
            separatorBefore: true,
            onSelect: () => checkNewYears(t)
        });
    }
    items.push(
        {
            label: 'Offload / Remove from Disk (Keep in Catalog)',
            danger: true,
            separatorBefore: true,
            onSelect: () => requestRemoval({ ...t, removalAction: 'offload' })
        },
        {
            label: 'Delete Permanently (Disk + Catalog)',
            danger: true,
            onSelect: () => requestRemoval({ ...t, removalAction: 'delete' })
        }
    );
    return items;
}

async function editRouteNote(t) {
    const note = prompt('Route note (up to 1000 characters):', t.note || '');
    if (note === null) return;
    if (note.length > 1000) {
        alert('Route notes must be 1000 characters or fewer.');
        return;
    }
    try {
        const response = await fetch('/api/catalog/note', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: t.name, note })
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not update route note (HTTP ${response.status}).`);
        }
        await loadTours();
    } catch (error) {
        alert(error.message || 'Could not update route note.');
    }
}

async function editBackupNote(t) {
    const note = prompt('Backup note (up to 1000 characters):', t.backup_note || '');
    if (note === null) return;
    if (note.length > 1000) {
        alert('Backup notes must be 1000 characters or fewer.');
        return;
    }
    try {
        const response = await fetch('/api/catalog/note', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: t.key || t.name, backup_note: note })
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not update backup note (HTTP ${response.status}).`);
        }
        await loadTours();
    } catch (error) {
        alert(error.message || 'Could not update backup note.');
    }
}

async function checkNewYears(t) {
    const tourName = t.name || t.key;
    try {
        const response = await fetch(`/api/place-route?name=${encodeURIComponent(tourName)}`, {
            cache: 'no-store'
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not load the saved route (HTTP ${response.status}).`);
        }

        const backdrop = document.createElement('div');
        backdrop.className = 'modal-backdrop place-route-backdrop';
        const card = document.createElement('section');
        card.className = 'card modal-card place-route-modal';
        card.setAttribute('role', 'dialog');
        card.setAttribute('aria-modal', 'true');
        card.setAttribute('aria-labelledby', 'place-route-title');
        const title = document.createElement('h2');
        title.id = 'place-route-title';
        title.textContent = `Update / Check New Years — ${data.place_name}`;
        card.appendChild(title);

        const pointSummary = point => {
            if (!point || !Number.isFinite(Number(point.lat)) || !Number.isFinite(Number(point.lon))) {
                return 'Unavailable';
            }
            return `${Number(point.lat).toFixed(5)}, ${Number(point.lon).toFixed(5)}`;
        };
        const summary = document.createElement('div');
        summary.className = 'place-route-summary';
        [
            ['Start', pointSummary(data.start)],
            [`Via (${Array.isArray(data.via) ? data.via.length : 0})`,
                Array.isArray(data.via) && data.via.length
                    ? data.via.map(pointSummary).join(' → ')
                    : 'None'],
            ['End', pointSummary(data.end)]
        ].forEach(([label, value]) => {
            const row = document.createElement('p');
            const strong = document.createElement('strong');
            strong.textContent = `${label}: `;
            const detail = document.createElement('span');
            detail.textContent = value;
            row.append(strong, detail);
            summary.appendChild(row);
        });
        card.appendChild(summary);

        const sourceNote = document.createElement('p');
        sourceNote.className = data.source === 'endpoints_only'
            ? 'place-route-source place-route-warning'
            : 'place-route-source';
        sourceNote.textContent = data.source === 'saved_via'
            ? 'Using the route points saved with your tour.'
            : data.source === 'sampled_route'
                ? 'Using points sampled from your saved route.'
                : 'Only start and end were saved; the route between them may differ from your original.';
        card.appendChild(sourceNote);

        const years = document.createElement('div');
        years.className = 'place-route-years';
        const yearsHeading = document.createElement('strong');
        yearsHeading.textContent = 'Already archived: ';
        years.appendChild(yearsHeading);
        const yearLabels = [];
        Object.keys(data.years_on_disk || {}).forEach(year => yearLabels.push(`✓ ${year}`));
        Object.keys(data.years_offloaded || {}).forEach(year => yearLabels.push(`☁ ${year}`));
        const yearsText = document.createElement('span');
        yearsText.textContent = yearLabels.length ? yearLabels.join(', ') : 'None';
        years.appendChild(yearsText);
        card.appendChild(years);

        const actions = document.createElement('div');
        actions.className = 'modal-actions place-route-actions';
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'btn secondary';
        cancel.textContent = 'Cancel';
        const scan = document.createElement('button');
        scan.type = 'button';
        scan.className = 'btn primary';
        scan.textContent = 'Scan route';
        actions.append(cancel, scan);
        card.appendChild(actions);
        backdrop.appendChild(card);
        document.body.appendChild(backdrop);

        const close = () => backdrop.remove();
        cancel.addEventListener('click', close);
        backdrop.addEventListener('click', event => {
            if (event.target === backdrop) close();
        });
        scan.addEventListener('click', () => {
            document.getElementById('tour-name').value = data.place_name || '';
            document.getElementById('start-link').value = data.start ? data.start.link : '';
            document.getElementById('end-link').value = data.end ? data.end.link : '';
            document.getElementById('route-note').value = data.note || '';
            viaPointLinks.replaceChildren();
            (Array.isArray(data.via) ? data.via : []).forEach(point => {
                if (point && typeof point.link === 'string') addViaPointRow(point.link);
            });
            updateContext = {
                place_key: data.place_key,
                place_name: data.place_name,
                years_on_disk: data.years_on_disk || {},
                years_offloaded: data.years_offloaded || {}
            };
            updateDownloadInProgress = false;
            close();
            btnScan.click();
        });
        scan.focus();
    } catch (error) {
        alert(error.message || 'Could not load the saved route.');
    }
}

async function requestRemoval(t) {
    const isOffloaded = Boolean(t.offloaded);
    const action = isOffloaded ? 'catalog' : t.removalAction;
    const name = t.name || t.key;
    let confirmation;

    if (action === 'offload') {
        confirmation = await askTypedConfirm({
            title: `Offload "${name}" from this computer?`,
            lines: [
                `This deletes the folder (${t.count} images, ${t.size_mb} MB) from this disk. A record stays in the catalog.`,
                'Only continue if you already copied this folder to your cloud or another disk. StreetView Studio cannot bring it back.'
            ],
            phrase: 'DELETE TOUR',
            withNote: 'Where is your backup? (optional)',
            noteValue: t.backup_note || '',
            confirmLabel: 'Offload (remove from disk)'
        });
    } else if (action === 'delete') {
        confirmation = await askTypedConfirm({
            title: `Delete "${name}" permanently?`,
            lines: ['The folder and its catalog record will be erased. This cannot be undone.'],
            phrase: 'DELETE TOUR',
            confirmLabel: 'Delete permanently'
        });
    } else {
        confirmation = await askTypedConfirm({
            title: `Remove "${name}" from the catalog?`,
            lines: ['Nothing is deleted from disk (this tour is not on this disk). The catalog will forget it.'],
            phrase: 'DELETE TOUR',
            confirmLabel: 'Remove from catalog'
        });
    }
    if (!confirmation.confirmed) return;

    const endpoint = isOffloaded ? '/api/catalog/remove' : '/api/tour/remove';
    const payload = isOffloaded
        ? { key: t.key, confirm: 'DELETE TOUR' }
        : {
            name,
            action,
            confirm: 'DELETE TOUR',
            backup_note: confirmation.note
        };
    try {
        const response = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            if (response.status === 409 && data.code === 'catalog_damaged') {
                alert('The catalog file is damaged; use Repair in the catalog panel first');
            } else {
                alert(data.error || `Removal failed (HTTP ${response.status}).`);
            }
            return;
        }
        if (data.stage === 'partial') {
            alert(`Removal is staged, but some files remain in ${data.leftover || 'a hidden folder'}. They will be cleaned at the next start.`);
        }
        await loadTours();
    } catch (error) {
        alert(error.message || 'Removal failed.');
    }
}

async function verifyTour(tourName, button) {
    button.disabled = true;
    let jobStarted = false;
    try {
        const response = await fetch('/api/verify', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: tourName })
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not verify ${tourName} (HTTP ${response.status}).`);
        }
        tourVerificationResults.delete(tourName);
        const oldResult = button.closest('.tour-item').querySelector('.verify-result');
        if (oldResult) oldResult.remove();
        jobStarted = true;
        activeJob = true;
        startProgressPolling();
    } catch (error) {
        alert(error.message);
    } finally {
        if (!jobStarted) button.disabled = false;
    }
}

async function toggleViewCopies(tourName, button, hasViewCopies) {
    const deleting = hasViewCopies;
    const prompt = deleting
        ? `Delete viewing copies for "${tourName}"? Full-resolution master images will remain.`
        : `Create 8K viewing copies for "${tourName}"? The full-resolution master images will remain.`;
    if (!window.confirm(prompt)) return;

    button.disabled = true;
    let jobStarted = false;
    try {
        const endpoint = deleting ? '/api/delete-view-copies' : '/api/view-copies';
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: tourName })
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
            alert(data.error || (deleting ? "Could not delete viewing copies." : "Could not start viewing-copy generation."));
            return;
        }
        if (deleting) {
            await loadTours();
        } else {
            jobStarted = true;
            startProgressPolling();
        }
    } catch (err) {
        alert(deleting ? "Server error while deleting viewing copies." : "Server error while creating viewing copies.");
    } finally {
        if (!jobStarted) button.disabled = false;
    }
}

async function resumeHistoryTour(tourName, button) {
    button.disabled = true;
    try {
        const response = await fetch('/api/history/resume', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: tourName })
        });
        const data = await readJsonResponse(response);
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not resume ${tourName} (HTTP ${response.status}).`);
        }
        historyDownloadResults.replaceChildren();
        historyDownloadResults.classList.remove('hidden');
        startProgressPolling();
    } catch (error) {
        alert(error.message);
        button.disabled = false;
    }
}

function openViewer(tourName) {
    window.open(`viewer.html?tour=${encodeURIComponent(tourName)}`, '_blank');
}

async function openTourFolder(tourName, button) {
    button.disabled = true;
    try {
        const response = await fetch('/api/open-folder', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: tourName })
        });
        const data = await response.json();
        if (!response.ok || !data.ok) {
            throw new Error(data.error || `Could not open folder (HTTP ${response.status}).`);
        }
    } catch (error) {
        alert(error.message || 'Could not open the tour folder.');
    } finally {
        button.disabled = false;
    }
}

function extendTour(tourName) {
    extendingTourName = tourName;
    document.getElementById('extend-modal-title').innerText = `Extend "${tourName}"`;
    document.getElementById('extend-direction').value = 'forward';
    document.getElementById('extend-end-link').value = "";
    updateExtendTargetLabel();
    document.getElementById('extend-modal').classList.remove('hidden');
}

document.getElementById('btn-extend-cancel').addEventListener('click', () => {
    document.getElementById('extend-modal').classList.add('hidden');
});

document.getElementById('btn-extend-confirm').addEventListener('click', async () => {
    const extra = parseInt(document.getElementById('extend-count').value, 10) || 20;
    const endLink = document.getElementById('extend-end-link').value.trim();
    const direction = document.getElementById('extend-direction').value;
    document.getElementById('extend-modal').classList.add('hidden');

    try {
        const endpoint = direction === 'backward' ? '/api/prepend' : '/api/extend';
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: extendingTourName, extra, end_link: endLink })
        });
        const data = await res.json();
        if (!data.ok) {
            alert(data.error || "Failed to extend tour.");
        } else {
            startProgressPolling();
        }
    } catch (err) {
        alert("Server error.");
    }
});

function updateExtendTargetLabel() {
    const backward = document.getElementById('extend-direction').value === 'backward';
    document.getElementById('extend-target-label').innerText = backward
        ? "Target Start Link (Optional — recommended if there is a junction/turn behind the start)"
        : "Target End Link (Optional — recommended if there is a junction/turn ahead)";
}

document.getElementById('extend-direction').addEventListener('change', updateExtendTargetLabel);

async function renameTour(oldName, displayName = oldName) {
    const newName = prompt("Enter new name for this tour:", displayName);
    if (!newName || newName.trim() === displayName) return;

    const res = await fetch('/api/rename', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ old_name: oldName, new_name: newName.trim() })
    });
    const data = await res.json();
    if (!data.ok) alert(data.error || "Rename failed.");
    else loadTours();
}

function openTrimModal(name, count) {
    if (count <= 1) {
        alert("Cannot trim an image. Tours must keep at least one image.");
        return;
    }
    trimmingTourName = name;
    trimmingTourCount = count;
    document.getElementById('trim-modal-title').innerText = `Trim "${name}"`;
    document.getElementById('trim-modal').classList.remove('hidden');
}

document.getElementById('btn-trim-cancel').addEventListener('click', () => {
    document.getElementById('trim-modal').classList.add('hidden');
});

async function confirmTrim(side) {
    const pointName = side === 'first' ? 'First Point (Start)' : 'Last Point (End)';
    if (!confirm(`Permanently delete the ${pointName} panorama image from "${trimmingTourName}"?\n\nThis action cannot be undone.`)) {
        return;
    }

    try {
        const res = await fetch('/api/trim', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: trimmingTourName, side })
        });
        const data = await res.json();
        document.getElementById('trim-modal').classList.add('hidden');
        if (!data.ok) {
            alert(data.error || "Could not trim the selected image.");
        } else {
            loadTours();
        }
    } catch (err) {
        alert("Server error.");
    }
}

document.getElementById('btn-trim-first').addEventListener('click', () => confirmTrim('first'));
document.getElementById('btn-trim-last').addEventListener('click', () => confirmTrim('last'));

async function loadSettings() {
    try {
        const res = await fetch('/api/config');
        const data = await res.json();
        if (!data.ok) return;
        if (data.capabilities && typeof data.capabilities === 'object') {
            const readOnly = data.capabilities.read_only === true;
            document.body.classList.toggle('read-only', readOnly);
            catalogImportButton.hidden = readOnly;
            catalogRepairButton.hidden = readOnly;
            document.getElementById('btn-browse-folder').hidden =
                data.capabilities.folder_picker === false;
        }
        applySettingsToModal(data.config);
        bgSlideIntervalMs = data.config.bg_slide_interval_ms;
    } catch (err) {}
}

function applySettingsToModal(config) {
    document.getElementById('settings-tours-directory').value = config.tours_directory;
    document.getElementById('settings-bg-interval').value = config.bg_slide_interval_ms;
    document.getElementById('settings-zen-timeout').value = config.zen_mode_timeout_ms;
    document.getElementById('settings-default-zoom').value = String(config.default_zoom_level);
    activeDefaultZoomLevel = Number(config.default_zoom_level);
    updateScanQuality();
}

function updateScanQuality() {
    const zoomLevel = zoomQualityNames[activeDefaultZoomLevel] ? activeDefaultZoomLevel : 5;
    scanQuality.textContent = `Quality: Zoom ${zoomLevel} - ${zoomQualityNames[zoomLevel]}`;
    scanQualityWarning.classList.toggle('hidden', zoomLevel >= 5);
}

document.getElementById('btn-settings').addEventListener('click', () => {
    document.getElementById('settings-modal').classList.remove('hidden');
    loadAudioSettings().catch(error => {
        alert(`Could not load audio files: ${error.message}`);
    });
});

document.getElementById('btn-settings-cancel').addEventListener('click', () => {
    document.getElementById('settings-modal').classList.add('hidden');
});

document.getElementById('btn-browse-folder').addEventListener('click', async () => {
    const browseButton = document.getElementById('btn-browse-folder');
    browseButton.disabled = true;
    try {
        const res = await fetch('/api/browse-folder');
        const data = await res.json();
        if (res.status === 501) {
            alert(data.error || "A folder dialog is not available here. Type the path instead.");
            return;
        }
        if (data.ok && data.path) {
            document.getElementById('settings-tours-directory').value = data.path;
        } else if (!data.cancelled) {
            alert(data.error || "Could not open the folder picker.");
        }
    } catch (err) {
        alert("Server error.");
    } finally {
        browseButton.disabled = false;
    }
});

document.getElementById('btn-settings-save').addEventListener('click', async () => {
    const payload = {
        tours_directory: document.getElementById('settings-tours-directory').value.trim(),
        bg_slide_interval_ms: parseInt(document.getElementById('settings-bg-interval').value, 10),
        zen_mode_timeout_ms: parseInt(document.getElementById('settings-zen-timeout').value, 10),
        default_zoom_level: parseInt(document.getElementById('settings-default-zoom').value, 10)
    };

    try {
        const res = await fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!data.ok) {
            alert(data.error || "Could not save settings.");
            return;
        }
        bgSlideIntervalMs = data.config.bg_slide_interval_ms;
        applySettingsToModal(data.config);
        document.getElementById('settings-modal').classList.add('hidden');
        loadTours();
    } catch (err) {
        alert("Server error.");
    }
});

async function loadAudioSettings() {
    const status = document.getElementById('settings-audio-status');
    status.textContent = 'Loading audio files...';
    status.classList.remove('error', 'success');
    try {
        const res = await fetch('/api/audio', { cache: 'no-store' });
        const data = await readAudioResponse(res, 'Audio list request');
        if (!res.ok) throw new Error(data.error || `Audio list request failed (HTTP ${res.status}).`);
        if (!data || !Array.isArray(data.files) ||
            data.files.some(filename => typeof filename !== 'string')) {
            throw new Error('Audio list response did not contain a valid file list.');
        }
        renderAudioSettings(data);
        status.textContent = data.files.length ? '' : 'No ambient audio uploaded yet.';
        return data;
    } catch (error) {
        status.textContent = error.message || 'Could not load audio files.';
        status.classList.add('error');
        throw error;
    }
}

async function readAudioResponse(response, action) {
    try {
        return await response.json();
    } catch (error) {
        throw new Error(`${action} returned an invalid response (HTTP ${response.status}).`);
    }
}

function renderAudioSettings(data) {
    const select = document.getElementById('settings-audio-select');
    const files = Array.isArray(data.files) ? data.files : [];
    select.replaceChildren();
    if (files.length === 0) {
        select.add(new Option('No audio files', ''));
    } else {
        files.forEach(filename => select.add(new Option(filename, filename)));
    }
    select.value = data.selected || '';
    document.getElementById('settings-audio-current').textContent = data.selected || 'None';
    document.getElementById('btn-audio-select').disabled = !select.value || select.value === data.selected;
    document.getElementById('btn-audio-remove').disabled = !select.value;
}

document.getElementById('settings-audio-select').addEventListener('change', (event) => {
    const current = document.getElementById('settings-audio-current').textContent;
    document.getElementById('btn-audio-select').disabled =
        !event.target.value || event.target.value === current;
    document.getElementById('btn-audio-remove').disabled = !event.target.value;
});

document.getElementById('btn-audio-select').addEventListener('click', async () => {
    const filename = document.getElementById('settings-audio-select').value;
    if (!filename) return;
    await postAudioAction('/api/select-audio', { filename }, 'Selected ambient audio.');
});

document.getElementById('btn-audio-upload').addEventListener('click', async () => {
    const input = document.getElementById('settings-audio-file');
    const file = input.files[0];
    if (!file) {
        const message = 'Choose an audio file before clicking Upload.';
        setAudioStatus(message, 'error');
        alert(message);
        return;
    }
    if (!/\.(mp3|ogg|wav)$/i.test(file.name)) {
        const message = 'Choose an .mp3, .ogg, or .wav audio file.';
        setAudioStatus(message, 'error');
        alert(message);
        return;
    }
    if (file.size > 100 * 1024 * 1024) {
        const message = 'Audio files must be no larger than 100 MB.';
        setAudioStatus(message, 'error');
        alert(message);
        return;
    }

    const button = document.getElementById('btn-audio-upload');
    button.disabled = true;
    setAudioStatus('Uploading audio...');
    try {
        const formData = new FormData();
        formData.append('file', file);
        const res = await fetch('/api/upload-audio', { method: 'POST', body: formData });
        const data = await readAudioResponse(res, 'Audio upload');
        if (!res.ok || !data.ok) {
            throw new Error(data.error || `Audio upload failed (HTTP ${res.status}).`);
        }
        if (!Array.isArray(data.files) || !data.filename || !data.files.includes(data.filename)) {
            throw new Error('Upload succeeded, but the server did not return the saved audio file list.');
        }
        input.value = '';
        renderAudioSettings({ files: data.files, selected: data.filename });
        setAudioStatus(`Uploaded and selected "${data.filename}".`, 'success');
    } catch (error) {
        const message = error.message || 'Could not upload audio.';
        setAudioStatus(message, 'error');
        alert(`Audio upload failed: ${message}`);
    } finally {
        button.disabled = false;
    }
});

document.getElementById('btn-audio-remove').addEventListener('click', async () => {
    const filename = document.getElementById('settings-audio-select').value;
    if (!filename || !confirm(`Permanently remove "${filename}" from Ambient Audio?`)) return;
    await postAudioAction('/api/delete-audio', { filename }, 'Removed ambient audio.');
});

async function postAudioAction(endpoint, payload, successMessage) {
    const buttonIds = ['btn-audio-select', 'btn-audio-upload', 'btn-audio-remove'];
    buttonIds.forEach(id => { document.getElementById(id).disabled = true; });
    setAudioStatus('Saving audio settings...');
    try {
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await readAudioResponse(res, 'Audio settings request');
        if (!res.ok || !data.ok) {
            throw new Error(data.error || `Audio settings request failed (HTTP ${res.status}).`);
        }
        if (Array.isArray(data.files)) {
            renderAudioSettings(data);
        } else {
            await loadAudioSettings();
        }
        setAudioStatus(successMessage, 'success');
    } catch (error) {
        const message = error.message || 'Could not update audio settings.';
        setAudioStatus(message, 'error');
        alert(`Audio settings failed: ${message}`);
    } finally {
        buttonIds.forEach(id => { document.getElementById(id).disabled = false; });
        document.getElementById('btn-audio-select').disabled =
            !document.getElementById('settings-audio-select').value ||
            document.getElementById('settings-audio-select').value ===
                document.getElementById('settings-audio-current').textContent;
        document.getElementById('btn-audio-remove').disabled =
            !document.getElementById('settings-audio-select').value;
    }
}

function setAudioStatus(message, state = '') {
    const status = document.getElementById('settings-audio-status');
    status.textContent = message;
    status.classList.remove('error', 'success');
    if (state) status.classList.add(state);
}
