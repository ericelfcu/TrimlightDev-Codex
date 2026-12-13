from pathlib import Path
from flask import Flask, jsonify, render_template_string, request
from importlib.metadata import version

app = Flask(__name__)

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport"
          content="width=device-width, initial-scale=1">
    <title>Trimlight Control</title>
    <style>
        body {
            margin: 0;
            background: #101827;
            color: white;
            font-family: Arial, sans-serif;
            padding: 20px;
        }
        h1 { color: #fbbf24; }
        .card {
            background: #202c40;
            padding: 20px;
            border-radius: 15px;
            margin-bottom: 15px;
        }
        .status { color: #4ade80; }
        .subtitle { color: #94a3b8; }
    
        .preset-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 12px;
        }
        .preset {
            background: #344155;
            color: white;
            border: 1px solid #475569;
            border-radius: 12px;
            padding: 18px 8px;
            font-size: 15px;
            cursor: pointer;
            overflow-wrap: anywhere;
        }
        .preset:active {
            background: #285c86;
        }
        #all-presets-panel[hidden] {
            display: none;
        }

        .timer-button {
            width: 100%;
            margin-top: 14px;
            background: #285c86;
            font-weight: bold;
        }
    
        .schedule-item {
            background: #344155;
            padding: 16px;
            border-radius: 12px;
            margin-top: 12px;
        }
        .schedule-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
        }
        .schedule-item p {
            margin: 8px 0;
        }
        .schedule-time {
            font-size: 18px;
            font-weight: bold;
        }
        .schedule-enabled {
            color: #4ade80;
        }
        .schedule-disabled {
            color: #94a3b8;
        }

        #schedule-editor[hidden] {
            display: none;
        }
        #schedule-editor {
            background: #344155;
            border-radius: 12px;
            padding: 18px;
            margin-top: 18px;
        }
        #schedule-editor label {
            display: block;
            margin-top: 14px;
            margin-bottom: 6px;
        }
        #schedule-editor input[type="time"],
        #schedule-editor select {
            width: 100%;
            box-sizing: border-box;
            padding: 12px;
            border-radius: 8px;
            background: #0f172a;
            color: white;
            border: 1px solid #64748b;
            font-size: 16px;
        }
        .schedule-edit-button {
            width: 100%;
            padding: 13px;
            margin-top: 12px;
            background: #285c86;
            border: 0;
            border-radius: 10px;
            color: white;
            font-size: 16px;
        }
        .schedule-checkbox {
            display: flex !important;
            align-items: center;
            gap: 10px;
        }
        .schedule-checkbox input {
            width: 20px;
            height: 20px;
        }
    #zones-panel[hidden] { display: none; }

/* Individual Trimlight zone controls */
.zone-row {
    padding: 14px 0;
    border-bottom: 1px solid #444;
}

.zone-editor {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 10px;
}

.zone-color-picker {
    width: 52px;
    height: 40px;
    padding: 2px;
    cursor: pointer;
}

.zone-editor button {
    width: auto;
    min-width: 75px;
    padding: 10px 14px;
}

.zone-editor button:disabled {
    opacity: 0.5;
    cursor: wait;
}

.zone-status {
    font-size: 13px;
    margin-top: 6px;
}


/* Expandable Trimlight zone cards */
.zone-mode-label {
    margin: 12px 0;
    padding: 12px;
    border-radius: 10px;
    background: #273348;
    font-weight: 600;
}

.zone-card {
    margin: 10px 0;
    border: 1px solid #46516a;
    border-radius: 12px;
    overflow: hidden;
    background: #1d2635;
}

.zone-card-header {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 12px;
    justify-content: space-between;
    padding: 15px;
    text-align: left;
    background: transparent;
    border: none;
    color: white;
    cursor: pointer;
}

.zone-card-info {
    display: flex;
    flex-direction: column;
    gap: 5px;
    flex: 1;
    min-width: 0;
}

.zone-card-details {
    font-size: 12px;
    color: #b8c3d5;
}

.zone-card-status {
    padding: 5px 10px;
    border-radius: 20px;
    font-size: 12px;
    font-weight: bold;
}

.zone-is-on {
    background: #225c3b;
    color: #b7ffd0;
}

.zone-is-off {
    background: #573038;
    color: #ffd1d1;
}

.zone-card-editor {
    padding: 15px;
    border-top: 1px solid #46516a;
}

.zone-card-editor[hidden] {
    display: none;
}

.zone-card-buttons {
    display: flex;
    gap: 10px;
    margin-bottom: 12px;
}

.zone-card-buttons button {
    flex: 1;
    min-height: 46px;
}

.zone-card-colors {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
}

.zone-card-colors button {
    min-height: 44px;
}

.zone-card-colors button:disabled {
    opacity: 0.5;
}

</style>
</head>
<body>
    <h1>💡 Trimlight Control</h1>
    <p class="subtitle">Home Lighting Dashboard</p>

    <div class="card">
        <h2>Controller</h2>
        <p id="controller-status" class="status">
            Connecting to controller...
        </p>
        <p id="controller-name">Controller: Loading...</p>
        <p id="controller-mode">Mode: Loading...</p>
        <p id="controller-firmware">Firmware: Loading...</p>
    </div>

    <div class="card">
        <h2>Presets</h2>
        <div class="preset-grid">
            <button class="preset" onclick="selectPreset('Everyday')">🟠 Everyday</button>
            <button class="preset" onclick="selectPreset('Nebraska')">🔴 Nebraska</button>
            <button class="preset" onclick="selectPreset('Christmas')">🎄 Christmas</button>
            <button class="preset" onclick="selectPreset('Halloween')">🎃 Halloween</button>
            <button class="preset" onclick="selectPreset('CandyCane')">🍬 CandyCane</button>
            <button class="preset" onclick="selectPreset('ChristmasMagic')">✨ ChristmasMagic</button>
        </div>
        
        <!-- trimlight-christmas-animation-editor-v1 -->
        <button class="preset timer-button"
                id="edit-christmas-animation"
                onclick="openChristmasAnimationEditor()">
            Edit Christmas Animation
        </button>

        <div id="christmas-animation-editor"
             class="schedule-item" hidden>

            <h3>Christmas Animation</h3>

            <label for="christmas-animation-mode">
                Animation
            </label>
            <select id="christmas-animation-mode">
                <option value="0">Static</option>
                <option value="1">Chase</option>
                <option value="5">Sparkle</option>
            </select>

            <p>
                <label for="christmas-animation-speed">
                    Animation Speed
                </label>
                <input type="range"
                       id="christmas-animation-speed"
                       min="1" max="255" value="127"
                       oninput="document.getElementById('christmas-speed-value').textContent=this.value">
                <span id="christmas-speed-value">127</span>
            </p>

            <p>
                <label for="christmas-animation-brightness">
                    Brightness
                </label>
                <input type="range"
                       id="christmas-animation-brightness"
                       min="1" max="255" value="255"
                       oninput="document.getElementById('christmas-brightness-value').textContent=this.value">
                <span id="christmas-brightness-value">255</span>
            </p>

            <div class="preset-grid">
                <button class="preset"
                        onclick="saveChristmasAnimation()">
                    Save Settings
                </button>
                <button class="preset"
                        onclick="closeChristmasAnimationEditor()">
                    Cancel
                </button>
            </div>

            <p id="christmas-animation-message"
               class="subtitle"></p>
        </div>

        <button class="preset timer-button"
                id="toggle-all-presets"
                onclick="toggleAllPresets()">
            Show All Presets
        </button>

        <div id="all-presets-panel" hidden>
            <p class="subtitle">Saved controller effects</p>
            <div class="preset-grid" id="all-presets-grid"></div>
        </div>

        <button class="preset timer-button"
                onclick="returnToTimer()">
            🕒 Return to Timer
        </button>
        <p id="preset-message" class="subtitle"></p>
    </div>

    <!-- trimlight-animation-library-v1 -->
    <div class="card" id="animation-library">
        <h2>Animation Library</h2>
        <p class="subtitle">
            Browse all 197 Trimlight animations.
            Browsing does not change your lights.
        </p>

        <p>
            <label for="animation-category">Animation Type</label>
            <select id="animation-category"
                    onchange="animationLibraryCategoryChanged()">
                <option value="custom">Custom (17)</option>
                <option value="builtin">Built-in (180)</option>
            </select>
        </p>


        <!-- trimlight-animation-families-v1 -->
        <p>
            <label for="animation-family">Animation Family</label>
            <select id="animation-family"
                    onchange="animationLibraryFamilyChanged()">
                <option value="all">All Animations</option>
                <option value="fade">Fade &amp; Breath</option>
                <option value="chase">Chase &amp; Stack</option>
                <option value="stars">Stars &amp; Sparkle</option>
                <option value="wave">Wave</option>
                <option value="comet">Comet &amp; Meteor</option>
                <option value="fire">Fire</option>
                <option value="strobe">Strobe</option>
                <option value="pulse">Pulse</option>
                <option value="spin">Spin</option>
                <option value="snake">Snake</option>
                <option value="other">Other</option>
            </select>
        </p>

        <p>
            <label for="animation-effect">Animation</label>
            <select id="animation-effect"
                    onchange="animationLibraryChanged()"></select>
        </p>

        <p>
            <label for="animation-color-preset">Color Preset</label>
            <select id="animation-color-preset"
                    onchange="animationLibraryChanged()"></select>
        </p>

        <p>
            <label for="animation-speed">Speed</label>
            <input type="range" id="animation-speed"
                   min="0" max="255" value="127"
                   oninput="animationLibraryChanged()">
            <span id="animation-speed-value">127</span>
        </p>

        <p>
            <label for="animation-brightness">Brightness</label>
            <input type="range" id="animation-brightness"
                   min="0" max="255" value="255"
                   oninput="animationLibraryChanged()">
            <span id="animation-brightness-value">255</span>
        </p>

        <p id="animation-library-summary" class="subtitle"></p>
        <p id="animation-library-message" class="subtitle">
            Loading animation catalog...
        </p>

        <!-- trimlight-animation-preview-controls-v1 -->
        <div class="animation-preview-controls">
            <p>
                <button type="button"
                        id="animation-preview-button"
                        onclick="previewSelectedAnimation()"
                        disabled>
                    Preview Animation
                </button>

                <button type="button"
                        id="animation-restore-button"
                        onclick="restorePreviousAnimation()"
                        disabled>
                    Restore Previous Effect
                </button>

                <button type="button"
                        id="animation-timer-button"
                        onclick="returnToTimer()">
                    Return to Timer
                </button>
            </p>

            <p id="animation-preview-status" class="subtitle"
               role="status" aria-live="polite">
                Checking preview status...
            </p>
        </div>
        <!-- end trimlight-animation-preview-controls-v1 -->
    </div>


    <div class="card">
        <h2>Zone Controls</h2>
        <p class="subtitle">Control individual sections of your 387 lights.</p>

        <button class="preset timer-button"
                id="toggle-zones"
                onclick="toggleZones()">
            Show All 18 Zones
        </button>

        <div id="zones-panel" hidden>
            <h3>Zone Control Mode</h3>

            <label for="zone-start-mode">Starting Configuration</label>
            <select id="zone-start-mode">
                <option value="animated">
                    Animated Colors - Preserve Recorded Effect
                </option>
                <option value="preserve">
                    Solid Colors - Use Reported Colors
                </option>
                <option value="off">
                    Solid Colors - Start All Off
                </option>
            </select>

            <p class="subtitle" id="zone-mode-description">
                <!-- trimlight-zone-interface-polish-v1 -->
                Animated Colors reapplies a compatible recorded
                animation and allows independent zone colors and On/Off.
                Solid Colors uses static lighting across all zones.
                Reported colors may not match the physical lights.
                Switching modes replaces the currently displayed effect.
            </p>

            <button class="preset timer-button"
                    id="initialize-zones"
                    onclick="initializeZoneMode()">
                Enter Zone Control Mode
            </button>

            <div id="zone-controls-list">
                <p class="subtitle">Loading zones...</p>
            </div>
        </div>

        <p id="zone-message" class="subtitle"></p>
    </div>

    <div class="card">
        <h2>Schedules</h2>
        
        <div id="schedule-list">
            <p class="subtitle">Loading schedules...</p>
        </div>

        <div id="schedule-editor" hidden>
            <h3 id="editor-title">Edit Schedule</h3>

            <label for="edit-effect">Lighting Effect</label>
            <select id="edit-effect"></select>

            <label for="edit-start">Start Time</label>
            <input id="edit-start" type="time">

            <label for="edit-end">End Time</label>
            <input id="edit-end" type="time">

            <label for="edit-repeat">Repeat</label>
            <select id="edit-repeat">
                <option value="0">Today Only</option>
                <option value="1">Every Day</option>
                <option value="2">Weekdays</option>
                <option value="3">Weekends</option>
            </select>

            <label class="schedule-checkbox">
                <input id="edit-enabled" type="checkbox">
                Schedule Enabled
            </label>

            <button class="schedule-edit-button"
                    onclick="reviewScheduleChanges()">
                Review Changes
            </button>

            <button class="schedule-edit-button"
                    onclick="closeScheduleEditor()">
                Cancel
            </button>

            <p id="schedule-review-message"></p>

            <div id="schedule-confirm-panel" hidden>
                <h3>Review Schedule Changes</h3>
                <pre id="schedule-change-summary"
                     style="white-space:pre-wrap"></pre>
                <p>These changes have NOT been saved.</p>
                <button id="schedule-confirm-button"
                        class="schedule-edit-button"
                        type="button" disabled>
                    Confirm Save
                </button>
            </div>
        </div>

    </div>

    <div class="card">
        <h2>Zones</h2>
        <p>18 lighting zones ready for integration.</p>
    </div>

