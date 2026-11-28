---
name: caffeinate
description: 'Keep the Mac awake, and the lock screen away, during a long task with `caffeinate -disu` in the background. User-invoked only; macOS.'
disable-model-invocation: true
---

Run `caffeinate -disu` in the background, so the Mac stays awake while a long task runs. If I gave a duration, add `-t <seconds>`.

`-u` declares the user active, so the lock screen doesn't come. `-di` alone keeps the hardware awake, but the Mac still locks, and SSH-signed commits then fail ([LEARNINGS](../../LEARNINGS.md#commits-fail-with-agent-refused-operation-while-the-mac-is-locked)).

Tell me it's running and that `/caffeinate-kill` stops it.
