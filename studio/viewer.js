const params = new URLSearchParams(window.location.search);
const tourName = params.get('tour');
const transitionOverlay = document.getElementById('transition-overlay');
const routeMap = document.getElementById('route-map');
const routeMapCanvas = document.getElementById('route-map-canvas');

let viewer = null;
let tourData = [];
let hasViewCopies = false;
let currentIndex = 0;
let primaryTour = null;
let activeTour = null;
let comparisonTour = null;
let comparisonSiblings = new Map();
let comparisonLoading = false;
let comparisonSwitchPending = false;
let comparisonSwitchSource = null;
let comparisonSceneSequence = 0;
let compareMessageTimer = null;
let routeMapContext = null;
let routeMapPoints = [];
let routeMapWidth = 0;
let routeMapHeight = 0;
let ambientAudioUrl = null;
let ambientAudio = null;
let audioLookupError = null;
let audioMessageTimer = null;
let swayMessageTimer = null;
let isTransitioning = false;
let sceneLoading = false;

const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
HTMLCanvasElement.prototype.toDataURL = function (type, quality) {
    if (type === 'image/png' && this.closest('.pnlm-render-container')) {
        return originalToDataURL.call(this, 'image/jpeg', 0.9);
    }
    return originalToDataURL.call(this, type, quality);
};
const preloadedImages = new Map();
let cameraFrame = null;
let isAutopilotPlaying = false;
let autopilotWaitingForSceneLoad = false;
let autopilotStartedAt = 0;
let autopilotDuration = 2500;
let autopilotStartHfov = 100;
let autopilotBaseHfov = 100;
const AUTOPILOT_ZOOM_DEG = 6;
let viewerLoaded = false;
let transitionOverlayFadeHandler = null;
let idleTimer = null;
let zenModeTimeoutMs = 5000;
const heldKeys = new Set();
const heldZoomKeys = new Set();
let cameraRotationActive = false;
let keyboardZoomActive = false;
let targetYaw = 0;
let targetPitch = 0;
let targetHfov = 100;
let lastCameraFrameAt = 0;
let isPointerSteering = false;
let isSwayEnabled = false;
let swayStartedAt = 0;
let swayLastAngle = 0;
const swayAmplitude = 10;
const swayPeriodMs = 12000;

setupRouteMap();
setupSoundscape();
setupFullscreenDoubleTapNavigation();

function setupFullscreenDoubleTapNavigation() {
    const panorama = document.getElementById('panorama');
    let touchStart = null;
    let previousTapAt = 0;

    const isHudTarget = target => target instanceof Element && Boolean(
        target.closest('.hud-element, button, input, select, textarea, a, [role="dialog"], .pnlm-controls-container')
    );

    panorama.addEventListener('touchstart', event => {
        if (event.touches.length !== 1 || isHudTarget(event.target)) {
            touchStart = null;
            return;
        }
        const touch = event.touches[0];
        touchStart = { x: touch.clientX, y: touch.clientY };
    }, { passive: true });

    panorama.addEventListener('touchend', event => {
        const start = touchStart;
        const touch = event.changedTouches[0];
        touchStart = null;
        if (!document.fullscreenElement || !start || !touch || isHudTarget(event.target)) {
            previousTapAt = 0;
            return;
        }
        if (Math.hypot(touch.clientX - start.x, touch.clientY - start.y) >= 24) {
            previousTapAt = 0;
            return;
        }

        const now = performance.now();
        if (previousTapAt && now - previousTapAt <= 300) {
            previousTapAt = 0;
            event.preventDefault();
            stopAutopilot();
            goToStep(currentIndex + (touch.clientY < window.innerHeight / 2 ? 1 : -1));
        } else {
            previousTapAt = now;
        }
    }, { passive: false });

    panorama.addEventListener('touchcancel', () => {
        touchStart = null;
        previousTapAt = 0;
    }, { passive: true });
}

if (!tourName) {
    document.getElementById('tour-title').innerText = "No tour selected";
} else {
    document.title = `${tourName} - StreetView Tour`;
    document.getElementById('tour-title').innerText = tourName;
    loadZenConfig().finally(loadTourData);
}

async function loadZenConfig() {
    try {
        const res = await fetch('/api/config');
        const data = await res.json();
        if (data.ok && data.config) {
            zenModeTimeoutMs = data.config.zen_mode_timeout_ms;
        }
    } catch (err) {}
}

function loadTourData() {
    fetch(`/tours/${encodeURIComponent(tourName)}/tour_data.json`)
        .then(res => res.json())
        .then(data => {
            if (!Array.isArray(data)) {
                throw new Error('Tour data must be a JSON list.');
            }
            tourData = data;
            hasViewCopies = tourData.some(item => Boolean(item.view_file));
            primaryTour = createTourState(tourName, tourData, {
                isPrimary: true,
                hasViewCopies
            });
            activeTour = primaryTour;
            updateActiveTourTitle();
            resizeRouteMap();
            initViewer();
            loadTourSiblings();
        })
        .catch(err => {
            document.getElementById('step-counter').innerText = "Failed to load tour data";
            console.error(err);
        });
}

function createTourState(name, data, metadata = {}) {
    const suffixMatch = name.match(/__(\d{4})$/);
    const dataYears = new Set(
        data
            .map(item => item && item.capture_year)
            .filter(year => Number.isInteger(year))
    );
    const captureYear = Number.isInteger(metadata.capture_year)
        ? metadata.capture_year
        : (suffixMatch ? Number(suffixMatch[1]) : (
            dataYears.size === 1 ? dataYears.values().next().value : null
        ));
    const placeName = typeof metadata.place_name === 'string' && metadata.place_name.trim()
        ? metadata.place_name.trim()
        : (suffixMatch ? name.slice(0, -suffixMatch[0].length) : name)
            .replace(/_/g, ' ').trim();
    return {
        name,
        data,
        captureYear,
        placeName,
        scanId: typeof metadata.scan_id === 'string' ? metadata.scan_id : null,
        isPrimary: Boolean(metadata.isPrimary),
        hasViewCopies: Boolean(metadata.hasViewCopies),
        sceneIds: metadata.isPrimary
            ? data.map((_, index) => `scene_${index}`)
            : null,
        scenesAdded: Boolean(metadata.isPrimary)
    };
}

function updateActiveTourTitle() {
    if (!activeTour) return;
    const title = activeTour.captureYear == null
        ? activeTour.placeName
        : `${activeTour.placeName} — ${activeTour.captureYear}`;
    document.title = `${title} - StreetView Tour`;
    document.getElementById('tour-title').textContent = title;

    const activeYear = document.getElementById('active-year');
    activeYear.hidden = activeTour.captureYear == null;
    activeYear.textContent = activeTour.captureYear == null
        ? ''
        : `${activeTour === primaryTour ? 'A' : 'B'} · ${activeTour.captureYear}`;
    updateYearComparisonControls();
}

