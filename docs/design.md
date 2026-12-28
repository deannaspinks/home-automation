# Design

This is a **spike**: can we drive IKEA lights and remotes through a DIRIGERA hub? The CLI is the API. One file per operation.

DIRIGERA is talked to through the unofficial [`dirigera`](https://pypi.org/project/dirigera/) client, not an official IKEA library. Only **lights** and **remotes** (DIRIGERA controllers: STYRBAR, RODRET, BILRESA, and similar) are in scope. Pair devices in the IKEA Home smart app.

## Layout

```
discover.py    connect, find, discover()
control.py     control() — imports find from discover.py
status.py      status() and listen() — imports find from discover.py
ikea.py        CLI
interfaces.py  Light, Remote, Hub contracts (empty ABCs)
mocks.py       in-memory Light, Remote, Hub (IKEA_MOCK=1)
```

```
ikea.py → discover.py / control.py / status.py → Hub (DIRIGERA or mocks)
```

`discover.py` owns hub credentials and targeting (`connect`, `find`) so control and status do not duplicate that.

## Operations

```python
from discover import discover
from control import control
from status import status, listen

discover()                                 # list[dict]
discover(kind="light")
discover(kind="remote")
control("on", name="KAJPLATS")             # light → yellow, 80%
control("colour", hue=200, name="KAJPLATS")
status(name="KAJPLATS")                    # dict
listen()                                   # blocks; remotePressEvent until Ctrl+C
listen(name="STYRBAR")

# In-memory hub (also: IKEA_MOCK=1 on the CLI)
from mocks import MockHub
hub = MockHub.demo()
discover(hub=hub)
control("on", name="KAJPLATS", hub=hub)
```

Rows are plain dicts (`id`, `name`, `kind`, `reachable`, plus hue/brightness on lights and `battery` on remotes). Lights also have `on`. `control` actions (`on`, `off`, `toggle`, `colour`, `dim`, `white`) apply to lights. Remotes raise `UnsupportedError` and point at `listen`.

Target with `name=` or `device_id=`. If neither is given, the unique device on the hub is used. More than one device requires `--name` or `--id`. `listen` without a target watches every remote.

## What we learned

- Matter lamps ignore hue while off. Power on, then set colour.
- Default on-look for a colour lamp: hue 60, saturation 1.0, brightness 80.
- Remotes are inputs. DIRIGERA does not turn them on/off like a lamp; button presses arrive as websocket `remotePressEvent` (`clickPattern`: `singlePress` / `doublePress` / `longPress`). Many remotes use the same pattern for every physical button (`{id}_1`); this spike reports what the hub sends.
- A dial / scroll wheel (BILRESA E2490 and similar `genericSwitch`) does not emit DIRIGERA websocket events. The hub may still dim a bound lamp; `listen` will stay quiet. `listen --raw` dumps every message so you can see that nothing arrived.

`DIRIGERA_IP` and `DIRIGERA_TOKEN` come from the environment (see `.env.example`). `IKEA_MOCK=1` skips the hub and uses `MockHub.demo()`, which holds KAJPLATS plus the Meeting room, Workshop, and Studio lamps, and STYRBAR and BILRESA remotes.

When `IkeaLights` is using that mock hub, `press` can simulate a STYRBAR or BILRESA click, and `dial` can simulate a BILRESA turn. Both commands return `None` (P1). A client confirms by watching share `event` (P3). Remotes still do not control lamps. `press` queues the same `{id}_1` `remotePressEvent` that `listen` already understands. `dial` publishes a mock share event only: real BILRESA dials do not emit DIRIGERA websocket events. A caller that wants a lamp dimmed sends `dim` separately. On a real hub both commands log an error and leave lamp and event state unchanged.

## Mock remote commands

### Contracts

- `press(name="nil", device_id="nil", click="singlePress", button="nil")` and `dial(brightness, name="nil", device_id="nil")` are one-way Actor methods. They return `None`.
- They run only when the actor hub is `MockHub`.
- `press` targets a remote, accepts `singlePress`, `doublePress`, or `longPress`, and accepts `button` (`on`, `off`, `left`, `right`) only for STYRBAR. The mock websocket payload stays `{id}_1` with `clickPattern`. `button` is not added to that payload.
- `dial` targets BILRESA and accepts brightness 1 to 100. Share `event` is `{"name": "BILRESA", "type": "dialTurn", "id": "<remote-id>", "click": "brightness <n>"}`.
- Neither command writes lamp state or share `device`.
- Confirmation is observation of share `event`.

### State

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> EventPublished: mock press or dial succeeds
    Idle --> Idle: real hub, light target, STYRBAR dial, or invalid input
    EventPublished --> EventPublished: later mock press or dial
    EventPublished --> Idle: listen starts and clears event
```

Lamp state is outside this machine. Mock press and dial leave it unchanged.

### Sequence

```mermaid
sequenceDiagram
    participant Client
    participant IkeaLights
    participant MockHub
    participant Share as share event
    Client->>IkeaLights: press(name=STYRBAR, click=singlePress)
    IkeaLights->>MockHub: press(remote-styrbar, singlePress)
    MockHub-->>IkeaLights: remotePressEvent JSON
    IkeaLights->>Share: parsed event
    Client->>Share: observe event
    Client->>IkeaLights: dial(40, name=BILRESA)
    IkeaLights->>MockHub: dial(remote-bilresa, 40)
    MockHub-->>IkeaLights: dialTurn share event
    IkeaLights->>Share: dialTurn event
    Client->>Share: observe event
```

### CRC cards

| Class | Responsibilities | Collaborators |
| --- | --- | --- |
| `IkeaLights` | Declare mock `press` and `dial` as one-way commands | `IkeaLightsImpl` |
| `IkeaLightsImpl` | Reject a real hub, a light, or a non-BILRESA dial; publish share `event`; leave lamps alone | `MockHub`, `find`, `parse_hub_message` |
| `MockHub` | Queue `{id}_1` press messages for `listen`; build a dial share event without a websocket message | `MockRemote` |
| `MockRemote` | Hold remote identity, name, and model | `MockHub` |
