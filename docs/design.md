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