function updateYearComparisonControls() {
    const compareButton = document.getElementById('btn-year-compare');
    const compareSelect = document.getElementById('year-compare-select');
    const activeOnB = Boolean(comparisonTour && activeTour === comparisonTour);
    compareButton.hidden = !comparisonTour;
    compareButton.textContent = activeOnB ? 'A / B (C) · A' : 'A / B (C) · B';
    compareButton.setAttribute('aria-pressed', String(activeOnB));
    compareSelect.value = comparisonTour ? comparisonTour.name : '';
    syncYearComparisonControls();
}

function syncYearComparisonControls() {
    const compareSelect = document.getElementById('year-compare-select');
    const compareButton = document.getElementById('btn-year-compare');
    compareSelect.disabled = sceneLoading || comparisonLoading;
    compareButton.disabled = sceneLoading || comparisonLoading || !comparisonTour;
}

async function loadTourSiblings() {
    try {
        const response = await fetch(`/api/tour-siblings?name=${encodeURIComponent(tourName)}`);
        if (!response.ok) {
            throw new Error(`Year lookup failed with HTTP ${response.status}.`);
        }
        const payload = await response.json();
        if (payload.current) {
            primaryTour.captureYear = Number.isInteger(payload.current.capture_year)
                ? payload.current.capture_year
                : primaryTour.captureYear;
            primaryTour.scanId = typeof payload.current.scan_id === 'string'
                ? payload.current.scan_id
                : null;
            primaryTour.placeName = typeof payload.current.place_name === 'string' &&
                payload.current.place_name.trim()
                ? payload.current.place_name.trim()
                : primaryTour.placeName;
            updateActiveTourTitle();
        }

        const siblings = Array.isArray(payload.siblings) ? payload.siblings : [];
        const select = document.getElementById('year-compare-select');
        comparisonSiblings = new Map();
        while (select.options.length > 1) {
            select.remove(1);
        }
        siblings.forEach(sibling => {
            if (typeof sibling.folder_name !== 'string' ||
                !Number.isInteger(sibling.capture_year)) return;
            comparisonSiblings.set(sibling.folder_name, sibling);
            const option = document.createElement('option');
            option.value = sibling.folder_name;
            option.textContent = `${sibling.capture_year} (${sibling.count} images)`;
            select.appendChild(option);
        });
        document.getElementById('year-compare-control').hidden = comparisonSiblings.size === 0;
        updateYearComparisonControls();
    } catch (error) {
        console.error('Could not load comparison years:', error);
    }
}

function showComparisonMessage(message) {
    const element = document.getElementById('compare-message');
    element.textContent = message;
    element.hidden = false;
    clearTimeout(compareMessageTimer);
    compareMessageTimer = setTimeout(() => {
        element.hidden = true;
    }, 3500);
}

function clearComparisonMessage() {
    clearTimeout(compareMessageTimer);
    document.getElementById('compare-message').hidden = true;
}

async function loadComparisonTour(sibling) {
    const cached = comparisonSiblings.get(sibling.folder_name);
    if (cached && cached.tour) return cached.tour;
    const response = await fetch(
        `/tours/${encodeURIComponent(sibling.folder_name)}/tour_data.json`
    );
    if (!response.ok) {
        throw new Error(`Could not load ${sibling.capture_year} tour data (HTTP ${response.status}).`);
    }
    const data = await response.json();
    if (!Array.isArray(data)) {
        throw new Error(`${sibling.capture_year} tour data is not a JSON list.`);
    }
    const comparison = createTourState(sibling.folder_name, data, {
        capture_year: sibling.capture_year,
        place_name: primaryTour.placeName,
        scan_id: sibling.scan_id,
        hasViewCopies: data.some(item => Boolean(item && item.view_file))
    });
    const scenePrefix = `comparison_${++comparisonSceneSequence}_`;
    comparison.sceneIds = data.map((_, index) => `${scenePrefix}${index}`);
    comparison.scenesAdded = false;
    cached.tour = comparison;
    return comparison;
}

function ensureComparisonScenes(tour) {
    if (tour.isPrimary || tour.scenesAdded) return;
    tour.data.forEach((item, index) => {
        viewer.addScene(tour.sceneIds[index], {
            type: 'equirectangular',
            panorama: panoUrl(item, tour.name),
            ignoreGPanoXMP: new URLSearchParams(location.search).has('noxmp'),
            autoLoad: true
        });
    });
    tour.scenesAdded = true;
}

function findAlignedIndex(sourceTour, targetTour, sourceIndex) {
    const sourceItem = sourceTour.data[sourceIndex];
    if (!sourceItem) return -1;
    if (sourceTour.scanId && targetTour.scanId &&
        sourceTour.scanId === targetTour.scanId) {
        if (!Number.isInteger(sourceItem.route_index)) return -1;
        const routeMatches = targetTour.data.reduce((matches, item, index) => {
            if (item && item.route_index === sourceItem.route_index) matches.push(index);
            return matches;
        }, []);
        return routeMatches.length === 1 ? routeMatches[0] : -1;
    }

    const hasCoordinate = value => value !== null && value !== undefined &&
        typeof value !== 'boolean' && String(value).trim() !== '';
    if (!hasCoordinate(sourceItem.lat) || !hasCoordinate(sourceItem.lon)) {
        return -1;
    }
    const sourceLat = Number(sourceItem.lat);
    const sourceLon = Number(sourceItem.lon);
    if (!Number.isFinite(sourceLat) || !Number.isFinite(sourceLon) ||
        sourceLat < -90 || sourceLat > 90 || sourceLon < -180 || sourceLon > 180) {
        return -1;
    }
    let nearestIndex = -1;
    let nearestDistance = Infinity;
    targetTour.data.forEach((item, index) => {
        if (!item || !hasCoordinate(item.lat) || !hasCoordinate(item.lon)) return;
        const lat = Number(item.lat);
        const lon = Number(item.lon);
        if (!Number.isFinite(lat) || !Number.isFinite(lon) ||
            lat < -90 || lat > 90 || lon < -180 || lon > 180) return;
        const radians = Math.PI / 180;
        const deltaLat = (lat - sourceLat) * radians;
        const deltaLon = (lon - sourceLon) * radians;
        const sourceLatitude = sourceLat * radians;
        const targetLatitude = lat * radians;
        const haversine = Math.sin(deltaLat / 2) ** 2 +
            Math.cos(sourceLatitude) * Math.cos(targetLatitude) *
            Math.sin(deltaLon / 2) ** 2;
        const distance = 6371000 * 2 * Math.atan2(
            Math.sqrt(Math.min(1, haversine)),
            Math.sqrt(Math.max(0, 1 - haversine))
        );
        if (distance < nearestDistance) {
            nearestDistance = distance;
            nearestIndex = index;
        }
    });
    return nearestDistance <= 12 ? nearestIndex : -1;
}

