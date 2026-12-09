// frontend/replay.js

let replay = null;
let currentTime = 0;
let playing = false;
let animationId = null;
let lastFrameTime = null;
let replayLoadId = 0;

const CAB_COLORS = {
    idle: "#808080",
    to_pickup: "#2563eb",
    occupied: "#16a34a",
    to_charger: "#d97706",
    charging: "#9333ea",
    waiting_charge: "#a855f7",
    repositioning: "#0891b2",
    depleted: "#dc2626",
    unknown: "#000000"
};

const PASSENGER_COLORS = {
    waiting: "#eab308",
    assigned: "#f97316",
    waiting_or_assigned: "#eab308",
    riding: "#16a34a"
};



/* History */

async function refreshReplayHistory(showRaw = false) {
    const container = document.getElementById("replayHistory");
    container.textContent = "";

    try {
        const res = await fetch("/api/history");

        if (!res.ok) {
            throw new Error("Failed to load history");
        }

        const history = await res.json();

        if (showRaw) {
            document.getElementById("historyOut").textContent =
                JSON.stringify(history, null, 2);
        }

        if (history.length === 0) {
            container.textContent = "No history";
            return;
        }

        // create button for each historical run
        for (const run of history) {
            const button = document.createElement("button");

            button.textContent = run.name;
            button.dataset.name = run.name;
            button.addEventListener("click", selectReplay);

            // failed or incomplete simulation cannot be replayed
            if (run.status !== "done") {
                button.disabled = true;
                button.textContent += " (" + run.status + ")";
            } else if (!run.summary || !Number.isFinite(run.summary.served)) {
                button.disabled = true;
                button.textContent += " (no replay data)";
            }

            container.appendChild(button);
            container.appendChild(document.createElement("br"));
        }

    } catch (error) {
        container.textContent = error.message;
    }
}


function selectReplay(event) {
    const name = event.currentTarget.dataset.name;
    loadReplay(name);
}


async function loadReplay(name) {
    pauseReplay();

    // prevent older requests from replacing the selected run
    replayLoadId += 1;
    const loadId = replayLoadId;

    replay = null;
    currentTime = 0;

    clearReplayDisplay();

    document.getElementById("name").value = name;
    document.getElementById("replayName").textContent = name;
    document.getElementById("replayMessage").textContent = "Loading replay...";

    try {
        const res = await fetch("/api/runs/" + encodeURIComponent(name));

        if (!res.ok) {
            throw new Error("Failed to load run");
        }

        const data = await res.json();

        if (loadId !== replayLoadId) {
            return;
        }

        if (data.status !== "done") {
            throw new Error(data.error || "Run is not completed");
        }

        if (!data.request || !Array.isArray(data.timeline)) {
            throw new Error("Replay data is missing");
        }

        if (!data.summary || !Number.isFinite(data.summary.served)) {
            throw new Error("This run has no real simulation data");
        }

        // prepare replay from historical request and timeline
        replay = prepareReplay(data);

        document.getElementById("replaySlider").max =
            Math.ceil(replay.endTime);

        document.getElementById("replayTime").max =
            replay.endTime;

        if (replay.fullState) {
            document.getElementById("replayMessage").textContent =
                "Full state replay";
        } else {
            document.getElementById("replayMessage").textContent =
                "Legacy replay: some assignment, idle and charging states are inferred or unavailable.";
        }

        drawLegend();
        seekReplay(0);

        document.getElementById("replaySection").scrollIntoView();

    } catch (error) {
        if (loadId === replayLoadId) {
            replay = null;
            document.getElementById("replayMessage").textContent =
                error.message;
        }
    }
}


function clearReplayDisplay() {
    const canvas = document.getElementById("replayCanvas");
    const ctx = canvas.getContext("2d");

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    document.getElementById("replaySlider").max = 0;
    document.getElementById("replaySlider").value = 0;
    document.getElementById("replayTime").value = 0;
    document.getElementById("replayClock").textContent = "0 / 0 sec";
    document.getElementById("replayCabStates").textContent = "";
    document.getElementById("replayPassengerStates").textContent = "";
}



/* Replay data */