<script>
async function refreshController() {
    const status = document.getElementById("controller-status");
    try {
        const response = await fetch("/api/controller", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Controller API unavailable");
        }

        const data = await response.json();

        status.textContent = data.online
            ? "● Controller Online"
            : "● Controller Offline";

        status.style.color = data.online
            ? "#4ade80"
            : "#f87171";

        document.getElementById("controller-name")
            .textContent = "Controller: " + (data.name || "Unknown");

        document.getElementById("controller-mode")
            .textContent = "Mode: " + (data.mode || "Unknown");

        document.getElementById("controller-firmware")
            .textContent = "Firmware: " + (data.firmware || "Unknown");

    } catch (error) {
        status.textContent = "Unable to connect to controller";
        status.style.color = "#f87171";
    }
}

refreshController();
setInterval(refreshController, 30000);
</script>

<script>
async function sendAction(command, name) {
    const message = document.getElementById("preset-message");

    const description = command === "timer"
        ? "Return to automatic Timer mode?"
        : "Activate " + name + "? This switches to Manual mode.";

    if (!confirm(description)) return;

    message.textContent = "Sending command...";

    try {
        const response = await fetch("/api/action", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({command, name})
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Command failed");
        }

        message.textContent = result.message || "Command completed.";
        await refreshController();
        await loadZones();

    } catch (error) {
        message.textContent = "Error: " + error.message;
    }
}


function toggleAllPresets() {
    const panel = document.getElementById("all-presets-panel");
    const button = document.getElementById("toggle-all-presets");

    if (!panel || !button) return;

    const expanding = panel.hidden;
    panel.hidden = !expanding;

    button.textContent = expanding
        ? "Show Favorites Only"
        : "Show All Presets";
}

function sendSavedEffect(effectId) {
    const message = document.getElementById("preset-message");

    if (message) {
        message.textContent = "Activating saved effect...";
    }

    fetch("/api/action", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            command: "saved_effect",
            effectId: effectId
        })
    })
    .then(async response => {
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "Activation failed");
        }

        if (message) {
            message.textContent = data.message;
        }

    loadZones();

    })
    .catch(error => {
        if (message) {
            message.textContent = error.message;
        }
    });
}


function toggleZones() {
    const panel = document.getElementById("zones-panel");
    const button = document.getElementById("toggle-zones");

    if (!panel || !button) return;

    panel.hidden = !panel.hidden;
    button.textContent = panel.hidden
        ? "Show All 18 Zones"
        : "Hide Zones";

    if (!panel.hidden) {
        loadZones();
    }
}



async function initializeZoneMode() {
    const selector = document.getElementById("zone-start-mode");
    const button = document.getElementById("initialize-zones");
    const message = document.getElementById("zone-message");

    if (!selector || !button || !message) return;

    const mode = selector.value;
    let description;

    if (mode === "animated") {
        description =
            "Activate the last recorded compatible animation and " +
            "enable independent zone On/Off control? " +
            "This will reapply that animation to the controller.";
    } else if (mode === "preserve") {
        description =
            "Enter static Zone Control Mode using the controller's " +
            "reported colors? This may replace a running animation.";
    } else {
        description =
            "Enter static Zone Control Mode and turn off all 18 zones?";
    }

    try {
        const currentStateResponse = await fetch(
            "/api/zone/state",
            {cache: "no-store"}
        );

        if (!currentStateResponse.ok) {
            throw new Error("Unable to verify zone session.");
        }

        const currentState = await currentStateResponse.json();

        if (currentState.active) {
            description +=
                "\n\nWARNING: Another Zone Control session is active. " +
                "Continuing will replace its lighting configuration.";
        }

    } catch (error) {
        message.textContent =
            "Unable to verify current Zone Control Mode: " +
            error.message;
        return;
    }

    if (!confirm(description)) return;

    button.disabled = true;
    message.textContent = "Initializing Zone Control Mode...";

    try {
        const url = mode === "animated"
            ? "/api/zone/animated/start"
            : "/api/zone/start";

        const response = await fetch(url, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({mode})
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Initialization failed");
        }

        await loadZones();

        message.textContent = mode === "animated"
            ? "Animated Zone Control active. Animation preserved."
            : "Static Zone Control active.";

        await refreshController();

    } catch (error) {
        message.textContent = "Error: " + error.message;
    } finally {
        button.disabled = false;
    }
}


let zoneUpdateBusy = false;

async function applyZoneColor(zoneNumber, color, button) {
    const message = document.getElementById("zone-message");

    if (zoneUpdateBusy) return;

    zoneUpdateBusy = true;
    button.disabled = true;

    if (message) {
        message.textContent =
            "Updating Zone " + zoneNumber + "...";
    }

    try {
        const stateResponse = await fetch("/api/zone/state", {
            cache: "no-store"
        });
        const state = await stateResponse.json();

        if (!stateResponse.ok) {
            throw new Error(state.error || "Unable to read zone mode");
        }



        const response = await fetch(
            state.controlType === "animated"
                ? (color === "#000000"
                    ? "/api/zone/animated/off"
                    : "/api/zone/animated/color")
                : "/api/zone/set", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                zone: zoneNumber,
                color: color
            })
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Zone update failed");
        }

        if (message) {
            message.textContent =
                "Zone " + zoneNumber +
                " updated to " + color.toUpperCase() + ".";
        }

    } catch (error) {
        if (message) {
            message.textContent = "Error: " + error.message;
        }
    } finally {
        button.disabled = false;
        zoneUpdateBusy = false;
    }
}