function switchActiveTour(targetTour) {
    if (!viewer || sceneLoading || isTransitioning) return false;
    const sourceTour = activeTour;
    const sourceIndex = currentIndex;
    const targetIndex = findAlignedIndex(sourceTour, targetTour, sourceIndex);
    if (targetIndex < 0) {
        showComparisonMessage(
            `No capture available at this position for ${targetTour.captureYear}.`
        );
        return false;
    }

    ensureComparisonScenes(targetTour);
    const sourceItem = sourceTour.data[sourceIndex];
    const targetItem = targetTour.data[targetIndex];
    const currentPitch = viewer.getPitch();
    const currentHfov = viewer.getHfov();
    const currentYaw = viewer.getYaw();
    const oldHeading = Number(sourceItem.heading);
    const newHeading = Number(targetItem.heading);
    const oldHeadingDeg = Number.isFinite(oldHeading) ? oldHeading * 180 / Math.PI : 0;
    const newHeadingDeg = Number.isFinite(newHeading) ? newHeading * 180 / Math.PI : 0;
    const worldCompassBearing = (oldHeadingDeg + currentYaw + 360) % 360;
    const targetYaw = normalizeYaw(worldCompassBearing - newHeadingDeg);

    stopAutopilot();
    heldKeys.clear();
    cameraRotationActive = false;
    comparisonSwitchSource = { tour: sourceTour, index: sourceIndex };
    comparisonSwitchPending = true;
    activeTour = targetTour;
    tourData = targetTour.data;
    currentIndex = targetIndex;
    hasViewCopies = targetTour.hasViewCopies;
    viewerLoaded = false;
    sceneLoading = true;
    isTransitioning = true;
    updatePreloadCache();
    buildMinimap();
    updateUI(targetIndex);
    updateActiveTourTitle();
    updateHdButton();
    syncYearComparisonControls();
    viewer.loadScene(
        sceneId(targetIndex, targetTour),
        currentPitch,
        targetYaw,
        currentHfov
    );
    return true;
}

function toggleYearComparison() {
    if (!comparisonTour || comparisonLoading || sceneLoading || isTransitioning) return;
    const targetTour = activeTour === primaryTour ? comparisonTour : primaryTour;
    switchActiveTour(targetTour);
}

async function selectComparisonTour() {
    const select = document.getElementById('year-compare-select');
    const selectedName = select.value;
    if (!selectedName) {
        if (comparisonTour && activeTour === comparisonTour &&
            !switchActiveTour(primaryTour)) {
            select.value = comparisonTour.name;
            return;
        }
        comparisonTour = null;
        updateYearComparisonControls();
        return;
    }

    const sibling = comparisonSiblings.get(selectedName);
    if (!sibling || comparisonLoading || sceneLoading || isTransitioning) return;
    const previousComparison = comparisonTour;
    comparisonLoading = true;
    syncYearComparisonControls();
    try {
        const candidate = await loadComparisonTour(sibling);
        if (sceneLoading || isTransitioning) {
            throw new Error('Wait for the current panorama to finish loading.');
        }
        if (findAlignedIndex(activeTour, candidate, currentIndex) < 0) {
            showComparisonMessage(
                `No capture available at this position for ${candidate.captureYear}.`
            );
            select.value = previousComparison ? previousComparison.name : '';
            return;
        }
        comparisonTour = candidate;
        comparisonLoading = false;
        updateYearComparisonControls();
        if (!switchActiveTour(candidate)) {
            comparisonTour = previousComparison;
            updateYearComparisonControls();
        }
    } catch (error) {
        comparisonTour = previousComparison;
        showComparisonMessage(error.message);
        select.value = previousComparison ? previousComparison.name : '';
        updateYearComparisonControls();
    } finally {
        comparisonLoading = false;
        syncYearComparisonControls();
    }
}

function panoUrl(item, sourceTourName = activeTour ? activeTour.name : tourName) {
    const file = params.get('hd') === '1' ? item.file : (item.view_file || item.file);
    const relativePath = file.replace(/\\/g, '/');
    const encodedPath = relativePath.split('/').map(encodeURIComponent).join('/');
    return `/tours/${encodeURIComponent(sourceTourName)}/${encodedPath}`;
}

function sceneId(index, tour = activeTour) {
    return tour && Array.isArray(tour.sceneIds)
        ? tour.sceneIds[index]
        : `scene_${index}`;
}

function updateHdButton() {
    const button = document.getElementById('btn-hd');
    const hdEnabled = params.get('hd') === '1';
    if (!hasViewCopies) {
        button.disabled = true;
        button.textContent = 'HD (Master)';
        button.setAttribute('aria-pressed', 'true');
        button.title = 'This tour has no 8K viewing copies; playing master images.';
    } else {
        button.disabled = false;
        button.textContent = hdEnabled ? 'HD ✓ (Master)' : 'HD';
        button.setAttribute('aria-pressed', String(hdEnabled));
        button.title = hdEnabled ? 'Load the viewing copies' : 'Load the full-resolution master';
    }
}

function initViewer() {
    const scenes = {};
    tourData.forEach((item, idx) => {
        scenes[sceneId(idx, primaryTour)] = {
            type: "equirectangular",
            panorama: panoUrl(item, primaryTour.name),
            ignoreGPanoXMP: new URLSearchParams(location.search).has('noxmp'),
            autoLoad: true
        };
    });

    updateHdButton();

    const initialYaw = getRoadForwardYaw(0);

    sceneLoading = true;
    viewer = pannellum.viewer('panorama', {
        default: {
            firstScene: sceneId(0, primaryTour),
            yaw: initialYaw,
            pitch: 0,
            hfov: 100,
            minHfov: 35,
            maxHfov: 115,
            sceneFadeDuration: 350,
            showControls: true,
            disableKeyboardCtrl: true,
            keyboardZoom: false
        },
        scenes: scenes
    });
    viewer.on('load', handleViewerLoad);
    viewer.on('error', handleViewerError);
    viewer.on('animatefinished', drawMiniMap);
    viewerLoaded = viewer.isLoaded();

    buildMinimap();
    updatePreloadCache();
    updateUI(0);
    setupControls();
    resetIdleTimer();
}

function getBearingDeg(from, to) {
    const rad = Math.PI / 180;
    const dLon = (to.lon - from.lon) * rad;
    const y = Math.sin(dLon) * Math.cos(to.lat * rad);
    const x = Math.cos(from.lat * rad) * Math.sin(to.lat * rad) -
        Math.sin(from.lat * rad) * Math.cos(to.lat * rad) * Math.cos(dLon);
    return (Math.atan2(y, x) / rad + 360) % 360;
}

