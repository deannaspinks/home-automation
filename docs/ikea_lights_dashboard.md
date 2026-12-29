# IkeaLights Dashboard page

This note records the read-only Aiko Services Dashboard page for the
`ikea_lights` Actor. The page draws the house from Share. Lamp commands
stay on the CLI and the Actor.

Design principles: P3 (observation is subscription), P5 (discover by
Service name), P6 (the Dashboard is a client of Share), P7 / ADR-022
(presentation shell).

## Contracts

### Actor Share

`IkeaLights` publishes these items. `device`, `devices`, `listening`, and
`event` keep their earlier meaning.

| Item | Shape | When it changes |
| --- | --- | --- |
| `lights` | dict keyed by device id (`share_key`) | start-up `discover`, later `discover`, lamp command, `refresh` of a lamp |
| `remotes` | dict keyed by device id | start-up `discover`, later `discover`, `refresh` of a remote |
| `devices` | list of snapshot rows | `discover`; a `kind` argument filters this list only |
| `device` | last commanded or refreshed row, or `None` | `on` / `off` / `toggle` / `colour` / `dim` / `white` / `refresh` |
| `listening` | bool | `listen` / `stop_listen` |
| `event` | last remote event, or `None` | listen worker |
| `last_error` | `-` or a short diagnostic | hub or command failure; cleared on the next success |

Share paths split on `.`. `share_key` replaces `.` in a device id with `_`.
The original id stays on the row.

Start-up calls `discover()` so a subscriber sees the house without a
client command (P3).

### Plug-in

| Surface | Contract |
| --- | --- |
| Module | `dashboard_plugin` |
| Registry key | `ikea_lights` (Service name and protocol short name) |
| Frame | `IkeaLightsFrame`, a `ServiceFrame` |
| Model | `IkeaLightsPage.rows(cache)` and `legend(cache)` |
| Input | Dashboard `ECConsumer` cache. No second consumer |
| Output | none. The page sends no Actor commands |
| Keys | `H` help. `D` `?` `x` `X` stay with the Dashboard |

Load:

```bash
PYTHONPATH=. aiko_dashboard \
    -p aiko_services.ide.tui.dashboard.plugins \
    -p dashboard_plugin
```

## State

```mermaid
stateDiagram-v2
    [*] --> Boot
    Boot --> HouseReady: discover succeeds
    Boot --> HouseEmpty: discover fails
    HouseReady --> HouseReady: lamp command or refresh
    HouseReady --> Listening: listen
    Listening --> HouseReady: stop_listen
    HouseReady --> HouseReady: remote event
    HouseEmpty --> HouseReady: later discover succeeds
    HouseReady --> PageOpen: Dashboard S on ikea_lights
    PageOpen --> HouseReady: D back
    PageOpen --> PageOpen: Share update redraws rows
```

## Sequence

Start-up snapshot, then a Dashboard subscribe:

```mermaid
sequenceDiagram
    participant Actor as IkeaLights
    participant Hub as DIRIGERA or mock
    participant Dash as Dashboard
    participant Page as IkeaLights page

    Actor->>Hub: connect
    Actor->>Hub: discover snapshots
    Hub-->>Actor: lights and remotes
    Actor->>Actor: Share lights, remotes, devices
    Dash->>Actor: ECConsumer share
    Actor-->>Dash: current replica
    Dash->>Page: S opens ikea_lights
    Page->>Dash: read ec_consumer.cache
    Page->>Page: draw lamp and remote rows
```

A lamp command from the CLI, observed on the page:

```mermaid
sequenceDiagram
    participant CLI as CLI or run_command
    participant Actor as IkeaLights
    participant Hub as DIRIGERA or mock
    participant Page as IkeaLights page

    CLI->>Actor: on name=KAJPLATS
    Actor->>Hub: set power and colour
    Hub-->>Actor: snapshot
    Actor->>Actor: Share device and lights.id
    Actor-->>Page: EC update
    Page->>Page: redraw KAJPLATS on
```

## CRC cards

| Class | Responsibilities | Collaborators |
| --- | --- | --- |
| `IkeaLightsImpl` | Own hub session; publish house Share; apply commands; record `last_error` | Hub, `ECProducer`, listen worker |
| `IkeaLightsPage` | Turn a Share replica into rows, legend, and help; claim `H` | none |
| `IkeaLightsFrame` | Layout, poll the Dashboard cache, embed `LogUI` | `ServiceFrame`, `IkeaLightsPage`, `LogUI` |
| Dashboard | Discover `ikea_lights`, hold the `ECConsumer`, raise the plug-in scene | Registrar, Share |

## Files

- `ikea_actor.py` — start-up discover and Share house
- `dashboard_plugin.py` — read-only page
- `test_ikea.py` — Actor Share tests
- `test_dashboard_plugin.py` — page model tests