function prepareReplay(data) {
    const result = {
        city: data.request.city,
        fleet: data.request.fleet,
        endTime: Number(data.request.params.end_time_s),
        summary: data.summary,
        nodes: new Map(),
        cabs: new Map(),
        passengers: new Map(),
        fullState: false
    };

    // sort historical events by time
    const timeline = data.timeline.slice();
    timeline.sort(compareEventTime);

    prepareNodes(result);
    prepareCabs(result);
    prepareEvents(result, timeline);

    // verify that the new cab state records are available
    result.fullState = true;

    for (const cab of result.cabs.values()) {
        if (cab.states.length === 0) {
            result.fullState = false;
            break;
        }
    }

    return result;
}


function compareEventTime(a, b) {
    return a.t - b.t;
}


function compareNodeId(a, b) {
    return a.id - b.id;
}


function prepareNodes(result) {
    for (const node of result.city.nodes) {
        result.nodes.set(node.id, node);
    }
}


function prepareCabs(result) {
    const nodes = [];

    // reproduce initial cab positions from make_cabs()
    for (const node of result.city.nodes) {
        if (node.type !== "none") {
            nodes.push(node);
        }
    }

    nodes.sort(compareNodeId);

    if (nodes.length === 0) {
        throw new Error("No open nodes in historical city");
    }

    for (let i = 0; i < result.fleet.size; i++) {
        const node = nodes[i % nodes.length];

        result.cabs.set(i, {
            id: i,
            initialX: node.x,
            initialY: node.y,
            initialBattery: result.fleet.initial_frac,
            lastBattery: result.fleet.initial_frac,
            moves: [],
            events: [],
            states: []
        });
    }
}


function getPassengerRecord(result, id) {
    if (!result.passengers.has(id)) {
        result.passengers.set(id, {
            id: id,
            request: null,
            events: [],
            states: []
        });
    }

    return result.passengers.get(id);
}


function prepareEvents(result, timeline) {
    const riders = new Map();

    for (const event of timeline) {

        // new cab state event
        if (event.type === "cab_state") {
            if (result.cabs.has(event.cab)) {
                result.cabs.get(event.cab).states.push(event);
            }

            continue;
        }

        // new passenger state event
        if (event.type === "passenger_state") {
            const passenger = getPassengerRecord(result, event.passenger);

            passenger.states.push(event);
            continue;
        }

        // original cab events
        if (event.cab !== null && result.cabs.has(event.cab)) {
            prepareCabEvent(result, event);
        }

        // original passenger events
        if (event.passenger !== null && event.passenger !== undefined) {
            preparePassengerEvent(result, event);
        }

        // track passengers for legacy replay
        if (event.type === "pickup") {
            riders.set(event.cab, event.passenger);
        }

        else if (event.type === "dropoff") {
            riders.delete(event.cab);
        }

        else if (event.type === "depleted") {
            if (riders.has(event.cab)) {
                const id = riders.get(event.cab);
                const passenger = getPassengerRecord(result, id);

                passenger.events.push({
                    t: event.t,
                    type: "failed",
                    cab: event.cab,
                    passenger: id,
                    x0: event.x0,
                    y0: event.y0,
                    x1: event.x1,
                    y1: event.y1
                });

                riders.delete(event.cab);
            }
        }
    }
}


function prepareCabEvent(result, event) {
    const cab = result.cabs.get(event.cab);

    // copy event for replay calculations
    const item = Object.assign({}, event);

    if (event.type === "move") {
        item.start_battery = cab.lastBattery;

        if (event.battery_frac !== null) {
            cab.lastBattery = event.battery_frac;
        }

        cab.moves.push(item);
    }

    else if (event.type === "charge_end") {
        cab.lastBattery = event.battery_frac;
    }

    else if (event.type === "depleted") {
        cab.lastBattery = 0;
    }

    item.end_battery = cab.lastBattery;
    cab.events.push(item);
}


function preparePassengerEvent(result, event) {
    const passenger = getPassengerRecord(result, event.passenger);

    if (event.type === "request") {
        passenger.request = event;
    }

    passenger.events.push(event);
}



/* State reconstruction */

// binary search for the last event at or before time t
function lastEventAt(events, t) {
    let left = 0;
    let right = events.length - 1;
    let result = null;

    while (left <= right) {
        const mid = Math.floor((left + right) / 2);

        if (events[mid].t <= t + 0.000000001) {
            result = events[mid];
            left = mid + 1;
        } else {
            right = mid - 1;
        }
    }

    return result;
}


function interpolate(a, b, ratio) {
    return a + (b - a) * ratio;
}