function getRoadForwardYaw(idx) {
    const item = tourData[idx];
    const headingDeg = ((item.heading || 0) * 180) / Math.PI;
    if (idx + 1 < tourData.length) {
        const nextItem = tourData[idx + 1];
        const link = (item.links || []).find(l => l.id === nextItem.id);
        const direction = link ? link.direction : getBearingDeg(item, nextItem);
        return normalizeYaw(direction - headingDeg);
    }
    return 0;
}

function normalizeYaw(deg) {
    let a = deg % 360;
    if (a > 180) a -= 360;
    if (a < -180) a += 360;
    return a;
}

function updatePreloadCache() {
    const preloadIndexes = [currentIndex + 1, currentIndex + 2, currentIndex + 3, currentIndex - 1]
        .filter(idx => idx >= 0 && idx < tourData.length);
    const tourKey = activeTour ? activeTour.name : tourName;
    const preloadKeys = new Set(preloadIndexes.map(idx => `${tourKey}:${idx}`));

    for (const [key, image] of preloadedImages) {
        if (!preloadKeys.has(key)) {
            image.onload = null;
            image.onerror = null;
            image.removeAttribute('src');
            preloadedImages.delete(key);
        }
    }

    preloadIndexes.forEach(idx => {
        const key = `${tourKey}:${idx}`;
        if (preloadedImages.has(key)) return;

        const image = new Image();
        preloadedImages.set(key, image);
        image.src = panoUrl(tourData[idx]);
    });
}

// স্মুথ জুম-ইন ট্রানজিশন + কম্পাস অ্যাঙ্গেল লক করে পরের ছবিতে যাওয়া
function goToStep(targetIdx, useZoomEffect = true) {
    if (isTransitioning || sceneLoading || targetIdx < 0 || targetIdx >= tourData.length || targetIdx === currentIndex) {
        if (targetIdx >= tourData.length && isAutopilotPlaying) {
            stopAutopilot();
        }
        return;
    }

    isTransitioning = true;
    const isForward = targetIdx > currentIndex;

    const currentPitch = viewer.getPitch();
    const currentHfov = viewer.getHfov();
    const currentYaw = viewer.getYaw();

    const oldHeadingDeg = (tourData[currentIndex].heading * 180) / Math.PI;
    const worldCompassBearing = (oldHeadingDeg + currentYaw + 360) % 360;

    const newHeadingDeg = (tourData[targetIdx].heading * 180) / Math.PI;
    const targetYaw = normalizeYaw(worldCompassBearing - newHeadingDeg);

    const performSwitch = () => {
        currentIndex = targetIdx;
        updatePreloadCache();
        viewerLoaded = false;
        sceneLoading = true;
        viewer.loadScene(sceneId(targetIdx), currentPitch, targetYaw, currentHfov);
        updateUI(targetIdx);
        setTimeout(() => {
            isTransitioning = false;
        }, 250);
    };

    // সামনে গেলে হালকা জুম-ইন মোশন ইফেক্ট দেবে
    if (useZoomEffect && isForward && Math.abs(targetIdx - currentIndex) === 1) {
        const zoomTarget = Math.max(55, currentHfov - 18);
        viewer.setHfov(zoomTarget, 220);
        setTimeout(performSwitch, 210);
    } else {
        performSwitch();
    }
}

function buildMinimap() {
    const minimap = document.getElementById('step-minimap');
    minimap.innerHTML = '';

    tourData.forEach((item, idx) => {
        const tick = document.createElement('div');
        tick.className = 'step-tick';
        tick.id = 'tick-' + idx;
        tick.title = `Point ${idx + 1}`;
        tick.addEventListener('click', () => {
            stopAutopilot();
            goToStep(idx, false);
        });
        minimap.appendChild(tick);
    });
}

function updateUI(idx) {
    const total = tourData.length;
    const counter = `Point ${idx + 1} / ${total}`;
    const captureDate = tourData[idx] && tourData[idx].capture_date;
    document.getElementById('step-counter').innerText = captureDate
        ? `${counter} • ${captureDate}`
        : counter;

    document.getElementById('btn-prev').disabled = (idx === 0);
    document.getElementById('btn-next').disabled = (idx === total - 1);

    document.querySelectorAll('.step-tick').forEach((el, i) => {
        const isActive = (i === idx);
        el.classList.toggle('active', isActive);
        if (isActive) {
            el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
    });
    drawMiniMap();
}

function setupRouteMap() {
    routeMapCanvas.addEventListener('click', jumpToNearestRoutePoint);
    document.getElementById('route-map-collapse').addEventListener('click', toggleRouteMapCollapse);
    document.getElementById('route-map-toggle').addEventListener('click', toggleRouteMapVisibility);
    window.addEventListener('keydown', (event) => {
        if ((event.key === 'm' || event.key === 'M') &&
            !(event.target instanceof HTMLElement && (
                event.target.isContentEditable ||
                ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName)
            ))) {
            event.preventDefault();
            toggleRouteMapVisibility();
            resetIdleTimer();
        }
    }, true);
    window.addEventListener('resize', resizeRouteMap, { passive: true });
    resizeRouteMap();
    drawMiniMap();
}

function setupSoundscape() {
    const soundButton = document.getElementById('btn-sound');
    const message = document.getElementById('sound-message');
    const audioLookup = fetch('/api/audio')
        .then(response => {
            if (!response.ok) {
                throw new Error(`Audio lookup failed with HTTP ${response.status}`);
            }
            return response.json();
        })
        .then(data => {
            if (!data || typeof data.available !== 'boolean') {
                throw new Error('Audio lookup returned an invalid response.');
            }
            ambientAudioUrl = data.available && typeof data.url === 'string' ? data.url : null;
        })
        .catch(error => {
            audioLookupError = error;
            console.error(error);
        });

    soundButton.addEventListener('click', async () => {
        await audioLookup;
        if (audioLookupError) {
            showSoundMessage('Could not check for audio. Please try again later.');
            return;
        }
        if (!ambientAudioUrl) {
            showSoundMessage('No audio found. Add an .mp3, .ogg, or .wav file to studio/audio/.');
            return;
        }

        if (ambientAudio && !ambientAudio.paused) {
            ambientAudio.pause();
            soundButton.textContent = '🔇 Sound';
            soundButton.setAttribute('aria-pressed', 'false');
            return;
        }

        if (!ambientAudio) {
            ambientAudio = new Audio(ambientAudioUrl);
            ambientAudio.loop = true;
            ambientAudio.volume = 0.35;
        }
        try {
            await ambientAudio.play();
            soundButton.textContent = '🔊 Sound';
            soundButton.setAttribute('aria-pressed', 'true');
        } catch (error) {
            console.error('Could not play ambient audio:', error);
            showSoundMessage('Could not play the audio file. Check its format and try again.');
        }
    });

    function showSoundMessage(text) {
        message.textContent = text;
        message.hidden = false;
        clearTimeout(audioMessageTimer);
        audioMessageTimer = setTimeout(() => {
            message.hidden = true;
        }, 4000);
    }
}

