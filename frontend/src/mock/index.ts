import type { QueryClient } from "@tanstack/react-query"
import type { Client } from "@/client/client"

import { mockAdapter } from "./adapter"
import { mutate, onChange, settle, settleDue, world } from "./world"

/** Serve every API call from the mock, and refresh what is on screen when the mock data
 * changes, in this tab or another one. */
export function installMock(client: Client, queryClient: QueryClient) {
  // On every request rather than on `instance.defaults`: the generated client's setConfig
  // replaces that object, so a default set there never reaches axios.
  client.instance.interceptors.request.use((config) => {
    config.adapter = mockAdapter
    return config
  })
  onChange(() => {
    queryClient.invalidateQueries()
  })
  // The checks worker: a run that has played out gets its outcome, even with no page asking.
  setInterval(() => {
    if (settleDue(world())) mutate(settle)
  }, 500)
}