function movementRatio(move, t) {
    const duration = move.arrive_t - move.t;

    if (duration <= 0) {
        return 1;
    }

    let ratio = (t - move.t) / duration;

    if (ratio < 0) {
        ratio = 0;
    }

    if (ratio > 1) {
        ratio = 1;
    }

    return ratio;
}


function isMoving(status) {
    if (status === "to_pickup") {
        return true;
    }

    if (status === "occupied") {
        return true;
    }

    if (status === "to_charger") {
        return true;
    }

    if (status === "repositioning") {
        return true;
    }

    return false;
}


function getInitialCabState(cab) {
    return {
        id: cab.id,
        x: cab.initialX,
        y: cab.initialY,
        battery: cab.initialBattery,
        status: "idle",
        passenger: null,
        station: null,
        chargingPhase: null
    };
}


function applyMove(state, move, t) {
    const ratio = movementRatio(move, t);

    state.x = interpolate(move.x0, move.x1, ratio);
    state.y = interpolate(move.y0, move.y1, ratio);

    if (Number.isFinite(move.start_battery) &&
        Number.isFinite(move.end_battery)) {

        state.battery = interpolate(
            move.start_battery,
            move.end_battery,
            ratio
        );
    } else {
        state.battery = null;
    }

    return state;
}


function getCabState(cab, t) {
    const event = lastEventAt(cab.states, t);

    // support historical results without state events
    if (event === null) {
        return getLegacyCabState(cab, t);
    }

    const state = {
        id: cab.id,
        x: event.x0,
        y: event.y0,
        battery: event.battery_frac,
        status: event.status,
        passenger: event.passenger,
        station: event.station,
        chargingPhase: event.charging_phase
    };

    // reconstruct position during movement
    if (isMoving(state.status)) {
        const move = lastEventAt(cab.moves, t);

        if (move !== null &&
            move.arrive_t > event.t &&
            move.status === state.status) {

            applyMove(state, move, t);
        }
    }

    // reconstruct battery during charging
    else if (state.status === "charging") {

        if (state.chargingPhase === "charging") {
            const elapsed = Math.max(0, t - event.t);

            state.battery += elapsed * event.charge_rate;

            if (state.battery > event.charge_target) {
                state.battery = event.charge_target;
            }
        }

        // waiting in charger queue: battery unchanged
    }

    return state;
}


function getLegacyCabState(cab, t) {
    const state = getInitialCabState(cab);
    const event = lastEventAt(cab.events, t);

    if (event === null) {
        return state;
    }

    state.status = event.status || "unknown";
    state.battery = event.end_battery;

    if (event.type === "move") {
        applyMove(state, event, t);

        // infer idle state during gaps in old movement records
        if (t >= event.arrive_t &&
            !(t >= replay.endTime && event.arrive_t >= replay.endTime - 0.000001)) {

            if (event.status === "to_charger" ||
                event.status === "occupied") {
                state.status = "unknown";
            } else {
                state.status = "idle";
            }
        }
    }

    else {
        state.x = event.x1;
        state.y = event.y1;
    }

    if (event.type === "pickup") {
        state.passenger = event.passenger;
    }

    else if (event.type === "charge_start") {
        state.status = "charging";

        // actual charging start time was not recorded
        state.battery = null;
    }

    return state;
}


function getPassengerState(passenger, t, cabs) {
    const stateEvent = lastEventAt(passenger.states, t);

    let state;

    if (stateEvent === null) {
        state = getLegacyPassengerState(passenger, t);

        if (state === null) {
            return null;
        }
    }

    else {
        state = {
            id: passenger.id,
            x: stateEvent.x0,
            y: stateEvent.y0,
            status: stateEvent.status,
            cab: stateEvent.cab
        };

        if (state.status === "completed") {
            state.x = stateEvent.x1;
            state.y = stateEvent.y1;
        }
    }

    // riding passenger shares the cab position
    if (state.status === "riding") {
        if (cabs.has(state.cab)) {
            const cab = cabs.get(state.cab);

            state.x = cab.x;
            state.y = cab.y;
        } else {
            state.x = null;
            state.y = null;
        }
    }

    return state;
}