function resizeRouteMap() {
    const rect = routeMapCanvas.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;

    const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
    const pixelWidth = Math.round(rect.width * pixelRatio);
    const pixelHeight = Math.round(rect.height * pixelRatio);
    if (routeMapCanvas.width !== pixelWidth || routeMapCanvas.height !== pixelHeight) {
        routeMapCanvas.width = pixelWidth;
        routeMapCanvas.height = pixelHeight;
    }

    routeMapContext = routeMapCanvas.getContext('2d');
    if (!routeMapContext) {
        console.error('Could not initialize the route map canvas context.');
        return;
    }
    routeMapContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    routeMapWidth = rect.width;
    routeMapHeight = rect.height;

    const hasCompleteCoordinates = tourData.length > 0 && tourData.every(item => {
        if (!item || item.lat === null || item.lat === undefined ||
            item.lon === null || item.lon === undefined ||
            String(item.lat).trim() === '' || String(item.lon).trim() === '') return false;
        const lat = Number(item.lat);
        const lon = Number(item.lon);
        return Number.isFinite(lat) && Number.isFinite(lon) &&
            lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180;
    });
    const coordinates = hasCompleteCoordinates
        ? tourData.map((item, index) => ({
            index,
            lat: Number(item.lat),
            lon: Number(item.lon)
        }))
        : tourData.map((item, index) => ({
            index,
            x: index,
            y: Math.sin(index * 0.7)
        }));

    if (coordinates.length === 0) {
        routeMapPoints = [];
        drawMiniMap();
        return;
    }

    if (hasCompleteCoordinates) {
        const meanLatitude = coordinates.reduce((sum, point) => sum + point.lat, 0) / coordinates.length;
        const longitudeScale = Math.cos(meanLatitude * Math.PI / 180);
        coordinates.forEach(point => {
            point.x = point.lon * longitudeScale;
            point.y = point.lat;
        });
    }

    const bounds = coordinates.reduce((result, point) => ({
        minX: Math.min(result.minX, point.x),
        maxX: Math.max(result.maxX, point.x),
        minY: Math.min(result.minY, point.y),
        maxY: Math.max(result.maxY, point.y)
    }), { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity });
    const padding = 26;
    const spanX = bounds.maxX - bounds.minX;
    const spanY = bounds.maxY - bounds.minY;
    const scale = Math.min(
        (routeMapWidth - padding * 2) / (spanX || 1),
        (routeMapHeight - padding * 2) / (spanY || 1)
    );
    const offsetX = (routeMapWidth - spanX * scale) / 2;
    const offsetY = (routeMapHeight - spanY * scale) / 2;

    routeMapPoints = coordinates.map(point => ({
        index: point.index,
        x: offsetX + (point.x - bounds.minX) * scale,
        y: routeMapHeight - offsetY - (point.y - bounds.minY) * scale
    }));
    drawMiniMap();
}

function drawMiniMap() {
    if (!routeMapContext || routeMap.classList.contains('map-hidden') ||
        routeMap.classList.contains('collapsed')) return;

    const context = routeMapContext;
    context.clearRect(0, 0, routeMapWidth, routeMapHeight);
    context.font = '10px sans-serif';
    context.fillStyle = 'rgba(226, 232, 240, 0.72)';
    context.textAlign = 'center';
    context.textBaseline = 'top';
    context.fillText('N', routeMapWidth / 2, 4);
    context.textBaseline = 'bottom';
    context.fillText('S', routeMapWidth / 2, routeMapHeight - 3);
    context.textBaseline = 'middle';
    context.fillText('W', 7, routeMapHeight / 2);
    context.fillText('E', routeMapWidth - 7, routeMapHeight / 2);

    if (routeMapPoints.length === 0) {
        context.fillStyle = 'rgba(203, 213, 225, 0.8)';
        context.font = '12px sans-serif';
        context.textAlign = 'center';
        context.fillText('No route coordinates', routeMapWidth / 2, routeMapHeight / 2);
        return;
    }

    context.beginPath();
    routeMapPoints.forEach((point, index) => {
        if (index === 0) context.moveTo(point.x, point.y);
        else context.lineTo(point.x, point.y);
    });
    context.lineWidth = 2.5;
    context.lineJoin = 'round';
    context.lineCap = 'round';
    context.strokeStyle = '#38bdf8';
    context.stroke();

    drawRouteMapMarker(routeMapPoints[0], '#34d399', 4);
    if (routeMapPoints.length > 1) {
        drawRouteMapMarker(routeMapPoints[routeMapPoints.length - 1], '#fb7185', 4);
    }

    const currentPoint = routeMapPoints.find(point => point.index === currentIndex);
    if (!currentPoint) return;

    const bearing = getWorldCompassBearing();
    if (bearing !== null) {
        const direction = (bearing - 90) * Math.PI / 180;
        const coneRadius = 24;
        context.beginPath();
        context.moveTo(currentPoint.x, currentPoint.y);
        context.arc(currentPoint.x, currentPoint.y, coneRadius, direction - 0.32, direction + 0.32);
        context.closePath();
        context.fillStyle = 'rgba(250, 204, 21, 0.2)';
        context.fill();
        context.strokeStyle = 'rgba(250, 204, 21, 0.55)';
        context.lineWidth = 1;
        context.stroke();
    }
    drawRouteMapMarker(currentPoint, '#facc15', 5);
}

function drawRouteMapMarker(point, color, radius) {
    const context = routeMapContext;
    context.beginPath();
    context.arc(point.x, point.y, radius, 0, Math.PI * 2);
    context.fillStyle = color;
    context.fill();
    context.lineWidth = 1.5;
    context.strokeStyle = 'rgba(15, 23, 42, 0.9)';
    context.stroke();
}

function getWorldCompassBearing() {
    if (!viewer || !tourData[currentIndex]) return null;
    const heading = Number(tourData[currentIndex].heading);
    if (!Number.isFinite(heading)) return null;
    return (heading * 180 / Math.PI + viewer.getYaw() + 360) % 360;
}

function jumpToNearestRoutePoint(event) {
    if (routeMapPoints.length === 0) return;
    const rect = routeMapCanvas.getBoundingClientRect();
    const clickX = event.clientX - rect.left;
    const clickY = event.clientY - rect.top;
    let nearestPoint = routeMapPoints[0];
    let nearestDistance = Infinity;

    routeMapPoints.forEach(point => {
        const dx = point.x - clickX;
        const dy = point.y - clickY;
        const distance = dx * dx + dy * dy;
        if (distance < nearestDistance) {
            nearestDistance = distance;
            nearestPoint = point;
        }
    });

    stopAutopilot();
    goToStep(nearestPoint.index, false);
}

