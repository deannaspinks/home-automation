# IKEA lights and remotes via DIRIGERA

Python CLI for IKEA lights (including a **KAJPLATS** white-and-colour lamp) and **remote controllers** on a **DIRIGERA** hub.

KAJPLATS is Matter over Thread. Pair the lamp to DIRIGERA in the IKEA Home smart app (scan the Matter QR code on the lamp or packaging). DIRIGERA is a Matter-certified hub and Thread border router; this program talks to the hub’s unofficial local API, not to the lamp over Matter directly.

Default colour is **yellow** (hue 60°, saturation 1.0).

Remote controllers (STYRBAR, RODRET, BILRESA, SOMRIG, TRADFRI, and similar) are also paired in the IKEA Home smart app. They are inputs: this CLI lists them, reads battery and reachability, and prints button presses with `listen`. It cannot turn a remote on or off like a lamp.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

1. Note the hub IP from your router or the IKEA app.
2. Generate a token (press the **Action** button on the hub when asked):

```bash
generate-token 192.168.0.130
```

3. Copy `.env.example` to `.env` and set `DIRIGERA_IP` and `DIRIGERA_TOKEN`.

To run without a hub, set `IKEA_MOCK=1`. That uses an in-memory hub with KAJPLATS plus the Meeting room, Workshop, and Studio lamps, and STYRBAR and BILRESA remotes. State lasts for one process; `listen` prints three canned STYRBAR presses (BILRESA stays quiet, like a dial).

When the actor is using that mock hub, a client can simulate a STYRBAR or BILRESA press, and a BILRESA dial turn. Those commands publish share `event`. Remotes remain inputs: they still do not control lamps, and a real DIRIGERA hub still cannot be asked to press a remote.

## Usage

```bash
python ikea.py discover
python ikea.py discover --kind light
python ikea.py discover --kind remote
python ikea.py on                          # light: on, yellow, 80%
python ikea.py off                         # light
python ikea.py toggle                      # light: on/off, keeps colour
python ikea.py colour --hue 60 --saturation 1.0   # light
python ikea.py dim 40                      # light
python ikea.py white --kelvin 2700         # light
python ikea.py on --name "KAJPLATS" --brightness 100
python ikea.py status                      # light or remote
python ikea.py status --name "STYRBAR"
python ikea.py listen                      # remote button events until Ctrl+C
python ikea.py listen --raw                # every hub websocket message
python ikea.py listen --name "STYRBAR"
```

```bash
IKEA_MOCK=1 python ikea.py discover
IKEA_MOCK=1 python ikea.py on --name KAJPLATS
IKEA_MOCK=1 python ikea.py listen --name STYRBAR
```

## Dashboard

The Actor snapshots the hub at start and publishes `lights` and `remotes`
in Share. A read-only Aiko Services Dashboard page draws that house:

```bash
IKEA_MOCK=1 python ikea_actor.py
```

In another terminal, from this repository:

```bash
PYTHONPATH=. aiko_dashboard \
    -p aiko_services.ide.tui.dashboard.plugins \
    -p dashboard_plugin
```

Select `ikea_lights` and press `S`. `H` is page help. `D` returns to the
Dashboard. The page sends no lamp commands. Design notes:
`docs/ikea_lights_dashboard.md`.

```bash
python -m unittest test_ikea.py test_dashboard_plugin.py
```