function getLegacyPassengerState(passenger, t) {
    if (passenger.request === null) {
        return null;
    }

    if (passenger.request.t > t) {
        return null;
    }

    const request = passenger.request;
    const event = lastEventAt(passenger.events, t);

    const state = {
        id: passenger.id,
        x: request.x0,
        y: request.y0,
        status: "waiting_or_assigned",
        cab: null
    };

    if (event === null) {
        return state;
    }

    if (event.type === "pickup") {
        state.status = "riding";
        state.cab = event.cab;
    }

    else if (event.type === "dropoff") {
        state.status = "completed";
        state.x = request.x1;
        state.y = request.y1;
    }

    else if (event.type === "cancel") {
        state.status = "cancelled";
    }

    else if (event.type === "failed") {
        state.status = "failed";
        state.x = event.x0;
        state.y = event.y0;
    }

    return state;
}


function getFrame(t) {
    const cabs = new Map();
    const passengers = [];

    // reconstruct cab states
    for (const cab of replay.cabs.values()) {
        const state = getCabState(cab, t);

        cabs.set(cab.id, state);
    }

    // reconstruct passenger states
    for (const passenger of replay.passengers.values()) {
        const state = getPassengerState(passenger, t, cabs);

        if (state !== null) {
            passengers.push(state);

            // restore riding passenger ID for legacy runs
            if (state.status === "riding" && cabs.has(state.cab)) {
                const cab = cabs.get(state.cab);
                cab.passenger = state.id;
            }
        }
    }

    return {
        t: t,
        cabs: cabs,
        passengers: passengers
    };
}



/* Rendering */

function getMapTransform(canvas) {
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;

    for (const node of replay.city.nodes) {
        minX = Math.min(minX, node.x);
        maxX = Math.max(maxX, node.x);
        minY = Math.min(minY, node.y);
        maxY = Math.max(maxY, node.y);
    }

    const width = maxX - minX;
    const height = maxY - minY;

    const scaleX = (canvas.width - 100) / Math.max(width, 1);
    const scaleY = (canvas.height - 100) / Math.max(height, 1);

    const scale = Math.min(scaleX, scaleY);

    return {
        minX: minX,
        minY: minY,
        scale: scale,
        offsetX: (canvas.width - width * scale) / 2,
        offsetY: (canvas.height - height * scale) / 2
    };
}


function screenPosition(x, y, transform) {
    return {
        x: transform.offsetX + (x - transform.minX) * transform.scale,
        y: transform.offsetY + (y - transform.minY) * transform.scale
    };
}


