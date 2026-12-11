# CyberCab Simulation

CyberCab Simulation is a discrete-event simulator designed to evaluate AI algorithms and decision strategies for autonomous electric taxi fleets.

The project evaluates the following algorithms and strategies:

- **Route Search:** Uniform-Cost Search (UCS), A*, and Resource-Constrained Shortest Path (RCSP)
- **Passenger Dispatch:** Greedy and Constraint Satisfaction Problem (CSP)
- **Energy Feasibility:** Energy-unaware and energy-aware dispatch
- **Charging:** Reactive and proactive charging
- **Fleet Coordination:** Demand Anticipation (DA) and Demand–Supply Balancing (DSB)

The simulator allows users to configure city scenarios, compare strategies, visualize vehicle movements, and evaluate simulation results.

For detailed system design, algorithms, experimental results, and discussion, please refer to the [Project Report](report.pdf).

## Live Demo

CyberCab Simulation is deployed on Microsoft Azure and can be accessed directly through a web browser without local installation.

**Website:** [http://cybercabsimulation.westus2.cloudapp.azure.com](http://cybercabsimulation.westus2.cloudapp.azure.com)

## GitHub Repository

The source code and project development history are available on GitHub.

**Repository:** [https://github.com/wenshaowu/cybercab-simulation](https://github.com/wenshaowu/cybercab-simulation)

**Branch:** `test/simple-animation`

## Running Locally

### 1. Clone the repository and switch to the simulation branch

```bash
git clone https://github.com/wenshaowu/cybercab-simulation.git
cd cybercab-simulation
git fetch origin
git checkout test/simple-animation
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Start the server

Run the following command from the project root directory:

```bash
uvicorn cybercab.server:app --host 127.0.0.1 --port 8000
```

### 4. Open the simulator

Open the following URL in your web browser:

http://localhost:8000

## Authors

- Wen-Shao Wu
- Kayla Ngo

California State University, Fullerton  
CPSC 481-07: Artificial Intelligence  
Fall 2026
