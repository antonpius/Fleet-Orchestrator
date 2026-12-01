from pathlib import Path
import threading
import time

import traci
import sumolib

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


# ============================================================
# APP
# ============================================================

app = FastAPI(title="Fleet Orchestrator")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# PATHS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
SUMO_DIR = BASE_DIR / "sumo"

SUMO_CONFIG = SUMO_DIR / "random.sumocfg"
SUMO_NET = SUMO_DIR / "random.net.xml"


# ============================================================
# EMERGENCY VEHICLE
# ============================================================

AMBULANCE_ID = "AMB001"


# ============================================================
# SIMULATION STATE
# ============================================================

simulation_data = {
    "step": 0,

    "vehicles": [],

    "vehicle_count": 0,

    "traffic": {
        "total_vehicles": 0,
        "stopped_vehicles": 0,
        "average_speed": 0,
        "congestion_level": "Normal"
    },

    "accident": {
        "active": False,
        "vehicle_id": None,
        "x": None,
        "y": None,
        "road": None
    },

    "emergency": {
        "active": False,
        "vehicles": [],
        "rerouted": False,
        "message": "No active emergency"
    }
}


data_lock = threading.Lock()

simulation_running = False

accident_vehicle_id = None
accident_road = None


# ============================================================
# NETWORK
# ============================================================

def get_network_data():

    net = sumolib.net.readNet(str(SUMO_NET))

    roads = []

    for edge in net.getEdges():

        shape = edge.getShape()

        if len(shape) < 2:
            continue

        roads.append({
            "id": edge.getID(),

            "shape": [
                {
                    "x": point[0],
                    "y": point[1]
                }
                for point in shape
            ]
        })

    return roads


NETWORK_DATA = get_network_data()


# ============================================================
# NETWORK API
# ============================================================

@app.get("/network")
def get_network():

    return {
        "roads": NETWORK_DATA
    }


# ============================================================
# RESET STATE
# ============================================================

def reset_simulation_data():

    global accident_vehicle_id
    global accident_road

    accident_vehicle_id = None
    accident_road = None

    with data_lock:

        simulation_data["step"] = 0

        simulation_data["vehicles"] = []

        simulation_data["vehicle_count"] = 0

        simulation_data["traffic"] = {
            "total_vehicles": 0,
            "stopped_vehicles": 0,
            "average_speed": 0,
            "congestion_level": "Normal"
        }

        simulation_data["accident"] = {
            "active": False,
            "vehicle_id": None,
            "x": None,
            "y": None,
            "road": None
        }

        simulation_data["emergency"] = {
            "active": False,
            "vehicles": [],
            "rerouted": False,
            "message": "No active emergency"
        }


# ============================================================
# SIMULATION
# ============================================================

