// An offline page can only use its own API, even if an old tab survives a restart.
const ingressBase = document.querySelector('meta[name="ingress-base"]')?.content || '';
if (ingressBase && (location.protocol !== 'https:' || location.pathname !== ingressBase+'/' ||
    !/^\/api\/hassio_ingress\/[a-zA-Z0-9_-]{16,256}$/.test(ingressBase))) throw Error('Invalid Ingress path');
const isSimulation = document.currentScript.getAttribute("src") === ingressBase + "/offline/assets/dashboard.js";
const apiBase = document.body.dataset.apiBase;
const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
if (isSimulation) {
    if (document.body.dataset.mode !== "offline" || !csrf || apiBase !== ingressBase + "/offline/api/") {
        throw new Error("Invalid simulator configuration");
    }
} else if (document.currentScript.getAttribute("src") !== "/static/dashboard.js" ||
           document.body.dataset.mode !== "live" || csrf || apiBase !== "/api/") {
    throw new Error("Invalid dashboard configuration");
}

let writeQueue = Promise.resolve();
let queuedWrites = 0;

async function dashboardRequest(path, options = {}) {
    if (!/^[a-z-]+(?:\/[a-z-]+)*(?:\?[^#]*)?$/.test(path)) {
        throw new Error("Invalid dashboard endpoint");
    }
    const url = apiBase + path;
    if (!isSimulation) return fetch(url, options);
    const settings = {...options, mode: "same-origin", redirect: "error"};
    if (!options.method || options.method === "GET") return fetch(url, settings);
    if (options.method !== "POST") throw new Error("Unsupported simulator request");
    settings.headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf};
    settings.body = options.body ?? "{}";

    const pending = document.getElementById("sim-pending");
    const error = document.getElementById("sim-error");
    const showQueue = () => {
        pending.textContent = queuedWrites ? queuedWrites + " pending" : "";
    };
    if (!queuedWrites) error.textContent = "";
    queuedWrites++;
    showQueue();
    const task = writeQueue.then(async () => {
        try {
            const response = await fetch(url, settings);
            if (!response.ok) {
                const result = await response.json().catch(() => null);
                const reason = typeof result?.error === "string" ? result.error :
                    "Simulator rejected request (" + response.status + ")";
                throw new Error(reason);
            }
            return response;
        } catch (failure) {
            error.textContent = failure.message;
            throw failure;
        } finally {
            queuedWrites--;
            showQueue();
        }
    });
    // The caller sees failures. Later queued operations can still run.
    writeQueue = task.catch(() => {});
    return task;
}


async function refreshController() {
    const status = document.getElementById("controller-status");
    try {
        const response = await dashboardRequest("controller", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Controller API unavailable");
        }

        const data = await response.json();

        status.textContent = data.online
            ? (isSimulation ? "● Simulator ready" : "● Controller Online")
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


async function sendAction(command, name, selection) {
    const message = document.getElementById("preset-message");

    const description = command === "timer"
        ? "Return to automatic Timer mode?"
        : "Activate " + name + "? This switches to Manual mode.";

    if (!confirm(description)) return;

    message.textContent = "Sending command...";

    try {
        const response = await dashboardRequest("action", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({command, name, ...selection})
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

function sendSavedEffect(effectId, selection) {
    const message = document.getElementById("preset-message");

    if (message) {
        message.textContent = "Activating saved effect...";
    }

    dashboardRequest("action", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            command: "saved_effect",
            effectId: effectId,
            ...selection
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
        ? (isSimulation ? "Show all zones" : "Show All 18 Zones")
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
            "Enter static Zone Control Mode and turn off all zones?";
    }

    try {
        const currentStateResponse = await dashboardRequest(
            "zone/state",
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
            ? "zone/animated/start"
            : "zone/start";

        const response = await dashboardRequest(url, {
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

    if (!isSimulation && zoneUpdateBusy) return;

    zoneUpdateBusy = true;
    button.disabled = true;

    if (message) {
        message.textContent =
            "Updating Zone " + zoneNumber + "...";
    }

    try {
        const stateResponse = await dashboardRequest("zone/state", {
            cache: "no-store"
        });
        const state = await stateResponse.json();

        if (!stateResponse.ok) {
            throw new Error(state.error || "Unable to read zone mode");
        }



        const response = await dashboardRequest(
            state.controlType === "animated"
                ? (color === "#000000"
                    ? "zone/animated/off"
                    : "zone/animated/color")
                : "zone/set", {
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

    if (!isSimulation && zoneUpdateBusy) return;

    zoneUpdateBusy = true;
    button.disabled = true;

    if (message) {
        message.textContent = "Restoring Zone " + zoneNumber + "...";
    }

    try {
        const stateResponse = await dashboardRequest("zone/state", {
            cache: "no-store"
        });
        const state = await stateResponse.json();

        if (!stateResponse.ok) {
            throw new Error(state.error || "Unable to read zone mode");
        }

        const response = await dashboardRequest(
            state.controlType === "animated"
                ? "zone/animated/on"
                : "zone/on", {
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
            dashboardRequest("zones", {cache: "no-store"}),
            dashboardRequest("zone/state", {cache: "no-store"})
        ]);

        const data = await zonesResponse.json();
        const state = await stateResponse.json();

        if (!zonesResponse.ok || !stateResponse.ok) {
            throw new Error(
                state.error || data.error || "Unable to load zones"
            );
        }

        if (!Array.isArray(data.zones) || (!isSimulation && data.zones.length !== 18) || !data.zones.length) {
            throw new Error(isSimulation ? "Check the local wiring layout." : "Expected 18 zones");
        }

        const animated = state.controlType === "animated";

        if (!Array.isArray(state.colors) || state.colors.length !== data.zones.length) {
            throw new Error("Invalid zone colors");
        }

        const disabledZones = animated
            ? state.disabledZones
            : state.colors.map(color => color.toUpperCase() === "#000000");

        if (!Array.isArray(disabledZones) || disabledZones.length !== data.zones.length) {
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
                    if (!isSimulation && zoneUpdateBusy) return;

                    zoneUpdateBusy = true;
                    restoreButton.disabled = true;

                    try {
                        const response = await dashboardRequest(
                            "zone/animated/restore", {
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
        const response = await dashboardRequest(
            "preset/christmas",
            {cache: "no-store"}
        );

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "Unable to load preset");
        }

        if (isSimulation) panel.dataset.revision = data.revision;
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

    if (window.centerEditor?.unsaved) {
        message.textContent = "Save your Studio draft before changing Christmas settings.";
        return;
    }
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
        const response = await dashboardRequest(
            "preset/christmas",
            {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    revision: isSimulation ?
                        document.getElementById("christmas-animation-editor").dataset.revision : undefined,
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

        if (isSimulation) {
            document.getElementById("christmas-animation-editor").dataset.revision = data.revision;
            if (window.ccLibrary && !window.centerEditor?.unsaved) {
                await window.ccLibrary.load(window.ccLibrary.name);
                await Promise.all([refreshSchedules(), loadAnimationLibrary()]);
            }
        }
        message.textContent =
            "Saved. Activate Christmas when ready.";

    } catch (error) {
        message.textContent = "Error: " + error.message;
    }
}

function selectPreset(button) {
    const {preset, revision, identity} = button.dataset;
    sendAction("preset", preset, isSimulation ? {revision, identity} : undefined);
}

function returnToTimer() {
    sendAction("timer");
}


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
        const response = await dashboardRequest("schedules", {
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
                    sendSavedEffect(effect.id, isSimulation ?
                        {revision: data.revision, identity: effect.identity} : undefined);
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
                openScheduleEditor(schedule, data.effects || [], data.revision);
            });

            card.append(header, effect, time, repeat, editButton);
            if (isSimulation && schedule.repetition && document.getElementById('cc')) {
                const item=data.effects.find(e=>e.id===schedule.effectId);
                if(!item || !/^[a-f0-9]{32}$/.test(item.identity)){container.appendChild(card);continue;}
                const time=t=>[t.hours,t.minutes].map(v=>String(v).padStart(2,'0')).join(':');
                const draft={version:1,name:item.name,identity:item.identity,start:time(schedule.start),
                    end:time(schedule.end),repetition:schedule.repetition};
                const link=document.createElement('a');
                link.textContent='Export disabled draft for Control Center';
                link.download='schedule.json';
                link.href='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(draft));
                card.append(link);
            }
            container.appendChild(card);
        }

    } catch (error) {
        container.textContent =
            "Unable to retrieve schedules: " + error.message;
    }
}

refreshSchedules();
setInterval(refreshSchedules, 60000);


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

function openScheduleEditor(schedule, effects, revision) {
    invalidateScheduleReview();
    editingSchedule = structuredClone(schedule);
    if (isSimulation) editingSchedule.revision = revision;

    document.getElementById("editor-title").textContent =
        "Edit Schedule " + (schedule.id + 1);

    const effectSelect = document.getElementById("edit-effect");
    effectSelect.replaceChildren();

    for (const effect of effects) {
        const option = document.createElement("option");
        option.value = effect.id;
        if (isSimulation) option.dataset.identity = effect.identity;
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
    if (isSimulation) {
        reviewedSchedule.revision = editingSchedule.revision;
        reviewedSchedule.identity = effectSelect.selectedOptions[0].dataset.identity;
    }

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

    const approved = confirm(isSimulation ? "Save this simulated schedule?" :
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
        const response = await dashboardRequest("schedules/save", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                revision: reviewed.revision,
                identity: reviewed.identity,
                original: reviewed.original,
                proposed: reviewed.proposed,
                clientDate: isSimulation ? undefined : clientDate
            })
        });

        const result = await response.json();

        if (!response.ok || !result.success || !result.verified) {
            throw new Error(result.error || "Save verification failed.");
        }

        closeScheduleEditor();
        await refreshSchedules();

        alert(isSimulation ? "Simulated schedule saved." : "Schedule saved and verified on your controller.");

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
            dashboardRequest("animations"),
            dashboardRequest("animation-presets")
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
        const response = await dashboardRequest("animation-preview/status", {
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
                ? (isSimulation ? "Original playback available to restore." : "Preview session active. Restore is available.")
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

    const response = await dashboardRequest(
        "animation-preview/preset?name=" + encodeURIComponent(name)
    );

    const details = await response.json();

    if (!response.ok || !details.success) {
        throw new Error(details.error || "Unable to load preset.");
    }

    if (isSimulation) {
        return {name, revision: details.revision, mode, speed, brightness};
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

        const response = await dashboardRequest("animation-preview/start", {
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

        const response = await dashboardRequest("animation-preview/restore", {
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



for (const button of document.querySelectorAll("[data-preset]")) {
    button.addEventListener("click", () => selectPreset(button));
}
for (const input of document.querySelectorAll("[data-output]")) {
    input.addEventListener("input", () => {
        document.getElementById(input.dataset.output).textContent = input.value;
    });
}
const dashboardActions = {
    openChristmasAnimationEditor: ["click", openChristmasAnimationEditor],
    saveChristmasAnimation: ["click", saveChristmasAnimation],
    closeChristmasAnimationEditor: ["click", closeChristmasAnimationEditor],
    toggleAllPresets: ["click", toggleAllPresets],
    returnToTimer: ["click", returnToTimer],
    animationLibraryCategoryChanged: ["change", animationLibraryCategoryChanged],
    animationLibraryFamilyChanged: ["change", animationLibraryFamilyChanged],
    animationLibraryChanged: ["input", animationLibraryChanged],
    previewSelectedAnimation: ["click", previewSelectedAnimation],
    restorePreviousAnimation: ["click", restorePreviousAnimation],
    toggleZones: ["click", toggleZones],
    initializeZoneMode: ["click", initializeZoneMode],
    reviewScheduleChanges: ["click", reviewScheduleChanges],
    closeScheduleEditor: ["click", closeScheduleEditor],
};
for (const control of document.querySelectorAll("[data-action]")) {
    const [event, handler] = dashboardActions[control.dataset.action];
    control.addEventListener(control.tagName === "SELECT" ? "change" : event, handler);
}
