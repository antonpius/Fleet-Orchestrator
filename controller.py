
import traci

SUMO_CONFIG = r"C:\Fleet-Orchestrator\sumo\random.sumocfg"

traci.start([
    "sumo-gui",
    "-c", SUMO_CONFIG,
    "--delay", "100"
])

accident_created = False

try:
    for step in range(500):
        traci.simulationStep()

        vehicle_ids = traci.vehicle.getIDList()

        print(f"\nSimulation Step: {step}")
        print(f"Active Vehicles: {len(vehicle_ids)}")

        # Simulate an accident at step 100
        if step == 100 and not accident_created:
            for vehicle_id in vehicle_ids:
                road_id = traci.vehicle.getRoadID(vehicle_id)

                # Select a vehicle on a normal road
                if not road_id.startswith(":"):
                    accident_vehicle = vehicle_id

                    # Temporarily stop the vehicle
                    traci.vehicle.setSpeed(accident_vehicle, 0)

                    print(
                        f"ACCIDENT SIMULATED: "
                        f"{accident_vehicle}"
                    )

                    accident_created = True
                    break

        # Display live vehicle information
        for vehicle_id in vehicle_ids[:5]:
            speed = traci.vehicle.getSpeed(vehicle_id)
            road_id = traci.vehicle.getRoadID(vehicle_id)

            print(
                f"Vehicle: {vehicle_id} | "
                f"Road: {road_id} | "
                f"Speed: {speed:.2f} m/s"
            )

finally:
    traci.close()