function drawMap(ctx, transform) {

    // draw streets
    ctx.lineWidth = 6;
    ctx.strokeStyle = "#b0b0b0";

    for (const edge of replay.city.edges) {

        // draw each two-way street once
        if (edge.from > edge.to) {
            continue;
        }

        const a = replay.nodes.get(edge.from);
        const b = replay.nodes.get(edge.to);

        if (!a || !b) {
            continue;
        }

        if (a.type === "none" || b.type === "none") {
            continue;
        }

        const p0 = screenPosition(a.x, a.y, transform);
        const p1 = screenPosition(b.x, b.y, transform);

        ctx.beginPath();
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.stroke();
    }

    // draw nodes
    ctx.font = "12px Arial";
    ctx.textAlign = "left";

    for (const node of replay.city.nodes) {
        const p = screenPosition(node.x, node.y, transform);

        if (node.type === "charger") {
            ctx.fillStyle = "#16a34a";
            ctx.fillRect(p.x - 10, p.y - 10, 20, 20);

            ctx.fillStyle = "black";
            ctx.fillText("N" + node.id + " CH", p.x + 14, p.y - 14);
            ctx.fillText(node.power_kw + "kW / " + node.slots, p.x + 14, p.y - 1);
        }

        else if (node.type === "none") {
            ctx.strokeStyle = "#dc2626";
            ctx.lineWidth = 2;

            ctx.beginPath();
            ctx.moveTo(p.x - 6, p.y - 6);
            ctx.lineTo(p.x + 6, p.y + 6);
            ctx.moveTo(p.x + 6, p.y - 6);
            ctx.lineTo(p.x - 6, p.y + 6);
            ctx.stroke();

            ctx.fillStyle = "black";
            ctx.fillText("N" + node.id, p.x + 10, p.y - 10);
        }

        else {
            ctx.fillStyle = "#606060";

            ctx.beginPath();
            ctx.arc(p.x, p.y, 5, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = "black";
            ctx.fillText("N" + node.id, p.x + 10, p.y - 10);
        }
    }
}


function getCabDisplayStatus(cab) {
    if (cab.status === "charging" &&
        cab.chargingPhase === "waiting") {

        return "waiting_charge";
    }

    return cab.status;
}


// separate markers that occupy the same map position
function markerPosition(p, used) {
    const key = Math.round(p.x) + "," + Math.round(p.y);
    const count = used.get(key) || 0;

    used.set(key, count + 1);

    if (count === 0) {
        return p;
    }

    const angle = ((count - 1) % 8) * Math.PI / 4;
    const radius = 22 * (1 + Math.floor((count - 1) / 8));

    return {
        x: p.x + Math.cos(angle) * radius,
        y: p.y + Math.sin(angle) * radius
    };
}


function drawCabs(ctx, frame, transform, used) {
    ctx.font = "11px Arial";
    ctx.textAlign = "center";

    for (const cab of frame.cabs.values()) {
        const point = screenPosition(cab.x, cab.y, transform);
        const p = markerPosition(point, used);

        const status = getCabDisplayStatus(cab);

        ctx.fillStyle = CAB_COLORS[status] || CAB_COLORS.unknown;
        ctx.fillRect(p.x - 12, p.y - 8, 24, 16);

        ctx.fillStyle = "white";
        ctx.fillText("C" + cab.id, p.x, p.y + 4);
    }
}


function drawPassengers(ctx, frame, transform, used) {
    ctx.font = "10px Arial";
    ctx.textAlign = "left";

    for (const passenger of frame.passengers) {

        // completed or cancelled passengers are no longer on the map
        if (!PASSENGER_COLORS[passenger.status]) {
            continue;
        }

        if (!Number.isFinite(passenger.x) ||
            !Number.isFinite(passenger.y)) {

            continue;
        }

        const point = screenPosition(
            passenger.x,
            passenger.y,
            transform
        );

        const p = markerPosition(point, used);

        ctx.fillStyle = PASSENGER_COLORS[passenger.status];

        ctx.beginPath();
        ctx.arc(p.x, p.y, 6, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "black";
        ctx.fillText("P" + passenger.id, p.x + 8, p.y + 3);
    }
}


function drawPassengerDestinations(ctx, frame, transform, used) {
    ctx.font = "10px Arial";
    ctx.textAlign = "left";

    for (const passenger of frame.passengers) {

        // only show destination after pickup
        if (passenger.status !== "riding") {
            continue;
        }

        // get passenger request
        const record = replay.passengers.get(passenger.id);

        if (!record || record.request === null) {
            continue;
        }

        const request = record.request;

        // get destination position
        const point = screenPosition(
            request.x1,
            request.y1,
            transform
        );

        const p = markerPosition(point, used);

        // draw destination circle without fill
        ctx.strokeStyle = PASSENGER_COLORS[passenger.status];
        ctx.lineWidth = 2;

        ctx.beginPath();
        ctx.arc(p.x, p.y, 8, 0, Math.PI * 2);
        ctx.stroke();

        // draw passenger ID
        ctx.fillStyle = "black";
        ctx.fillText("P" + passenger.id, p.x + 10, p.y + 3);
    }
}


function drawLegend() {
    const container = document.getElementById("replayLegend");
    container.textContent = "";

    for (const status of Object.keys(CAB_COLORS)) {
        const span = document.createElement("span");

        span.style.color = CAB_COLORS[status];
        span.textContent = "■ " + status + "  ";

        container.appendChild(span);
    }

    container.appendChild(document.createElement("br"));

    for (const status of Object.keys(PASSENGER_COLORS)) {
        const span = document.createElement("span");

        span.style.color = PASSENGER_COLORS[status];
        span.textContent = "● " + status + "  ";

        container.appendChild(span);
    }

    container.appendChild(document.createElement("br"));

    const destination = document.createElement("span");
    destination.textContent = "○ Passenger destination";

    container.appendChild(destination);
}


function formatBattery(battery) {
    if (!Number.isFinite(battery)) {
        return "unknown";
    }

    const percentage = Math.max(0, Math.min(100, battery * 100));

    return percentage.toFixed(2) + "%";
}


function formatPosition(x, y) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
        return "unknown";
    }

    return "(" + x.toFixed(3) + ", " + y.toFixed(3) + ")";
}