function toggleRouteMapCollapse() {
    const button = document.getElementById('route-map-collapse');
    const collapsed = routeMap.classList.toggle('collapsed');
    button.textContent = collapsed ? '+' : '−';
    button.setAttribute('aria-expanded', String(!collapsed));
    button.setAttribute('aria-label', collapsed ? 'Expand route map' : 'Collapse route map');
    if (!collapsed) resizeRouteMap();
}

function toggleRouteMapVisibility() {
    const hidden = routeMap.classList.toggle('map-hidden');
    routeMap.setAttribute('aria-hidden', String(hidden));
    const toggle = document.getElementById('route-map-toggle');
    toggle.setAttribute('aria-pressed', String(!hidden));
    toggle.textContent = hidden ? 'Map' : 'Map ✓';
    if (!hidden) resizeRouteMap();
}

// অটোপাইলট (Auto-Play) কন্ট্রোল
function toggleAutopilot() {
    if (isAutopilotPlaying) {
        stopAutopilot();
    } else {
        startAutopilot();
    }
}

function startAutopilot() {
    if (tourData.length < 2 || isAutopilotPlaying) return;

    heldZoomKeys.clear();
    keyboardZoomActive = false;
    targetHfov = viewer.getHfov();
    if (currentIndex >= tourData.length - 1) {
        goToStep(0, false);
    }
    const btn = document.getElementById('btn-autopilot');
    btn.classList.add('playing');
    btn.innerHTML = "&#10074;&#10074; Pause";

    autopilotDuration = parseInt(document.getElementById('speed-select').value, 10) || 2500;
    isAutopilotPlaying = true;
    autopilotBaseHfov = viewer.getHfov();
    if (isSwayEnabled) {
        swayStartedAt = performance.now();
        swayLastAngle = 0;
    }
    if (viewerLoaded) {
        autopilotStartHfov = viewer.getHfov();
        autopilotStartedAt = performance.now();
    } else {
        autopilotWaitingForSceneLoad = true;
    }
    requestCameraFrame();
}

function captureTransitionFrame() {
    const renderer = viewer.getRenderer();
    const canvas = renderer && renderer.getCanvas();
    if (!canvas || canvas.width === 0 || canvas.height === 0) return;

    try {
        transitionOverlay.style.backgroundImage = `url("${canvas.toDataURL('image/jpeg', 0.55)}")`;
        transitionOverlay.classList.add('visible');
    } catch (error) {
        console.warn('Could not capture panorama transition frame:', error);
        clearTransitionOverlay();
    }
}

function clearTransitionOverlay() {
    transitionOverlay.classList.remove('visible');
    transitionOverlay.style.backgroundImage = 'none';
    if (transitionOverlayFadeHandler) {
        transitionOverlay.removeEventListener('transitionend', transitionOverlayFadeHandler);
        transitionOverlayFadeHandler = null;
    }
}

function fadeTransitionOverlay() {
    if (!transitionOverlay.classList.contains('visible')) return;

    if (transitionOverlayFadeHandler) {
        transitionOverlay.removeEventListener('transitionend', transitionOverlayFadeHandler);
    }
    transitionOverlayFadeHandler = (event) => {
        if (event.target !== transitionOverlay || event.propertyName !== 'opacity') return;
        if (!transitionOverlay.classList.contains('visible')) {
            transitionOverlay.style.backgroundImage = 'none';
        }
        transitionOverlay.removeEventListener('transitionend', transitionOverlayFadeHandler);
        transitionOverlayFadeHandler = null;
    };
    transitionOverlay.addEventListener('transitionend', transitionOverlayFadeHandler);
    transitionOverlay.classList.remove('visible');
}

function handleViewerLoad() {
    sceneLoading = false;
    viewerLoaded = true;
    if (comparisonSwitchPending) {
        comparisonSwitchPending = false;
        comparisonSwitchSource = null;
        isTransitioning = false;
        clearComparisonMessage();
        updateActiveTourTitle();
    }
    syncYearComparisonControls();
    syncCameraTargets();
    lastCameraFrameAt = performance.now();
    fadeTransitionOverlay();
    drawMiniMap();
    if (isAutopilotPlaying && autopilotWaitingForSceneLoad) {
        autopilotWaitingForSceneLoad = false;
        autopilotStartHfov = viewer.getHfov();
        autopilotStartedAt = performance.now();
        if (isSwayEnabled) {
            swayLastAngle = getSwayAngle(autopilotStartedAt);
        }
    }
    requestCameraFrame();
}

function handleViewerError(error) {
    sceneLoading = false;
    console.error('Panorama scene failed to load:', error);
    clearTransitionOverlay();
    if (comparisonSwitchPending && comparisonSwitchSource) {
        activeTour = comparisonSwitchSource.tour;
        tourData = activeTour.data;
        currentIndex = comparisonSwitchSource.index;
        hasViewCopies = activeTour.hasViewCopies;
        comparisonSwitchPending = false;
        comparisonSwitchSource = null;
        isTransitioning = false;
        updatePreloadCache();
        buildMinimap();
        updateUI(currentIndex);
        updateActiveTourTitle();
        updateHdButton();
        showComparisonMessage('Could not load the selected year panorama.');
    }
    syncYearComparisonControls();
    viewerLoaded = viewer.isLoaded();
    if (isAutopilotPlaying && autopilotWaitingForSceneLoad) {
        stopAutopilot();
    }
}

function requestCameraFrame() {
    if (!viewerLoaded ||
        (!isAutopilotPlaying && !cameraRotationActive && !keyboardZoomActive) ||
        cameraFrame !== null) return;
    cameraFrame = requestAnimationFrame(animateCameraFrame);
}