async function restoreZoneColor(zoneNumber, button) {
    const message = document.getElementById("zone-message");

    if (zoneUpdateBusy) return;

    zoneUpdateBusy = true;
    button.disabled = true;

    if (message) {
        message.textContent = "Restoring Zone " + zoneNumber + "...";
    }

    try {
        const stateResponse = await fetch("/api/zone/state", {
            cache: "no-store"
        });
        const state = await stateResponse.json();

        if (!stateResponse.ok) {
            throw new Error(state.error || "Unable to read zone mode");
        }

        const response = await fetch(
            state.controlType === "animated"
                ? "/api/zone/animated/on"
                : "/api/zone/on", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({zone: zoneNumber})
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Restore failed");
        }

        if (message) {
            message.textContent = "Zone " + zoneNumber +
                " restored to its previous color.";
        }

        await loadZones();

    } catch (error) {
        if (message) {
            message.textContent = "Error: " + error.message;
        }
    } finally {
        button.disabled = false;
        zoneUpdateBusy = false;
    }
}


// trimlight-expandable-zones-v1
let expandedZoneNumber = null;

async function loadZones() {
    const container = document.getElementById("zone-controls-list");
    const message = document.getElementById("zone-message");

    if (!container) return;

    try {
        const [zonesResponse, stateResponse] = await Promise.all([
            fetch("/api/zones", {cache: "no-store"}),
            fetch("/api/zone/state", {cache: "no-store"})
        ]);

        const data = await zonesResponse.json();
        const state = await stateResponse.json();

        if (!zonesResponse.ok || !stateResponse.ok) {
            throw new Error(
                state.error || data.error || "Unable to load zones"
            );
        }

        if (!Array.isArray(data.zones) || data.zones.length !== 18) {
            throw new Error("Expected 18 zones");
        }

        const animated = state.controlType === "animated";

        if (!Array.isArray(state.colors) || state.colors.length !== 18) {
            throw new Error("Invalid zone colors");
        }

        const disabledZones = animated
            ? state.disabledZones
            : state.colors.map(color => color.toUpperCase() === "#000000");

        if (!Array.isArray(disabledZones) || disabledZones.length !== 18) {
            throw new Error("Invalid zone status");
        }

        container.replaceChildren();

        const modeLabel = document.createElement("div");
        modeLabel.className = "zone-mode-label";
        modeLabel.textContent = !state.active
            ? "Zone Control Mode is not active"
            : animated
                ? "Animated Mode — " + (state.effectName || "Active Effect")
                : "Static Color Mode";

        container.appendChild(modeLabel);

        for (const zone of data.zones) {
            const number = Number(zone.Zone);
            const index = number - 1;
            const isOff = disabledZones[index];

            const card = document.createElement("div");
            card.className = "zone-card";

            const header = document.createElement("button");
            header.type = "button";
            header.className = "zone-card-header";

            const info = document.createElement("div");
            info.className = "zone-card-info";

            const title = document.createElement("strong");
            title.textContent = "Zone " + number + " · " + zone.Name;

            const details = document.createElement("span");
            details.className = "zone-card-details";
            details.textContent =
                "Bulbs " + zone.Start + "–" + zone.End +
                " (" + zone.Count + " lights)";

            info.append(title, details);

            const status = document.createElement("span");
            // trimlight-zone-status-improvements-v1
            status.className = "zone-card-status " +
                (!state.active
                    ? "zone-is-off"
                    : isOff ? "zone-is-off" : "zone-is-on");
            status.textContent = !state.active
                ? "INACTIVE"
                : isOff ? "OFF" : "ON";

            const arrow = document.createElement("span");
            arrow.textContent =
                expandedZoneNumber === number ? "▲" : "▼";

            header.append(info, status, arrow);

            const editor = document.createElement("div");
            editor.className = "zone-card-editor";
            editor.hidden = expandedZoneNumber !== number;

            header.addEventListener("click", () => {
                expandedZoneNumber =
                    expandedZoneNumber === number ? null : number;
                loadZones();
            });

            const controls = document.createElement("div");
            controls.className = "zone-card-buttons";

            const onButton = document.createElement("button");
            onButton.type = "button";
            onButton.textContent = "On";
            onButton.className = "zone-on-button";
            onButton.disabled = !state.active;

            onButton.addEventListener("click", async () => {
                await restoreZoneColor(number, onButton);
            });

            const offButton = document.createElement("button");
            offButton.type = "button";
            offButton.textContent = "Off";
            offButton.className = "zone-off-button";
            offButton.disabled = !state.active;

            offButton.addEventListener("click", async () => {
                await applyZoneColor(number, "#000000", offButton);
                await loadZones();
            });

            controls.append(onButton, offButton);
            editor.appendChild(controls);

            const colorControls = document.createElement("div");
            colorControls.className = "zone-card-colors";

            const picker = document.createElement("input");
            picker.type = "color";
            picker.value = state.colors[index];
            picker.disabled = !state.active;
            picker.className = "zone-color-picker";

            const colorLabel = document.createElement("span");
            colorLabel.textContent = picker.value.toUpperCase();

            picker.addEventListener("input", () => {
                colorLabel.textContent = picker.value.toUpperCase();
            });

            const applyButton = document.createElement("button");
            applyButton.type = "button";
            applyButton.textContent = "Apply Color";
            applyButton.disabled = !state.active;

            applyButton.addEventListener("click", async () => {
                await applyZoneColor(number, picker.value, applyButton);
                await loadZones();
            });

            colorControls.append(picker, colorLabel, applyButton);
            editor.appendChild(colorControls);

            if (animated) {
                applyButton.textContent = "Apply Animated Color";

                const restoreButton = document.createElement("button");
                restoreButton.type = "button";
                restoreButton.textContent = "Restore Original";
                restoreButton.disabled = !state.active;

                restoreButton.addEventListener("click", async () => {
                    if (zoneUpdateBusy) return;

                    zoneUpdateBusy = true;
                    restoreButton.disabled = true;

                    try {
                        const response = await fetch(
                            "/api/zone/animated/restore", {
                                method: "POST",
                                headers: {
                                    "Content-Type": "application/json"
                                },
                                body: JSON.stringify({zone: number})
                            }
                        );

                        const result = await response.json();

                        if (!response.ok || !result.success) {
                            throw new Error(
                                result.error || "Restore failed"
                            );
                        }

                        if (message) {
                            message.textContent =
                                "Zone " + number +
                                " restored to original animated color.";
                        }

                        await loadZones();

                    } catch (error) {
                        if (message) {
                            message.textContent =
                                "Error: " + error.message;
                        }
                    } finally {
                        restoreButton.disabled = false;
                        zoneUpdateBusy = false;
                    }
                });

                colorControls.appendChild(restoreButton);
            }

            card.append(header, editor);
            container.appendChild(card);
        }

    } catch (error) {
        if (message) {
            message.textContent = "Error: " + error.message;
        }
    }
}



async function openChristmasAnimationEditor() {
    const panel = document.getElementById(
        "christmas-animation-editor"
    );
    const message = document.getElementById(
        "christmas-animation-message"
    );

    message.textContent = "Loading Christmas settings...";

    try {
        const response = await fetch(
            "/api/preset/christmas",
            {cache: "no-store"}
        );

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "Unable to load preset");
        }

        document.getElementById(
            "christmas-animation-mode"
        ).value = String(data.mode);

        document.getElementById(
            "christmas-animation-speed"
        ).value = data.speed;

        document.getElementById(
            "christmas-speed-value"
        ).textContent = data.speed;

        document.getElementById(
            "christmas-animation-brightness"
        ).value = data.brightness;

        document.getElementById(
            "christmas-brightness-value"
        ).textContent = data.brightness;

        panel.hidden = false;
        message.textContent =
            "Settings only. Saving will not activate the preset.";

    } catch (error) {
        panel.hidden = false;
        message.textContent = "Error: " + error.message;
    }
}

function closeChristmasAnimationEditor() {
    document.getElementById(
        "christmas-animation-editor"
    ).hidden = true;
}

async function saveChristmasAnimation() {
    const message = document.getElementById(
        "christmas-animation-message"
    );

    const mode = Number(document.getElementById(
        "christmas-animation-mode"
    ).value);

    const speed = Number(document.getElementById(
        "christmas-animation-speed"
    ).value);

    const brightness = Number(document.getElementById(
        "christmas-animation-brightness"
    ).value);

    if (!confirm(
        "Save Christmas animation settings? " +
        "This will not change the currently running lights."
    )) return;

    message.textContent = "Saving...";

    try {
        const response = await fetch(
            "/api/preset/christmas",
            {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    mode,
                    speed,
                    brightness
                })
            }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "Save failed");
        }

        message.textContent =
            "Saved. Activate Christmas when ready.";

    } catch (error) {
        message.textContent = "Error: " + error.message;
    }
}

function selectPreset(name) {
    sendAction("preset", name);
}

function returnToTimer() {
    sendAction("timer");
}
</script>

<script>
function formatScheduleTime(value) {
    if (!value) return "Unknown";

    const hours = Number(value.hours);
    const minutes = Number(value.minutes);

    const suffix = hours >= 12 ? "PM" : "AM";
    const displayHour = hours % 12 || 12;

    return displayHour + ":" +
        String(minutes).padStart(2, "0") +
        " " + suffix;
}

