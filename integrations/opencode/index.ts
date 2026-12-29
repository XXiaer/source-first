// OpenCode V2 local plugin. Deliberately observes no tool content.
import { Plugin } from "@opencode/plugin"
import { spawnSync } from "node:child_process"

function bridge(payload: object): { text?: string } {
  const [python, ...args] = "@argv@"
  const run = spawnSync(python, args, {
    input: JSON.stringify(payload), encoding: "utf8", timeout: 3000, windowsHide: true,
  })
  if (run.status === 0) {
    console.error(run.stderr.trim())
    try { return JSON.parse(run.stdout) } catch { /* failed hook */ }
  }
  console.error("[source-first] bridge unavailable")
  return {}
}

export default Plugin.define({
  id: "source-first",
  async setup(ctx) {
    await ctx.session.hook("context", (event) => {
      const { text } = bridge({ event: "context" })
      if (text) event.system.push({ type: "text", text })
    })
    await ctx.tool.hook("execute.after", (event) => {
      bridge({ event: "execute.after", status: event.status })
    })
  },
})
