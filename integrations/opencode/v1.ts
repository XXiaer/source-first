// V1 hosts load a direct plugin file, without the V2 plugin package.
import { spawnSync } from "node:child_process"

export const SourceFirst = async () => {
  const [python, ...args] = "@argv@"
  const run = spawnSync(python, args, {
    input: JSON.stringify({event: "context"}), encoding: "utf8",
    timeout: 3000, windowsHide: true
  })
  if (run.status !== 0) return {}
  const reminder = JSON.parse(run.stdout).text
  return {
    "experimental.chat.system.transform": async (_input: unknown, output: {system: string[]}) => {
      if (reminder && !output.system.includes(reminder)) output.system.push(reminder)
    }
  }
}