async function refreshSchedules() {
    const container = document.getElementById("schedule-list");

    try {
        const response = await fetch("/api/schedules", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Schedule API unavailable");
        }

        const data = await response.json();

        // Populate saved controller effects.
        const presetGrid = document.getElementById("all-presets-grid");

        if (presetGrid) {
            presetGrid.replaceChildren();

            const effects = data.effects || [];

            for (const effect of effects) {
                const button = document.createElement("button");
                button.className = "preset";
                button.type = "button";
                button.textContent = "✨ " + effect.name;

                button.onclick = () => {
                    sendSavedEffect(effect.id);
                };

                presetGrid.appendChild(button);
            }
        }

        container.replaceChildren();

        if (!data.schedules || data.schedules.length === 0) {
            container.textContent = "No schedules found.";
            return;
        }

        for (const schedule of data.schedules) {
            const card = document.createElement("div");
            card.className = "schedule-item";

            const header = document.createElement("div");
            header.className = "schedule-header";

            const title = document.createElement("strong");
            title.textContent = "Schedule " + (schedule.id + 1);

            const status = document.createElement("span");
            status.className = schedule.enabled
                ? "schedule-enabled"
                : "schedule-disabled";
            status.textContent = schedule.enabled
                ? "● Enabled"
                : "○ Disabled";

            header.append(title, status);

            const effect = document.createElement("p");
            effect.textContent = "✨ " + schedule.effect;

            const time = document.createElement("p");
            time.className = "schedule-time";
            time.textContent =
                formatScheduleTime(schedule.start) +
                " – " +
                formatScheduleTime(schedule.end);

            const repeat = document.createElement("p");
            repeat.className = "subtitle";
            repeat.textContent = schedule.repetition === 1
                ? "Repeats daily"
                : "Repetition: " + schedule.repetition;

            const editButton = document.createElement("button");
            editButton.className = "schedule-edit-button";
            editButton.textContent = "✏️ Edit Schedule";
            editButton.addEventListener("click", () => {
                openScheduleEditor(schedule, data.effects || []);
            });

            card.append(header, effect, time, repeat, editButton);
            container.appendChild(card);
        }

    } catch (error) {
        container.textContent =
            "Unable to retrieve schedules: " + error.message;
    }
}

refreshSchedules();
setInterval(refreshSchedules, 60000);
</script>

<script>
let editingSchedule = null;
let reviewedSchedule = null;

function invalidateScheduleReview() {
    reviewedSchedule = null;
    document.getElementById("schedule-confirm-panel").hidden = true;
    document.getElementById("schedule-confirm-button").disabled = true;
}

function toTimeInput(value) {
    return String(value.hours).padStart(2, "0") +
        ":" + String(value.minutes).padStart(2, "0");
}

function openScheduleEditor(schedule, effects) {
    invalidateScheduleReview();
    editingSchedule = structuredClone(schedule);

    document.getElementById("editor-title").textContent =
        "Edit Schedule " + (schedule.id + 1);

    const effectSelect = document.getElementById("edit-effect");
    effectSelect.replaceChildren();

    for (const effect of effects) {
        const option = document.createElement("option");
        option.value = effect.id;
        option.textContent = effect.name;
        effectSelect.appendChild(option);
    }

    effectSelect.value = schedule.effectId;
    document.getElementById("edit-start").value =
        toTimeInput(schedule.start);
    document.getElementById("edit-end").value =
        toTimeInput(schedule.end);
    document.getElementById("edit-repeat").value =
        schedule.repetition;
    document.getElementById("edit-enabled").checked =
        schedule.enabled;

    document.getElementById("schedule-review-message").textContent = "";
    document.getElementById("schedule-editor").hidden = false;
    document.getElementById("schedule-editor").scrollIntoView({
        behavior: "smooth"
    });
}

function closeScheduleEditor() {
    invalidateScheduleReview();
    editingSchedule = null;
    document.getElementById("schedule-editor").hidden = true;
}

for (const id of [
    "edit-effect", "edit-start", "edit-end",
    "edit-repeat", "edit-enabled"
]) {
    const field = document.getElementById(id);
    field.addEventListener("input", invalidateScheduleReview);
    field.addEventListener("change", invalidateScheduleReview);
}

function reviewScheduleChanges() {
    if (!editingSchedule) return;

    invalidateScheduleReview();

    const effectSelect = document.getElementById("edit-effect");
    const start = document.getElementById("edit-start").value;
    const end = document.getElementById("edit-end").value;
    const repeatSelect = document.getElementById("edit-repeat");
    const enabled = document.getElementById("edit-enabled").checked;

    const validTime = value =>
        /^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(value);

    if (!validTime(start) || !validTime(end) || !effectSelect.value) {
        alert("Please complete all schedule fields.");
        return;
    }

    const parseTime = value => {
        const [hours, minutes] = value.split(":").map(Number);
        return {hours, minutes};
    };

    const proposed = {
        id: editingSchedule.id,
        enable: enabled,
        effectId: Number(effectSelect.value),
        repetition: Number(repeatSelect.value),
        startTime: parseTime(start),
        endTime: parseTime(end)
    };

    const original = {
        id: editingSchedule.id,
        enable: editingSchedule.enabled,
        effectId: editingSchedule.effectId,
        repetition: editingSchedule.repetition,
        startTime: editingSchedule.start,
        endTime: editingSchedule.end
    };

    const repetitionNames = [
        "Today Only", "Every Day", "Weekdays", "Weekends"
    ];

    const originalSummary = [
        "CURRENT SETTINGS",
        "Effect: " + editingSchedule.effect,
        "Start: " + formatScheduleTime(editingSchedule.start),
        "End: " + formatScheduleTime(editingSchedule.end),
        "Repeat: " + repetitionNames[editingSchedule.repetition],
        "Enabled: " + (editingSchedule.enabled ? "Yes" : "No")
    ].join("\n");

    const proposedSummary = [
        "PROPOSED SETTINGS",
        "Effect: " + effectSelect.selectedOptions[0].textContent,
        "Start: " + formatScheduleTime(proposed.startTime),
        "End: " + formatScheduleTime(proposed.endTime),
        "Repeat: " + repetitionNames[proposed.repetition],
        "Enabled: " + (proposed.enable ? "Yes" : "No")
    ].join("\n");

    reviewedSchedule = {original, proposed};

    document.getElementById("schedule-change-summary").textContent =
        originalSummary + "\n\n" + proposedSummary;

    document.getElementById("schedule-confirm-panel").hidden = false;
    document.getElementById("schedule-review-message").textContent =
        "Review the settings below before saving.";

    document.getElementById("schedule-confirm-button").disabled = false;
}


async function confirmScheduleSave() {
    if (!reviewedSchedule || !editingSchedule) return;

    const reviewed = structuredClone(reviewedSchedule);
    const button = document.getElementById("schedule-confirm-button");
    const message = document.getElementById("schedule-review-message");

    // Prevent duplicate submissions.
    button.disabled = true;

    const approved = confirm(
        "Save Schedule " + (reviewed.proposed.id + 1) +
        " to your Trimlight controller?\n\n" +
        "This will update the controller's actual schedule."
    );

    if (!approved) {
        button.disabled = false;
        return;
    }

    const now = new Date();

    const clientDate = {
        year: now.getFullYear(),
        month: now.getMonth() + 1,
        day: now.getDate()
    };

    message.textContent = "Saving and verifying schedule...";

    try {
        const response = await fetch("/api/schedules/save", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                original: reviewed.original,
                proposed: reviewed.proposed,
                clientDate
            })
        });

        const result = await response.json();

        if (!response.ok || !result.success || !result.verified) {
            throw new Error(result.error || "Save verification failed.");
        }

        closeScheduleEditor();
        await refreshSchedules();

        alert("Schedule saved and verified on your controller.");

    } catch (error) {
        message.textContent =
            "Save not verified: " + error.message +
            " Check controller status before retrying.";
        invalidateScheduleReview();
    }
}

document.getElementById("schedule-confirm-button")
    .addEventListener("click", confirmScheduleSave);


// trimlight-animation-library-js-v1

let animationLibraryCatalog = null;

async function loadAnimationLibrary() {
    const message = document.getElementById(
        "animation-library-message"
    );

    try {
        const responses = await Promise.all([
            fetch("/api/animations"),
            fetch("/api/animation-presets")
        ]);

        if (responses.some(response => !response.ok)) {
            throw new Error("Unable to load library data");
        }

        const catalog = await responses[0].json();
        const presets = await responses[1].json();

        if (!catalog.success || !presets.success) {
            throw new Error("Library data unavailable");
        }

        animationLibraryCatalog = catalog;

        const presetSelect = document.getElementById(
            "animation-color-preset"
        );

        presetSelect.replaceChildren();

        for (const name of presets.presets) {
            const option = document.createElement("option");
            option.value = name;
            option.textContent = name;
            presetSelect.appendChild(option);
        }

        animationLibraryCategoryChanged();

        message.textContent =
            "197 animations loaded. Lights unchanged.";

    } catch (error) {
        message.textContent =
            "Animation Library error: " + error.message;
    }
}


// trimlight-animation-families-js-v1

function animationLibraryFamilyForEffect(effect) {
    const name = effect.name.toLowerCase();

    if (
        name.includes("fade") ||
        name.includes("breath") ||
        name.includes("gradual") &&
        !name.includes("snake") &&
        !name.includes("chase")
    ) {
        return "fade";
    }

    if (
        name.includes("chase") ||
        name.includes("stack")
    ) {
        return "chase";
    }

    if (name.includes("star")) {
        return "stars";
    }

    if (name.includes("wave")) {
        return "wave";
    }

    if (
        name.includes("comet") ||
        name.includes("meteor")
    ) {
        return "comet";
    }

    if (name.includes("fire")) {
        return "fire";
    }

    if (name.includes("strobe")) {
        return "strobe";
    }

    if (name.includes("pulse")) {
        return "pulse";
    }

    if (name.includes("spin")) {
        return "spin";
    }

    if (name.includes("snake")) {
        return "snake";
    }

    return "other";
}

function animationLibraryFamilyChanged() {
    animationLibraryCategoryChanged();
}

function animationLibraryCategoryChanged() {
    if (!animationLibraryCatalog) return;

    const category = document.getElementById(
        "animation-category"
    ).value;

    const effects = category === "custom"
        ? animationLibraryCatalog.custom
        : animationLibraryCatalog.builtin;

    const family = document.getElementById(
        "animation-family"
    ).value;

    const filteredEffects = family === "all"
        ? effects
        : effects.filter(
            effect =>
                animationLibraryFamilyForEffect(effect) === family
        );

    const select = document.getElementById(
        "animation-effect"
    );

    select.replaceChildren();

    for (const effect of filteredEffects) {
        const option = document.createElement("option");
        option.value = String(effect.mode);
        option.textContent =
            effect.mode + " — " + effect.name;
        select.appendChild(option);
    }

    if (filteredEffects.length === 0) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = "No animations in this family";
        select.appendChild(option);

        document.getElementById(
            "animation-library-summary"
        ).textContent = "Choose another animation family.";

        return;
    }

    animationLibraryChanged();
}