function animateCameraFrame(timestamp) {
    cameraFrame = null;
    if (!viewerLoaded) return;

    const dt = Math.max(0, Math.min((timestamp - lastCameraFrameAt) / 1000, 0.05));
    lastCameraFrameAt = timestamp;
    let deltaSway = 0;
    let currentYaw = viewer.getYaw();
    let currentPitch = viewer.getPitch();

    if (cameraRotationActive) {
        const yawDirection = Number(heldKeys.has('ArrowRight') || heldKeys.has('d')) -
            Number(heldKeys.has('ArrowLeft') || heldKeys.has('a'));
        const pitchDirection = Number(heldKeys.has('ArrowUp')) - Number(heldKeys.has('ArrowDown'));
        targetYaw = normalizeYaw(targetYaw + yawDirection * 75 * dt);
        targetPitch = Math.max(-90, Math.min(90, targetPitch + pitchDirection * 75 * dt));

        const yawDifference = normalizeYaw(targetYaw - currentYaw);
        const pitchDifference = targetPitch - currentPitch;
        if (heldKeys.size === 0 && Math.abs(yawDifference) < 0.02 && Math.abs(pitchDifference) < 0.02) {
            currentYaw = targetYaw;
            currentPitch = targetPitch;
            cameraRotationActive = false;
        } else {
            const factor = 1 - Math.exp(-14 * dt);
            currentYaw = normalizeYaw(currentYaw + yawDifference * factor);
            currentPitch += pitchDifference * factor;
        }
    }

    if (keyboardZoomActive && !isAutopilotPlaying) {
        const zoomDirection = Number(heldZoomKeys.has('out')) -
            Number(heldZoomKeys.has('in'));
        targetHfov = Math.max(35, Math.min(115, targetHfov + zoomDirection * 75 * dt));
        const currentHfov = viewer.getHfov();
        const hfovDifference = targetHfov - currentHfov;
        if (heldZoomKeys.size === 0 && Math.abs(hfovDifference) < 0.05) {
            viewer.setHfov(targetHfov, false);
            keyboardZoomActive = false;
        } else {
            const zoomFactor = 1 - Math.exp(-14 * dt);
            viewer.setHfov(currentHfov + hfovDifference * zoomFactor, false);
        }
    }

    if (isAutopilotPlaying) {
        if (isSwayEnabled) {
            const swayAngle = getSwayAngle(timestamp);
            const userSteering = isPointerSteering || heldKeys.size > 0 || cameraRotationActive;
            if (!userSteering) {
                deltaSway = swayAngle - swayLastAngle;
            }
            swayLastAngle = swayAngle;
        }

        viewer.setYaw(currentYaw + deltaSway, false);
        viewer.setPitch(currentPitch, false);

        const progress = Math.min(1, (timestamp - autopilotStartedAt) / autopilotDuration);
        const hfov = autopilotStartHfov - AUTOPILOT_ZOOM_DEG * progress;
        viewer.setHfov(hfov, false);
        drawMiniMap();

        if (progress === 1) {
            const nextIndex = currentIndex + 1;
            if (nextIndex >= tourData.length) {
                stopAutopilot();
                return;
            }

            const oldHeadingDeg = (tourData[currentIndex].heading * 180) / Math.PI;
            const worldCompassBearing = (oldHeadingDeg + viewer.getYaw() + 360) % 360;
            const newHeadingDeg = (tourData[nextIndex].heading * 180) / Math.PI;
            const targetYaw = normalizeYaw(worldCompassBearing - newHeadingDeg);
            const targetPitch = viewer.getPitch();

            currentIndex = nextIndex;
            updatePreloadCache();
            viewerLoaded = false;
            sceneLoading = true;
            autopilotWaitingForSceneLoad = true;
            viewer.loadScene(sceneId(nextIndex), targetPitch, targetYaw, autopilotBaseHfov);
            updateUI(nextIndex);

            if (nextIndex >= tourData.length - 1) {
                stopAutopilot();
                return;
            }
        }
    } else if (cameraRotationActive || currentYaw !== viewer.getYaw() || currentPitch !== viewer.getPitch()) {
        viewer.setYaw(currentYaw, false);
        viewer.setPitch(currentPitch, false);
        drawMiniMap();
    }

    requestCameraFrame();
}

function stopAutopilot() {
    isAutopilotPlaying = false;
    autopilotWaitingForSceneLoad = false;
    if (!cameraRotationActive && cameraFrame !== null) {
        cancelAnimationFrame(cameraFrame);
        cameraFrame = null;
    }

    const btn = document.getElementById('btn-autopilot');
    btn.classList.remove('playing');
    btn.innerHTML = "&#9654; Autopilot";
}

function toggleFullscreen() {
    if (!document.fullscreenElement) {
        document.documentElement.requestFullscreen().catch(() => {});
    } else {
        document.exitFullscreen().catch(() => {});
    }
}

function setKeyboardHelpVisible(visible) {
    document.getElementById('keyboard-help').hidden = !visible;
    document.getElementById('btn-keyboard-help').setAttribute(
        'aria-expanded',
        String(visible)
    );
}

function toggleKeyboardHelp() {
    const help = document.getElementById('keyboard-help');
    setKeyboardHelpVisible(help.hidden);
}

function startKeyboardZoom(direction, event) {
    event.preventDefault();
    event.stopPropagation();
    if (isAutopilotPlaying) stopAutopilot();
    if (!keyboardZoomActive) targetHfov = viewer.getHfov();
    keyboardZoomActive = true;
    if (!event.repeat) {
        targetHfov = Math.max(35, Math.min(115, targetHfov + direction * 5));
    }
    heldZoomKeys.add(direction < 0 ? 'in' : 'out');
    requestCameraFrame();
}

// ৫-সেকেন্ড নাড়াচাড়া না করলে সব HUD লুকিয়ে ক্লিন স্ক্রিন করা (Zen Mode)
function resetIdleTimer() {
    document.body.classList.remove('zen-mode');
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
        document.body.classList.add('zen-mode');
    }, zenModeTimeoutMs);
}

function getSwayAngle(timestamp) {
    const phase = ((timestamp - swayStartedAt) / swayPeriodMs) * Math.PI * 2;
    return Math.sin(phase) * swayAmplitude;
}

function toggleSway() {
    isSwayEnabled = !isSwayEnabled;
    const button = document.getElementById('btn-sway');
    button.setAttribute('aria-pressed', String(isSwayEnabled));
    if (isSwayEnabled) {
        swayStartedAt = performance.now();
        swayLastAngle = 0;
    }
    showSwayMessage();
}

function showSwayMessage() {
    const message = document.getElementById('sway-message');
    message.textContent = isSwayEnabled
        ? (isAutopilotPlaying
            ? 'Scenic Look-Around enabled.'
            : 'Scenic Look-Around enabled; it runs during Autopilot.')
        : 'Scenic Look-Around disabled.';
    message.hidden = false;
    clearTimeout(swayMessageTimer);
    swayMessageTimer = setTimeout(() => {
        message.hidden = true;
    }, 2500);
}

function syncCameraTargets() {
    if (!viewer) return;
    targetYaw = normalizeYaw(viewer.getYaw());
    targetPitch = viewer.getPitch();
    lastCameraFrameAt = performance.now();
    cameraRotationActive = heldKeys.size > 0;
}

function isCameraRotationKey(key) {
    return ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'a', 'd'].includes(
        key.length === 1 ? key.toLowerCase() : key
    );
}

function getNormalizedKey(key) {
    return key.length === 1 ? key.toLowerCase() : key;
}