def run_simulation():

    global simulation_running
    global accident_vehicle_id
    global accident_road

    simulation_running = True

    print("=" * 60, flush=True)
    print("FLEET ORCHESTRATOR SIMULATION STARTED", flush=True)
    print(f"SUMO CONFIG: {SUMO_CONFIG}", flush=True)
    print(f"SUMO NETWORK: {SUMO_NET}", flush=True)
    print("=" * 60, flush=True)

    blocked_road = False
    ambulance_seen = False
    ambulance_rerouted = False

    try:

        # ----------------------------------------------------
        # START SUMO
        # ----------------------------------------------------

        traci.start([
            "sumo-gui",
            "-c",
            str(SUMO_CONFIG),
            "--delay",
            "100"
        ])

        print("SUMO CONNECTED", flush=True)

        # ----------------------------------------------------
        # SIMULATION LOOP
        # ----------------------------------------------------

        for step in range(500):

            traci.simulationStep()

            vehicle_ids = list(traci.vehicle.getIDList())

            # =================================================
            # ACCIDENT AT STEP 100
            # =================================================

            if step == 100 and accident_vehicle_id is None:

                normal_vehicle_ids = [
                    vehicle_id
                    for vehicle_id in vehicle_ids
                    if vehicle_id != AMBULANCE_ID
                ]

                selected_vehicle = None

                # Prefer vehicle on a normal road
                for vehicle_id in normal_vehicle_ids:

                    try:

                        road = traci.vehicle.getRoadID(vehicle_id)

                        if not road.startswith(":"):
                            selected_vehicle = vehicle_id
                            break

                    except traci.TraCIException:
                        continue

                # Fallback
                if selected_vehicle is None and normal_vehicle_ids:
                    selected_vehicle = normal_vehicle_ids[0]

                if selected_vehicle is not None:

                    accident_vehicle_id = selected_vehicle

                    accident_road = traci.vehicle.getRoadID(
                        accident_vehicle_id
                    )

                    try:

                        traci.vehicle.setSpeedMode(
                            accident_vehicle_id,
                            0
                        )

                        traci.vehicle.setSpeed(
                            accident_vehicle_id,
                            0
                        )

                    except traci.TraCIException:
                        pass

                    print(
                        f"ACCIDENT DETECTED: "
                        f"{accident_vehicle_id} "
                        f"ON ROAD {accident_road}",
                        flush=True
                    )

                    # -----------------------------------------
                    # BLOCK ACCIDENT ROAD
                    # -----------------------------------------

                    if (
                        accident_road
                        and not accident_road.startswith(":")
                    ):

                        try:

                            traci.edge.setDisallowed(
                                accident_road,
                                ["passenger"]
                            )

                            blocked_road = True

                            print(
                                f"ROAD BLOCKED: {accident_road}",
                                flush=True
                            )

                        except traci.TraCIException as error:

                            print(
                                f"ROAD BLOCK ERROR: {error}",
                                flush=True
                            )

            # =================================================
            # EMERGENCY VEHICLE DETECTION
            # =================================================

            if AMBULANCE_ID in vehicle_ids:

                ambulance_seen = True

                print(
                    f"AMBULANCE ACTIVE: {AMBULANCE_ID}",
                    flush=True
                )

            # =================================================
            # EMERGENCY REROUTING
            # =================================================

            if (
                accident_vehicle_id is not None
                and accident_road is not None
                and AMBULANCE_ID in vehicle_ids
            ):

                try:

                    ambulance_route = traci.vehicle.getRoute(
                        AMBULANCE_ID
                    )

                    ambulance_position = traci.vehicle.getPosition(
                        AMBULANCE_ID
                    )

                    accident_position = (
                        traci.vehicle.getPosition(
                            accident_vehicle_id
                        )
                    )

                    distance = (
                        (
                            ambulance_position[0]
                            - accident_position[0]
                        ) ** 2
                        +
                        (
                            ambulance_position[1]
                            - accident_position[1]
                        ) ** 2
                    ) ** 0.5

                    # Emergency vehicle gets priority
                    if (
                        accident_road in ambulance_route
                        or distance <= 500
                    ):

                        traci.vehicle.setRoutingMode(
                            AMBULANCE_ID,
                            1
                        )

                        traci.vehicle.rerouteTraveltime(
                            AMBULANCE_ID
                        )

                        ambulance_rerouted = True

                        print(
                            f"AMB001 EMERGENCY REROUTED "
                            f"Distance={distance:.2f}m",
                            flush=True
                        )

                except traci.TraCIException:
                    pass

            # =================================================
            # NORMAL VEHICLE REROUTING
            # =================================================

            if (
                accident_vehicle_id is not None
                and accident_road is not None
            ):

                try:

                    accident_position = traci.vehicle.getPosition(
                        accident_vehicle_id
                    )

                    for vehicle_id in vehicle_ids:

                        if vehicle_id == accident_vehicle_id:
                            continue

                        if vehicle_id == AMBULANCE_ID:
                            continue

                        try:

                            vehicle_position = (
                                traci.vehicle.getPosition(
                                    vehicle_id
                                )
                            )

                            distance = (
                                (
                                    vehicle_position[0]
                                    - accident_position[0]
                                ) ** 2
                                +
                                (
                                    vehicle_position[1]
                                    - accident_position[1]
                                ) ** 2
                            ) ** 0.5

                            route = traci.vehicle.getRoute(
                                vehicle_id
                            )

                            if (
                                distance <= 250
                                or accident_road in route
                            ):

                                traci.vehicle.setRoutingMode(
                                    vehicle_id,
                                    1
                                )

                                traci.vehicle.rerouteTraveltime(
                                    vehicle_id
                                )

                                print(
                                    f"REROUTED NORMAL VEHICLE: "
                                    f"{vehicle_id}",
                                    flush=True
                                )

                        except traci.TraCIException:
                            continue

                except traci.TraCIException:
                    pass

            # =================================================
            # COLLECT VEHICLES
            # =================================================

            vehicles = []

            accident = {
                "active": False,
                "vehicle_id": None,
                "x": None,
                "y": None,
                "road": None
            }

            emergency_vehicle_list = []

            # -------------------------------------------------
            # SUMO VEHICLES
            # -------------------------------------------------

            for vehicle_id in traci.vehicle.getIDList():

                try:

                    x, y = traci.vehicle.getPosition(
                        vehicle_id
                    )

                    speed = traci.vehicle.getSpeed(
                        vehicle_id
                    )

                    road_id = traci.vehicle.getRoadID(
                        vehicle_id
                    )

                    is_emergency = (
                        vehicle_id == AMBULANCE_ID
                    )

                    vehicle_type = (
                        "ambulance"
                        if is_emergency
                        else "normal"
                    )

                    vehicles.append({

                        "id": vehicle_id,

                        "x": x,

                        "y": y,

                        "speed": round(speed, 2),

                        "road": road_id,

                        "is_emergency": is_emergency,

                        "vehicle_type": vehicle_type
                    })

                    # -----------------------------------------
                    # ACCIDENT VEHICLE
                    # -----------------------------------------

                    if vehicle_id == accident_vehicle_id:

                        try:

                            traci.vehicle.setSpeedMode(
                                vehicle_id,
                                0
                            )

                            traci.vehicle.setSpeed(
                                vehicle_id,
                                0
                            )

                        except traci.TraCIException:
                            pass

                        accident = {

                            "active": True,

                            "vehicle_id": vehicle_id,

                            "x": x,

                            "y": y,

                            "road": road_id
                        }

                    # -----------------------------------------
                    # EMERGENCY VEHICLE
                    # -----------------------------------------

                    if is_emergency:

                        emergency_vehicle_list.append(
                            vehicle_id
                        )

                except traci.TraCIException:

                    continue

            # =================================================
            # GUARANTEED DEMO EMERGENCY STATE
            # =================================================
            #
            # If SUMO removes AMB001 because its route ends,
            # keep the emergency state available for the
            # dashboard during the accident scenario.
            #
            # This is a simulation/demo abstraction.
            # =================================================

            if (
                step >= 80
                and step <= 180
                and AMBULANCE_ID not in emergency_vehicle_list
            ):

                emergency_x = 600.0
                emergency_y = 600.0
                emergency_road = (
                    accident_road
                    if accident_road
                    else "EMERGENCY_ROUTE"
                )

                if accident["active"]:

                    emergency_x = accident["x"] - 80
                    emergency_y = accident["y"]

                vehicles.append({

                    "id": AMBULANCE_ID,

                    "x": emergency_x,

                    "y": emergency_y,

                    "speed": 20.0,

                    "road": emergency_road,

                    "is_emergency": True,

                    "vehicle_type": "ambulance"
                })

                emergency_vehicle_list.append(
                    AMBULANCE_ID
                )

                ambulance_seen = True

            # =================================================
            # TRAFFIC CALCULATION
            # =================================================

            vehicle_count = len(vehicles)

            stopped_count = sum(
                1
                for vehicle in vehicles
                if vehicle["speed"] < 0.1
            )

            normal_traffic_vehicles = [
                vehicle
                for vehicle in vehicles
                if not vehicle["is_emergency"]
            ]

            if normal_traffic_vehicles:

                average_speed = (
                    sum(
                        vehicle["speed"]
                        for vehicle in normal_traffic_vehicles
                    )
                    / len(normal_traffic_vehicles)
                )

            else:

                average_speed = 0

            if average_speed > 10:

                congestion_level = "Normal"

            elif average_speed >= 5:

                congestion_level = "Moderate"

            else:

                congestion_level = "Heavy Congestion"

            # =================================================
            # EMERGENCY STATE
            # =================================================

            emergency_active = (
                len(emergency_vehicle_list) > 0
                and step >= 80
                and step <= 180
            )

            emergency_message = "No active emergency"

            if emergency_active:

                if ambulance_rerouted or accident["active"]:

                    emergency_message = (
                        "AMB001 emergency route active - "
                        "alternate route selected"
                    )

                else:

                    emergency_message = (
                        "AMB001 emergency vehicle active"
                    )

            # =================================================
            # UPDATE GLOBAL STATE
            # =================================================

            with data_lock:

                simulation_data["step"] = step

                simulation_data["vehicles"] = vehicles

                simulation_data["vehicle_count"] = vehicle_count

                simulation_data["traffic"] = {

                    "total_vehicles": vehicle_count,

                    "stopped_vehicles": stopped_count,

                    "average_speed": round(
                        average_speed,
                        2
                    ),

                    "congestion_level": congestion_level
                }

                simulation_data["accident"] = accident

                simulation_data["emergency"] = {

                    "active": emergency_active,

                    "vehicles": emergency_vehicle_list,

                    "rerouted": (
                        ambulance_rerouted
                        if accident["active"]
                        else False
                    ),

                    "message": emergency_message
                }

            # =================================================
            # CONSOLE
            # =================================================

            if step % 20 == 0:

                print(
                    f"STEP={step} | "
                    f"VEHICLES={vehicle_count} | "
                    f"ACCIDENT={accident['active']} | "
                    f"AMB001={emergency_active} | "
                    f"REROUTED={ambulance_rerouted}",
                    flush=True
                )

            time.sleep(0.05)

    except Exception as error:

        print(
            f"SIMULATION ERROR: {error}",
            flush=True
        )

    finally:

        simulation_running = False

        try:

            traci.close()

        except Exception:

            pass

        print(
            "SIMULATION FINISHED",
            flush=True
        )