function animationLibraryChanged() {
    if (!animationLibraryCatalog) return;

    const category = document.getElementById(
        "animation-category"
    ).value;

    const mode = Number(
        document.getElementById("animation-effect").value
    );

    const speed = document.getElementById(
        "animation-speed"
    ).value;

    const brightness = document.getElementById(
        "animation-brightness"
    ).value;

    const preset = document.getElementById(
        "animation-color-preset"
    ).value;

    document.getElementById(
        "animation-speed-value"
    ).textContent = speed;

    document.getElementById(
        "animation-brightness-value"
    ).textContent = brightness;

    const effects = category === "custom"
        ? animationLibraryCatalog.custom
        : animationLibraryCatalog.builtin;

    const selected = effects.find(
        effect => effect.mode === mode
    );

    if (!selected) return;

    const colorNote = category === "builtin"
        ? "Built-in colors are predefined."
        : "Uses selected preset colors when activated.";

    document.getElementById(
        "animation-library-summary"
    ).textContent =
        selected.name +
        " | Mode " + mode +
        " | Speed " + speed +
        " | Brightness " + brightness +
        " | Preset " + preset +
        " | " + colorNote;
}


// trimlight-preview-buttons-js-v1
let trimlightPreviewBusy = false;
let trimlightRestoreAvailable = false;
let trimlightStatusKnown = false;

const trimlightZoneCounts = [
    20,29,16,30,44,24,29,11,13,
    13,11,17,51,33,13,13,10,10
];

const trimlightColors = {
    Red: 0xFF0000,
    Green: 0x00FF00,
    White: 0xFFFFFF,
    Orange: 0xFFA500,
    Purple: 0x800080
};

function trimlightPreviewMessage(message) {
    const element = document.getElementById("animation-preview-status");
    if (element) element.textContent = message;
}

function trimlightUpdateButtons() {
    const preview = document.getElementById("animation-preview-button");
    const restore = document.getElementById("animation-restore-button");

    if (preview) {
        preview.disabled = trimlightPreviewBusy ||
            !trimlightStatusKnown || !animationLibraryCatalog;
    }

    if (restore) {
        restore.disabled = trimlightPreviewBusy ||
            !trimlightStatusKnown || !trimlightRestoreAvailable;
    }
}

async function trimlightRefreshPreviewStatus() {
    trimlightStatusKnown = false;
    trimlightUpdateButtons();

    try {
        const response = await fetch("/api/animation-preview/status", {
            cache: "no-store"
        });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Status request failed");
        }

        trimlightRestoreAvailable = Boolean(data.restoreAvailable);
        trimlightStatusKnown = true;

        trimlightPreviewMessage(
            trimlightRestoreAvailable
                ? "Preview session active. Restore is available."
                : "Ready to preview an animation."
        );
    } catch (error) {
        trimlightRestoreAvailable = false;
        trimlightPreviewMessage("Status error: " + error.message);
    }

    trimlightUpdateButtons();
}

async function trimlightBuildPreview() {
    const category = document.getElementById("animation-category").value;
    const mode = Number(document.getElementById("animation-effect").value);
    const speed = Number(document.getElementById("animation-speed").value);
    const brightness = Number(document.getElementById("animation-brightness").value);

    if (!Number.isInteger(mode) || !Number.isInteger(speed) ||
        !Number.isInteger(brightness) ||
        speed < 0 || speed > 255 ||
        brightness < 0 || brightness > 255) {
        throw new Error("Invalid animation settings.");
    }

    if (category === "builtin") {
        if (mode < 0 || mode > 179) {
            throw new Error("Invalid built-in mode.");
        }

        return {
            category: 0,
            mode: mode,
            speed: speed,
            brightness: brightness,
            pixelLen: 1,
            reverse: false
        };
    }

    if (category !== "custom" || mode < 0 || mode > 16) {
        throw new Error("Invalid custom animation.");
    }

    const name = document.getElementById("animation-color-preset").value;

    const response = await fetch(
        "/api/animation-preview/preset?name=" + encodeURIComponent(name)
    );

    const details = await response.json();

    if (!response.ok || !details.success) {
        throw new Error(details.error || "Unable to load preset.");
    }

    const colors = details.colors.map(color => {
        if (!Object.prototype.hasOwnProperty.call(trimlightColors, color)) {
            throw new Error("Unsupported color: " + color);
        }
        return trimlightColors[color];
    });

    if (!colors.length) {
        throw new Error("Preset contains no colors.");
    }

    const groupSize = details.bulbsPerColor;

    if (!Number.isInteger(groupSize) || groupSize < 1) {
        throw new Error("Invalid preset bulb grouping.");
    }

    const pixels = trimlightZoneCounts.map((count, index) => ({
        index: index,
        count: count,
        color: colors[Math.floor(index / groupSize) % colors.length],
        disable: false
    }));

    if (pixels.reduce((total, pixel) => total + pixel.count, 0) !== 387) {
        throw new Error("Bulb configuration does not total 387.");
    }

    return {
        category: 1,
        mode: mode,
        speed: speed,
        brightness: brightness,
        pixels: pixels
    };
}

async function previewSelectedAnimation() {
    if (trimlightPreviewBusy || !trimlightStatusKnown) return;

    trimlightPreviewBusy = true;
    trimlightUpdateButtons();

    try {
        trimlightPreviewMessage("Preparing preview...");
        const effect = await trimlightBuildPreview();

        const response = await fetch("/api/animation-preview/start", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(effect)
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Preview failed.");
        }

        trimlightPreviewMessage("Animation preview activated.");
    } catch (error) {
        trimlightPreviewMessage("Preview error: " + error.message);
    } finally {
        trimlightPreviewBusy = false;
        await trimlightRefreshPreviewStatus();
    }
}

async function restorePreviousAnimation() {
    if (trimlightPreviewBusy || !trimlightRestoreAvailable) return;

    trimlightPreviewBusy = true;
    trimlightUpdateButtons();

    try {
        trimlightPreviewMessage("Restoring previous effect...");

        const response = await fetch("/api/animation-preview/restore", {
            method: "POST"
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Restore failed.");
        }

        trimlightPreviewMessage(
            result.message || "Previous effect restored."
        );
    } catch (error) {
        trimlightPreviewMessage("Restore error: " + error.message);
    } finally {
        trimlightPreviewBusy = false;
        await trimlightRefreshPreviewStatus();
    }
}

document.addEventListener("DOMContentLoaded", () => {
    trimlightRefreshPreviewStatus();
    const catalogWait = setInterval(() => {
        trimlightUpdateButtons();
        if (animationLibraryCatalog) clearInterval(catalogWait);
    }, 250);
    setTimeout(() => clearInterval(catalogWait), 10000);
});

document.addEventListener(
    "DOMContentLoaded",
    loadAnimationLibrary
);

</script>
</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/api/controller")
def controller():
    try:
        import importlib.util

        cli_path = str(Path.home() / "trimlight-cli.py")
        spec = importlib.util.spec_from_file_location(
            "trimlight_cli", cli_path
        )
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        response = cli.api_get("oauth/resources/devices")
        devices = response.get("data") or []

        if not devices:
            return jsonify({
                "online": False,
                "message": "No controllers found"
            })

        device = devices[0]

        mode = {
            0: "Off",
            1: "Manual",
            2: "Timer"
        }.get(device.get("switchState"), "Unknown")

        return jsonify({
            "name": device.get("name"),
            "online": device.get("connectivity") == 1,
            "firmware": device.get("fwVersionName"),
            "mode": mode
        })

    except Exception:
        app.logger.exception("Controller request failed")
        return jsonify({
            "error": "Unable to retrieve controller status"
        }), 502




def _zone_session_path():
    return Path.home() / ".config/trimlight/dashboard-zone-session.json"


def _invalidate_zone_session():
    _zone_session_path().unlink(missing_ok=True)


def _activate_zone_session(control_type):
    import json
    import os
    import tempfile

    path = _zone_session_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=".dashboard-zone-session-",
        delete=False
    ) as f:
        temporary = Path(f.name)
        json.dump({"controlType": control_type}, f)
        f.write("\n")

    os.replace(temporary, path)


def _current_zone_session():
    import json

    path = _zone_session_path()

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as f:
        state = json.load(f)

    return state.get("controlType")


@app.route("/api/preset/christmas", methods=["GET", "POST"])
def christmas_animation_settings():
    import json
    import os
    import tempfile

    path = Path.home() / ".config/trimlight/presets.json"

    try:
        with path.open(encoding="utf-8-sig") as f:
            presets = json.load(f)

        christmas = presets.get("Christmas")

        if not isinstance(christmas, dict):
            return jsonify({"error": "Christmas preset missing"}), 404

        if request.method == "GET":
            return jsonify({
                "success": True,
                "mode": int(christmas.get("Mode", 0)),
                "speed": int(christmas.get("Speed", 127)),
                "brightness": int(christmas.get("Brightness", 255))
            })

        data = request.get_json(silent=True) or {}

        mode = data.get("mode")
        speed = data.get("speed")
        brightness = data.get("brightness")

        if type(mode) is not int or mode not in (0, 1, 5):
            return jsonify({"error": "Invalid animation mode"}), 400

        for value, name in (
            (speed, "speed"),
            (brightness, "brightness")
        ):
            if type(value) is not int or not 1 <= value <= 255:
                return jsonify({
                    "error": f"Invalid {name}"
                }), 400

        christmas["Mode"] = mode
        christmas["Speed"] = speed
        christmas["Brightness"] = brightness

        directory = path.parent

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".presets-",
            suffix=".tmp",
            delete=False
        ) as temp:
            json.dump(presets, temp, indent=2)
            temp.write("\n")
            temp_path = Path(temp.name)

        try:
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

        return jsonify({
            "success": True,
            "message": "Christmas animation settings saved"
        })

    except Exception:
        app.logger.exception("Christmas preset settings failed")
        return jsonify({
            "error": "Unable to process Christmas settings"
        }), 500




