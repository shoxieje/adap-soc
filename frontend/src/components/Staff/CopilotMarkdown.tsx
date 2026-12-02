import { ArrowUpRight } from "lucide-react"

import { cn } from "@/lib/utils"
import {
  type InlineNode,
  parseInlineNodes,
  parseMarkdownBlocks,
} from "./copilotState"

function currentOrigin(): string | undefined {
  return typeof window !== "undefined" ? window.location.origin : undefined
}

function InlineNodes({ nodes }: { nodes: InlineNode[] }) {
  return (
    <>
      {nodes.map((node, i) => {
        const key = `${node.kind}-${i}`
        if (node.kind === "bold") {
          return (
            <strong key={key} className="font-semibold text-foreground">
              <InlineNodes nodes={node.children} />
            </strong>
          )
        }
        if (node.kind === "italic") {
          return (
            <em key={key} className="italic text-muted-foreground">
              <InlineNodes nodes={node.children} />
            </em>
          )
        }
        if (node.kind === "code") {
          return (
            <code
              key={key}
              className="rounded-sm bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground"
            >
              {node.value}
            </code>
          )
        }
        if (node.kind === "link") {
          return (
            <a
              key={key}
              href={node.href}
              target={node.external ? "_blank" : undefined}
              rel={node.external ? "noopener noreferrer" : undefined}
              className="inline-flex items-baseline gap-0.5 underline underline-offset-4 hover:text-muted-foreground"
            >
              <span>
                <InlineNodes nodes={node.children} />
              </span>
              {node.external && (
                <ArrowUpRight
                  aria-hidden="true"
                  className="inline size-3 shrink-0 translate-y-0.5"
                />
              )}
            </a>
          )
        }
        return <span key={key}>{node.value}</span>
      })}
    </>
  )
}

/** Safe in-house Markdown renderer: no raw HTML, links restricted to `https:` and same-origin. */
export function CopilotMarkdown({
  content,
  className,
}: {
  content: string
  className?: string
}) {
  const blocks = parseMarkdownBlocks(content)
  const origin = currentOrigin()

  return (
    <div
      className={cn(
        "flex flex-col gap-2.5 text-sm leading-relaxed break-words [overflow-wrap:anywhere] text-foreground",
        className,
      )}
    >
      {blocks.map((block, idx) => {
        const key = `${block.kind}-${idx}`
        if (block.kind === "heading") {
          const Tag = block.level === 1 ? "h2" : "h3"
          return (
            <Tag
              key={key}
              className={cn(
                "mt-1 font-medium tracking-tight text-foreground",
                block.level === 1 ? "text-base" : "text-sm",
              )}
            >
              <InlineNodes nodes={parseInlineNodes(block.text, origin)} />
            </Tag>
          )
        }
        if (block.kind === "blockquote") {
          return (
            <blockquote
              key={key}
              className="border-l-2 border-border pl-3.5 text-muted-foreground"
            >
              {block.lines.map((line, lIdx) => (
                <p key={`${key}-${lIdx}`}>
                  <InlineNodes nodes={parseInlineNodes(line, origin)} />
                </p>
              ))}
            </blockquote>
          )
        }
        if (block.kind === "code") {
          return (
            <pre
              key={key}
              className="overflow-x-auto rounded-md border bg-muted/40 p-3 font-mono text-xs text-foreground"
            >
              <code>{block.code}</code>
            </pre>
          )
        }
        if (block.kind === "list") {
          const Tag = block.ordered ? "ol" : "ul"
          return (
            <Tag
              key={key}
              className={cn(
                "space-y-1 pl-5",
                block.ordered ? "list-decimal" : "list-disc",
              )}
            >
              {block.items.map((item, j) => (
                <li
                  key={`${key}-${j}`}
                  style={
                    item.level > 0
                      ? { marginLeft: `${item.level * 16}px` }
                      : undefined
                  }
                  className="marker:text-muted-foreground"
                >
                  <InlineNodes nodes={parseInlineNodes(item.text, origin)} />
                </li>
              ))}
            </Tag>
          )
        }
        return (
          <p key={key}>
            <InlineNodes nodes={parseInlineNodes(block.text, origin)} />
          </p>
        )
      })}
    </div>
  )
}
