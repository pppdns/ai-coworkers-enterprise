---
name: caffeinate-kill
description: 'Stop the background `caffeinate -disu` that /caffeinate started. User-invoked only; macOS.'
disable-model-invocation: true
---

Stop the `caffeinate -disu` process that `/caffeinate` started: `pkill -f '^caffeinate -disu'`. Leave other `caffeinate` processes alone. Then check with `pgrep -fl caffeinate` and tell me the result.