@app.route("/api/animation-presets", methods=["GET"])
def get_animation_preset_names():
    import json

    path = Path.home() / ".config/trimlight/presets.json"

    try:
        with path.open(encoding="utf-8") as f:
            presets = json.load(f)

        if not isinstance(presets, dict):
            raise ValueError("Preset file is not an object")

        return jsonify({
            "success": True,
            "presets": sorted(presets.keys())
        })

    except Exception:
        app.logger.exception("Unable to read preset names")
        return jsonify({
            "success": False,
            "error": "Unable to read preset names"
        }), 500


@app.route("/api/animations", methods=["GET"])
def get_animation_catalog():
    import json

    catalog_path = (
        Path.home()
        / "trimlight-web"
        / "data"
        / "animations.json"
    )

    try:
        with catalog_path.open(encoding="utf-8") as f:
            catalog = json.load(f)

        return jsonify({
            "success": True,
            "custom": catalog.get("custom", []),
            "builtin": catalog.get("builtin", [])
        })

    except Exception:
        app.logger.exception("Unable to load animation catalog")
        return jsonify({
            "success": False,
            "error": "Unable to load animation catalog"
        }), 500


@app.route("/api/action", methods=["POST"])
def action():
    from flask import request
    import subprocess
    import sys

    data = request.get_json(silent=True) or {}
    command = data.get("command")

    allowed_presets = {
        "Everyday", "Nebraska", "Christmas",
        "Halloween", "CandyCane", "ChristmasMagic"
    }

    if command == "preset":
        name = data.get("name")

        if name not in allowed_presets:
            return jsonify({"error": "Invalid preset"}), 400

        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "activate",
            name
        ]

    elif command == "saved_effect":
        effect_id = data.get("effectId")

        if type(effect_id) is not int or not 1 <= effect_id <= 60:
            return jsonify({"error": "Invalid effect ID"}), 400

        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "view-effect",
            str(effect_id)
        ]

    elif command == "timer":
        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "timer"
        ]

    else:
        return jsonify({"error": "Invalid command"}), 400

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            app.logger.error(
                "Trimlight command failed: %s",
                result.stderr
            )
            return jsonify({
                "error": "Trimlight command failed"
            }), 502

        _invalidate_zone_session()

        return jsonify({
            "success": True,
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Trimlight command timed out"
        }), 504






@app.route("/api/zone/start", methods=["POST"])
def start_zone_mode():
    import subprocess
    import sys
    from flask import request

    data = request.get_json(silent=True) or {}
    mode = data.get("mode")

    if mode not in ("preserve", "off"):
        return jsonify({"error": "Invalid starting mode"}), 400

    args = [
        sys.executable,
        str(Path.home() / "trimlight-cli.py"),
        "zone-start",
        mode
    ]

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            return jsonify({
                "error": result.stderr.strip()
                         or "Unable to start Zone Control Mode"
            }), 502

        _activate_zone_session("static")

        return jsonify({
            "success": True,
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Zone initialization timed out"
        }), 504



@app.route("/api/zone/on", methods=["POST"])
def api_zone_on():
    if _current_zone_session() == "animated":
        return jsonify(
            success=False,
            error="Static color commands are disabled during animated control."
        ), 409

    import subprocess
    import sys

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone number"), 400

    result = subprocess.run(
        [sys.executable, str(Path.home() / "trimlight-cli.py"),
         "zone-on", str(zone)],
        capture_output=True,
        text=True,
        timeout=45
    )

    if result.returncode != 0:
        return jsonify(
            success=False,
            error=result.stderr.strip() or result.stdout.strip()
        ), 500

    return jsonify(success=True, zone=zone)


@app.route("/api/zone/set", methods=["POST"])
def set_zone_color():
    if _current_zone_session() == "animated":
        return jsonify(
            success=False,
            error="Static color commands are disabled during animated control."
        ), 409

    import subprocess
    import sys
    from flask import request

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")
    color = data.get("color")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify({"error": "Invalid zone number"}), 400

    if not isinstance(color, str) or len(color) != 7:
        return jsonify({"error": "Invalid color format"}), 400

    if not color.startswith("#"):
        return jsonify({"error": "Color must start with #"}), 400

    try:
        color_value = int(color[1:], 16)
    except ValueError:
        return jsonify({"error": "Invalid RGB color"}), 400

    args = [
        sys.executable,
        str(Path.home() / "trimlight-cli.py"),
        "zone-set",
        str(zone),
        f"{color_value:06X}"
    ]

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            return jsonify({
                "error": result.stderr.strip()
                         or "Zone update failed"
            }), 502

        return jsonify({
            "success": True,
            "zone": zone,
            "color": f"#{color_value:06X}",
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Zone update timed out"
        }), 504





def _run_animated_zone_command(*arguments):
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            *arguments
        ],
        capture_output=True,
        text=True,
        timeout=45
    )

    if result.returncode:
        return jsonify({
            "success": False,
            "error": result.stderr.strip()
                     or result.stdout.strip()
                     or "Animated zone command failed"
        }), 502

    return jsonify({
        "success": True,
        "message": result.stdout.strip()
    })



def _friendly_animated_zone_error(response):
    """Convert known compatibility errors to readable messages."""
    if isinstance(response, tuple):
        flask_response, status = response[:2]
    else:
        flask_response = response
        status = response.status_code

    if status < 400:
        return response

    payload = flask_response.get_json(silent=True) or {}
    error = str(payload.get("error", ""))

    if "does not have 18 independent zone segments" in error:
        return jsonify(
            success=False,
            error=(
                "This animation does not support independent zone "
                "control. Select an effect with 18 zone-aligned "
                "segments, such as ChristmasSparkle, and try again."
            )
        ), 409

    return response


@app.route("/api/zone/animated/start", methods=["POST"])
def api_animated_zone_start():
    result = _run_animated_zone_command("animated-zone-start")
    result = _friendly_animated_zone_error(result)

    if isinstance(result, tuple):
        return result

    if result.status_code != 200:
        return result

    payload = result.get_json(silent=True) or {}

    if payload.get("success") is not True:
        return result

    _activate_zone_session("animated")
    return result


@app.route("/api/zone/animated/off", methods=["POST"])
def api_animated_zone_off():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-off", str(zone)
    )


@app.route("/api/zone/animated/on", methods=["POST"])
def api_animated_zone_on():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-on", str(zone)
    )


@app.route("/api/zone/animated/color", methods=["POST"])
def api_animated_zone_color():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")
    color = data.get("color")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    import re

    if not isinstance(color, str) or not re.fullmatch(
        r"#[0-9A-Fa-f]{6}", color
    ):
        return jsonify(success=False, error="Invalid RGB color"), 400

    return _run_animated_zone_command(
        "animated-zone-color", str(zone), color[1:]
    )


@app.route("/api/zone/animated/restore", methods=["POST"])
def api_animated_zone_restore():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-restore", str(zone)
    )


@app.route("/api/zone/state")
def get_zone_state():
    import json

    animated_path = (
        Path.home() /
        ".config/trimlight/animated-zone-state.json"
    )

    if _current_zone_session() == "animated" and animated_path.exists():
        try:
            with animated_path.open(encoding="utf-8-sig") as f:
                animated = json.load(f)

            if animated.get("active") is True:
                disabled = animated.get("disabledZones", [])

                if len(disabled) == 18:
                    return jsonify({
                        "active": True,
                        "controlType": "animated",
                        "effectName": animated.get("effectName"),
                        "disabledZones": disabled,
                        "colors": [
                            "#{:06X}".format(
                                (
                                    animated.get("colorOverrides")
                                    or [None] * 18
                                )[i]
                                if (
                                    animated.get("colorOverrides")
                                    or [None] * 18
                                )[i] is not None
                                else [
                                    p for p in
                                    animated["originalEffect"]["pixels"]
                                    if p.get("count", 0) > 0
                                ][i]["color"]
                            )
                            for i in range(18)
                        ]
                    })
        except Exception:
            app.logger.exception("Unable to read animated state")

    state_path = (
        Path.home() /
        ".config/trimlight/zone-control-state.json"
    )

    try:
        with state_path.open(encoding="utf-8") as f:
            state = json.load(f)

        colors = state.get("colors")

        if not isinstance(colors, list) or len(colors) != 18:
            return jsonify({
                "error": "Invalid zone configuration"
            }), 500

        if any(
            type(color) is not int or not 0 <= color <= 16777215
            for color in colors
        ):
            return jsonify({
                "error": "Invalid zone color values"
            }), 500

        return jsonify({
            "active": (
                state.get("active") is True
                and _current_zone_session() == "static"
            ),
            "controlType": "static",
            "mode": state.get("mode"),
            "speed": state.get("speed"),
            "brightness": state.get("brightness"),
            "colors": [
                f"#{color:06X}" for color in colors
            ]
        })

    except Exception:
        app.logger.exception("Unable to read zone state")
        return jsonify({
            "error": "Unable to read zone state"
        }), 500


@app.route("/api/zones")
def get_zones():
    import json

    try:
        zone_path = Path.home() / ".config/trimlight/zones.json"

        with zone_path.open(encoding="utf-8-sig") as f:
            zones = json.load(f)

        if len(zones) != 18:
            return jsonify({
                "error": "Expected exactly 18 zones"
            }), 500

        return jsonify({"zones": zones})

    except Exception:
        app.logger.exception("Unable to retrieve zones")
        return jsonify({
            "error": "Unable to retrieve zones"
        }), 500