function setupControls() {
    document.getElementById('btn-prev').addEventListener('click', () => {
        stopAutopilot();
        goToStep(currentIndex - 1, false);
    });

    document.getElementById('btn-next').addEventListener('click', () => {
        stopAutopilot();
        goToStep(currentIndex + 1, true);
    });

    document.getElementById('btn-autopilot').addEventListener('click', toggleAutopilot);

    document.getElementById('speed-select').addEventListener('change', () => {
        if (isAutopilotPlaying) {
            autopilotDuration = parseInt(document.getElementById('speed-select').value, 10) || 2500;
            if (viewerLoaded && !autopilotWaitingForSceneLoad) {
                autopilotStartHfov = viewer.getHfov();
                autopilotStartedAt = performance.now();
            }
        }
    });

    document.getElementById('btn-sway').addEventListener('click', toggleSway);
    document.getElementById('btn-fullscreen').addEventListener('click', toggleFullscreen);
    document.getElementById('btn-keyboard-help').addEventListener(
        'click', toggleKeyboardHelp
    );
    document.getElementById('btn-keyboard-help-close').addEventListener(
        'click', () => setKeyboardHelpVisible(false)
    );
    document.getElementById('year-compare-select').addEventListener(
        'change', selectComparisonTour
    );
    document.getElementById('btn-year-compare').addEventListener(
        'click', toggleYearComparison
    );
    document.getElementById('btn-hd').addEventListener('click', () => {
        const nextUrl = new URL(window.location.href);
        nextUrl.searchParams.set('tour', activeTour.name);
        if (nextUrl.searchParams.get('hd') === '1') {
            nextUrl.searchParams.delete('hd');
        } else {
            nextUrl.searchParams.set('hd', '1');
        }
        window.location.assign(nextUrl.href);
    });

    // ড্রাইভিং কিবোর্ড কন্ট্রোল
    window.addEventListener('keydown', (e) => {
        resetIdleTimer();

        if (e.target instanceof HTMLElement && (
            e.target.isContentEditable ||
            ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)
        )) {
            return;
        }

        if (e.key === '+' || e.key === '=' || e.code === 'NumpadAdd') {
            startKeyboardZoom(-1, e);
        } else if (e.key === '-' || e.code === 'NumpadSubtract') {
            startKeyboardZoom(1, e);
        } else if (e.key === '0') {
            e.preventDefault();
            e.stopPropagation();
            if (isAutopilotPlaying) stopAutopilot();
            heldZoomKeys.clear();
            targetHfov = 100;
            keyboardZoomActive = true;
            requestCameraFrame();
        } else if (e.key === 'n' || e.key === 'N') {
            e.preventDefault();
            e.stopPropagation();
            document.getElementById('btn-sound').click();
        } else if (e.key === 'h' || e.key === 'H') {
            e.preventDefault();
            e.stopPropagation();
            document.getElementById('btn-hd').click();
        } else if (e.key === '?' || e.key === '/' || e.key === 'k' || e.key === 'K') {
            e.preventDefault();
            e.stopPropagation();
            toggleKeyboardHelp();
        } else if (e.key === 'Escape' &&
            !document.getElementById('keyboard-help').hidden) {
            e.preventDefault();
            e.stopPropagation();
            setKeyboardHelpVisible(false);
        } else if (
            (e.code === 'KeyL' || e.key.toLowerCase() === 'l') &&
            !e.ctrlKey && !e.altKey && !e.metaKey
        ) {
            e.preventDefault();
            e.stopPropagation();
            toggleSway();
        } else if (e.key === 'c' || e.key === 'C') {
            e.preventDefault();
            e.stopPropagation();
            toggleYearComparison();
        } else if (e.key === "w" || e.key === "W" || e.key === "PageUp") {
            e.preventDefault();
            e.stopPropagation();
            stopAutopilot();
            goToStep(currentIndex + 1, true);
        } else if (e.key === "s" || e.key === "S" || e.key === "PageDown") {
            e.preventDefault();
            e.stopPropagation();
            stopAutopilot();
            goToStep(currentIndex - 1, false);
        } else if (isCameraRotationKey(e.key)) {
            e.preventDefault();
            e.stopPropagation();
            const key = getNormalizedKey(e.key);
            if (!e.repeat) {
                if (!cameraRotationActive) syncCameraTargets();
                if (key === 'ArrowLeft' || key === 'a') {
                    targetYaw = normalizeYaw(targetYaw - 7);
                } else if (key === 'ArrowRight' || key === 'd') {
                    targetYaw = normalizeYaw(targetYaw + 7);
                } else if (key === 'ArrowUp') {
                    targetPitch = Math.min(90, targetPitch + 5);
                } else if (key === 'ArrowDown') {
                    targetPitch = Math.max(-90, targetPitch - 5);
                }
            }
            heldKeys.add(key);
            cameraRotationActive = true;
            requestCameraFrame();
        } else if (e.key === "Home") {
            e.preventDefault();
            e.stopPropagation();
            stopAutopilot();
            goToStep(0, false);
        } else if (e.key === "End") {
            e.preventDefault();
            e.stopPropagation();
            stopAutopilot();
            goToStep(tourData.length - 1, false);
        } else if (e.code === "Space" || e.key === " ") {
            e.preventDefault();
            e.stopPropagation();
            toggleAutopilot();
        } else if (e.key === "f" || e.key === "F") {
            e.preventDefault();
            e.stopPropagation();
            toggleFullscreen();
        }
    }, true);

    window.addEventListener('keyup', (e) => {
        const key = getNormalizedKey(e.key);
        let zoomKey = null;
        if (e.key === '+' || e.key === '=' || e.code === 'NumpadAdd') {
            zoomKey = 'in';
        } else if (e.key === '-' || e.code === 'NumpadSubtract') {
            zoomKey = 'out';
        }
        const zoomKeyReleased = zoomKey && heldZoomKeys.delete(zoomKey);
        if (heldKeys.delete(key) || zoomKeyReleased) {
            e.stopPropagation();
            resetIdleTimer();
        }
    }, true);

    window.addEventListener('blur', () => {
        if (heldKeys.size > 0 || heldZoomKeys.size > 0) {
            heldKeys.clear();
            heldZoomKeys.clear();
            requestCameraFrame();
        }
    });

    window.addEventListener('pointerdown', () => {
        syncCameraTargets();
        isPointerSteering = true;
    }, { passive: true });

    window.addEventListener('mousedown', syncCameraTargets, { passive: true });
    window.addEventListener('touchstart', syncCameraTargets, { passive: true });

    ['pointerup', 'pointercancel', 'mouseup', 'touchend', 'touchcancel'].forEach(evt => {
        window.addEventListener(evt, () => {
            isPointerSteering = false;
        }, { passive: true });
    });

    window.addEventListener('mousemove', () => {
        resetIdleTimer();
        if (isPointerSteering) drawMiniMap();
    }, { passive: true });

    window.addEventListener('touchmove', drawMiniMap, { passive: true });

    ['mousedown', 'wheel', 'touchstart'].forEach(evt => {
        window.addEventListener(evt, resetIdleTimer, { passive: true });
    });
}
