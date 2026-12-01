
const canvas = document.getElementById("map");
const ctx = canvas.getContext("2d");

const API_URL = "http://127.0.0.1:8000";

let roads = [];
let networkLoaded = false;

let minX = Infinity;
let maxX = -Infinity;
let minY = Infinity;
let maxY = -Infinity;


// Load road network
async function loadNetwork() {
    try {
        const response = await fetch(`${API_URL}/network`);
        const data = await response.json();

        roads = data.roads;

        for (const road of roads) {
            for (const point of road.shape) {
                minX = Math.min(minX, point.x);
                maxX = Math.max(maxX, point.x);
                minY = Math.min(minY, point.y);
                maxY = Math.max(maxY, point.y);
            }
        }

        networkLoaded = true;
        console.log("Road network loaded:", roads.length);

    } catch (error) {
        console.error("Network loading failed:", error);
    }
}


// Convert SUMO coordinates to canvas coordinates
function toScreen(point) {
    const padding = 40;

    const rangeX = Math.max(maxX - minX, 1);
    const rangeY = Math.max(maxY - minY, 1);

    return {
        x: padding +
            ((point.x - minX) / rangeX) *
            (canvas.width - padding * 2),

        y: canvas.height - padding -
            ((point.y - minY) / rangeY) *
            (canvas.height - padding * 2)
    };
}


// Draw roads
function drawRoads() {
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#64748b";

    for (const road of roads) {
        if (road.shape.length < 2) continue;

        ctx.beginPath();

        const first = toScreen(road.shape[0]);
        ctx.moveTo(first.x, first.y);

        for (let i = 1; i < road.shape.length; i++) {
            const point = toScreen(road.shape[i]);
            ctx.lineTo(point.x, point.y);
        }

        ctx.stroke();
    }
}


// Draw vehicles and accident marker
function drawVehicles(vehicles, accident) {
    for (const vehicle of vehicles) {
        const point = toScreen({
            x: vehicle.x,
            y: vehicle.y
        });

        const isAccident =
            accident &&
            accident.active &&
            vehicle.id === accident.vehicle_id;

        // Accident vehicle = red
        // Normal vehicle = green
        ctx.beginPath();
        ctx.arc(point.x, point.y, isAccident ? 8 : 5, 0, Math.PI * 2);

        ctx.fillStyle = isAccident ? "#ef4444" : "#35d07f";
        ctx.fill();

        if (isAccident) {
            ctx.strokeStyle = "#fecaca";
            ctx.lineWidth = 2;
            ctx.stroke();
        }

        ctx.fillStyle = "white";
        ctx.font = "10px Arial";

        ctx.fillText(
            vehicle.id,
            point.x + 10,
            point.y
        );

        if (isAccident) {
            ctx.fillStyle = "#f87171";
            ctx.font = "bold 12px Arial";

            ctx.fillText(
                "ACCIDENT",
                point.x + 10,
                point.y - 12
            );
        }
    }
}


// Draw map
function drawMap(vehicles, accident) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (!networkLoaded) {
        ctx.fillStyle = "white";
        ctx.fillText("Loading road network...", 20, 30);
        return;
    }

    drawRoads();
    drawVehicles(vehicles, accident);
}


// Update dashboard
async function updateDashboard() {
    try {
        const response = await fetch(`${API_URL}/fleet/state`);
        const data = await response.json();

        const incident = data.accident;

        const incidentStatus = document.getElementById("incidentStatus");
        const incidentVehicle = document.getElementById("incidentVehicle");
        const incidentRoad = document.getElementById("incidentRoad");
        const incidentLocation = document.getElementById("incidentLocation");
        const incidentSpeed = document.getElementById("incidentSpeed");

        if (incident.active) {
            incidentStatus.textContent = "ACCIDENT DETECTED";
            incidentStatus.style.color = "#dc2626";

            incidentVehicle.textContent = incident.vehicle_id;
            incidentRoad.textContent = incident.road;

            incidentLocation.textContent =
                `${incident.x.toFixed(2)}, ${incident.y.toFixed(2)}`;

            const accidentVehicle = data.vehicles.find(
                vehicle => vehicle.id === incident.vehicle_id
            );

            if (accidentVehicle) {
                incidentSpeed.textContent =
                    `${accidentVehicle.speed.toFixed(2)} m/s`;
            }
        } else {
            incidentStatus.textContent = "No Incident";
            incidentStatus.style.color = "#16a34a";

            incidentVehicle.textContent = "-";
            incidentRoad.textContent = "-";
            incidentLocation.textContent = "-";
            incidentSpeed.textContent = "-";
        }

        const traffic = data.traffic;

        document.getElementById("totalVehicles").textContent =
            traffic.total_vehicles;

        document.getElementById("stoppedVehicles").textContent =
            traffic.stopped_vehicles;

        document.getElementById("averageSpeed").textContent =
            `${traffic.average_speed} m/s`;

        const congestionLevel = document.getElementById("congestionLevel");

        congestionLevel.textContent = data.traffic.congestion_level;

        if (data.traffic.congestion_level === "Heavy Congestion") {
            congestionLevel.style.color = "#dc2626";
        } else if (data.traffic.congestion_level === "Moderate") {
            congestionLevel.style.color = "#d97706";
        } else {
            congestionLevel.style.color = "#16a34a";
        }

        document.getElementById("step").textContent = data.step;

        document.getElementById("vehicleCount").textContent =
            data.vehicle_count;

        document.getElementById("status").textContent = "Connected";

        drawMap(data.vehicles, data.accident);

    } catch (error) {
        document.getElementById("status").textContent =
            "Backend offline";

        console.error(error);
    }
}


// Initialize dashboard
loadNetwork();

setInterval(updateDashboard, 500);

updateDashboard();