@app.route("/api/schedules")
def schedules():
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "trimlight_cli",
            str(Path.home() / "trimlight-cli.py")
        )
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        devices = cli.api_get("oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            return jsonify({"error": "Controller not found"}), 502

        device_id = devices[0]["deviceId"]
        result = cli.api_post("device/get", device_id, {})

        if result.get("code") != 0:
            return jsonify({"error": "Schedule retrieval failed"}), 502

        payload = result.get("payload") or {}
        effects = payload.get("effects") or []

        names = {
            e["id"]: e.get("name", "Unknown")
            for e in effects if "id" in e
        }

        daily = []
        for item in payload.get("daily") or []:
            effect_id = item.get("effectId")
            daily.append({
                "id": item.get("id"),
                "enabled": item.get("enable"),
                "effect": names.get(effect_id, f"Effect {effect_id}"),
                "effectId": effect_id,
                "start": item.get("startTime"),
                "end": item.get("endTime"),
                "repetition": item.get("repetition")
            })

        effect_options = [
            {
                "id": effect.get("id"),
                "name": effect.get("name", f"Effect {effect.get('id')}")
            }
            for effect in effects
            if effect.get("id") is not None
        ]

        current_datetime = payload.get("currentDatetime") or {}

        return jsonify({
            "schedules": daily,
            "effects": effect_options,
            "currentDate": {
                "month": current_datetime.get("month"),
                "day": current_datetime.get("day")
            },
            "controllerDateTime": current_datetime
        })

    except Exception:
        app.logger.exception("Schedule retrieval failed")
        return jsonify({"error": "Unable to retrieve schedules"}), 502



@app.route("/api/schedules/save", methods=["POST"])
def save_schedule():
    import importlib.util

    def valid_time(value):
        return (
            isinstance(value, dict)
            and type(value.get("hours")) is int
            and type(value.get("minutes")) is int
            and 0 <= value["hours"] <= 23
            and 0 <= value["minutes"] <= 59
        )

    def schedule_fields(item):
        return {
            "id": item.get("id"),
            "enable": item.get("enable"),
            "effectId": item.get("effectId"),
            "repetition": item.get("repetition"),
            "startTime": item.get("startTime"),
            "endTime": item.get("endTime")
        }

    try:
        # Only accept JSON requests from this local dashboard.
        if request.mimetype != "application/json":
            return jsonify({"error": "JSON required"}), 415

        origin = request.headers.get("Origin")
        expected_origin = "http://127.0.0.1:5001"

        if origin != expected_origin:
            return jsonify({
                "error": "Request origin not authorized"
            }), 403

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({"error": "Invalid JSON request"}), 400

        proposed = data.get("proposed")
        original = data.get("original")

        if not isinstance(proposed, dict) or not isinstance(original, dict):
            return jsonify({"error": "Missing schedule information"}), 400

        schedule_id = proposed.get("id")

        if type(schedule_id) is not int or schedule_id not in (0, 1):
            return jsonify({"error": "Invalid schedule ID"}), 400

        if original.get("id") != schedule_id:
            return jsonify({"error": "Schedule ID mismatch"}), 400

        if type(proposed.get("enable")) is not bool:
            return jsonify({"error": "Invalid enabled status"}), 400

        if type(proposed.get("effectId")) is not int:
            return jsonify({"error": "Invalid effect ID"}), 400

        if (
            type(proposed.get("repetition")) is not int
            or proposed["repetition"] not in (0, 1, 2, 3)
        ):
            return jsonify({"error": "Invalid repetition"}), 400

        if not valid_time(proposed.get("startTime")):
            return jsonify({"error": "Invalid start time"}), 400

        if not valid_time(proposed.get("endTime")):
            return jsonify({"error": "Invalid end time"}), 400

        spec = importlib.util.spec_from_file_location(
            "trimlight_cli",
            str(Path.home() / "trimlight-cli.py")
        )
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        devices = cli.api_get("oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            return jsonify({"error": "Controller not found"}), 502

        device_id = devices[0]["deviceId"]

        before = cli.api_post("device/get", device_id, {}).get("payload") or {}

        matching = [
            item for item in before.get("daily") or []
            if item.get("id") == schedule_id
        ]

        if len(matching) != 1:
            return jsonify({"error": "Schedule not found"}), 409

        current = schedule_fields(matching[0])

        if current != schedule_fields(original):
            return jsonify({
                "error": "Schedule changed on controller. Refresh before saving."
            }), 409

        available_effects = {
            effect.get("id")
            for effect in before.get("effects") or []
            if type(effect.get("id")) is int
        }

        if proposed["effectId"] not in available_effects:
            return jsonify({"error": "Effect is not stored on controller"}), 400

        controller_time = before.get("currentDatetime") or {}
        month = controller_time.get("month")
        day = controller_time.get("day")

        if (
            type(month) is not int
            or type(day) is not int
            or not 1 <= month <= 12
            or not 1 <= day <= 31
        ):
            return jsonify({"error": "Controller date unavailable"}), 409

        # Compare controller date against the phone's submitted date.
        client_date = data.get("clientDate")

        if not isinstance(client_date, dict):
            return jsonify({"error": "Phone date is required"}), 400

        if (
            type(client_date.get("year")) is not int
            or type(client_date.get("month")) is not int
            or type(client_date.get("day")) is not int
        ):
            return jsonify({"error": "Invalid phone date"}), 400

        controller_year = controller_time.get("year")

        if type(controller_year) is not int:
            return jsonify({"error": "Controller year unavailable"}), 409

        if controller_year < 100:
            controller_year += 2000

        if (
            controller_year != client_date["year"]
            or month != client_date["month"]
            or day != client_date["day"]
        ):
            return jsonify({
                "error": "Controller date does not match phone date. "
                         "Check controller clock before saving."
            }), 409

        save_payload = {
            **schedule_fields(proposed),
            "currentDate": {"month": month, "day": day}
        }

        cli.api_post("device/daily/save", device_id, save_payload)

        after = cli.api_post("device/get", device_id, {}).get("payload") or {}

        verified = [
            item for item in after.get("daily") or []
            if item.get("id") == schedule_id
        ]

        if len(verified) != 1 or (
            schedule_fields(verified[0]) != schedule_fields(proposed)
        ):
            return jsonify({
                "error": "Save sent, but controller verification did not match."
            }), 502

        return jsonify({
            "success": True,
            "verified": True,
            "message": "Schedule saved and verified on controller."
        })

    except Exception:
        app.logger.exception("Schedule save failed")
        return jsonify({
            "error": "Schedule operation failed. Check controller before retrying."
        }), 502


@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "application": "Trimlight Control",
        "flask_version": version("flask")
    })





# === ANIMATION PREVIEW SESSION SUPPORT ===

def _animation_preview_session_path():
    return (
        Path.home()
        / ".config/trimlight/animation-preview-session.json"
    )


def _read_animation_preview_session():
    import json

    path = _animation_preview_session_path()

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as f:
        session = json.load(f)

    if not isinstance(session, dict):
        raise RuntimeError("Invalid animation preview session.")

    if session.get("version") != 1:
        raise RuntimeError("Unsupported preview session version.")

    if session.get("originalMode") not in (0, 1, 2):
        raise RuntimeError("Invalid original controller mode.")

    if session["originalMode"] == 1:
        effect = session.get("originalEffect")
        required = (
            "category", "mode", "speed",
            "brightness", "pixels"
        )

        if not isinstance(effect, dict):
            raise RuntimeError("Missing original effect.")

        if any(key not in effect for key in required):
            raise RuntimeError("Incomplete original effect.")

    return session


def _save_animation_preview_session(session):
    import json
    import os
    import tempfile

    path = _animation_preview_session_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".animation-preview-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary = Path(f.name)
            os.chmod(temporary, 0o600)
            json.dump(session, f, indent=2)
            f.write("\n")

        os.replace(temporary, path)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _clear_animation_preview_session():
    _animation_preview_session_path().unlink(
        missing_ok=True
    )

# === END ANIMATION PREVIEW SESSION SUPPORT ===



# === ANIMATION PREVIEW STATUS API ===

@app.route("/api/animation-preview/status", methods=["GET"])
def animation_preview_status():
    try:
        session = _read_animation_preview_session()

        if session is None:
            return jsonify({
                "active": False,
                "restoreAvailable": False,
                "originalMode": None
            })

        mode = session["originalMode"]

        return jsonify({
            "active": True,
            "restoreAvailable": True,
            "originalMode": {
                0: "Off",
                1: "Manual",
                2: "Timer"
            }[mode]
        })

    except Exception:
        app.logger.exception(
            "Unable to read animation preview session"
        )
        return jsonify({
            "error": "Unable to read preview session"
        }), 500

# === END ANIMATION PREVIEW STATUS API ===



# === ANIMATION PREVIEW VALIDATION ===