function drawCabStates(frame) {
    const lines = ["Cab states"];

    for (const cab of frame.cabs.values()) {
        let line = "Cab " + cab.id;

        line += " | " + getCabDisplayStatus(cab);
        line += " | " + formatPosition(cab.x, cab.y);
        line += " | battery: " + formatBattery(cab.battery);

        if (cab.passenger !== null && cab.passenger !== undefined) {
            line += " | Passenger " + cab.passenger;
        }

        if (cab.station !== null && cab.station !== undefined) {
            line += " | Station " + cab.station;
        }

        lines.push(line);
    }

    document.getElementById("replayCabStates").textContent =
        lines.join("\n");
}


function drawPassengerStates(frame) {
    const counts = {
        waiting: 0,
        assigned: 0,
        waiting_or_assigned: 0,
        riding: 0,
        completed: 0,
        cancelled: 0,
        failed: 0
    };

    const lines = ["Passenger states"];

    for (const passenger of frame.passengers) {
        if (passenger.status in counts) {
            counts[passenger.status] += 1;
        }

        // show active passenger information
        if (!PASSENGER_COLORS[passenger.status]) {
            continue;
        }

        let line = "Passenger " + passenger.id;

        line += " | " + passenger.status;
        line += " | " + formatPosition(passenger.x, passenger.y);

        if (passenger.cab !== null && passenger.cab !== undefined) {
            line += " | Cab " + passenger.cab;
        }

        lines.push(line);
    }

    lines.push("");
    lines.push("Passenger counts:");

    for (const status of Object.keys(counts)) {
        lines.push(status + ": " + counts[status]);
    }

    document.getElementById("replayPassengerStates").textContent =
        lines.join("\n");
}


function drawFrame(t) {
    if (replay === null) {
        return;
    }

    const canvas = document.getElementById("replayCanvas");
    const ctx = canvas.getContext("2d");

    // reconstruct current frame
    const frame = getFrame(t);
    const transform = getMapTransform(canvas);

    // clear previous frame
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // draw current frame
    const used = new Map();

    drawMap(ctx, transform);
    drawCabs(ctx, frame, transform, used);
    drawPassengers(ctx, frame, transform, used);
    drawPassengerDestinations(ctx, frame, transform, used);

    drawCabStates(frame);
    drawPassengerStates(frame);

    // update timeline controls
    document.getElementById("replaySlider").value =
        Math.floor(t);

    if (t >= replay.endTime) {
        document.getElementById("replaySlider").value =
            Math.ceil(replay.endTime);
    }

    document.getElementById("replayTime").value =
        Number(t.toFixed(3));

    document.getElementById("replayClock").textContent =
        t.toFixed(2) + " / " + replay.endTime + " sec";
}



/* Playback controls */

function seekReplay(t) {
    pauseReplay();

    if (replay === null) {
        return;
    }

    t = Number(t);

    if (!Number.isFinite(t)) {
        return;
    }

    currentTime = Math.max(0, Math.min(replay.endTime, t));

    drawFrame(currentTime);
}


function stepReplay(step) {
    if (replay === null) {
        return;
    }

    let target = currentTime;

    if (step < 0) {
        target = Math.ceil(currentTime) - 1;
    }

    else if (step > 0) {
        target = Math.floor(currentTime) + 1;
    }

    seekReplay(target);
}


function getPlaybackSpeed() {
    const speed = Number(
        document.getElementById("replaySpeed").value
    );

    if (!Number.isFinite(speed) || speed <= 0) {
        return 1;
    }

    return speed;
}


function playReplay() {
    if (replay === null || playing) {
        return;
    }

    // restart playback if current time is at the end
    if (currentTime >= replay.endTime) {
        currentTime = 0;
        drawFrame(currentTime);
    }

    playing = true;
    lastFrameTime = null;

    animationId = requestAnimationFrame(updatePlayback);
}


function pauseReplay() {
    playing = false;

    if (animationId !== null) {
        cancelAnimationFrame(animationId);
    }

    animationId = null;
    lastFrameTime = null;
}


function updatePlayback(timestamp) {
    if (!playing || replay === null) {
        return;
    }

    if (lastFrameTime !== null) {
        const elapsed = (timestamp - lastFrameTime) / 1000;
        const speed = getPlaybackSpeed();

        currentTime += elapsed * speed;
    }

    lastFrameTime = timestamp;

    if (currentTime >= replay.endTime) {
        currentTime = replay.endTime;
        drawFrame(currentTime);
        pauseReplay();
        return;
    }

    drawFrame(currentTime);

    animationId = requestAnimationFrame(updatePlayback);
}