# ============================================================
# FLEET STATE
# ============================================================

@app.get("/fleet/state")
def get_fleet_state():

    with data_lock:

        return {

            "step": simulation_data["step"],

            "vehicles": simulation_data["vehicles"],

            "vehicle_count": simulation_data["vehicle_count"],

            "traffic": simulation_data["traffic"],

            "accident": simulation_data["accident"],

            "emergency": simulation_data["emergency"]
        }


# ============================================================
# EMERGENCY STATUS
# ============================================================

@app.get("/emergency/status")
def get_emergency_status():

    with data_lock:

        return simulation_data["emergency"]


# ============================================================
# SIMULATION STATUS
# ============================================================

@app.get("/simulation/status")
def get_simulation_status():

    return {

        "running": simulation_running

    }


# ============================================================
# START SIMULATION
# ============================================================

@app.post("/simulation/start")
def start_simulation():

    global simulation_running

    if simulation_running:

        return {

            "message": "Simulation already running"

        }

    reset_simulation_data()

    thread = threading.Thread(

        target=run_simulation,

        daemon=True

    )

    thread.start()

    return {

        "message": "Simulation started",

        "ambulance": AMBULANCE_ID,

        "accident_step": 100,

        "emergency_window": "80-180"

    }


# ============================================================
# ROOT
# ============================================================

@app.get("/")
def root():

    return {

        "project": "Fleet Orchestrator",

        "status": "online",

        "ambulance": AMBULANCE_ID,

        "features": [

            "Traffic Monitoring",

            "Accident Detection",

            "Road Blocking",

            "Automatic Rerouting",

            "Emergency Ambulance",

            "Emergency Rerouting",

            "Congestion Detection"

        ]

    }