import { queryOptions } from "@tanstack/react-query"

import { AssistantService, type LegalNode } from "@/client"

export function lawDocumentQuery(docId: string) {
  return queryOptions({
    queryKey: ["legal-document", docId],
    queryFn: async () =>
      (await AssistantService.readLaw({ path: { doc_id: docId } })).data,
    retry: false,
  })
}

export function provisionChildren(nodes: readonly LegalNode[]) {
  const byParent = new Map<string, LegalNode[]>()
  for (const node of nodes) {
    if (!node.parent) continue
    const children = byParent.get(node.parent)
    if (children) children.push(node)
    else byParent.set(node.parent, [node])
  }
  return byParent
}

export function provisionMarker(node: LegalNode): string {
  const label = node.label.slice(node.label.lastIndexOf(" ") + 1)
  return `${label}${node.kind === "clause" ? "." : ")"}`
}

export function provisionOpening(
  node: LegalNode,
  children: readonly LegalNode[],
): string {
  // The corpus keeps each provision verbatim, including its separately addressable children.
  const first = children[0]
  if (first?.kind !== "point" && first?.kind !== "clause") return node.text
  const start = node.text.indexOf(`${provisionMarker(first)} ${first.text}`)
  return start < 0 ? node.text : node.text.slice(0, start).trimEnd()
}

export function showProvisionSource(
  node: LegalNode,
  articlePage: number | undefined,
): boolean {
  return node.kind === "article" || node.source_page !== articlePage
}
