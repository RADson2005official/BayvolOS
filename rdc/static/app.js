document.addEventListener('DOMContentLoaded', () => {
    // --- Core Input & Status Elements ---
    const topImageFileInput = document.getElementById('topImageFile');
    const frontImageFileInput = document.getElementById('frontImageFile');
    const processUploadedBtn = document.getElementById('processUploadedBtn');
    const loadStatus = document.getElementById('loadStatus');
    const exifStatusEl = document.getElementById('exifStatus');
    const exifMetaDetailsEl = document.getElementById('exifMetaDetails');
    const topImagePreview = document.getElementById('topImage');
    const frontImagePreview = document.getElementById('frontImage');

    // --- 3D Calibration, Geospatial & VLM Controls ---
    const calModeBayRadio = document.getElementById('calModeBay');
    const calModeScaleRadio = document.getElementById('calModeScale');
    const bayDimensionsFields = document.getElementById('bay-dimensions-fields');
    const scaleFactorFields = document.getElementById('scale-factor-fields');
    const bayWidthInput = document.getElementById('bayWidth');
    const bayLengthInput = document.getElementById('bayLength');
    const wallHeightInput = document.getElementById('wallHeight');
    const scaleFactorInput = document.getElementById('scaleFactor');

    const clearGeoBtn = document.getElementById('clearGeoBtn');
    const latitudeInput = document.getElementById('latitude');
    const longitudeInput = document.getElementById('longitude');
    const captureTimeInput = document.getElementById('captureTime');
    const bayAzimuthInput = document.getElementById('bayAzimuth');

    const vlmProviderSelect = document.getElementById('vlmProvider');
    const vlmModelInput = document.getElementById('vlmModel');
    const vlmApiKeyInput = document.getElementById('vlmApiKey');

    // --- Instant Re-calibration, Bay Presets & Click Overlays ---
    const applyRecalibrateBtn = document.getElementById('applyRecalibrateBtn');
    const recalTimingBadge = document.getElementById('recalTimingBadge');
    const bayPresetSelect = document.getElementById('bayPresetSelect');
    const bayPresetNameInput = document.getElementById('bayPresetName');
    const savePresetBtn = document.getElementById('savePresetBtn');
    const deletePresetBtn = document.getElementById('deletePresetBtn');

    const topOverlayCanvas = document.getElementById('topOverlayCanvas');
    const frontOverlayCanvas = document.getElementById('frontOverlayCanvas');
    const topCornersBadge = document.getElementById('topCornersBadge');
    const frontWallBadge = document.getElementById('frontWallBadge');
    const calTopCornersBtn = document.getElementById('calTopCornersBtn');
    const clearTopCornersBtn = document.getElementById('clearTopCornersBtn');
    const calFrontWallBtn = document.getElementById('calFrontWallBtn');
    const clearFrontWallBtn = document.getElementById('clearFrontWallBtn');

    // --- Batch Directory & Measurement History Controls ---
    const dirPathInput = document.getElementById('dirPath');
    const loadImagesBtn = document.getElementById('loadImagesBtn');
    const prevBtn = document.getElementById('prevBtn');
    const nextBtn = document.getElementById('nextBtn');
    const pairInfoEl = document.getElementById('pairInfo');
    const processCurrentBtn = document.getElementById('processCurrentBtn');
    const processAllBtn = document.getElementById('processAllBtn');
    const saveResultsBtn = document.getElementById('saveResultsBtn');
    const exportCsvBtn = document.getElementById('exportCsvBtn');
    const exportJsonBtn = document.getElementById('exportJsonBtn');
    const clearHistoryBtn = document.getElementById('clearHistoryBtn');
    const historyBody = document.getElementById('history-body');

    const statusDiv = document.getElementById('status');
    const consoleDiv = document.getElementById('console');
    const resultsBody = document.getElementById('results-body');
    const visualizationDiv = document.getElementById('visualization');

    // --- Analysis Insights Elements ---
    const analysisInsightsDiv = document.getElementById('analysis-insights');
    const calibrationSummaryCard = document.getElementById('calibration-summary-card');
    const calModeBadge = document.getElementById('calModeBadge');
    const calBayXY = document.getElementById('calBayXY');
    const calZMax = document.getElementById('calZMax');
    const calZMean = document.getElementById('calZMean');
    const calFrontScale = document.getElementById('calFrontScale');
    const calMethodText = document.getElementById('calMethodText');

    const solarSummaryCard = document.getElementById('solar-summary-card');
    const solarLightingBadge = document.getElementById('solarLightingBadge');
    const solarElevVal = document.getElementById('solarElevVal');
    const solarAzimVal = document.getElementById('solarAzimVal');
    const solarRelAngleVal = document.getElementById('solarRelAngleVal');
    const solarSourceText = document.getElementById('solarSourceText');
    const solarCoordsText = document.getElementById('solarCoordsText');

    const vlmSummaryCard = document.getElementById('vlm-summary-card');
    const vlmModeBadge = document.getElementById('vlmModeBadge');
    const vlmConfidenceBadge = document.getElementById('vlmConfidenceBadge');
    const vlmMaterialVal = document.getElementById('vlmMaterialVal');
    const vlmHwRatioVal = document.getElementById('vlmHwRatioVal');
    const vlmShedVal = document.getElementById('vlmShedVal');
    const vlmWallsVal = document.getElementById('vlmWallsVal');
    const vlmTopBreakdown = document.getElementById('vlmTopBreakdown');
    const vlmFrontBreakdown = document.getElementById('vlmFrontBreakdown');
    const vlmShadowRegions = document.getElementById('vlmShadowRegions');
    const vlmReasoningText = document.getElementById('vlmReasoningText');
    const vlmFallbackNote = document.getElementById('vlmFallbackNote');

    // --- Processing Pipeline Layers Window Elements ---
    const pipelineLayerCount = document.getElementById('pipelineLayerCount');
    const pipelineEmpty = document.getElementById('pipeline-empty');
    const pipelineContent = document.getElementById('pipeline-content');
    const pipelineModeToggle = document.getElementById('pipeline-mode-toggle');
    const pipelineSingleModeBtn = document.getElementById('pipelineSingleModeBtn');
    const pipelineAllModeBtn = document.getElementById('pipelineAllModeBtn');

    const pipelineTabs = document.getElementById('pipeline-tabs');
    const pipelineInspectorPanel = document.getElementById('pipeline-inspector-panel');
    const pipelineStageStepBadge = document.getElementById('pipeline-stage-step-badge');
    const pipelineStageTitle = document.getElementById('pipeline-stage-title');
    const pipelinePrevStageBtn = document.getElementById('pipelinePrevStageBtn');
    const pipelineNextStageBtn = document.getElementById('pipelineNextStageBtn');
    const pipelineDescription = document.getElementById('pipeline-description');
    const pipelineStageView = document.getElementById('pipeline-stage-view');
    const pipelineTopImg = document.getElementById('pipeline-top-img');
    const pipelineFrontImg = document.getElementById('pipeline-front-img');
    const pipelineTopTrigger = document.getElementById('pipeline-top-trigger');
    const pipelineFrontTrigger = document.getElementById('pipeline-front-trigger');
    const pipelineInspectTopBtn = document.getElementById('pipelineInspectTopBtn');
    const pipelineInspectFrontBtn = document.getElementById('pipelineInspectFrontBtn');
    const pipelineAllGrid = document.getElementById('pipeline-all-grid');

    // --- Lightbox Modal Elements ---
    const lightbox = document.getElementById('pipeline-lightbox');
    const lightboxBackdrop = document.getElementById('lightbox-backdrop');
    const lightboxStageBadge = document.getElementById('lightbox-stage-badge');
    const lightboxTitle = document.getElementById('lightbox-title');
    const lightboxSubtitle = document.getElementById('lightbox-subtitle');
    const lightboxViewSwitch = document.getElementById('lightbox-view-switch');
    const lightboxViewTopBtn = document.getElementById('lightboxViewTopBtn');
    const lightboxViewFrontBtn = document.getElementById('lightboxViewFrontBtn');
    const lightboxStageNav = document.getElementById('lightbox-stage-nav');
    const lightboxPrevBtn = document.getElementById('lightboxPrevBtn');
    const lightboxNextBtn = document.getElementById('lightboxNextBtn');
    const lightboxZoomOutBtn = document.getElementById('lightboxZoomOutBtn');
    const lightboxZoomLabel = document.getElementById('lightboxZoomLabel');
    const lightboxZoomInBtn = document.getElementById('lightboxZoomInBtn');
    const lightboxZoomResetBtn = document.getElementById('lightboxZoomResetBtn');
    const lightboxDownloadLink = document.getElementById('lightboxDownloadLink');
    const lightboxCloseBtn = document.getElementById('lightboxCloseBtn');
    const lightboxStageArea = document.getElementById('lightbox-stage-area');
    const lightboxImg = document.getElementById('lightbox-img');
    const lightboxHint = document.getElementById('lightbox-hint');

    // --- Application State ---
    let currentLayers = [];
    let activeStageIdx = 0;
    let pipelineViewMode = 'single'; // 'single' | 'all'
    let preferredVizMode = null; // null | 'image' | 'mesh'
    let activeMeshViewer = null;
    let exifRequestSeq = 0;
    let pendingExifPromise = null;
    let currentCacheKey = null;
    let currentResultState = null;
    let recalTimer = null;
    let loadedPairs = [];
    let activePairIdx = -1;
    let loadedPresets = [];
    let unsavedResults = [];
    let homographyCorners = []; // Array of up to 4 normalized [x, y] points
    let wallRefPoints = []; // Array of up to 2 normalized [x, y] points
    let captureMode = null; // null | 'top' | 'front'
    const exifAutoFilled = {
        latLon: false,
        time: false,
    };

    const lightboxState = {
        open: false,
        mode: 'layer', // 'layer' | 'single'
        stageIdx: 0,
        view: 'top', // 'top' | 'front'
        singleTitle: '',
        singleSubtitle: '',
        singleSrc: '',
        singleFilename: 'stockpile-inspect.png',
        zoom: 1,
        panX: 0,
        panY: 0,
        dragging: false,
        dragStartX: 0,
        dragStartY: 0,
    };

    // --- Helper Functions ---
    function updateStatus(message, isError = false) {
        if (statusDiv) {
            statusDiv.textContent = `Status: ${message}`;
            if (isError) {
                statusDiv.style.backgroundColor = 'rgba(220, 38, 38, 0.28)';
                statusDiv.style.borderColor = 'rgba(248, 113, 113, 0.65)';
                statusDiv.style.color = '#fecaca';
            } else {
                statusDiv.style.backgroundColor = 'rgba(255, 255, 255, 0.12)';
                statusDiv.style.borderColor = 'rgba(186, 230, 253, 0.28)';
                statusDiv.style.color = '#f8fafc';
            }
        }
        logToConsole(message);
    }

    function logToConsole(message) {
        if (!consoleDiv) return;
        const timestamp = new Date().toLocaleTimeString();
        const logEntry = document.createElement('div');
        logEntry.textContent = `[${timestamp}] ${message}`;
        consoleDiv.appendChild(logEntry);
        consoleDiv.scrollTop = consoleDiv.scrollHeight;
    }

    function checkFilesSelected() {
        const topFile = topImageFileInput && topImageFileInput.files.length > 0;
        const frontFile = frontImageFileInput && frontImageFileInput.files.length > 0;
        if (processUploadedBtn) {
            processUploadedBtn.disabled = !(topFile && frontFile);
        }
        if (!loadStatus) return;
        if (topFile && frontFile) {
            loadStatus.textContent = 'Ready to process.';
        } else if (topFile) {
            loadStatus.textContent = 'Front view image missing.';
        } else if (frontFile) {
            loadStatus.textContent = 'Top view image missing.';
        } else {
            loadStatus.textContent = 'Select top and front view images.';
        }
    }

    function previewImage(fileInput, imgElement) {
        if (!fileInput || !imgElement) return;
        if (fileInput.files && fileInput.files[0]) {
            const reader = new FileReader();
            reader.onload = function (e) {
                imgElement.src = e.target.result;
                imgElement.alt = `Preview: ${fileInput.files[0].name}`;
                redrawCalibrationOverlays();
                syncClickCalibrationButtons();
            };
            reader.readAsDataURL(fileInput.files[0]);
        } else {
            imgElement.removeAttribute('src');
            imgElement.alt = imgElement.id === 'topImage' ? 'Top View Image' : 'Front View Image';
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
        }
    }

    // --- Calibration, Geo & VLM UI Helpers ---
    function getSelectedCalibrationMode() {
        if (calModeScaleRadio && calModeScaleRadio.checked) {
            return 'scale_factor';
        }
        return 'bay_dimensions';
    }

    function syncCalibrationModeUI() {
        const isScale = getSelectedCalibrationMode() === 'scale_factor';
        if (bayDimensionsFields) {
            bayDimensionsFields.style.display = isScale ? 'none' : 'grid';
        }
        if (scaleFactorFields) {
            scaleFactorFields.style.display = isScale ? 'grid' : 'none';
        }
    }

    if (calModeBayRadio) {
        calModeBayRadio.addEventListener('change', () => {
            syncCalibrationModeUI();
            scheduleInstantRecalibrate();
        });
    }
    if (calModeScaleRadio) {
        calModeScaleRadio.addEventListener('change', () => {
            syncCalibrationModeUI();
            scheduleInstantRecalibrate();
        });
    }
    syncCalibrationModeUI();

    [bayWidthInput, bayLengthInput, wallHeightInput, scaleFactorInput].forEach((inp) => {
        if (inp) {
            inp.addEventListener('input', () => scheduleInstantRecalibrate());
        }
    });

    if (applyRecalibrateBtn) {
        applyRecalibrateBtn.addEventListener('click', () => runInstantRecalibrate());
    }

    function readCalibrationPayload() {
        const calMode = getSelectedCalibrationMode();
        const bayWVal = bayWidthInput ? bayWidthInput.value.trim() : '';
        const bayLVal = bayLengthInput ? bayLengthInput.value.trim() : '';
        const wallHVal = wallHeightInput ? wallHeightInput.value.trim() : '';
        const scaleVal = scaleFactorInput ? scaleFactorInput.value.trim() : '';

        if (calMode === 'bay_dimensions') {
            if (!bayWVal && !bayLVal) {
                return { error: 'Enter Bay Width or Bay Length (m) for Bay Dimensions calibration.' };
            }
            if ((bayWVal && !(Number(bayWVal) > 0)) || (bayLVal && !(Number(bayLVal) > 0))) {
                return { error: 'Bay Width and Bay Length must be greater than 0.' };
            }
            if (wallHVal && !(Number(wallHVal) > 0)) {
                return { error: 'Wall Height must be greater than 0 when specified.' };
            }
        } else if (!scaleVal || !(Number(scaleVal) > 0)) {
            return { error: 'Manual Scale Factor must be greater than 0.' };
        }

        const out = { calibrationMode: calMode };
        if (calMode === 'bay_dimensions') {
            if (bayWVal) out.bayWidth = Number(bayWVal);
            if (bayLVal) out.bayLength = Number(bayLVal);
            if (wallHVal) out.wallHeight = Number(wallHVal);
            if (scaleVal && Number(scaleVal) > 0) out.scaleFactor = Number(scaleVal);
        } else {
            out.scaleFactor = Number(scaleVal);
        }
        return out;
    }

    function scheduleInstantRecalibrate() {
        if (!currentCacheKey) return;
        if (recalTimer) clearTimeout(recalTimer);
        recalTimer = setTimeout(() => {
            runInstantRecalibrate();
        }, 220);
    }

    async function runInstantRecalibrate() {
        if (!currentCacheKey) return;
        const calPayload = readCalibrationPayload();
        if (calPayload.error) return;

        try {
            const response = await fetch('/recalibrate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ cache_key: currentCacheKey, ...calPayload }),
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || `HTTP ${response.status}`);
            }

            if (currentResultState) {
                currentResultState.volume = data.volume;
                currentResultState.calibration_metrics = data.calibration_metrics;
                currentResultState.visualization = {
                    mesh: data.visualization && data.visualization.mesh,
                    image: null, // Invalidate stale lazy 3D PNG on new calibration
                };
            }
            if (recalTimingBadge) {
                recalTimingBadge.textContent = `Recalibrated in ${Number(data.recalibrate_ms || 0).toFixed(1)} ms`;
            }
            updateStatus(`Instant recalibration: ${Number(data.volume).toFixed(3)} m³ (${Number(data.recalibrate_ms || 0).toFixed(1)} ms)`);
            appendResultRow(currentResultState || data, 'Recal');
            renderAnalysisInsights(currentResultState || data);
            if (data.visualization && data.visualization.mesh) {
                render3DVisualization(currentResultState ? currentResultState.visualization : data.visualization, currentResultState || data);
            }
        } catch (err) {
            logToConsole(`Recalibration error: ${err.message}`);
        }
    }

    // --- 4-Corner Top View & 2-Point Front Wall Click Calibration ---
    function syncClickCalibrationButtons() {
        const hasTop = Boolean(topImagePreview && topImagePreview.getAttribute('src'));
        const hasFront = Boolean(frontImagePreview && frontImagePreview.getAttribute('src'));
        if (calTopCornersBtn) {
            calTopCornersBtn.disabled = !hasTop;
            calTopCornersBtn.classList.toggle('active-capture', captureMode === 'top');
            calTopCornersBtn.textContent = captureMode === 'top'
                ? `Click Corner ${homographyCorners.length + 1}/4...`
                : 'Calibrate 4 Bay Corners';
        }
        if (clearTopCornersBtn) {
            clearTopCornersBtn.disabled = homographyCorners.length === 0;
        }
        if (topCornersBadge) {
            topCornersBadge.textContent = homographyCorners.length === 4
                ? '4/4 rectified'
                : `${homographyCorners.length}/4 corners`;
            topCornersBadge.classList.toggle('active', homographyCorners.length === 4);
        }

        if (calFrontWallBtn) {
            calFrontWallBtn.disabled = !hasFront;
            calFrontWallBtn.classList.toggle('active-capture', captureMode === 'front');
            calFrontWallBtn.textContent = captureMode === 'front'
                ? `Click Wall Pt ${wallRefPoints.length + 1}/2...`
                : 'Calibrate Wall Height';
        }
        if (clearFrontWallBtn) {
            clearFrontWallBtn.disabled = wallRefPoints.length === 0;
        }
        if (frontWallBadge) {
            frontWallBadge.textContent = wallRefPoints.length === 2
                ? '2/2 wall ref'
                : `${wallRefPoints.length}/2 wall pts`;
            frontWallBadge.classList.toggle('active', wallRefPoints.length === 2);
        }

        if (topOverlayCanvas) topOverlayCanvas.classList.toggle('capturing', captureMode === 'top');
        if (frontOverlayCanvas) frontOverlayCanvas.classList.toggle('capturing', captureMode === 'front');
    }

    function drawOverlayPoints(canvas, imgEl, points, isQuad) {
        if (!canvas || !imgEl) return;
        const w = Math.max(1, imgEl.clientWidth || imgEl.naturalWidth || 300);
        const h = Math.max(1, imgEl.clientHeight || imgEl.naturalHeight || 200);
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        ctx.clearRect(0, 0, w, h);
        if (!points || points.length === 0) return;

        const pxPts = points.map(([nx, ny]) => [nx * w, ny * h]);
        ctx.lineWidth = 2;
        if (isQuad) {
            ctx.strokeStyle = '#06b6d4';
            ctx.fillStyle = 'rgba(6, 182, 212, 0.16)';
            ctx.beginPath();
            pxPts.forEach(([px, py], i) => {
                if (i === 0) ctx.moveTo(px, py);
                else ctx.lineTo(px, py);
            });
            if (pxPts.length === 4) {
                ctx.closePath();
                ctx.fill();
            }
            ctx.stroke();
        } else {
            ctx.strokeStyle = '#ec4899';
            ctx.beginPath();
            pxPts.forEach(([px, py], i) => {
                if (i === 0) ctx.moveTo(px, py);
                else ctx.lineTo(px, py);
            });
            ctx.stroke();
        }

        pxPts.forEach(([px, py], i) => {
            ctx.fillStyle = isQuad ? '#0284c7' : '#db2777';
            ctx.beginPath();
            ctx.arc(px, py, 6, 0, Math.PI * 2);
            ctx.fill();
            ctx.strokeStyle = '#ffffff';
            ctx.lineWidth = 1.5;
            ctx.stroke();
            ctx.fillStyle = '#ffffff';
            ctx.font = 'bold 10px sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(isQuad ? String(i + 1) : (i === 0 ? 'T' : 'B'), px, py);
        });
    }

    function redrawCalibrationOverlays() {
        drawOverlayPoints(topOverlayCanvas, topImagePreview, homographyCorners, true);
        drawOverlayPoints(frontOverlayCanvas, frontImagePreview, wallRefPoints, false);
    }

    function setCaptureMode(mode) {
        captureMode = (captureMode === mode) ? null : mode;
        if (captureMode === 'top' && homographyCorners.length === 4) {
            homographyCorners = [];
        }
        if (captureMode === 'front' && wallRefPoints.length === 2) {
            wallRefPoints = [];
        }
        redrawCalibrationOverlays();
        syncClickCalibrationButtons();
    }

    if (calTopCornersBtn) calTopCornersBtn.addEventListener('click', () => setCaptureMode('top'));
    if (calFrontWallBtn) calFrontWallBtn.addEventListener('click', () => setCaptureMode('front'));
    if (clearTopCornersBtn) {
        clearTopCornersBtn.addEventListener('click', () => {
            homographyCorners = [];
            if (captureMode === 'top') captureMode = null;
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
        });
    }
    if (clearFrontWallBtn) {
        clearFrontWallBtn.addEventListener('click', () => {
            wallRefPoints = [];
            if (captureMode === 'front') captureMode = null;
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
        });
    }

    if (topOverlayCanvas) {
        topOverlayCanvas.addEventListener('click', (e) => {
            if (captureMode !== 'top') return;
            const rect = topOverlayCanvas.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0) return;
            const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
            const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
            homographyCorners.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
            if (homographyCorners.length >= 4) {
                homographyCorners = homographyCorners.slice(0, 4);
                captureMode = null;
                logToConsole('Top View 4-corner homography bay quad calibrated.');
            }
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
        });
    }

    if (frontOverlayCanvas) {
        frontOverlayCanvas.addEventListener('click', (e) => {
            if (captureMode !== 'front') return;
            const rect = frontOverlayCanvas.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0) return;
            const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
            const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
            wallRefPoints.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
            if (wallRefPoints.length >= 2) {
                wallRefPoints = wallRefPoints.slice(0, 2);
                captureMode = null;
                logToConsole('Front View 2-point retaining wall height reference calibrated.');
            }
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
        });
    }

    if (topImagePreview) topImagePreview.addEventListener('load', redrawCalibrationOverlays);
    if (frontImagePreview) frontImagePreview.addEventListener('load', redrawCalibrationOverlays);
    syncClickCalibrationButtons();

    // --- Saved Bay Presets (/api/bay_presets) ---
    async function loadBayPresets() {
        if (!bayPresetSelect) return;
        try {
            const resp = await fetch('/api/bay_presets');
            const data = await resp.json();
            if (!resp.ok) return;
            loadedPresets = Array.isArray(data.presets) ? data.presets : [];
            const prevVal = bayPresetSelect.value;
            bayPresetSelect.innerHTML = '<option value="">-- Select Saved Bay --</option>';
            loadedPresets.forEach((p) => {
                const opt = document.createElement('option');
                opt.value = p.name;
                opt.textContent = `${p.name} (${p.bay_width_m || '?'}×${p.bay_length_m || '?'}m)`;
                bayPresetSelect.appendChild(opt);
            });
            if (prevVal && loadedPresets.some((p) => p.name === prevVal)) {
                bayPresetSelect.value = prevVal;
            }
            if (deletePresetBtn) deletePresetBtn.disabled = !bayPresetSelect.value;
        } catch (err) {
            logToConsole(`Bay presets load error: ${err.message}`);
        }
    }

    if (bayPresetSelect) {
        bayPresetSelect.addEventListener('change', () => {
            const name = bayPresetSelect.value;
            if (deletePresetBtn) deletePresetBtn.disabled = !name;
            const preset = loadedPresets.find((p) => p.name === name);
            if (!preset) return;
            if (bayPresetNameInput) bayPresetNameInput.value = preset.name;
            if (preset.calibration_mode === 'scale_factor') {
                if (calModeScaleRadio) calModeScaleRadio.checked = true;
            } else if (calModeBayRadio) {
                calModeBayRadio.checked = true;
            }
            syncCalibrationModeUI();
            if (bayWidthInput && preset.bay_width_m != null) bayWidthInput.value = String(preset.bay_width_m);
            if (bayLengthInput && preset.bay_length_m != null) bayLengthInput.value = String(preset.bay_length_m);
            if (wallHeightInput && preset.wall_height_m != null) wallHeightInput.value = String(preset.wall_height_m);
            if (scaleFactorInput && preset.scale_factor != null) scaleFactorInput.value = String(preset.scale_factor);
            if (bayAzimuthInput && preset.bay_azimuth_deg != null) bayAzimuthInput.value = String(preset.bay_azimuth_deg);
            homographyCorners = Array.isArray(preset.homography_corners) ? preset.homography_corners : [];
            wallRefPoints = Array.isArray(preset.wall_ref_points) ? preset.wall_ref_points : [];
            redrawCalibrationOverlays();
            syncClickCalibrationButtons();
            logToConsole(`Loaded bay preset '${preset.name}'.`);
            scheduleInstantRecalibrate();
        });
    }

    if (savePresetBtn) {
        savePresetBtn.addEventListener('click', async () => {
            const name = bayPresetNameInput ? bayPresetNameInput.value.trim() : '';
            if (!name) {
                updateStatus('Enter a Preset Name (e.g., Bay 1) before saving.', true);
                return;
            }
            const cal = readCalibrationPayload();
            if (cal.error) {
                updateStatus(cal.error, true);
                return;
            }
            try {
                const resp = await fetch('/api/bay_presets', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        name,
                        calibration_mode: cal.calibrationMode,
                        bay_width_m: cal.bayWidth ?? null,
                        bay_length_m: cal.bayLength ?? null,
                        wall_height_m: cal.wallHeight ?? null,
                        scale_factor: cal.scaleFactor ?? 0.01,
                        bay_azimuth_deg: bayAzimuthInput ? Number(bayAzimuthInput.value || 0) : 0,
                        homography_corners: homographyCorners.length === 4 ? homographyCorners : null,
                        wall_ref_points: wallRefPoints.length === 2 ? wallRefPoints : null,
                    }),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
                await loadBayPresets();
                if (bayPresetSelect) bayPresetSelect.value = name;
                if (deletePresetBtn) deletePresetBtn.disabled = false;
                updateStatus(`Saved bay preset '${name}'.`);
            } catch (err) {
                updateStatus(`Failed to save preset: ${err.message}`, true);
            }
        });
    }

    if (deletePresetBtn) {
        deletePresetBtn.addEventListener('click', async () => {
            const name = bayPresetSelect ? bayPresetSelect.value : '';
            if (!name) return;
            try {
                const resp = await fetch(`/api/bay_presets?name=${encodeURIComponent(name)}`, { method: 'DELETE' });
                if (resp.ok) {
                    if (bayPresetNameInput && bayPresetNameInput.value === name) bayPresetNameInput.value = '';
                    await loadBayPresets();
                    updateStatus(`Deleted bay preset '${name}'.`);
                }
            } catch (err) {
                updateStatus(`Failed to delete preset: ${err.message}`, true);
            }
        });
    }

    function appendResultRow(result, tagLabel = null) {
        const cal = (result && result.calibration_metrics) ? result.calibration_metrics : {};
        const vlm = (result && result.vlm_analysis) ? result.vlm_analysis : {};
        const solar = (result && result.solar_context) ? result.solar_context : {};
        if (resultsBody) {
            const newRow = resultsBody.insertRow();
            newRow.insertCell(0).textContent = tagLabel ? `${resultsBody.rows.length} (${tagLabel})` : String(resultsBody.rows.length);
            newRow.insertCell(1).textContent = result.volume !== undefined ? Number(result.volume).toFixed(3) : 'Error';
            newRow.insertCell(2).textContent = (cal.bay_width_m !== undefined && cal.bay_length_m !== undefined)
                ? `${Number(cal.bay_width_m).toFixed(2)} × ${Number(cal.bay_length_m).toFixed(2)}`
                : '—';
            newRow.insertCell(3).textContent = cal.z_max_m !== undefined ? Number(cal.z_max_m).toFixed(2) : '—';
            newRow.insertCell(4).textContent = cal.calibration_mode === 'bay_dimensions'
                ? 'Bay Dims'
                : (cal.calibration_mode === 'scale_factor' ? 'Scale Factor' : (cal.calibration_mode || '—'));
            newRow.insertCell(5).textContent = result.timestamp || new Date().toLocaleTimeString();
        }
        unsavedResults.push({
            top_name: result.top_name || (topImageFileInput && topImageFileInput.files && topImageFileInput.files[0] ? topImageFileInput.files[0].name : 'top'),
            front_name: result.front_name || (frontImageFileInput && frontImageFileInput.files && frontImageFileInput.files[0] ? frontImageFileInput.files[0].name : 'front'),
            volume_m3: Number(result.volume || 0),
            z_max_m: cal.z_max_m ?? null,
            bay_width_m: cal.bay_width_m ?? null,
            bay_length_m: cal.bay_length_m ?? null,
            wall_height_m: cal.wall_height_m ?? null,
            scale_factor: result.scale_factor ?? cal.scale_factor_input ?? null,
            calibration_mode: cal.calibration_mode ?? null,
            calibration_method: cal.calibration_method ?? null,
            vlm_provider: vlm.provider_used ?? null,
            pile_material: vlm.pile_material ?? null,
            solar_lighting: solar.lighting_condition ?? null,
        });
        if (saveResultsBtn) saveResultsBtn.disabled = unsavedResults.length === 0;
    }

    async function loadHistoryTable() {
        if (!historyBody) return;
        try {
            const resp = await fetch('/api/history?limit=50');
            const data = await resp.json();
            if (!resp.ok) return;
            const rows = Array.isArray(data.history) ? data.history : [];
            historyBody.innerHTML = '';
            if (rows.length === 0) {
                const tr = historyBody.insertRow();
                const td = tr.insertCell(0);
                td.colSpan = 5;
                td.className = 'muted-note';
                td.textContent = 'No saved measurements yet.';
                return;
            }
            rows.forEach((h) => {
                const tr = historyBody.insertRow();
                tr.insertCell(0).textContent = String(h.created_at || '').replace('T', ' ').replace('Z', '');
                tr.insertCell(1).textContent = `${h.top_name || '?'} + ${h.front_name || '?'}`;
                tr.insertCell(2).textContent = h.volume_m3 != null ? Number(h.volume_m3).toFixed(3) : '—';
                tr.insertCell(3).textContent = h.z_max_m != null ? Number(h.z_max_m).toFixed(2) : '—';
                tr.insertCell(4).textContent = (h.bay_width_m != null && h.bay_length_m != null)
                    ? `${Number(h.bay_width_m).toFixed(1)}×${Number(h.bay_length_m).toFixed(1)}`
                    : '—';
            });
        } catch (err) {
            logToConsole(`History load error: ${err.message}`);
        }
    }

    if (saveResultsBtn) {
        saveResultsBtn.addEventListener('click', async () => {
            if (unsavedResults.length === 0) return;
            try {
                const resp = await fetch('/api/history', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ entries: unsavedResults }),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
                unsavedResults = [];
                saveResultsBtn.disabled = true;
                await loadHistoryTable();
                updateStatus(data.message || 'Saved results to measurement history.');
            } catch (err) {
                updateStatus(`Failed to save history: ${err.message}`, true);
            }
        });
    }

    if (exportCsvBtn) {
        exportCsvBtn.addEventListener('click', () => {
            window.location.href = '/api/history/export?format=csv';
        });
    }
    if (exportJsonBtn) {
        exportJsonBtn.addEventListener('click', () => {
            window.location.href = '/api/history/export?format=json';
        });
    }
    if (clearHistoryBtn) {
        clearHistoryBtn.addEventListener('click', async () => {
            try {
                const resp = await fetch('/api/history?all=true', { method: 'DELETE' });
                if (resp.ok) {
                    await loadHistoryTable();
                    updateStatus('Cleared saved measurement history.');
                }
            } catch (err) {
                updateStatus(`Failed to clear history: ${err.message}`, true);
            }
        });
    }

    // --- Batch Directory Loading & Navigation ---
    function showLoadedPair(idx) {
        if (idx < 0 || idx >= loadedPairs.length) return;
        activePairIdx = idx;
        const pair = loadedPairs[idx];
        if (pairInfoEl) {
            pairInfoEl.textContent = `Pair ${idx + 1}/${loadedPairs.length}: ${pair.label}`;
        }
        if (topImagePreview) {
            topImagePreview.src = pair.top_url;
            topImagePreview.alt = pair.top_name;
        }
        if (frontImagePreview) {
            frontImagePreview.src = pair.front_url;
            frontImagePreview.alt = pair.front_name;
        }
        if (prevBtn) prevBtn.disabled = idx <= 0;
        if (nextBtn) nextBtn.disabled = idx >= loadedPairs.length - 1;
        if (processCurrentBtn) processCurrentBtn.disabled = false;
        if (processAllBtn) processAllBtn.disabled = false;
        syncClickCalibrationButtons();
    }

    function buildBatchRequestBody() {
        const cal = readCalibrationPayload();
        if (cal.error) return cal;
        const body = { ...cal };
        const latVal = latitudeInput ? latitudeInput.value.trim() : '';
        const lonVal = longitudeInput ? longitudeInput.value.trim() : '';
        const capTimeVal = captureTimeInput ? captureTimeInput.value.trim() : '';
        const azimuthVal = bayAzimuthInput ? bayAzimuthInput.value.trim() : '';
        if (latVal && lonVal) {
            body.latitude = latVal;
            body.longitude = lonVal;
        }
        if (capTimeVal) body.captureTime = capTimeVal;
        if (azimuthVal) body.bayAzimuth = azimuthVal;
        body.vlmProvider = vlmProviderSelect ? vlmProviderSelect.value : 'auto';
        if (vlmModelInput && !vlmModelInput.disabled && vlmModelInput.value.trim()) {
            body.vlmModel = vlmModelInput.value.trim();
        }
        if (vlmApiKeyInput && !vlmApiKeyInput.disabled && vlmApiKeyInput.value.trim()) {
            body.vlmApiKey = vlmApiKeyInput.value.trim();
        }
        if (homographyCorners.length === 4) body.homographyCorners = homographyCorners;
        if (wallRefPoints.length === 2) body.wallRefPoints = wallRefPoints;
        return body;
    }

    function applyPipelineResultToUI(result, labelTag = null) {
        currentCacheKey = result.cache_key || null;
        currentResultState = result;
        if (applyRecalibrateBtn) applyRecalibrateBtn.disabled = !currentCacheKey;
        if (recalTimingBadge && currentCacheKey) {
            recalTimingBadge.textContent = result.cache_hit
                ? 'Cached CV/VLM ready — adjust dims for instant recalibration'
                : 'Ready — adjust dims above for instant recalibration';
        }
        appendResultRow(result, labelTag);
        renderAnalysisInsights(result);
        if (result.visualization && (result.visualization.image || result.visualization.mesh)) {
            render3DVisualization(result.visualization, result);
        }
        if (Array.isArray(result.layers)) {
            renderPipelineLayers(result.layers);
        }
    }

    if (loadImagesBtn) {
        loadImagesBtn.addEventListener('click', async () => {
            const directory = dirPathInput ? dirPathInput.value.trim() : '';
            if (!directory) {
                updateStatus('Enter a yard image directory path first.', true);
                return;
            }
            updateStatus(`Loading image pairs from ${directory}...`);
            try {
                const resp = await fetch('/load_images', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ directory }),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
                loadedPairs = Array.isArray(data.pairs) ? data.pairs : [];
                if (loadedPairs.length > 0) {
                    showLoadedPair(0);
                    updateStatus(data.message || `Loaded ${loadedPairs.length} image pairs.`);
                } else {
                    activePairIdx = -1;
                    if (pairInfoEl) pairInfoEl.textContent = 'No pairs found';
                    if (prevBtn) prevBtn.disabled = true;
                    if (nextBtn) nextBtn.disabled = true;
                    if (processCurrentBtn) processCurrentBtn.disabled = true;
                    if (processAllBtn) processAllBtn.disabled = true;
                    updateStatus('No image pairs found in directory.', true);
                }
            } catch (err) {
                updateStatus(`Failed to load images: ${err.message}`, true);
            }
        });
    }

    if (prevBtn) prevBtn.addEventListener('click', () => { if (activePairIdx > 0) showLoadedPair(activePairIdx - 1); });
    if (nextBtn) nextBtn.addEventListener('click', () => { if (activePairIdx < loadedPairs.length - 1) showLoadedPair(activePairIdx + 1); });

    if (processCurrentBtn) {
        processCurrentBtn.addEventListener('click', async () => {
            if (activePairIdx < 0) return;
            const body = buildBatchRequestBody();
            if (body.error) {
                updateStatus(body.error, true);
                return;
            }
            body.index = activePairIdx;
            updateStatus(`Processing pair ${activePairIdx + 1}/${loadedPairs.length}...`);
            processCurrentBtn.disabled = true;
            try {
                const resp = await fetch('/process_pair', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
                applyPipelineResultToUI(data, `P${activePairIdx + 1}`);
                updateStatus(`Processed pair ${activePairIdx + 1}: ${Number(data.volume).toFixed(3)} m³`);
            } catch (err) {
                updateStatus(`Error processing pair: ${err.message}`, true);
            } finally {
                processCurrentBtn.disabled = false;
            }
        });
    }

    if (processAllBtn) {
        processAllBtn.addEventListener('click', async () => {
            if (loadedPairs.length === 0) return;
            const body = buildBatchRequestBody();
            if (body.error) {
                updateStatus(body.error, true);
                return;
            }
            updateStatus(`Batch processing ${loadedPairs.length} yard pairs...`);
            processAllBtn.disabled = true;
            try {
                const resp = await fetch('/process_all', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
                const list = Array.isArray(data.results) ? data.results : [];
                list.forEach((resItem, i) => {
                    if (i === list.length - 1) {
                        applyPipelineResultToUI(resItem, `Batch-${i + 1}`);
                    } else {
                        appendResultRow(resItem, `Batch-${i + 1}`);
                    }
                });
                updateStatus(`${data.message} Total Volume: ${Number(data.total_volume || 0).toFixed(3)} m³`);
            } catch (err) {
                updateStatus(`Batch processing error: ${err.message}`, true);
            } finally {
                processAllBtn.disabled = false;
            }
        });
    }

    function syncVlmProviderUI() {
        if (!vlmProviderSelect) return;
        const prov = vlmProviderSelect.value || 'auto';
        const placeholders = {
            auto: 'Auto default model',
            ollama: 'e.g. qwen3.5:4b',
            gemini: 'e.g. gemini-2.5-flash',
            openai: 'e.g. gpt-4o-mini',
            semantic_cv: 'N/A for Semantic CV',
        };
        if (vlmModelInput) {
            vlmModelInput.placeholder = placeholders[prov] || 'Optional model';
            vlmModelInput.disabled = prov === 'semantic_cv';
        }
        if (vlmApiKeyInput) {
            const keyDisabled = prov === 'semantic_cv' || prov === 'ollama';
            vlmApiKeyInput.disabled = keyDisabled;
            vlmApiKeyInput.placeholder = keyDisabled
                ? 'Not required for local mode'
                : 'Optional (never persisted)';
        }
    }

    if (vlmProviderSelect) {
        vlmProviderSelect.addEventListener('change', syncVlmProviderUI);
        syncVlmProviderUI();
    }

    if (latitudeInput) {
        latitudeInput.addEventListener('input', () => { exifAutoFilled.latLon = false; });
    }
    if (longitudeInput) {
        longitudeInput.addEventListener('input', () => { exifAutoFilled.latLon = false; });
    }
    if (captureTimeInput) {
        captureTimeInput.addEventListener('input', () => { exifAutoFilled.time = false; });
    }
    if (clearGeoBtn) {
        clearGeoBtn.addEventListener('click', () => {
            if (latitudeInput) latitudeInput.value = '';
            if (longitudeInput) longitudeInput.value = '';
            if (captureTimeInput) captureTimeInput.value = '';
            if (bayAzimuthInput) bayAzimuthInput.value = '0';
            exifAutoFilled.latLon = false;
            exifAutoFilled.time = false;
            if (exifStatusEl) {
                exifStatusEl.dataset.state = 'idle';
                exifStatusEl.textContent = 'EXIF: Geo fields cleared';
            }
        });
    }

    async function extractMetadataForSelectedFiles() {
        const topFile = topImageFileInput && topImageFileInput.files && topImageFileInput.files[0];
        const frontFile = frontImageFileInput && frontImageFileInput.files && frontImageFileInput.files[0];

        if (!topFile && !frontFile) {
            ++exifRequestSeq;
            pendingExifPromise = null;
            if (exifAutoFilled.latLon) {
                if (latitudeInput) latitudeInput.value = '';
                if (longitudeInput) longitudeInput.value = '';
                exifAutoFilled.latLon = false;
            }
            if (exifAutoFilled.time) {
                if (captureTimeInput) captureTimeInput.value = '';
                exifAutoFilled.time = false;
            }
            if (exifStatusEl) {
                exifStatusEl.dataset.state = 'idle';
                exifStatusEl.textContent = 'EXIF: Select image(s) to auto-detect GPS & time';
            }
            if (exifMetaDetailsEl) {
                exifMetaDetailsEl.textContent = 'Select image files to auto-extract EXIF GPS, capture time, and lens focal length.';
            }
            return;
        }

        const reqId = ++exifRequestSeq;
        if (exifStatusEl) {
            exifStatusEl.dataset.state = 'loading';
            exifStatusEl.textContent = 'EXIF: Extracting metadata...';
        }

        const formData = new FormData();
        if (topFile) formData.append('topImageFile', topFile);
        if (frontFile) formData.append('frontImageFile', frontFile);

        const exifTask = (async () => {
            try {
                const response = await fetch('/extract_metadata', {
                    method: 'POST',
                    body: formData,
                });
                const data = await response.json();
                if (reqId !== exifRequestSeq) return;
                if (!response.ok) {
                    throw new Error(data.error || `HTTP ${response.status}`);
                }

                if (data.has_gps && data.latitude !== null && data.latitude !== undefined && data.longitude !== null && data.longitude !== undefined) {
                    const latEmpty = !latitudeInput || !latitudeInput.value.trim();
                    const lonEmpty = !longitudeInput || !longitudeInput.value.trim();
                    if ((latEmpty && lonEmpty) || exifAutoFilled.latLon) {
                        if (latitudeInput) latitudeInput.value = String(data.latitude);
                        if (longitudeInput) longitudeInput.value = String(data.longitude);
                        exifAutoFilled.latLon = true;
                    }
                } else if (exifAutoFilled.latLon) {
                    if (latitudeInput) latitudeInput.value = '';
                    if (longitudeInput) longitudeInput.value = '';
                    exifAutoFilled.latLon = false;
                }

                if (data.timestamp) {
                    const timeEmpty = !captureTimeInput || !captureTimeInput.value.trim();
                    if (timeEmpty || exifAutoFilled.time) {
                        if (captureTimeInput) captureTimeInput.value = String(data.timestamp);
                        exifAutoFilled.time = true;
                    }
                } else if (exifAutoFilled.time) {
                    if (captureTimeInput) captureTimeInput.value = '';
                    exifAutoFilled.time = false;
                }

                const dimParts = [];
                if (data.top_dimensions && data.top_dimensions.width && data.top_dimensions.height) {
                    dimParts.push(`Top ${data.top_dimensions.width}×${data.top_dimensions.height}`);
                }
                if (data.front_dimensions && data.front_dimensions.width && data.front_dimensions.height) {
                    dimParts.push(`Front ${data.front_dimensions.width}×${data.front_dimensions.height}`);
                }
                const dimLabel = dimParts.length > 0
                    ? dimParts.join(', ')
                    : (data.width && data.height ? `${data.width}×${data.height}` : '');

                if (exifStatusEl) {
                    if (data.has_gps || data.timestamp) {
                        exifStatusEl.dataset.state = 'found';
                        const parts = [];
                        if (data.has_gps) {
                            parts.push(`GPS ${Number(data.latitude).toFixed(4)}, ${Number(data.longitude).toFixed(4)}`);
                        }
                        if (data.timestamp) {
                            parts.push(String(data.timestamp).replace('T', ' '));
                        }
                        exifStatusEl.textContent = `EXIF: ${parts.join(' · ')}`;
                    } else {
                        exifStatusEl.dataset.state = 'none';
                        exifStatusEl.textContent = dimLabel
                            ? `EXIF: None (${dimLabel})`
                            : 'EXIF: No GPS/timestamp found';
                    }
                }

                if (exifMetaDetailsEl) {
                    const infoBits = [];
                    if (data.source_summary) infoBits.push(data.source_summary);
                    if (dimLabel) infoBits.push(dimLabel);
                    if (data.camera_model) infoBits.push(data.camera_model);
                    exifMetaDetailsEl.textContent = infoBits.join(' · ') || 'Metadata checked.';
                }

                logToConsole(`EXIF metadata (${data.source_summary || 'checked'})`);
            } catch (error) {
                if (reqId !== exifRequestSeq) return;
                if (exifStatusEl) {
                    exifStatusEl.dataset.state = 'error';
                    exifStatusEl.textContent = `EXIF check failed`;
                }
                if (exifMetaDetailsEl) {
                    exifMetaDetailsEl.textContent = `EXIF extraction error: ${error.message}`;
                }
                logToConsole(`EXIF extraction error: ${error.message}`);
            } finally {
                if (reqId === exifRequestSeq) {
                    pendingExifPromise = null;
                }
            }
        })();

        pendingExifPromise = exifTask;
        return exifTask;
    }

    if (topImageFileInput) {
        topImageFileInput.addEventListener('change', () => {
            previewImage(topImageFileInput, topImagePreview);
            checkFilesSelected();
            extractMetadataForSelectedFiles();
        });
    }

    if (frontImageFileInput) {
        frontImageFileInput.addEventListener('change', () => {
            previewImage(frontImageFileInput, frontImagePreview);
            checkFilesSelected();
            extractMetadataForSelectedFiles();
        });
    }

    // Allow clicking input preview images to inspect in lightbox once loaded
    if (topImagePreview) {
        topImagePreview.addEventListener('click', () => {
            const src = topImagePreview.getAttribute('src');
            if (src) {
                openSingleLightbox('Input Top View', 'Uploaded original top-view image', src, 'input_top_view.png');
            }
        });
    }
    if (frontImagePreview) {
        frontImagePreview.addEventListener('click', () => {
            const src = frontImagePreview.getAttribute('src');
            if (src) {
                openSingleLightbox('Input Front View', 'Uploaded original front-view image', src, 'input_front_view.png');
            }
        });
    }

    // --- Client-Side Upload Optimization (runs AFTER EXIF extraction on originals) ---
    function formatFileBytes(bytes) {
        const num = Number(bytes);
        if (!Number.isFinite(num) || num < 0) return '0 B';
        if (num < 1024) return `${Math.round(num)} B`;
        if (num < 1024 * 1024) return `${Math.round(num / 1024)} KB`;
        return `${(num / (1024 * 1024)).toFixed(1)} MB`;
    }

    function toJpegFilename(originalName) {
        const raw = String(originalName || 'image.jpg').trim() || 'image.jpg';
        return raw.replace(/\.[^.]+$/, '') + '.jpg';
    }

    /**
     * Downscale oversized images client-side via offscreen canvas to JPEG (<= maxDim)
     * so uploads stay well below AWS Lambda's 6 MB payload ceiling.
     * Falls back cleanly to the original File if canvas or image decode fails.
     */
    async function resizeImageForUpload(file, maxDim = 1600, quality = 0.88) {
        if (!file) {
            return { blob: file, filename: 'image.jpg', originalSize: 0, finalSize: 0, resized: false };
        }
        const originalSize = Number(file.size || 0);
        const originalName = file.name || 'image.jpg';

        if (typeof document === 'undefined' || typeof Image === 'undefined') {
            return { blob: file, filename: originalName, originalSize, finalSize: originalSize, resized: false };
        }

        const hasObjectUrl = typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function';
        let objectUrl = null;

        try {
            const srcUrl = await new Promise((resolve, reject) => {
                if (hasObjectUrl) {
                    try {
                        objectUrl = URL.createObjectURL(file);
                        resolve(objectUrl);
                        return;
                    } catch (_) {
                        // Fall through to FileReader fallback
                    }
                }
                if (typeof FileReader === 'undefined') {
                    reject(new Error('No image URL loader available'));
                    return;
                }
                const reader = new FileReader();
                reader.onload = (e) => resolve(e.target.result);
                reader.onerror = () => reject(new Error('Failed to read image file'));
                reader.readAsDataURL(file);
            });

            const img = await new Promise((resolve, reject) => {
                const imageEl = new Image();
                imageEl.onload = () => resolve(imageEl);
                imageEl.onerror = () => reject(new Error('Failed to decode image for resize'));
                imageEl.src = srcUrl;
            });

            const srcW = Number(img.naturalWidth || img.width || 0);
            const srcH = Number(img.naturalHeight || img.height || 0);
            if (srcW <= 0 || srcH <= 0) {
                return { blob: file, filename: originalName, originalSize, finalSize: originalSize, resized: false };
            }

            const exceedsDim = srcW > maxDim || srcH > maxDim;
            const exceedsPayloadTarget = originalSize > 2 * 1024 * 1024;
            if (!exceedsDim && !exceedsPayloadTarget) {
                return {
                    blob: file,
                    filename: originalName,
                    originalSize,
                    finalSize: originalSize,
                    resized: false,
                    width: srcW,
                    height: srcH,
                };
            }

            const scale = exceedsDim ? (maxDim / Math.max(srcW, srcH)) : 1;
            const dstW = Math.max(1, Math.round(srcW * scale));
            const dstH = Math.max(1, Math.round(srcH * scale));

            const canvas = document.createElement('canvas');
            canvas.width = dstW;
            canvas.height = dstH;
            const ctx = canvas && typeof canvas.getContext === 'function' ? canvas.getContext('2d') : null;
            if (!ctx || typeof canvas.toBlob !== 'function') {
                return { blob: file, filename: originalName, originalSize, finalSize: originalSize, resized: false };
            }

            ctx.drawImage(img, 0, 0, dstW, dstH);

            let jpegBlob = await new Promise((resolve) => {
                try {
                    canvas.toBlob((b) => resolve(b || null), 'image/jpeg', quality);
                } catch (_) {
                    resolve(null);
                }
            });

            if (jpegBlob && jpegBlob.size > 2.2 * 1024 * 1024) {
                const compactBlob = await new Promise((resolve) => {
                    try {
                        canvas.toBlob((b) => resolve(b || null), 'image/jpeg', Math.min(0.76, quality));
                    } catch (_) {
                        resolve(null);
                    }
                });
                if (compactBlob && compactBlob.size < jpegBlob.size) {
                    jpegBlob = compactBlob;
                }
            }

            if (!jpegBlob || (originalSize > 0 && jpegBlob.size >= originalSize && !exceedsDim)) {
                return { blob: file, filename: originalName, originalSize, finalSize: originalSize, resized: false };
            }

            const outName = toJpegFilename(originalName);
            let uploadFile = jpegBlob;
            if (typeof File === 'function') {
                try {
                    uploadFile = new File([jpegBlob], outName, {
                        type: 'image/jpeg',
                        lastModified: file.lastModified || Date.now(),
                    });
                } catch (_) {
                    uploadFile = jpegBlob;
                }
            }

            return {
                blob: uploadFile,
                filename: outName,
                originalSize,
                finalSize: Number(uploadFile.size || jpegBlob.size || originalSize),
                resized: true,
                width: dstW,
                height: dstH,
                origWidth: srcW,
                origHeight: srcH,
            };
        } catch (_) {
            return { blob: file, filename: originalName, originalSize, finalSize: originalSize, resized: false };
        } finally {
            if (objectUrl && typeof URL !== 'undefined' && typeof URL.revokeObjectURL === 'function') {
                try {
                    URL.revokeObjectURL(objectUrl);
                } catch (_) {
                    // Ignore cleanup errors
                }
            }
        }
    }

    // --- Upload & Process Handler ---
    if (processUploadedBtn) {
        processUploadedBtn.addEventListener('click', async () => {
            if (!topImageFileInput.files[0] || !frontImageFileInput.files[0]) {
                updateStatus('Please select both top and front view images.', true);
                return;
            }

            const calMode = getSelectedCalibrationMode();
            const bayWVal = bayWidthInput ? bayWidthInput.value.trim() : '';
            const bayLVal = bayLengthInput ? bayLengthInput.value.trim() : '';
            const wallHVal = wallHeightInput ? wallHeightInput.value.trim() : '';
            const scaleVal = scaleFactorInput ? scaleFactorInput.value.trim() : '';

            if (calMode === 'bay_dimensions') {
                if (!bayWVal && !bayLVal) {
                    updateStatus('Enter Bay Width or Bay Length (m) for Bay Dimensions calibration.', true);
                    return;
                }
                if ((bayWVal && !(Number(bayWVal) > 0)) || (bayLVal && !(Number(bayLVal) > 0))) {
                    updateStatus('Bay Width and Bay Length must be greater than 0.', true);
                    return;
                }
                if (wallHVal && !(Number(wallHVal) > 0)) {
                    updateStatus('Wall Height must be greater than 0 when specified.', true);
                    return;
                }
            } else if (!scaleVal || !(Number(scaleVal) > 0)) {
                updateStatus('Manual Scale Factor must be greater than 0.', true);
                return;
            }

            processUploadedBtn.disabled = true;

            try {
                // Ensure any in-flight /extract_metadata on original files completes before resizing
                if (pendingExifPromise) {
                    await pendingExifPromise;
                }

                const latVal = latitudeInput ? latitudeInput.value.trim() : '';
                const lonVal = longitudeInput ? longitudeInput.value.trim() : '';
                const capTimeVal = captureTimeInput ? captureTimeInput.value.trim() : '';
                const azimuthVal = bayAzimuthInput ? bayAzimuthInput.value.trim() : '';

                if ((latVal && !lonVal) || (!latVal && lonVal)) {
                    updateStatus('Provide both Latitude and Longitude (or leave both blank for EXIF fallback).', true);
                    return;
                }

                const topOrigFile = topImageFileInput.files[0];
                const frontOrigFile = frontImageFileInput.files[0];

                updateStatus('Optimizing images for upload...');
                const [topUpload, frontUpload] = await Promise.all([
                    resizeImageForUpload(topOrigFile, 1600, 0.88),
                    resizeImageForUpload(frontOrigFile, 1600, 0.88),
                ]);

                const totalOrigBytes = (topUpload.originalSize || 0) + (frontUpload.originalSize || 0);
                const totalFinalBytes = (topUpload.finalSize || 0) + (frontUpload.finalSize || 0);
                if (topUpload.resized || frontUpload.resized) {
                    const topPart = topUpload.resized
                        ? `Top ${formatFileBytes(topUpload.originalSize)} -> ${formatFileBytes(topUpload.finalSize)} (${topUpload.width}×${topUpload.height})`
                        : `Top ${formatFileBytes(topUpload.originalSize)}`;
                    const frontPart = frontUpload.resized
                        ? `Front ${formatFileBytes(frontUpload.originalSize)} -> ${formatFileBytes(frontUpload.finalSize)} (${frontUpload.width}×${frontUpload.height})`
                        : `Front ${formatFileBytes(frontUpload.originalSize)}`;
                    logToConsole(`Upload resize: ${topPart}, ${frontPart} | Total ${formatFileBytes(totalOrigBytes)} -> ${formatFileBytes(totalFinalBytes)}`);
                    updateStatus(`Processing uploaded images (${formatFileBytes(totalOrigBytes)} -> ${formatFileBytes(totalFinalBytes)})...`);
                } else {
                    if (totalOrigBytes > 0) {
                        logToConsole(`Upload payload: ${formatFileBytes(totalOrigBytes)} (within <=1600px Lambda limit)`);
                    }
                    updateStatus('Processing uploaded images (Calibration + Solar SfS + VLM)...');
                }

                const formData = new FormData();
                formData.append('topImageFile', topUpload.blob, topUpload.filename);
                formData.append('frontImageFile', frontUpload.blob, frontUpload.filename);
                formData.append('calibrationMode', calMode);

                if (calMode === 'bay_dimensions') {
                    if (bayWVal) formData.append('bayWidth', bayWVal);
                    if (bayLVal) formData.append('bayLength', bayLVal);
                    if (wallHVal) formData.append('wallHeight', wallHVal);
                    if (scaleVal && Number(scaleVal) > 0) formData.append('scaleFactor', scaleVal);
                } else {
                    formData.append('scaleFactor', scaleVal);
                }

                if (latVal && lonVal) {
                    formData.append('latitude', latVal);
                    formData.append('longitude', lonVal);
                }
                if (capTimeVal) {
                    formData.append('captureTime', capTimeVal);
                }
                if (azimuthVal) {
                    formData.append('bayAzimuth', azimuthVal);
                }

                if (homographyCorners.length === 4) {
                    formData.append('homographyCorners', JSON.stringify(homographyCorners));
                }
                if (wallRefPoints.length === 2) {
                    formData.append('wallRefPoints', JSON.stringify(wallRefPoints));
                }

                const vlmProviderVal = vlmProviderSelect ? vlmProviderSelect.value : 'auto';
                formData.append('vlmProvider', vlmProviderVal);
                if (vlmModelInput && !vlmModelInput.disabled && vlmModelInput.value.trim()) {
                    formData.append('vlmModel', vlmModelInput.value.trim());
                }
                if (vlmApiKeyInput && !vlmApiKeyInput.disabled && vlmApiKeyInput.value.trim()) {
                    formData.append('vlmApiKey', vlmApiKeyInput.value.trim());
                }

                const response = await fetch('/process_uploaded_images', {
                    method: 'POST',
                    body: formData,
                });

                const result = await response.json();

                if (!response.ok) {
                    throw new Error(result.error || `HTTP error! status: ${response.status}`);
                }

                updateStatus(result.message || 'Processing complete.');
                const cal = result.calibration_metrics || {};
                const solar = result.solar_context || {};
                const vlm = result.vlm_analysis || {};

                logToConsole(`Volume: ${result.volume !== undefined ? Number(result.volume).toFixed(3) : 'N/A'} m³`);
                if (cal.bay_width_m !== undefined && cal.bay_length_m !== undefined) {
                    logToConsole(
                        `Calibrated Bay: ${Number(cal.bay_width_m).toFixed(2)}m × ${Number(cal.bay_length_m).toFixed(2)}m` +
                        ` | Z max: ${Number(cal.z_max_m || 0).toFixed(2)}m | Mode: ${cal.calibration_mode || calMode}`
                    );
                }
                if (solar.available) {
                    logToConsole(
                        `Solar Context: ${solar.lighting_condition} (elev ${Number(solar.solar_elevation_deg).toFixed(1)}°, ` +
                        `az ${Number(solar.solar_azimuth_deg).toFixed(1)}°)`
                    );
                }
                if (vlm.provider_used) {
                    logToConsole(
                        `Scene Analyzer: ${vlm.mode === 'vlm' ? 'VLM' : 'Semantic CV'} (${vlm.provider_used}) — ${vlm.pile_material || 'granular'}`
                    );
                }
                logToConsole(`Processing Time: ${result.processing_time !== undefined ? Number(result.processing_time).toFixed(2) : 'N/A'}s`);

                applyPipelineResultToUI(result);
            } catch (error) {
                console.error('Error processing uploaded images:', error);
                updateStatus(`Error processing images: ${error.message}`, true);
            } finally {
                checkFilesSelected();
            }
        });
    }

    // =========================================================================
    //  0. Calibration, Geospatial Solar & VLM Scene Understanding Cards
    // =========================================================================
    function formatMaterialLabel(raw) {
        if (!raw) return 'Granular Material';
        return String(raw)
            .split('_')
            .map((w) => (w ? w[0].toUpperCase() + w.slice(1) : ''))
            .join(' ');
    }

    function formatLightingMeta(condition) {
        const table = {
            harsh_direct_sun: { label: 'Harsh Direct Sun', cls: 'badge-harsh' },
            moderate_angled_sun: { label: 'Moderate Angled Sun', cls: 'badge-moderate' },
            low_angle_long_shadows: { label: 'Low Angle / Long Shadows', cls: 'badge-low' },
            diffuse_or_night: { label: 'Diffuse / Night', cls: 'badge-diffuse' },
            not_provided: { label: 'Not Provided', cls: 'badge-muted' },
        };
        return table[condition] || { label: formatMaterialLabel(condition || 'not_provided'), cls: 'badge-muted' };
    }

    function renderClassBreakdownBar(containerEl, fractions) {
        if (!containerEl) return;
        containerEl.innerHTML = '';
        if (!fractions || typeof fractions !== 'object') {
            const emptyMsg = document.createElement('span');
            emptyMsg.className = 'config-hint';
            emptyMsg.textContent = 'No class breakdown available.';
            containerEl.appendChild(emptyMsg);
            return;
        }

        const sand = Math.max(0, Number(fractions.sand_aggregate || 0));
        const shadow = Math.max(0, Number(fractions.cast_shadow || 0));
        const shed = Math.max(0, Number(fractions.shed_roof_truss || 0));
        const wall = Math.max(0, Number(fractions.concrete_wall_floor || 0));
        const total = Math.max(sand + shadow + shed + wall, 1e-6);

        const bar = document.createElement('div');
        bar.className = 'vlm-stacked-bar';
        const segments = [
            { val: sand, cls: 'vlm-seg-sand', title: `Sand: ${(sand * 100).toFixed(1)}%` },
            { val: shadow, cls: 'vlm-seg-shadow', title: `Shadow: ${(shadow * 100).toFixed(1)}%` },
            { val: shed, cls: 'vlm-seg-shed', title: `Shed/Sky: ${(shed * 100).toFixed(1)}%` },
            { val: wall, cls: 'vlm-seg-wall', title: `Walls/Floor: ${(wall * 100).toFixed(1)}%` },
        ];
        segments.forEach((seg) => {
            const pct = (seg.val / total) * 100;
            if (pct <= 0) return;
            const div = document.createElement('div');
            div.className = seg.cls;
            div.style.width = `${pct.toFixed(2)}%`;
            div.title = seg.title;
            bar.appendChild(div);
        });
        containerEl.appendChild(bar);

        const pctRow = document.createElement('div');
        pctRow.className = 'vlm-pct-row';
        [
            `Sand ${(sand * 100).toFixed(1)}%`,
            `Shadow ${(shadow * 100).toFixed(1)}%`,
            `Shed ${(shed * 100).toFixed(1)}%`,
            `Walls ${(wall * 100).toFixed(1)}%`,
        ].forEach((txt) => {
            const span = document.createElement('span');
            span.textContent = txt;
            pctRow.appendChild(span);
        });
        containerEl.appendChild(pctRow);
    }

    function renderAnalysisInsights(result) {
        if (!analysisInsightsDiv || !result) return;
        const cal = result.calibration_metrics;
        const solar = result.solar_context;
        const vlm = result.vlm_analysis;
        const exif = result.exif_metadata || {};

        if (!cal && !solar && !vlm) {
            analysisInsightsDiv.style.display = 'none';
            return;
        }
        analysisInsightsDiv.style.display = 'flex';

        // 1) Calibration Metrics Card
        if (calibrationSummaryCard) {
            calibrationSummaryCard.style.display = cal ? 'block' : 'none';
            if (cal) {
                const isBayMode = cal.calibration_mode === 'bay_dimensions';
                if (calModeBadge) {
                    calModeBadge.textContent = isBayMode ? 'Bay Dimensions' : 'Scale Factor (m/px)';
                    calModeBadge.className = `insight-badge ${isBayMode ? 'badge-blue' : 'badge-amber'}`;
                }
                if (calBayXY) {
                    calBayXY.textContent = `${Number(cal.bay_width_m).toFixed(2)} × ${Number(cal.bay_length_m).toFixed(2)} m` +
                        (cal.bay_area_m2 !== undefined ? ` (${Number(cal.bay_area_m2).toFixed(1)} m²)` : '');
                }
                if (calZMax) {
                    calZMax.textContent = `${Number(cal.z_max_m || 0).toFixed(2)} m`;
                }
                if (calZMean) {
                    const wallStr = cal.wall_height_m != null ? `${Number(cal.wall_height_m).toFixed(2)} m` : 'None';
                    calZMean.textContent = `${Number(cal.z_mean_m || 0).toFixed(2)} m / Wall: ${wallStr}`;
                }
                if (calFrontScale) {
                    const mmPx = cal.front_px_to_m != null ? `${(Number(cal.front_px_to_m) * 1000).toFixed(2)} mm/px` : '—';
                    const fillPct = cal.pile_fill_fraction != null ? `${(Number(cal.pile_fill_fraction) * 100).toFixed(0)}% fill` : '';
                    calFrontScale.textContent = fillPct ? `${mmPx} · ${fillPct}` : mmPx;
                }
                if (calMethodText) {
                    calMethodText.textContent = cal.calibration_method || 'Calibrated 3D grid';
                }
            }
        }

        // 2) Solar & Geospatial Context Card
        if (solarSummaryCard) {
            solarSummaryCard.style.display = solar ? 'block' : 'none';
            if (solar) {
                const avail = Boolean(solar.available);
                const lightMeta = formatLightingMeta(avail ? solar.lighting_condition : 'not_provided');
                if (solarLightingBadge) {
                    solarLightingBadge.textContent = lightMeta.label;
                    solarLightingBadge.className = `insight-badge ${lightMeta.cls}`;
                }
                if (solarElevVal) {
                    solarElevVal.textContent = (avail && solar.solar_elevation_deg != null)
                        ? `${Number(solar.solar_elevation_deg).toFixed(1)}°`
                        : '—';
                }
                if (solarAzimVal) {
                    solarAzimVal.textContent = (avail && solar.solar_azimuth_deg != null)
                        ? `${Number(solar.solar_azimuth_deg).toFixed(1)}°`
                        : '—';
                }
                if (solarRelAngleVal) {
                    solarRelAngleVal.textContent = (avail && solar.relative_sun_angle_deg != null)
                        ? `${Number(solar.relative_sun_angle_deg).toFixed(1)}°`
                        : '—';
                }
                if (solarSourceText) {
                    if (avail) {
                        const fb = exif.solar_fallback_used || {};
                        const srcParts = [];
                        if (solar.source) srcParts.push(String(solar.source).toUpperCase());
                        if (fb.gps || fb.timestamp) srcParts.push('EXIF auto-fallback');
                        if (solar.timestamp_iso) srcParts.push(solar.timestamp_iso);
                        solarSourceText.textContent = srcParts.join(' · ') || 'Active';
                    } else {
                        solarSourceText.textContent = solar.note || 'No GPS/timestamp provided; directional SfS disabled.';
                    }
                }
                if (solarCoordsText) {
                    if (avail && solar.latitude != null && solar.longitude != null) {
                        const shdVec = (solar.shadow_dx != null && solar.shadow_dy != null)
                            ? `Shadow vec (${Number(solar.shadow_dx).toFixed(2)}, ${Number(solar.shadow_dy).toFixed(2)})`
                            : '';
                        solarCoordsText.textContent = `${Number(solar.latitude).toFixed(5)}°, ${Number(solar.longitude).toFixed(5)}°` +
                            ` · Bay ${Number(solar.bay_azimuth_deg || 0).toFixed(0)}°` +
                            (shdVec ? ` · ${shdVec}` : '');
                    } else {
                        solarCoordsText.textContent = exif.source_summary || 'Enter Latitude/Longitude or upload GPS-tagged image.';
                    }
                }
            }
        }

        // 3) VLM Scene Understanding Card
        if (vlmSummaryCard) {
            vlmSummaryCard.style.display = vlm ? 'block' : 'none';
            if (vlm) {
                const isLiveVlm = vlm.mode === 'vlm';
                if (vlmModeBadge) {
                    const prov = vlm.provider_used || 'semantic_cv';
                    const modelTag = vlm.model_used ? ` (${vlm.model_used})` : '';
                    vlmModeBadge.textContent = isLiveVlm
                        ? `Live VLM: ${prov}${modelTag}`
                        : `Semantic CV (${prov})`;
                    vlmModeBadge.className = `insight-badge ${isLiveVlm ? 'badge-green' : 'badge-blue'}`;
                }
                if (vlmConfidenceBadge) {
                    const confPct = vlm.confidence != null ? Math.round(Number(vlm.confidence) * 100) : null;
                    vlmConfidenceBadge.textContent = confPct !== null ? `Confidence: ${confPct}%` : 'Confidence: —';
                    vlmConfidenceBadge.className = `insight-badge ${confPct !== null && confPct >= 75 ? 'badge-green' : 'badge-amber'}`;
                }
                if (vlmMaterialVal) {
                    vlmMaterialVal.textContent = formatMaterialLabel(vlm.pile_material);
                }
                if (vlmHwRatioVal) {
                    vlmHwRatioVal.textContent = vlm.estimated_height_to_wall_ratio != null
                        ? `${Number(vlm.estimated_height_to_wall_ratio).toFixed(2)}×`
                        : '—';
                }
                if (vlmShedVal) {
                    vlmShedVal.textContent = vlm.shed_detected ? 'Detected & Masked' : 'Not Detected';
                }
                if (vlmWallsVal) {
                    const wallY = vlm.front_wall_top_y_norm != null ? ` (y=${Number(vlm.front_wall_top_y_norm).toFixed(2)})` : '';
                    vlmWallsVal.textContent = (vlm.concrete_walls_detected ? 'Detected' : 'Open/Border') + wallY;
                }

                renderClassBreakdownBar(vlmTopBreakdown, vlm.top_class_fractions);
                renderClassBreakdownBar(vlmFrontBreakdown, vlm.front_class_fractions);

                if (vlmShadowRegions) {
                    vlmShadowRegions.innerHTML = '';
                    const regions = Array.isArray(vlm.shadow_regions) ? vlm.shadow_regions : [];
                    if (regions.length > 0) {
                        regions.forEach((reg) => {
                            const pill = document.createElement('span');
                            pill.className = 'vlm-shadow-pill';
                            pill.textContent = `Shadow: ${reg}`;
                            vlmShadowRegions.appendChild(pill);
                        });
                    } else {
                        const pill = document.createElement('span');
                        pill.className = 'vlm-shadow-pill';
                        const topShd = Number(vlm.shadow_fraction_top || 0) * 100;
                        const frontShd = Number(vlm.shadow_fraction_front || 0) * 100;
                        pill.textContent = `Shadows: Top ${topShd.toFixed(1)}% · Front ${frontShd.toFixed(1)}%`;
                        vlmShadowRegions.appendChild(pill);
                    }
                }

                if (vlmReasoningText) {
                    vlmReasoningText.textContent = vlm.reasoning || 'Scene segmented into sand/aggregate, cast shadow, shed trusses, and concrete bay walls.';
                }
                if (vlmFallbackNote) {
                    if (vlm.fallback_note) {
                        vlmFallbackNote.style.display = 'block';
                        vlmFallbackNote.textContent = `Provider fallback note: ${vlm.fallback_note}`;
                    } else {
                        vlmFallbackNote.style.display = 'none';
                        vlmFallbackNote.textContent = '';
                    }
                }
            }
        }
    }

    // =========================================================================
    //  1. Visual Processing Pipeline Window & Fullscreen Inspect Lightbox
    // =========================================================================
    function parseStageLabel(layer, idx) {
        const raw = (layer && layer.name) ? String(layer.name).trim() : `Stage ${idx + 1}`;
        const numStr = String(idx + 1).padStart(2, '0');
        const match = raw.match(/^Stage\s*\d+\s*[:\-–]\s*(.+)$/i);
        const shortName = match ? match[1].trim() : raw;
        return { numStr, fullName: raw, shortName };
    }

    function setPipelineMode(mode) {
        pipelineViewMode = mode === 'all' ? 'all' : 'single';
        if (pipelineSingleModeBtn) {
            const isSingle = pipelineViewMode === 'single';
            pipelineSingleModeBtn.classList.toggle('active', isSingle);
            pipelineSingleModeBtn.setAttribute('aria-pressed', String(isSingle));
        }
        if (pipelineAllModeBtn) {
            const isAll = pipelineViewMode === 'all';
            pipelineAllModeBtn.classList.toggle('active', isAll);
            pipelineAllModeBtn.setAttribute('aria-pressed', String(isAll));
        }

        if (pipelineViewMode === 'single') {
            if (pipelineAllGrid) pipelineAllGrid.style.display = 'none';
            if (pipelineInspectorPanel) pipelineInspectorPanel.style.display = 'block';
            showSingleStage(activeStageIdx);
        } else {
            if (pipelineInspectorPanel) pipelineInspectorPanel.style.display = 'none';
            showAllStages();
        }
    }

    function updatePipelineFlowHighlights(idx) {
        if (!pipelineTabs) return;
        const cards = pipelineTabs.querySelectorAll('.pipeline-flow-card');
        cards.forEach((card, cardIdx) => {
            const isActive = cardIdx === idx;
            card.classList.toggle('active', isActive);
            card.setAttribute('aria-selected', String(isActive));
        });
        const arrows = pipelineTabs.querySelectorAll('.pipeline-flow-arrow');
        arrows.forEach((arrow) => {
            const arrowStage = Number(arrow.dataset.arrowIdx || 0);
            arrow.classList.toggle('reached', arrowStage <= idx);
        });
    }

    function showSingleStage(idx) {
        const layer = currentLayers[idx];
        if (!layer) return;
        activeStageIdx = idx;
        updatePipelineFlowHighlights(idx);

        const { fullName } = parseStageLabel(layer, idx);
        if (pipelineStageStepBadge) {
            pipelineStageStepBadge.textContent = `Stage ${idx + 1} of ${currentLayers.length}`;
        }
        if (pipelineStageTitle) {
            pipelineStageTitle.textContent = fullName;
        }
        if (pipelineDescription) {
            pipelineDescription.style.display = layer.description ? 'block' : 'none';
            pipelineDescription.textContent = layer.description || '';
        }
        if (pipelineStageView) {
            pipelineStageView.style.display = 'grid';
        }
        if (pipelineTopImg) {
            pipelineTopImg.src = layer.top_image || '';
            pipelineTopImg.alt = `${fullName} - Top View`;
        }
        if (pipelineFrontImg) {
            pipelineFrontImg.src = layer.front_image || '';
            pipelineFrontImg.alt = `${fullName} - Front View`;
        }
        if (pipelinePrevStageBtn) {
            pipelinePrevStageBtn.disabled = idx <= 0;
        }
        if (pipelineNextStageBtn) {
            pipelineNextStageBtn.disabled = idx >= currentLayers.length - 1;
        }
    }

    function showAllStages() {
        if (!pipelineAllGrid) return;
        pipelineAllGrid.innerHTML = '';

        currentLayers.forEach((layer, idx) => {
            if (idx > 0) {
                const connector = document.createElement('div');
                connector.className = 'pipeline-flow-row-connector';
                connector.setAttribute('aria-hidden', 'true');
                connector.textContent = `\u2193 Flow to Stage ${idx + 1}`;
                pipelineAllGrid.appendChild(connector);
            }

            const { numStr, fullName } = parseStageLabel(layer, idx);
            const row = document.createElement('div');
            row.className = 'pipeline-grid-row';
            row.id = `pipeline-flow-row-${idx}`;
            if (idx === activeStageIdx) {
                row.classList.add('highlighted');
            }

            const header = document.createElement('div');
            header.className = 'pipeline-grid-row-header';

            const titleBlock = document.createElement('div');
            const titleWrap = document.createElement('div');
            titleWrap.className = 'pipeline-grid-row-title-wrap';

            const stepBadge = document.createElement('span');
            stepBadge.className = 'pipeline-step-badge';
            stepBadge.textContent = `Stage ${numStr}`;

            const title = document.createElement('h4');
            title.textContent = fullName;

            titleWrap.appendChild(stepBadge);
            titleWrap.appendChild(title);
            titleBlock.appendChild(titleWrap);

            if (layer.description) {
                const desc = document.createElement('p');
                desc.textContent = layer.description;
                titleBlock.appendChild(desc);
            }

            const jumpBtn = document.createElement('button');
            jumpBtn.type = 'button';
            jumpBtn.className = 'pipeline-step-nav-btn';
            jumpBtn.textContent = 'Focus in Inspector';
            jumpBtn.addEventListener('click', () => {
                activeStageIdx = idx;
                setPipelineMode('single');
            });

            header.appendChild(titleBlock);
            header.appendChild(jumpBtn);
            row.appendChild(header);

            const views = document.createElement('div');
            views.className = 'pipeline-stage-view';

            views.appendChild(createAllLayerViewCard(idx, 'top', 'Top View', layer.top_image || '', fullName));
            views.appendChild(createAllLayerViewCard(idx, 'front', 'Front View', layer.front_image || '', fullName));

            row.appendChild(views);
            pipelineAllGrid.appendChild(row);
        });

        pipelineAllGrid.style.display = 'flex';
    }

    function createAllLayerViewCard(stageIdx, viewKey, viewLabel, imgSrc, stageName) {
        const card = document.createElement('div');
        card.className = 'pipeline-view-card';

        const head = document.createElement('div');
        head.className = 'pipeline-view-card-head';

        const label = document.createElement('h4');
        label.textContent = viewLabel;

        const inspectBtn = document.createElement('button');
        inspectBtn.type = 'button';
        inspectBtn.className = 'pipeline-inspect-btn';
        inspectBtn.innerHTML = 'Inspect &#x2922;';
        inspectBtn.title = `Open ${stageName} (${viewLabel}) fullscreen`;
        inspectBtn.addEventListener('click', () => openLayerLightbox(stageIdx, viewKey));

        head.appendChild(label);
        head.appendChild(inspectBtn);

        const trigger = document.createElement('div');
        trigger.className = 'pipeline-img-trigger';
        trigger.setAttribute('tabindex', '0');
        trigger.setAttribute('role', 'button');
        trigger.setAttribute('aria-label', `Inspect ${stageName} - ${viewLabel}`);

        const img = document.createElement('img');
        img.src = imgSrc;
        img.alt = `${stageName} - ${viewLabel}`;

        const hint = document.createElement('span');
        hint.className = 'pipeline-img-overlay-hint';
        hint.textContent = 'Click to inspect';

        trigger.appendChild(img);
        trigger.appendChild(hint);
        trigger.addEventListener('click', () => openLayerLightbox(stageIdx, viewKey));
        trigger.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                openLayerLightbox(stageIdx, viewKey);
            }
        });

        card.appendChild(head);
        card.appendChild(trigger);
        return card;
    }

    function renderPipelineLayers(layers) {
        if (!pipelineContent || !pipelineTabs) return;
        currentLayers = Array.isArray(layers) ? layers : [];
        const count = currentLayers.length;

        logToConsole(`Processing pipeline layers: ${count}`);
        console.log(`Processing pipeline layers: ${count}`);

        if (pipelineLayerCount) {
            pipelineLayerCount.textContent = `${count} ${count === 1 ? 'layer' : 'layers'}`;
        }

        if (count === 0) {
            if (pipelineEmpty) pipelineEmpty.style.display = 'block';
            pipelineContent.style.display = 'none';
            if (pipelineModeToggle) pipelineModeToggle.style.display = 'none';
            return;
        }

        if (pipelineEmpty) pipelineEmpty.style.display = 'none';
        pipelineContent.style.display = 'block';
        if (pipelineModeToggle) pipelineModeToggle.style.display = 'inline-flex';
        pipelineTabs.innerHTML = '';

        currentLayers.forEach((layer, idx) => {
            if (idx > 0) {
                const arrow = document.createElement('div');
                arrow.className = 'pipeline-flow-arrow';
                arrow.dataset.arrowIdx = String(idx);
                arrow.setAttribute('aria-hidden', 'true');
                arrow.textContent = '\u2192';
                pipelineTabs.appendChild(arrow);
            }

            const { numStr, fullName, shortName } = parseStageLabel(layer, idx);
            const cardBtn = document.createElement('button');
            cardBtn.type = 'button';
            cardBtn.className = 'pipeline-tab pipeline-flow-card';
            cardBtn.setAttribute('role', 'tab');
            cardBtn.setAttribute('aria-selected', 'false');
            cardBtn.title = fullName;
            cardBtn.setAttribute('aria-label', fullName);

            const topRow = document.createElement('div');
            topRow.className = 'pipeline-card-top';

            const numSpan = document.createElement('span');
            numSpan.className = 'pipeline-card-num';
            numSpan.textContent = numStr;

            const titleSpan = document.createElement('span');
            titleSpan.className = 'pipeline-card-title';
            titleSpan.textContent = shortName;

            topRow.appendChild(numSpan);
            topRow.appendChild(titleSpan);

            const thumbs = document.createElement('div');
            thumbs.className = 'pipeline-card-thumbs';

            const topSlot = document.createElement('div');
            topSlot.className = 'pipeline-thumb-slot';
            const topThumb = document.createElement('img');
            topThumb.src = layer.top_image || '';
            topThumb.alt = `${fullName} Top Thumbnail`;
            const topLbl = document.createElement('span');
            topLbl.className = 'pipeline-thumb-label';
            topLbl.textContent = 'Top';
            topSlot.appendChild(topThumb);
            topSlot.appendChild(topLbl);

            const frontSlot = document.createElement('div');
            frontSlot.className = 'pipeline-thumb-slot';
            const frontThumb = document.createElement('img');
            frontThumb.src = layer.front_image || '';
            frontThumb.alt = `${fullName} Front Thumbnail`;
            const frontLbl = document.createElement('span');
            frontLbl.className = 'pipeline-thumb-label';
            frontLbl.textContent = 'Front';
            frontSlot.appendChild(frontThumb);
            frontSlot.appendChild(frontLbl);

            thumbs.appendChild(topSlot);
            thumbs.appendChild(frontSlot);

            cardBtn.appendChild(topRow);
            cardBtn.appendChild(thumbs);

            cardBtn.addEventListener('click', () => {
                activeStageIdx = idx;
                updatePipelineFlowHighlights(idx);
                if (pipelineViewMode === 'single') {
                    showSingleStage(idx);
                } else {
                    const rows = pipelineAllGrid ? pipelineAllGrid.querySelectorAll('.pipeline-grid-row') : [];
                    rows.forEach((r, rIdx) => r.classList.toggle('highlighted', rIdx === idx));
                    const targetRow = document.getElementById(`pipeline-flow-row-${idx}`);
                    if (targetRow) {
                        targetRow.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    }
                }
            });

            pipelineTabs.appendChild(cardBtn);
        });

        activeStageIdx = 0;
        setPipelineMode(pipelineViewMode);
    }

    // Pipeline inspector & mode event listeners
    if (pipelineSingleModeBtn) {
        pipelineSingleModeBtn.addEventListener('click', () => setPipelineMode('single'));
    }
    if (pipelineAllModeBtn) {
        pipelineAllModeBtn.addEventListener('click', () => setPipelineMode('all'));
    }
    if (pipelinePrevStageBtn) {
        pipelinePrevStageBtn.addEventListener('click', () => {
            if (activeStageIdx > 0) showSingleStage(activeStageIdx - 1);
        });
    }
    if (pipelineNextStageBtn) {
        pipelineNextStageBtn.addEventListener('click', () => {
            if (activeStageIdx < currentLayers.length - 1) showSingleStage(activeStageIdx + 1);
        });
    }

    function bindInspectTrigger(el, viewKey) {
        if (!el) return;
        el.addEventListener('click', () => {
            if (currentLayers.length > 0) openLayerLightbox(activeStageIdx, viewKey);
        });
        el.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                if (currentLayers.length > 0) openLayerLightbox(activeStageIdx, viewKey);
            }
        });
    }

    bindInspectTrigger(pipelineTopTrigger, 'top');
    bindInspectTrigger(pipelineFrontTrigger, 'front');
    if (pipelineInspectTopBtn) {
        pipelineInspectTopBtn.addEventListener('click', () => {
            if (currentLayers.length > 0) openLayerLightbox(activeStageIdx, 'top');
        });
    }
    if (pipelineInspectFrontBtn) {
        pipelineInspectFrontBtn.addEventListener('click', () => {
            if (currentLayers.length > 0) openLayerLightbox(activeStageIdx, 'front');
        });
    }

    // --- Lightbox Implementation ---
    function applyLightboxTransform() {
        if (!lightboxImg) return;
        lightboxImg.style.transform = `translate(${lightboxState.panX}px, ${lightboxState.panY}px) scale(${lightboxState.zoom})`;
        lightboxImg.style.cursor = lightboxState.zoom > 1 ? (lightboxState.dragging ? 'grabbing' : 'grab') : 'zoom-in';
        if (lightboxZoomLabel) {
            lightboxZoomLabel.textContent = Math.abs(lightboxState.zoom - 1) < 0.02
                ? 'Fit'
                : `${Math.round(lightboxState.zoom * 100)}%`;
        }
    }

    function resetLightboxZoom() {
        lightboxState.zoom = 1;
        lightboxState.panX = 0;
        lightboxState.panY = 0;
        applyLightboxTransform();
    }

    function renderLightboxContent() {
        if (!lightbox) return;
        if (lightboxState.mode === 'layer') {
            const layer = currentLayers[lightboxState.stageIdx];
            if (!layer) return;
            const { numStr, fullName } = parseStageLabel(layer, lightboxState.stageIdx);
            const isTop = lightboxState.view === 'top';
            const src = isTop ? (layer.top_image || '') : (layer.front_image || '');
            const viewLabel = isTop ? 'Top View' : 'Front View';

            if (lightboxStageBadge) {
                lightboxStageBadge.textContent = `Stage ${numStr} / ${String(currentLayers.length).padStart(2, '0')}`;
            }
            if (lightboxTitle) {
                lightboxTitle.textContent = `${fullName} — ${viewLabel}`;
            }
            if (lightboxSubtitle) {
                lightboxSubtitle.textContent = layer.description || '';
                lightboxSubtitle.style.display = layer.description ? 'block' : 'none';
            }
            if (lightboxViewSwitch) lightboxViewSwitch.style.display = 'inline-flex';
            if (lightboxStageNav) lightboxStageNav.style.display = 'inline-flex';
            if (lightboxViewTopBtn) lightboxViewTopBtn.classList.toggle('active', isTop);
            if (lightboxViewFrontBtn) lightboxViewFrontBtn.classList.toggle('active', !isTop);
            if (lightboxPrevBtn) lightboxPrevBtn.disabled = lightboxState.stageIdx <= 0;
            if (lightboxNextBtn) lightboxNextBtn.disabled = lightboxState.stageIdx >= currentLayers.length - 1;
            if (lightboxImg) {
                lightboxImg.src = src;
                lightboxImg.alt = `${fullName} - ${viewLabel}`;
            }
            if (lightboxDownloadLink) {
                lightboxDownloadLink.href = src || '#';
                lightboxDownloadLink.download = `stockpile_stage_${numStr}_${lightboxState.view}.png`;
            }
            if (lightboxHint) {
                lightboxHint.textContent = 'Scroll or +/- to zoom · Drag to pan when zoomed · Left/Right keys switch stage · Esc to close';
            }
        } else {
            if (lightboxStageBadge) lightboxStageBadge.textContent = 'Inspect';
            if (lightboxTitle) lightboxTitle.textContent = lightboxState.singleTitle;
            if (lightboxSubtitle) {
                lightboxSubtitle.textContent = lightboxState.singleSubtitle;
                lightboxSubtitle.style.display = lightboxState.singleSubtitle ? 'block' : 'none';
            }
            if (lightboxViewSwitch) lightboxViewSwitch.style.display = 'none';
            if (lightboxStageNav) lightboxStageNav.style.display = 'none';
            if (lightboxImg) {
                lightboxImg.src = lightboxState.singleSrc;
                lightboxImg.alt = lightboxState.singleTitle;
            }
            if (lightboxDownloadLink) {
                lightboxDownloadLink.href = lightboxState.singleSrc || '#';
                lightboxDownloadLink.download = lightboxState.singleFilename;
            }
            if (lightboxHint) {
                lightboxHint.textContent = 'Scroll or +/- to zoom · Drag to pan when zoomed · Double-click to toggle zoom · Esc to close';
            }
        }
    }

    function openLayerLightbox(stageIdx, viewKey) {
        if (!lightbox || currentLayers.length === 0) return;
        lightboxState.open = true;
        lightboxState.mode = 'layer';
        lightboxState.stageIdx = Math.max(0, Math.min(stageIdx, currentLayers.length - 1));
        lightboxState.view = viewKey === 'front' ? 'front' : 'top';
        resetLightboxZoom();
        renderLightboxContent();
        lightbox.hidden = false;
        document.body.style.overflow = 'hidden';
    }

    function openSingleLightbox(title, subtitle, src, filename) {
        if (!lightbox || !src) return;
        lightboxState.open = true;
        lightboxState.mode = 'single';
        lightboxState.singleTitle = title || 'Image Inspect';
        lightboxState.singleSubtitle = subtitle || '';
        lightboxState.singleSrc = src;
        lightboxState.singleFilename = filename || 'stockpile-inspect.png';
        resetLightboxZoom();
        renderLightboxContent();
        lightbox.hidden = false;
        document.body.style.overflow = 'hidden';
    }

    function closeLightbox() {
        if (!lightbox) return;
        lightboxState.open = false;
        lightboxState.dragging = false;
        lightbox.hidden = true;
        document.body.style.overflow = '';
    }

    if (lightboxCloseBtn) lightboxCloseBtn.addEventListener('click', closeLightbox);
    if (lightboxBackdrop) lightboxBackdrop.addEventListener('click', closeLightbox);

    if (lightboxViewTopBtn) {
        lightboxViewTopBtn.addEventListener('click', () => {
            if (lightboxState.mode !== 'layer') return;
            lightboxState.view = 'top';
            renderLightboxContent();
        });
    }
    if (lightboxViewFrontBtn) {
        lightboxViewFrontBtn.addEventListener('click', () => {
            if (lightboxState.mode !== 'layer') return;
            lightboxState.view = 'front';
            renderLightboxContent();
        });
    }
    if (lightboxPrevBtn) {
        lightboxPrevBtn.addEventListener('click', () => {
            if (lightboxState.mode === 'layer' && lightboxState.stageIdx > 0) {
                lightboxState.stageIdx -= 1;
                renderLightboxContent();
            }
        });
    }
    if (lightboxNextBtn) {
        lightboxNextBtn.addEventListener('click', () => {
            if (lightboxState.mode === 'layer' && lightboxState.stageIdx < currentLayers.length - 1) {
                lightboxState.stageIdx += 1;
                renderLightboxContent();
            }
        });
    }
    if (lightboxZoomInBtn) {
        lightboxZoomInBtn.addEventListener('click', () => {
            lightboxState.zoom = Math.min(5, lightboxState.zoom * 1.25);
            applyLightboxTransform();
        });
    }
    if (lightboxZoomOutBtn) {
        lightboxZoomOutBtn.addEventListener('click', () => {
            lightboxState.zoom = Math.max(0.5, lightboxState.zoom / 1.25);
            if (lightboxState.zoom <= 1.01) {
                lightboxState.panX = 0;
                lightboxState.panY = 0;
            }
            applyLightboxTransform();
        });
    }
    if (lightboxZoomResetBtn) {
        lightboxZoomResetBtn.addEventListener('click', resetLightboxZoom);
    }

    if (lightboxStageArea) {
        lightboxStageArea.addEventListener('wheel', (e) => {
            if (!lightboxState.open) return;
            e.preventDefault();
            const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
            lightboxState.zoom = Math.max(0.5, Math.min(5, lightboxState.zoom * factor));
            if (lightboxState.zoom <= 1.01) {
                lightboxState.panX = 0;
                lightboxState.panY = 0;
            }
            applyLightboxTransform();
        }, { passive: false });

        lightboxStageArea.addEventListener('dblclick', () => {
            if (lightboxState.zoom > 1.05) {
                resetLightboxZoom();
            } else {
                lightboxState.zoom = 2.2;
                applyLightboxTransform();
            }
        });

        lightboxStageArea.addEventListener('pointerdown', (e) => {
            if (lightboxState.zoom <= 1) return;
            lightboxState.dragging = true;
            lightboxState.dragStartX = e.clientX - lightboxState.panX;
            lightboxState.dragStartY = e.clientY - lightboxState.panY;
            lightboxStageArea.setPointerCapture(e.pointerId);
            applyLightboxTransform();
        });

        lightboxStageArea.addEventListener('pointermove', (e) => {
            if (!lightboxState.dragging) return;
            lightboxState.panX = e.clientX - lightboxState.dragStartX;
            lightboxState.panY = e.clientY - lightboxState.dragStartY;
            applyLightboxTransform();
        });

        const stopPan = () => {
            if (!lightboxState.dragging) return;
            lightboxState.dragging = false;
            applyLightboxTransform();
        };
        lightboxStageArea.addEventListener('pointerup', stopPan);
        lightboxStageArea.addEventListener('pointercancel', stopPan);
    }

    document.addEventListener('keydown', (e) => {
        if (!lightboxState.open) return;
        if (e.key === 'Escape') {
            closeLightbox();
        } else if (lightboxState.mode === 'layer' && e.key === 'ArrowLeft') {
            if (lightboxState.stageIdx > 0) {
                lightboxState.stageIdx -= 1;
                renderLightboxContent();
            }
        } else if (lightboxState.mode === 'layer' && e.key === 'ArrowRight') {
            if (lightboxState.stageIdx < currentLayers.length - 1) {
                lightboxState.stageIdx += 1;
                renderLightboxContent();
            }
        }
    });

    // =========================================================================
    //  2. Dual-Mode 3D Visualization + Offline Pure-JS Canvas 3D Mesh Engine
    // =========================================================================
    function normalizeMeshData(rawMesh) {
        if (!rawMesh || typeof rawMesh !== 'object') return null;
        const { x, y, z } = rawMesh;
        if (!Array.isArray(x) || !Array.isArray(y) || !Array.isArray(z) || z.length === 0) {
            return null;
        }

        let ny = 0;
        let nx = 0;
        const zIs2D = Array.isArray(z[0]);

        if (zIs2D) {
            ny = z.length;
            nx = Array.isArray(z[0]) ? z[0].length : 0;
        } else {
            ny = Array.isArray(y[0]) ? y.length : y.length;
            nx = Array.isArray(x[0]) ? x[0].length : x.length;
            if (nx * ny !== z.length) return null;
        }

        if (nx < 2 || ny < 2) return null;

        const xIs2D = Array.isArray(x[0]);
        const yIs2D = Array.isArray(y[0]);
        const total = nx * ny;
        const vx = new Float64Array(total);
        const vy = new Float64Array(total);
        const vz = new Float64Array(total);

        let xMin = Infinity;
        let xMax = -Infinity;
        let yMin = Infinity;
        let yMax = -Infinity;
        let zMin = Infinity;
        let zMax = -Infinity;

        for (let iy = 0; iy < ny; iy++) {
            for (let ix = 0; ix < nx; ix++) {
                const idx = iy * nx + ix;
                let xv;
                if (xIs2D) {
                    xv = Number(x[iy] && x[iy][ix]);
                } else if (x.length === nx) {
                    xv = Number(x[ix]);
                } else {
                    xv = Number(x[idx]);
                }

                let yv;
                if (yIs2D) {
                    yv = Number(y[iy] && y[iy][ix]);
                } else if (y.length === ny) {
                    yv = Number(y[iy]);
                } else {
                    yv = Number(y[idx]);
                }

                const zv = zIs2D ? Number(z[iy] && z[iy][ix]) : Number(z[idx]);

                const fx = Number.isFinite(xv) ? xv : ix;
                const fy = Number.isFinite(yv) ? yv : iy;
                const fz = Number.isFinite(zv) ? zv : 0;

                vx[idx] = fx;
                vy[idx] = fy;
                vz[idx] = fz;

                if (fx < xMin) xMin = fx;
                if (fx > xMax) xMax = fx;
                if (fy < yMin) yMin = fy;
                if (fy > yMax) yMax = fy;
                if (fz < zMin) zMin = fz;
                if (fz > zMax) zMax = fz;
            }
        }

        return {
            nx,
            ny,
            vx,
            vy,
            vz,
            xMin,
            xMax,
            yMin,
            yMax,
            zMin,
            zMax,
        };
    }

    const TERRAIN_STOPS = [
        [0.00, [30, 58, 95]],
        [0.15, [45, 118, 118]],
        [0.38, [88, 166, 92]],
        [0.62, [212, 186, 98]],
        [0.82, [196, 128, 74]],
        [1.00, [245, 240, 232]],
    ];

    function sampleTerrainColor(t) {
        const clamped = Math.max(0, Math.min(1, t));
        for (let i = 0; i < TERRAIN_STOPS.length - 1; i++) {
            const [t0, c0] = TERRAIN_STOPS[i];
            const [t1, c1] = TERRAIN_STOPS[i + 1];
            if (clamped >= t0 && clamped <= t1) {
                const f = (clamped - t0) / Math.max(1e-6, t1 - t0);
                return [
                    c0[0] + (c1[0] - c0[0]) * f,
                    c0[1] + (c1[1] - c0[1]) * f,
                    c0[2] + (c1[2] - c0[2]) * f,
                ];
            }
        }
        return TERRAIN_STOPS[TERRAIN_STOPS.length - 1][1];
    }

    class InteractiveMeshViewer {
        constructor(canvas, meshData, hudAngleEl, onStateChange, calMetrics = null) {
            this.canvas = canvas;
            this.ctx = canvas.getContext('2d');
            this.mesh = meshData;
            this.hudAngleEl = hudAngleEl;
            this.onStateChange = onStateChange;
            this.calMetrics = calMetrics || null;

            const xSpan = Math.max(meshData.xMax - meshData.xMin, 1e-4);
            const ySpan = Math.max(meshData.yMax - meshData.yMin, 1e-4);
            const zSpan = Math.max(meshData.zMax - meshData.zMin, 1e-4);
            const horizSpan = Math.max(xSpan, ySpan);
            const baseSpan = Math.max(horizSpan, zSpan * 1.1);

            this.xSpan = xSpan;
            this.ySpan = ySpan;
            this.zSpan = zSpan;
            this.baseSpan = baseSpan;
            this.cx = (meshData.xMin + meshData.xMax) * 0.5;
            this.cy = (meshData.yMin + meshData.yMax) * 0.5;
            this.cz = meshData.zMin + zSpan * 0.35;
            this.normScale = 1.65 / baseSpan;

            // Default angle & state (1x true physical aspect ratio)
            this.defaultZScale = 1.0;
            this.yaw = -0.72;
            this.pitch = 0.56;
            this.zoom = 1.0;
            this.panX = 0;
            this.panY = 0;
            this.zScale = this.defaultZScale;
            this.renderStyle = 'shaded-mesh'; // 'shaded-mesh' | 'wireframe' | 'shaded'

            const totalVerts = meshData.nx * meshData.ny;
            this.projX = new Float64Array(totalVerts);
            this.projY = new Float64Array(totalVerts);
            this.viewX = new Float64Array(totalVerts);
            this.viewY = new Float64Array(totalVerts);
            this.viewZ = new Float64Array(totalVerts);

            const quadCount = (meshData.nx - 1) * (meshData.ny - 1);
            this.quadOrder = new Int32Array(quadCount);
            this.quadDepth = new Float64Array(quadCount);
            for (let i = 0; i < quadCount; i++) {
                this.quadOrder[i] = i;
            }

            this.dragging = false;
            this.dragMode = 'rotate';
            this.lastX = 0;
            this.lastY = 0;
            this.rafPending = false;
            this.destroyed = false;

            this._bindEvents();
            this.resize();
            this.requestRender();
        }

        _bindEvents() {
            this._onPointerDown = (e) => {
                this.dragging = true;
                this.dragMode = (e.shiftKey || e.button === 2) ? 'pan' : 'rotate';
                this.lastX = e.clientX;
                this.lastY = e.clientY;
                if (this.canvas.setPointerCapture) {
                    try {
                        this.canvas.setPointerCapture(e.pointerId);
                    } catch (_) {
                        // Ignore capture errors on synthetic events
                    }
                }
            };

            this._onPointerMove = (e) => {
                if (!this.dragging) return;
                const dx = e.clientX - this.lastX;
                const dy = e.clientY - this.lastY;
                this.lastX = e.clientX;
                this.lastY = e.clientY;

                if (this.dragMode === 'pan') {
                    this.panX += dx;
                    this.panY += dy;
                } else {
                    this.yaw += dx * 0.0085;
                    this.pitch = Math.max(-1.48, Math.min(1.52, this.pitch + dy * 0.0075));
                }
                this.requestRender();
            };

            this._onPointerUp = () => {
                this.dragging = false;
            };

            this._onContextMenu = (e) => e.preventDefault();

            this._onWheel = (e) => {
                e.preventDefault();
                const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
                this.zoom = Math.max(0.45, Math.min(3.5, this.zoom * factor));
                this.requestRender();
            };

            this._onDblClick = () => {
                this.setPreset('iso');
            };

            this._onResize = () => {
                this.resize();
                this.requestRender();
            };

            this.canvas.addEventListener('pointerdown', this._onPointerDown);
            this.canvas.addEventListener('pointermove', this._onPointerMove);
            this.canvas.addEventListener('pointerup', this._onPointerUp);
            this.canvas.addEventListener('pointercancel', this._onPointerUp);
            this.canvas.addEventListener('contextmenu', this._onContextMenu);
            this.canvas.addEventListener('wheel', this._onWheel, { passive: false });
            this.canvas.addEventListener('dblclick', this._onDblClick);
            window.addEventListener('resize', this._onResize);

            if (typeof ResizeObserver !== 'undefined') {
                this._resizeObserver = new ResizeObserver(() => {
                    this.resize();
                    this.requestRender();
                });
                if (this.canvas.parentElement) {
                    this._resizeObserver.observe(this.canvas.parentElement);
                }
            }
        }

        destroy() {
            this.destroyed = true;
            this.canvas.removeEventListener('pointerdown', this._onPointerDown);
            this.canvas.removeEventListener('pointermove', this._onPointerMove);
            this.canvas.removeEventListener('pointerup', this._onPointerUp);
            this.canvas.removeEventListener('pointercancel', this._onPointerUp);
            this.canvas.removeEventListener('contextmenu', this._onContextMenu);
            this.canvas.removeEventListener('wheel', this._onWheel);
            this.canvas.removeEventListener('dblclick', this._onDblClick);
            window.removeEventListener('resize', this._onResize);
            if (this._resizeObserver) {
                this._resizeObserver.disconnect();
            }
        }

        resize() {
            const rect = this.canvas.getBoundingClientRect();
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            const width = Math.max(320, Math.floor(rect.width || this.canvas.clientWidth || 540));
            const height = Math.max(260, Math.floor(rect.height || this.canvas.clientHeight || 380));
            if (this.canvas.width !== Math.floor(width * dpr) || this.canvas.height !== Math.floor(height * dpr)) {
                this.canvas.width = Math.floor(width * dpr);
                this.canvas.height = Math.floor(height * dpr);
            }
            this.cssWidth = width;
            this.cssHeight = height;
            this.dpr = dpr;
        }

        setPreset(name) {
            this.panX = 0;
            this.panY = 0;
            if (name === 'top') {
                this.yaw = 0;
                this.pitch = 1.50;
                this.zoom = 1.05;
            } else if (name === 'front') {
                this.yaw = 0;
                this.pitch = 0.14;
                this.zoom = 1.05;
            } else if (name === 'side') {
                this.yaw = -Math.PI / 2;
                this.pitch = 0.16;
                this.zoom = 1.05;
            } else {
                this.yaw = -0.72;
                this.pitch = 0.56;
                this.zoom = 1.0;
            }
            this.requestRender();
        }

        adjustZoom(multiplier) {
            this.zoom = Math.max(0.45, Math.min(3.5, this.zoom * multiplier));
            this.requestRender();
        }

        setRenderStyle(style) {
            this.renderStyle = style;
            if (this.onStateChange) this.onStateChange(this);
            this.requestRender();
        }

        cycleZScale() {
            const options = [1.0, 1.5, 2.5];
            const currIdx = options.findIndex((v) => Math.abs(v - this.zScale) < 0.05);
            this.zScale = options[(currIdx + 1) % options.length];
            if (this.onStateChange) this.onStateChange(this);
            this.requestRender();
            return this.zScale;
        }

        _projectWorldPoint(wx, wy, wz, cosY, sinY, cosP, sinP, camDist, fovScale, cxScreen, cyScreen) {
            const px = (wx - this.cx) * this.normScale;
            const py = (wy - this.cy) * this.normScale;
            const pz = (wz - this.cz) * this.normScale * this.zScale;

            const x1 = px * cosY - py * sinY;
            const y1 = px * sinY + py * cosY;
            const z1 = pz;

            const vx = x1;
            const vyUp = z1 * cosP + y1 * sinP;
            const vzFwd = y1 * cosP - z1 * sinP;

            const dist = Math.max(0.6, camDist + vzFwd);
            const pScale = fovScale / dist;
            return {
                sx: cxScreen + vx * pScale,
                sy: cyScreen - vyUp * pScale,
                vx,
                vy: vyUp,
                vz: vzFwd,
            };
        }

        requestRender() {
            if (this.destroyed || this.rafPending) return;
            this.rafPending = true;
            requestAnimationFrame(() => {
                this.rafPending = false;
                if (!this.destroyed) this.render();
            });
        }

        render() {
            if (!this.ctx) return;
            if (!this.cssWidth || !this.cssHeight) this.resize();

            const ctx = this.ctx;
            const w = this.cssWidth;
            const h = this.cssHeight;
            ctx.save();
            ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
            ctx.clearRect(0, 0, w, h);

            const cosY = Math.cos(this.yaw);
            const sinY = Math.sin(this.yaw);
            const cosP = Math.cos(this.pitch);
            const sinP = Math.sin(this.pitch);
            const camDist = 3.75;
            const fovScale = Math.min(w, h) * 1.15 * this.zoom;
            const cxScreen = w * 0.5 + this.panX;
            const cyScreen = h * 0.52 + this.panY;

            const { nx, ny, vx, vy, vz, xMin, xMax, yMin, yMax, zMin, zMax } = this.mesh;

            // Project all surface vertices
            const total = nx * ny;
            for (let i = 0; i < total; i++) {
                const px = (vx[i] - this.cx) * this.normScale;
                const py = (vy[i] - this.cy) * this.normScale;
                const pz = (vz[i] - this.cz) * this.normScale * this.zScale;

                const x1 = px * cosY - py * sinY;
                const y1 = px * sinY + py * cosY;
                const z1 = pz;

                const viewX = x1;
                const viewY = z1 * cosP + y1 * sinP;
                const viewZ = y1 * cosP - z1 * sinP;

                const dist = Math.max(0.6, camDist + viewZ);
                const pScale = fovScale / dist;
                this.viewX[i] = viewX;
                this.viewY[i] = viewY;
                this.viewZ[i] = viewZ;
                this.projX[i] = cxScreen + viewX * pScale;
                this.projY[i] = cyScreen - viewY * pScale;
            }

            // Compute & project rectangular bay bounding box
            const wallHeightM = (this.calMetrics && Number.isFinite(Number(this.calMetrics.wall_height_m)))
                ? Number(this.calMetrics.wall_height_m)
                : 0;
            const bayWallTop = zMin + Math.max(wallHeightM, this.zSpan * 1.08, this.baseSpan * 0.09);
            const boxWorld = [
                [xMin, yMin, zMin],
                [xMax, yMin, zMin],
                [xMax, yMax, zMin],
                [xMin, yMax, zMin],
                [xMin, yMin, bayWallTop],
                [xMax, yMin, bayWallTop],
                [xMax, yMax, bayWallTop],
                [xMin, yMax, bayWallTop],
            ];
            const boxProj = boxWorld.map((pt) =>
                this._projectWorldPoint(pt[0], pt[1], pt[2], cosY, sinY, cosP, sinP, camDist, fovScale, cxScreen, cyScreen)
            );

            // Identify furthest corner to draw back bay walls behind mesh
            let backCornerIdx = 0;
            for (let c = 1; c < 8; c++) {
                if (boxProj[c].vz > boxProj[backCornerIdx].vz) {
                    backCornerIdx = c;
                }
            }

            const boxEdges = [
                [0, 1], [1, 2], [2, 3], [3, 0],
                [4, 5], [5, 6], [6, 7], [7, 4],
                [0, 4], [1, 5], [2, 6], [3, 7],
            ];

            // Draw subtle bay floor polygon & grid
            ctx.beginPath();
            ctx.moveTo(boxProj[0].sx, boxProj[0].sy);
            ctx.lineTo(boxProj[1].sx, boxProj[1].sy);
            ctx.lineTo(boxProj[2].sx, boxProj[2].sy);
            ctx.lineTo(boxProj[3].sx, boxProj[3].sy);
            ctx.closePath();
            ctx.fillStyle = 'rgba(30, 41, 59, 0.45)';
            ctx.fill();

            // Draw back bay wireframe edges before surface
            ctx.lineWidth = 1;
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)';
            boxEdges.forEach(([a, b]) => {
                if (a === backCornerIdx || b === backCornerIdx) {
                    ctx.beginPath();
                    ctx.moveTo(boxProj[a].sx, boxProj[a].sy);
                    ctx.lineTo(boxProj[b].sx, boxProj[b].sy);
                    ctx.stroke();
                }
            });

            // Sort quads back-to-front (Painter's algorithm)
            const qCols = nx - 1;
            const qRows = ny - 1;
            const quadCount = qCols * qRows;
            for (let qy = 0; qy < qRows; qy++) {
                const row0 = qy * nx;
                const row1 = (qy + 1) * nx;
                for (let qx = 0; qx < qCols; qx++) {
                    const qIdx = qy * qCols + qx;
                    const i0 = row0 + qx;
                    const i1 = i0 + 1;
                    const i2 = row1 + qx + 1;
                    const i3 = row1 + qx;
                    this.quadDepth[qIdx] = (this.viewZ[i0] + this.viewZ[i1] + this.viewZ[i2] + this.viewZ[i3]) * 0.25;
                }
            }
            this.quadOrder.sort((a, b) => this.quadDepth[b] - this.quadDepth[a]);

            // Light direction vector (upper-left-front toward scene)
            const lx = -0.42;
            const ly = 0.56;
            const lz = -0.71;
            const zRange = Math.max(zMax - zMin, 1e-6);

            for (let k = 0; k < quadCount; k++) {
                const qIdx = this.quadOrder[k];
                const qy = Math.floor(qIdx / qCols);
                const qx = qIdx - qy * qCols;

                const i0 = qy * nx + qx;
                const i1 = i0 + 1;
                const i2 = i0 + nx + 1;
                const i3 = i0 + nx;

                const x0 = this.projX[i0];
                const y0 = this.projY[i0];
                const x1 = this.projX[i1];
                const y1 = this.projY[i1];
                const x2 = this.projX[i2];
                const y2 = this.projY[i2];
                const x3 = this.projX[i3];
                const y3 = this.projY[i3];

                const zAvg = (vz[i0] + vz[i1] + vz[i2] + vz[i3]) * 0.25;
                const t = Math.max(0, Math.min(1, (zAvg - zMin) / zRange));
                const isFloor = t < 0.015;

                // Diagonal normal in view space for directional shading
                const d1x = this.viewX[i2] - this.viewX[i0];
                const d1y = this.viewY[i2] - this.viewY[i0];
                const d1z = this.viewZ[i2] - this.viewZ[i0];
                const d2x = this.viewX[i3] - this.viewX[i1];
                const d2y = this.viewY[i3] - this.viewY[i1];
                const d2z = this.viewZ[i3] - this.viewZ[i1];

                let nxv = d1y * d2z - d1z * d2y;
                let nyv = d1z * d2x - d1x * d2z;
                let nzv = d1x * d2y - d1y * d2x;
                const nLen = Math.hypot(nxv, nyv, nzv) || 1;
                nxv /= nLen;
                nyv /= nLen;
                nzv /= nLen;
                if (nzv > 0) {
                    nxv = -nxv;
                    nyv = -nyv;
                    nzv = -nzv;
                }

                const diff = Math.max(0, nxv * lx + nyv * ly + nzv * lz);
                const shade = 0.62 + 0.38 * diff;
                const baseRgb = isFloor ? [46, 61, 84] : sampleTerrainColor(t);
                const r = Math.max(0, Math.min(255, Math.round(baseRgb[0] * shade)));
                const g = Math.max(0, Math.min(255, Math.round(baseRgb[1] * shade)));
                const b = Math.max(0, Math.min(255, Math.round(baseRgb[2] * shade)));

                ctx.beginPath();
                ctx.moveTo(x0, y0);
                ctx.lineTo(x1, y1);
                ctx.lineTo(x2, y2);
                ctx.lineTo(x3, y3);
                ctx.closePath();

                if (this.renderStyle === 'wireframe') {
                    ctx.fillStyle = 'rgba(15, 23, 42, 0.32)';
                    ctx.fill();
                    ctx.lineWidth = 0.85;
                    ctx.strokeStyle = isFloor
                        ? 'rgba(100, 116, 139, 0.45)'
                        : `rgb(${Math.min(255, r + 35)}, ${Math.min(255, g + 35)}, ${Math.min(255, b + 35)})`;
                    ctx.stroke();
                } else if (this.renderStyle === 'shaded') {
                    const fillStr = `rgb(${r}, ${g}, ${b})`;
                    ctx.fillStyle = fillStr;
                    ctx.fill();
                    ctx.lineWidth = 0.65;
                    ctx.strokeStyle = fillStr;
                    ctx.stroke();
                } else {
                    ctx.fillStyle = `rgb(${r}, ${g}, ${b})`;
                    ctx.fill();
                    ctx.lineWidth = 0.55;
                    ctx.strokeStyle = isFloor ? 'rgba(148, 163, 184, 0.25)' : 'rgba(15, 23, 42, 0.30)';
                    ctx.stroke();
                }
            }

            // Draw front bay wireframe edges & dimension labels
            ctx.lineWidth = 1.15;
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.52)';
            boxEdges.forEach(([a, b]) => {
                if (a !== backCornerIdx && b !== backCornerIdx) {
                    ctx.beginPath();
                    ctx.moveTo(boxProj[a].sx, boxProj[a].sy);
                    ctx.lineTo(boxProj[b].sx, boxProj[b].sy);
                    ctx.stroke();
                }
            });

            // Optional calibrated retaining wall height reference line (back + side walls)
            if (wallHeightM > 0) {
                const wallZ = zMin + wallHeightM;
                const wallCorners = [
                    [xMin, yMin, wallZ],
                    [xMin, yMax, wallZ],
                    [xMax, yMax, wallZ],
                    [xMax, yMin, wallZ],
                ].map((pt) =>
                    this._projectWorldPoint(pt[0], pt[1], pt[2], cosY, sinY, cosP, sinP, camDist, fovScale, cxScreen, cyScreen)
                );
                ctx.save();
                ctx.setLineDash([4, 4]);
                ctx.lineWidth = 1.3;
                ctx.strokeStyle = 'rgba(251, 191, 36, 0.85)';
                ctx.beginPath();
                ctx.moveTo(wallCorners[0].sx, wallCorners[0].sy);
                ctx.lineTo(wallCorners[1].sx, wallCorners[1].sy);
                ctx.lineTo(wallCorners[2].sx, wallCorners[2].sy);
                ctx.lineTo(wallCorners[3].sx, wallCorners[3].sy);
                ctx.stroke();
                ctx.restore();
            }

            // Axis dimension annotations along front-most / outer bay edges
            ctx.font = '600 11px "Segoe UI", sans-serif';
            ctx.fillStyle = '#bae6fd';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            const xEdge = (boxProj[0].vz + boxProj[1].vz) <= (boxProj[3].vz + boxProj[2].vz)
                ? [boxProj[0], boxProj[1]]
                : [boxProj[3], boxProj[2]];
            const yEdge = (boxProj[1].vz + boxProj[2].vz) <= (boxProj[0].vz + boxProj[3].vz)
                ? [boxProj[1], boxProj[2]]
                : [boxProj[0], boxProj[3]];
            let zTopCorner = boxProj[4];
            for (let c = 5; c < 8; c++) {
                if (boxProj[c].sx < zTopCorner.sx) zTopCorner = boxProj[c];
            }

            const midX = {
                sx: (xEdge[0].sx + xEdge[1].sx) * 0.5,
                sy: Math.max(xEdge[0].sy, xEdge[1].sy) + 14,
            };
            const midY = {
                sx: (yEdge[0].sx + yEdge[1].sx) * 0.5 + 16,
                sy: Math.max(yEdge[0].sy, yEdge[1].sy) + 10,
            };

            ctx.fillText(`X: ${this.xSpan.toFixed(2)}m`, midX.sx, Math.min(h - 26, midX.sy));
            ctx.fillText(`Y: ${this.ySpan.toFixed(2)}m`, Math.min(w - 48, midY.sx), Math.min(h - 26, midY.sy));
            ctx.fillText(`Z max: ${zMax.toFixed(2)}m`, Math.max(46, zTopCorner.sx), Math.max(24, zTopCorner.sy - 12));

            ctx.restore();

            if (this.hudAngleEl) {
                const yawDeg = Math.round((this.yaw * 180) / Math.PI);
                const pitchDeg = Math.round((this.pitch * 180) / Math.PI);
                this.hudAngleEl.textContent = `Yaw: ${yawDeg}° · Pitch: ${pitchDeg}° · Zoom: ${this.zoom.toFixed(2)}×`;
            }
        }
    }

    function render3DVisualization(vizData, fullResult = null) {
        if (!visualizationDiv || !vizData) return;
        let hasImage = Boolean(vizData.image);
        const meshData = normalizeMeshData(vizData.mesh);
        if (!hasImage && !meshData) return;

        if (activeMeshViewer) {
            activeMeshViewer.destroy();
            activeMeshViewer = null;
        }

        if (meshData) {
            logToConsole(`Interactive 3D mesh ready: ${meshData.ny}×${meshData.nx} surface grid`);
        }

        visualizationDiv.innerHTML = '';

        // Top toolbar with mode toggle & telemetry pills
        const toolbar = document.createElement('div');
        toolbar.className = 'viz-toolbar';

        const modeSwitch = document.createElement('div');
        modeSwitch.className = 'viz-mode-switch';
        modeSwitch.setAttribute('role', 'group');
        modeSwitch.setAttribute('aria-label', '3D Visualization Mode');

        const canLazyRender = Boolean(hasImage || currentCacheKey || (vizData && vizData.mesh));
        const imageModeBtn = document.createElement('button');
        imageModeBtn.type = 'button';
        imageModeBtn.className = 'viz-mode-btn';
        imageModeBtn.dataset.vizMode = 'image';
        imageModeBtn.textContent = '3D Surface Render';
        imageModeBtn.disabled = !canLazyRender;

        const meshModeBtn = document.createElement('button');
        meshModeBtn.type = 'button';
        meshModeBtn.className = 'viz-mode-btn';
        meshModeBtn.dataset.vizMode = 'mesh';
        meshModeBtn.textContent = meshData ? 'Interactive 3D Mesh' : '3D Mesh (N/A)';
        meshModeBtn.disabled = !meshData;

        modeSwitch.appendChild(imageModeBtn);
        modeSwitch.appendChild(meshModeBtn);
        toolbar.appendChild(modeSwitch);

        const metaGroup = document.createElement('div');
        metaGroup.className = 'viz-meta-group';
        const calMetrics = (fullResult && fullResult.calibration_metrics) ? fullResult.calibration_metrics : null;
        if (fullResult && fullResult.volume !== undefined) {
            const volPill = document.createElement('span');
            volPill.className = 'viz-stat-pill';
            volPill.textContent = `Vol: ${Number(fullResult.volume).toFixed(3)} m³`;
            metaGroup.appendChild(volPill);
        }
        if (calMetrics && calMetrics.bay_width_m !== undefined && calMetrics.bay_length_m !== undefined) {
            const bayPill = document.createElement('span');
            bayPill.className = 'viz-stat-pill';
            bayPill.textContent = `Bay: ${Number(calMetrics.bay_width_m).toFixed(2)}×${Number(calMetrics.bay_length_m).toFixed(2)}m`;
            metaGroup.appendChild(bayPill);
        }
        if (calMetrics && calMetrics.z_max_m !== undefined) {
            const zPill = document.createElement('span');
            zPill.className = 'viz-stat-pill';
            zPill.textContent = `Z max: ${Number(calMetrics.z_max_m).toFixed(2)}m`;
            metaGroup.appendChild(zPill);
        }
        if (meshData) {
            const gridPill = document.createElement('span');
            gridPill.className = 'viz-stat-pill';
            gridPill.textContent = `Mesh: ${meshData.ny}×${meshData.nx}`;
            metaGroup.appendChild(gridPill);
        }
        if (canLazyRender) {
            const expandImgBtn = document.createElement('button');
            expandImgBtn.type = 'button';
            expandImgBtn.className = 'viz-tool-btn';
            expandImgBtn.innerHTML = 'Inspect Render &#x2922;';
            expandImgBtn.addEventListener('click', async () => {
                const imgUri = await ensureLazy3DRenderImage();
                if (!imgUri) return;
                const volStr = fullResult && fullResult.volume !== undefined
                    ? `Volume: ${Number(fullResult.volume).toFixed(4)} m³`
                    : '3D Wave Surface Reconstruction';
                openSingleLightbox('3D Wave Surface Render', volStr, imgUri, 'stockpile_3d_surface.png');
            });
            metaGroup.appendChild(expandImgBtn);
        }
        toolbar.appendChild(metaGroup);
        visualizationDiv.appendChild(toolbar);

        // Subtoolbar for interactive mesh controls (visible in mesh mode)
        const subtoolbar = document.createElement('div');
        subtoolbar.className = 'viz-subtoolbar';
        subtoolbar.style.display = 'none';

        const presetGroup = document.createElement('div');
        presetGroup.className = 'viz-control-group';

        const styleGroup = document.createElement('div');
        styleGroup.className = 'viz-control-group';

        subtoolbar.appendChild(presetGroup);
        subtoolbar.appendChild(styleGroup);
        visualizationDiv.appendChild(subtoolbar);

        // Viewport Stage
        const stage = document.createElement('div');
        stage.className = 'viz-stage';

        // Image Pane
        const imagePane = document.createElement('div');
        imagePane.className = 'viz-image-pane';
        function mountRenderImage(srcUri) {
            imagePane.innerHTML = '';
            const img = document.createElement('img');
            img.className = 'viz-render-img';
            img.src = srcUri;
            img.alt = '3D Pile Reconstruction';
            img.title = 'Click to inspect high-res 3D render fullscreen';
            img.addEventListener('click', () => {
                const volStr = fullResult && fullResult.volume !== undefined
                    ? `Volume: ${Number(fullResult.volume).toFixed(4)} m³`
                    : '3D Wave Surface Reconstruction';
                openSingleLightbox('3D Wave Surface Render', volStr, srcUri, 'stockpile_3d_surface.png');
            });
            imagePane.appendChild(img);
        }
        if (hasImage) {
            mountRenderImage(vizData.image);
        } else {
            imagePane.innerHTML = '<div class="viz-placeholder">Click 3D Surface Render to generate static high-res Matplotlib PNG on demand.</div>';
        }
        async function ensureLazy3DRenderImage() {
            if (vizData.image) return vizData.image;
            imagePane.innerHTML = '<div class="viz-placeholder">Rendering 3D Matplotlib PNG on demand...</div>';
            try {
                const resp = await fetch('/render_3d_png', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        cache_key: currentCacheKey,
                        surface_mesh: vizData.mesh,
                        calibration_metrics: calMetrics,
                        volume: fullResult ? fullResult.volume : undefined,
                    }),
                });
                const data = await resp.json();
                if (!resp.ok || !data.image) throw new Error(data.error || `HTTP ${resp.status}`);
                vizData.image = data.image;
                hasImage = true;
                mountRenderImage(data.image);
                return data.image;
            } catch (err) {
                imagePane.innerHTML = `<div class="viz-placeholder">3D Render failed: ${err.message}</div>`;
                return null;
            }
        }
        stage.appendChild(imagePane);

        // Canvas Pane
        const canvasPane = document.createElement('div');
        canvasPane.className = 'viz-canvas-pane';
        canvasPane.style.display = 'none';

        let canvasEl = null;
        let hudAngle = null;
        if (meshData) {
            canvasEl = document.createElement('canvas');
            canvasEl.id = 'viz-3d-canvas';
            canvasEl.className = 'viz-3d-canvas';
            canvasEl.setAttribute('aria-label', 'Interactive 3D Wave Surface Mesh');

            hudAngle = document.createElement('div');
            hudAngle.className = 'viz-hud-top-left';
            hudAngle.textContent = 'Yaw: -41° · Pitch: 32° · Zoom: 1.00×';

            const colorbar = document.createElement('div');
            colorbar.className = 'viz-colorbar';
            const barGrad = document.createElement('div');
            barGrad.className = 'viz-colorbar-gradient';
            const barLabels = document.createElement('div');
            barLabels.className = 'viz-colorbar-labels';
            const maxSpan = document.createElement('span');
            maxSpan.textContent = `${meshData.zMax.toFixed(2)}m`;
            const midSpan = document.createElement('span');
            midSpan.textContent = `${((meshData.zMin + meshData.zMax) * 0.5).toFixed(2)}m`;
            const minSpan = document.createElement('span');
            minSpan.textContent = `${meshData.zMin.toFixed(2)}m`;
            barLabels.appendChild(maxSpan);
            barLabels.appendChild(midSpan);
            barLabels.appendChild(minSpan);
            colorbar.appendChild(barGrad);
            colorbar.appendChild(barLabels);

            const hudHint = document.createElement('div');
            hudHint.className = 'viz-hud-bottom';
            hudHint.textContent = 'Drag to rotate · Scroll to zoom · Shift+Drag to pan · Double-click to reset';

            canvasPane.appendChild(canvasEl);
            canvasPane.appendChild(hudAngle);
            canvasPane.appendChild(colorbar);
            canvasPane.appendChild(hudHint);
        }
        stage.appendChild(canvasPane);
        visualizationDiv.appendChild(stage);

        if (calMetrics) {
            const calBar = document.createElement('div');
            calBar.className = 'viz-calibration-bar';

            const calItems = document.createElement('div');
            calItems.className = 'viz-cal-items';
            const modeLabel = calMetrics.calibration_mode === 'bay_dimensions' ? 'Bay Dimensions' : 'Scale Factor';
            const wallLabel = calMetrics.wall_height_m != null ? `${Number(calMetrics.wall_height_m).toFixed(2)}m` : 'N/A';

            [
                ['Mode', modeLabel],
                ['X', `${Number(calMetrics.bay_width_m).toFixed(2)}m`],
                ['Y', `${Number(calMetrics.bay_length_m).toFixed(2)}m`],
                ['Z max', `${Number(calMetrics.z_max_m || 0).toFixed(2)}m`],
                ['Wall', wallLabel],
            ].forEach(([lbl, val]) => {
                const span = document.createElement('span');
                span.className = 'viz-cal-item';
                span.textContent = `${lbl}: `;
                const strong = document.createElement('strong');
                strong.textContent = val;
                span.appendChild(strong);
                calItems.appendChild(span);
            });

            const calMethod = document.createElement('span');
            calMethod.className = 'viz-cal-method';
            calMethod.textContent = calMetrics.calibration_method || '';

            calBar.appendChild(calItems);
            calBar.appendChild(calMethod);
            visualizationDiv.appendChild(calBar);
        }

        // Initialize Interactive Canvas Controls if mesh is available
        if (meshData && canvasEl) {
            let zScaleBtnRef = null;
            const styleBtns = {};

            const syncStyleButtons = (viewer) => {
                Object.entries(styleBtns).forEach(([key, btn]) => {
                    btn.classList.toggle('active', viewer.renderStyle === key);
                });
                if (zScaleBtnRef) {
                    zScaleBtnRef.textContent = `Z: ${viewer.zScale}×`;
                }
            };

            activeMeshViewer = new InteractiveMeshViewer(canvasEl, meshData, hudAngle, syncStyleButtons, calMetrics);

            [
                ['iso', 'Iso'],
                ['top', 'Top'],
                ['front', 'Front'],
                ['side', 'Side'],
            ].forEach(([presetKey, label]) => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'viz-tool-btn';
                btn.textContent = label;
                btn.addEventListener('click', () => activeMeshViewer.setPreset(presetKey));
                presetGroup.appendChild(btn);
            });

            const zoomOutBtn = document.createElement('button');
            zoomOutBtn.type = 'button';
            zoomOutBtn.className = 'viz-tool-btn';
            zoomOutBtn.textContent = '−';
            zoomOutBtn.title = 'Zoom Out';
            zoomOutBtn.addEventListener('click', () => activeMeshViewer.adjustZoom(1 / 1.18));

            const zoomInBtn = document.createElement('button');
            zoomInBtn.type = 'button';
            zoomInBtn.className = 'viz-tool-btn';
            zoomInBtn.textContent = '+';
            zoomInBtn.title = 'Zoom In';
            zoomInBtn.addEventListener('click', () => activeMeshViewer.adjustZoom(1.18));

            presetGroup.appendChild(zoomOutBtn);
            presetGroup.appendChild(zoomInBtn);

            [
                ['shaded-mesh', 'Shaded + Mesh'],
                ['wireframe', 'Wireframe'],
                ['shaded', 'Shaded'],
            ].forEach(([styleKey, label]) => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'viz-tool-btn';
                btn.textContent = label;
                btn.addEventListener('click', () => activeMeshViewer.setRenderStyle(styleKey));
                styleBtns[styleKey] = btn;
                styleGroup.appendChild(btn);
            });

            zScaleBtnRef = document.createElement('button');
            zScaleBtnRef.type = 'button';
            zScaleBtnRef.className = 'viz-tool-btn';
            zScaleBtnRef.title = 'Z-axis scale (1× = true physical aspect ratio). Click to toggle 1× / 1.5× / 2.5×';
            zScaleBtnRef.addEventListener('click', () => activeMeshViewer.cycleZScale());
            styleGroup.appendChild(zScaleBtnRef);

            syncStyleButtons(activeMeshViewer);
        }

        async function setVizMode(mode) {
            const targetMode = (mode === 'mesh' && meshData) ? 'mesh' : (canLazyRender ? 'image' : 'mesh');
            preferredVizMode = targetMode;

            const showMesh = targetMode === 'mesh';
            imageModeBtn.classList.toggle('active', !showMesh);
            meshModeBtn.classList.toggle('active', showMesh);
            imagePane.style.display = showMesh ? 'none' : 'flex';
            canvasPane.style.display = showMesh ? 'block' : 'none';
            subtoolbar.style.display = showMesh ? 'flex' : 'none';

            if (!showMesh) {
                await ensureLazy3DRenderImage();
            } else if (activeMeshViewer) {
                activeMeshViewer.resize();
                activeMeshViewer.render();
                requestAnimationFrame(() => {
                    activeMeshViewer.resize();
                    activeMeshViewer.requestRender();
                });
            }
        }

        imageModeBtn.addEventListener('click', () => setVizMode('image'));
        meshModeBtn.addEventListener('click', () => setVizMode('mesh'));

        const initialMode = preferredVizMode
            ? (preferredVizMode === 'mesh' && meshData ? 'mesh' : (canLazyRender ? 'image' : 'mesh'))
            : (meshData ? 'mesh' : 'image');
        setVizMode(initialMode);
    }

    // --- Initial Setup ---
    updateStatus('Application ready. Please select top and front view images.');
    checkFilesSelected();
    loadBayPresets();
    loadHistoryTable();

    const enhancedRadio = document.querySelector('input[name="pipelineMode"][value="enhanced"]');
    const enhancedOptionsDiv = document.getElementById('enhanced-options');
    if (enhancedRadio && enhancedOptionsDiv) {
        document.querySelectorAll('input[name="pipelineMode"]').forEach((radio) => {
            radio.addEventListener('change', (event) => {
                enhancedOptionsDiv.style.display = event.target.value === 'enhanced' ? 'block' : 'none';
            });
        });
        enhancedOptionsDiv.style.display = enhancedRadio.checked ? 'block' : 'none';
    }
});
