# Birdy device management API (version 1)

## Two ports

| Port | What | Who may use it |
|---|---|---|
| 8080, HTTP | The page and its existing addresses, unchanged, plus `GET /api/v1/info` | Anyone on the network |
| 8443, HTTPS | Everything else below | Needs a key, except where noted |

Passwords and keys only ever travel over 8443. Never accept them on 8080, and answer 404 there for the 8443 addresses.

**Certificate:** Birdy makes its own at install time (EC P-256, valid 20 years, private key readable only by Birdy's user) and keeps it for good. The Manager remembers the certificate's SHA-256 at pairing and refuses any other, so a new certificate means pairing again. Updates must not replace it. Birdy's clock can be wrong, so set the start date to 2020-01-01. TLS 1.2 or later.

## General rules

- Requests with a body are `POST` with `Content-Type: application/json`, at most 4 KB. Anything else gets 400 `bad_request`.
- The key goes in `Authorization: Bearer <key>`. Missing or wrong: 401 `unauthorized`.
- Every reply is JSON with `Cache-Control: no-store`. Clients ignore fields they don't know.
- Success is 200. Actions that finish later answer 202 at once, then start about 2 seconds later so the reply gets out.
- Errors are `{"error": "<code>", "message": "<one plain sentence for the user>"}`.
- No CORS headers.

| Code | HTTP | Meaning |
|---|---|---|
| `bad_request` | 400 | Malformed or invalid |
| `unauthorized` | 401 | No key, or a wrong or removed one |
| `pairing_closed` | 403 | Pairing isn't open |
| `not_found` | 404 | No such address or network |
| `in_use` | 409 | That network is the one in use |
| `busy` | 409 | A Wi-Fi change or an update is running |
| `too_many` | 429 | Too many wrong passwords |
| `failed` | 500 | It went wrong; `message` says how |

## Who is this

`GET http://<birdy>:8080/api/v1/info`: no key, and it must never wake the camera.

```json
{"device": "birdy", "api": 1, "id": "3f9c0a7be1d24c55", "name": "Birdy", "version": "1.1.0", "admin_port": 8443}
```

`id` is 16 random hex digits made once at install and never changed. `version` comes from a `VERSION` file in the repository. The Manager treats a Birdy without this address as old software.

## Pairing

`GET /api/v1/pair` (8443, no key)

```json
{"open": true, "seconds_left": 87}
```

`seconds_left` is null when there is no time limit.

`POST /api/v1/pair` (8443, no key) with `{"name": "OpenFlight Manager"}`

```json
{"key": "<64 hex digits>", "id": "3f9c0a7be1d24c55", "name": "Birdy"}
```

- Pairing is open for 120 seconds after power-on, counted from when the service first starts in that boot. Remember that start in `/run`, so restarting the service doesn't reopen it.
- A Birdy that has never been paired and has no web password stays open until one of the two happens.
- One successful pairing closes it until the next power-on.
- Otherwise: 403 `pairing_closed`.
- Keys come from `secrets.token_hex(32)`. Store only their SHA-256, with the name and date, and compare with `hmac.compare_digest`. Keep up to 8 and drop the oldest.

`POST /api/v1/unpair` with `{}` removes the key it was sent with and answers `{"ok": true}`.

## System

`GET /api/v1/system`

```json
{"id": "3f9c0a7be1d24c55", "name": "Birdy", "version": "1.1.0", "commit": "f3ff8e8", "hostname": "openflight-birdy", "model": "Raspberry Pi 3 Model B Plus Rev 1.3", "temp_c": 52.1, "uptime_s": 1234}
```

`POST /api/v1/system/restart` with `{}` restarts the Pi. 202 `{"ok": true}`

`POST /api/v1/system/shutdown` with `{}` shuts the Pi down. 202 `{"ok": true}`

## Updates

`GET /api/v1/update`

```json
{"state": "idle", "version": "1.1.0", "latest": "1.2.0", "available": true, "message": ""}
```

- `state` is `idle`, `checking`, `updating`, `done` or `failed`. `done` and `failed` stay until the next check or update, also after a restart.
- `latest` is null until a check has worked. `message` is a sentence for the user, such as why it failed.

`POST /api/v1/update/check` with `{}`. 202 `{"ok": true}`; read the result from `GET /api/v1/update`.

`POST /api/v1/update/start` with `{}`. 202 `{"ok": true}`, or 409 `busy`.

## Wi-Fi

`GET /api/v1/wifi`

```json
{
  "mode": "client",
  "ssid": "Home",
  "signal": 71,
  "wired": false,
  "networks": [{"ssid": "Home", "priority": 0}, {"ssid": "OpenFlight", "priority": 0}],
  "job": null
}
```

- `mode` is `client`, `hotspot` (Birdy's own network) or `none`. `ssid` and `signal` (0 to 100) are null when they don't apply.
- `wired` is true when a network cable gives Birdy an address.
- `networks` lists every saved network except Birdy's own hotspot. Passwords are never returned.
- `job` is the last join since power-on, or null:

```json
{"ssid": "OpenFlight", "state": "waiting", "error": null, "message": ""}
```

`state` is `waiting` (not in range yet), `joining`, `joined` or `failed`. `error` is null, `out_of_range`, `wrong_password`, `no_address` or `other`.

`GET /api/v1/wifi/scan` takes up to 15 seconds.

```json
{"networks": [{"ssid": "Home", "signal": 71, "secure": true}]}
```

Strongest first, each name once, without Birdy's own.

`POST /api/v1/wifi/save` with `{"ssid": "OpenFlight", "password": "secret123", "priority": 0}`

- Saves a network without switching. Replaces a saved one with the same name. `{"ok": true}`
- `password` is null for an open network. Otherwise 8 to 63 printable characters, or 64 hex digits.
- `ssid` is 1 to 32 bytes of UTF-8, and never Birdy's own hotspot name.
- `priority` is optional, a whole number from -100 to 100, default 0. It becomes NetworkManager's autoconnect priority.
- The network in use may be saved again, for a new password. That must not drop the connection.

`POST /api/v1/wifi/join` with `{"ssid": "OpenFlight", "wait_s": 120}`

- Joins a saved network. 202 `{"ok": true}`, 404 `not_found` if it isn't saved, 409 `busy` during another join.
- `wait_s` is optional, 0 to 300, default 0. Birdy stays where it is and looks for the network about every 5 seconds, then switches as soon as it appears. The Manager uses this just before the Pi 5 turns on its hotspot. If the network never appears, the job fails with `out_of_range` and Birdy stays where it was.
- After switching, Birdy has 45 seconds to connect and get an address. If that fails, it goes back to the network it had, then to any other known one, then to its own hotspot. The user must never be locked out.
- If the network it is on disappears while it waits, it keeps looking for the wanted one until `wait_s` runs out, and only then falls back.
- Already on that network: answer 202 and set the job to `joined` right away.

`POST /api/v1/wifi/forget` with `{"ssid": "Home"}`: `{"ok": true}`, 404 `not_found`, or 409 `in_use`.

## Birdy's own web page

`POST /api/v1/password` with `{"password": "..."}` sets the web password (8 or more characters). Without a key it is only allowed while pairing is open and no password is set. Afterwards it needs a key. `{"ok": true}`

`POST /api/v1/login` (no key) with `{"password": "..."}` gives `{"key": "..."}`, a key like the pairing one that expires after 30 days and doesn't count toward the 8. A wrong password gets 401 `unauthorized`. After 5 wrong ones in a row: 429 `too_many` for 60 seconds. Store the password only as an `hashlib.scrypt` hash with a salt.

## Finding it

- Announce `_birdy._tcp`, port 8080, with TXT records `id=<id>` and `api=1`.
- Birdy keeps whatever hostname its Pi has. Find it by the announcement above, or by an address the user gives; don't assume `openflight-birdy.local`.

## Reserved

`GET /api/v1/status` and `GET /api/v1/putts` on port 8080 are for OpenFlight and come later.

## Notes on this version

- `seconds_left` is 0 when pairing is closed.
- `POST /api/v1/update/check` also answers 409 `busy` during a join or an update. Restart and shut down answer 409 `busy` during an update.
- If a join finds the network but the wait ran out while Birdy was on its own Wi-Fi, where it may not be able to look around, Birdy tries the network once before it gives up.
- Port 8080 answers 404 to `GET /api/v1/info` until `install-admin.sh` has been run.
- `GET /` on 8443 is the settings page, not part of the API.