def _validate_animation_preview(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid preview request.")

    category = data.get("category")
    mode = data.get("mode")
    speed = data.get("speed")
    brightness = data.get("brightness")

    if type(category) is not int or category not in (0, 1):
        raise ValueError("Invalid animation category.")

    maximum_mode = 179 if category == 0 else 16

    if (
        type(mode) is not int
        or not 0 <= mode <= maximum_mode
    ):
        raise ValueError("Invalid animation mode.")

    for name, value in (
        ("speed", speed),
        ("brightness", brightness)
    ):
        if type(value) is not int or not 0 <= value <= 255:
            raise ValueError("Invalid " + name + ".")

    result = {
        "category": category,
        "mode": mode,
        "speed": speed,
        "brightness": brightness
    }

    if category == 0:
        pixel_len = data.get("pixelLen", 10)
        reverse = data.get("reverse", False)

        if (
            type(pixel_len) is not int
            or not 1 <= pixel_len <= 90
        ):
            raise ValueError("Invalid built-in pixel length.")

        if type(reverse) is not bool:
            raise ValueError("Invalid reverse setting.")

        result["pixelLen"] = pixel_len
        result["reverse"] = reverse

    else:
        pixels = data.get("pixels")

        if (
            not isinstance(pixels, list)
            or not 1 <= len(pixels) <= 30
        ):
            raise ValueError("Invalid custom pixel configuration.")

        validated = []

        for index, pixel in enumerate(pixels):
            if not isinstance(pixel, dict):
                raise ValueError("Invalid pixel segment.")

            if pixel.get("index") != index:
                raise ValueError("Pixel indices must be sequential.")

            count = pixel.get("count")
            color = pixel.get("color")
            disabled = pixel.get("disable")

            if type(count) is not int or not 0 <= count <= 60:
                raise ValueError("Invalid pixel count.")

            if (
                type(color) is not int
                or not 0 <= color <= 16777215
            ):
                raise ValueError("Invalid pixel color.")

            if type(disabled) is not bool:
                raise ValueError("Invalid pixel disable flag.")

            validated.append({
                "index": index,
                "count": count,
                "color": color,
                "disable": disabled
            })

        result["pixels"] = validated

    return result

# === END ANIMATION PREVIEW VALIDATION ===



# === LIVE ANIMATION PREVIEW API ===

_animation_preview_lock = __import__("threading").Lock()


def _animation_preview_cli():
    import importlib.util

    path = Path.home() / "trimlight-cli.py"
    spec = importlib.util.spec_from_file_location(
        "trimlight_preview_cli", str(path)
    )
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    return cli


def _animation_preview_controller(cli):
    devices = (
        cli.api_get("oauth/resources/devices").get("data") or []
    )

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    result = cli.api_post("device/get", device_id, {})
    payload = result.get("payload") or {}

    mode = payload.get("switchState")

    if type(mode) is not int or mode not in (0, 1, 2):
        raise RuntimeError("Unknown controller operating mode.")

    return device_id, payload


def _animation_preview_capture(payload):
    import copy

    mode = payload["switchState"]
    session = {
        "version": 1,
        "originalMode": mode,
        "originalEffect": None,
        "lastPreview": None
    }

    if mode == 1:
        effect = payload.get("currentEffect")

        if not isinstance(effect, dict):
            raise RuntimeError(
                "Cannot capture the current Manual effect."
            )

        category = effect.get("category")
        required = [
            "category", "mode", "speed", "brightness"
        ]

        if category == 0:
            required += ["pixelLen", "reverse"]
        elif category == 1:
            required += ["pixels"]
        else:
            raise RuntimeError("Unknown current effect category.")

        if any(key not in effect for key in required):
            raise RuntimeError(
                "Current effect is incomplete; preview refused."
            )

        captured = {
            key: copy.deepcopy(effect[key])
            for key in required
        }

        # Validate the captured effect before saving it.
        session["originalEffect"] = (
            _validate_animation_preview(captured)
        )

    return session


@app.route("/api/animation-preview/start", methods=["POST"])
def animation_preview_start():
    import copy

    data = request.get_json(silent=True)

    try:
        effect = _validate_animation_preview(data)
    except ValueError as exc:
        return jsonify(
            success=False,
            error=str(exc)
        ), 400

    if not _animation_preview_lock.acquire(blocking=False):
        return jsonify(
            success=False,
            error="Another animation preview is in progress."
        ), 409

    try:
        cli = _animation_preview_cli()
        device_id, payload = _animation_preview_controller(cli)

        session = _read_animation_preview_session()

        if session is None:
            session = _animation_preview_capture(payload)
            _save_animation_preview_session(session)

        else:
            if not _animation_preview_matches_controller(
                session, payload
            ):
                return jsonify(
                    success=False,
                    error=(
                        "Controller effect changed outside the "
                        "preview session. Preview refused."
                    )
                ), 409

        if payload["switchState"] != 1:
            cli.api_post(
                "device/update",
                device_id,
                {"switchState": 1}
            )

        cli.api_post(
            "device/effect/preview",
            device_id,
            effect
        )

        session["lastPreview"] = copy.deepcopy(effect)
        _save_animation_preview_session(session)

        _invalidate_zone_session()

        return jsonify(
            success=True,
            message="Animation preview activated.",
            mode="Manual",
            restoreAvailable=True
        )

    except Exception:
        app.logger.exception("Animation preview failed")
        return jsonify(
            success=False,
            error=(
                "Animation preview failed. "
                "Check controller status before retrying."
            )
        ), 502

    finally:
        _animation_preview_lock.release()

# === END LIVE ANIMATION PREVIEW API ===



# === ANIMATION PREVIEW RESTORE API ===

@app.route("/api/animation-preview/restore", methods=["POST"])
def animation_preview_restore():

    if not _animation_preview_lock.acquire(blocking=False):
        return jsonify(
            success=False,
            error="Another preview operation is in progress."
        ), 409

    try:
        session = _read_animation_preview_session()

        if session is None:
            return jsonify(
                success=False,
                error="No previous animation preview to restore."
            ), 409

        cli = _animation_preview_cli()
        device_id, payload = _animation_preview_controller(cli)

        original_mode = session["originalMode"]

        if not _animation_preview_matches_controller(
            session, payload
        ):
            return jsonify(
                success=False,
                error=(
                    "Controller effect no longer matches the "
                    "preview session. Automatic restore refused."
                )
            ), 409

        if original_mode == 1:
            effect = session["originalEffect"]

            if not isinstance(effect, dict):
                raise RuntimeError(
                    "Original Manual effect is missing."
                )

            effect = _validate_animation_preview(effect)

            if payload["switchState"] != 1:
                cli.api_post(
                    "device/update",
                    device_id,
                    {"switchState": 1}
                )

            cli.api_post(
                "device/effect/preview",
                device_id,
                effect
            )

            message = "Previous Manual effect restored."

        elif original_mode == 2:
            cli.api_post(
                "device/update",
                device_id,
                {"switchState": 2}
            )

            message = "Controller returned to Timer mode."

        elif original_mode == 0:
            cli.api_post(
                "device/update",
                device_id,
                {"switchState": 0}
            )

            message = "Controller returned to Off mode."

        else:
            raise RuntimeError("Invalid original controller mode.")

        _clear_animation_preview_session()
        _invalidate_zone_session()

        return jsonify(
            success=True,
            message=message,
            restoreAvailable=False
        )

    except Exception:
        app.logger.exception(
            "Animation preview restoration failed"
        )
        return jsonify(
            success=False,
            error=(
                "Unable to restore previous controller state. "
                "Preview session has been preserved."
            )
        ), 502

    finally:
        _animation_preview_lock.release()

# === END ANIMATION PREVIEW RESTORE API ===



# === ANIMATION PREVIEW EFFECT VERIFICATION ===

def _animation_effect_fingerprint(effect):
    import hashlib
    import json

    if not isinstance(effect, dict):
        raise ValueError("Invalid controller effect.")

    category = effect.get("category")

    if category == 0:
        fields = (
            "category", "mode", "speed",
            "brightness", "pixelLen", "reverse"
        )
    elif category == 1:
        fields = (
            "category", "mode", "speed",
            "brightness", "pixels"
        )
    else:
        raise ValueError("Unknown effect category.")

    normalized = {
        key: effect.get(key)
        for key in fields
    }

    if any(value is None for value in normalized.values()):
        raise ValueError("Incomplete controller effect.")

    encoded = json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def _animation_preview_matches_controller(session, payload):
    if not isinstance(session, dict):
        return False

    expected = session.get("lastPreview")

    if not isinstance(expected, dict):
        return False

    if payload.get("switchState") != 1:
        return False

    actual = payload.get("currentEffect")

    if not isinstance(actual, dict):
        return False

    fields = ("category", "mode", "speed", "brightness")

    if any(expected.get(k) != actual.get(k) for k in fields):
        return False

    if expected.get("category") == 0:
        return (
            expected.get("pixelLen") == actual.get("pixelLen")
            and expected.get("reverse") == actual.get("reverse")
        )

    if expected.get("category") != 1:
        return False

    expected_pixels = expected.get("pixels")
    actual_pixels = actual.get("pixels")

    if not isinstance(expected_pixels, list):
        return False

    if not isinstance(actual_pixels, list):
        return False

    if len(actual_pixels) < len(expected_pixels):
        return False

    if actual_pixels[:len(expected_pixels)] != expected_pixels:
        return False

    extra = actual_pixels[len(expected_pixels):]

    return all(
        isinstance(pixel, dict)
        and pixel.get("count") == 0
        for pixel in extra
    )


# === END ANIMATION PREVIEW EFFECT VERIFICATION ===




# trimlight-preset-details-v1
@app.route("/api/animation-preview/preset")
def animation_preview_preset_details():
    import json

    name = request.args.get("name", "")
    path = Path.home() / ".config/trimlight/presets.json"

    try:
        presets = json.loads(path.read_text())
        preset = presets.get(name)

        if not isinstance(preset, dict):
            return jsonify(success=False, error="Preset not found"), 404

        colors = preset.get("Colors")

        if not colors:
            zones = preset.get("Zones", {})
            colors = list(dict.fromkeys(zones.values()))

        count = preset.get("BulbsPerColor", 1)

        if (
            not isinstance(colors, list)
            or not colors
            or type(count) is not int
            or count < 1
        ):
            raise ValueError("Invalid preset configuration")

        return jsonify(
            success=True,
            colors=colors,
            bulbsPerColor=count
        )

    except (OSError, ValueError, TypeError, AttributeError):
        return jsonify(
            success=False,
            error="Unable to read preset configuration"
        ), 500

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5001,
        debug=False,
        use_reloader=False
    )
