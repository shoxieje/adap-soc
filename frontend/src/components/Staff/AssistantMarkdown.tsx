import { Link } from "@tanstack/react-router"
import { ArrowUpRight } from "lucide-react"
import { LegalRef, RefText, RuleRef } from "@/components/References/RefText"
import type { References } from "@/components/References/references"
import { cn } from "@/lib/utils"
import {
  type InlineNode,
  parseInlineNodes,
  parseMarkdownBlocks,
} from "./assistantState"

function currentOrigin(): string | undefined {
  return typeof window !== "undefined" ? window.location.origin : undefined
}

const LINK_CLASS =
  "inline-flex items-baseline gap-0.5 underline underline-offset-4 hover:text-muted-foreground"

function InlineNodes({
  nodes,
  refs,
}: {
  nodes: InlineNode[]
  refs?: References
}) {
  return (
    <>
      {nodes.map((node, i) => {
        const key = `${node.kind}-${i}`
        if (node.kind === "bold") {
          return (
            <strong key={key} className="font-semibold text-foreground">
              <InlineNodes nodes={node.children} refs={refs} />
            </strong>
          )
        }
        if (node.kind === "italic") {
          return (
            <em key={key} className="italic text-muted-foreground">
              <InlineNodes nodes={node.children} refs={refs} />
            </em>
          )
        }
        if (node.kind === "legalRef") {
          return <LegalRef key={key} legal={node.legal} label={node.value} />
        }
        if (node.kind === "ruleRef") {
          return <RuleRef key={key} rule={node.rule} />
        }
        if (node.kind === "code") {
          return (
            <code
              key={key}
              className="rounded-sm bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground"
            >
              <RefText text={node.value} refs={refs} />
            </code>
          )
        }
        if (node.kind === "link") {
          if (node.external) {
            return (
              <a
                key={key}
                href={node.href}
                target="_blank"
                rel="noopener noreferrer"
                className={LINK_CLASS}
              >
                <span>
                  <InlineNodes nodes={node.children} refs={refs} />
                </span>
                <ArrowUpRight
                  aria-hidden="true"
                  className="inline size-3 shrink-0 translate-y-0.5"
                />
              </a>
            )
          }
          return (
            <Link
              key={key}
              {...(node.href.startsWith("#")
                ? { to: ".", search: true, hash: node.href.slice(1) }
                : { href: node.href })}
              className={LINK_CLASS}
            >
              <span>
                <InlineNodes nodes={node.children} refs={refs} />
              </span>
            </Link>
          )
        }
        return <span key={key}>{node.value}</span>
      })}
    </>
  )
}

/** Safe in-house Markdown renderer: no raw HTML, links restricted to `https:` and same-origin, cited rule ids linked via `RuleRef`. */
export function AssistantMarkdown({
  content,
  refs,
  className,
}: {
  content: string
  refs?: References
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
              <InlineNodes
                refs={refs}
                nodes={parseInlineNodes(
                  block.text,
                  origin,
                  refs?.citedRules,
                  refs?.citedLegal,
                )}
              />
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
                  <InlineNodes
                    refs={refs}
                    nodes={parseInlineNodes(
                      line,
                      origin,
                      refs?.citedRules,
                      refs?.citedLegal,
                    )}
                  />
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
              <code>
                <RefText text={block.code} refs={refs} />
              </code>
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
                  <InlineNodes
                    refs={refs}
                    nodes={parseInlineNodes(
                      item.text,
                      origin,
                      refs?.citedRules,
                      refs?.citedLegal,
                    )}
                  />
                </li>
              ))}
            </Tag>
          )
        }
        return (
          <p key={key}>
            <InlineNodes
              refs={refs}
              nodes={parseInlineNodes(
                block.text,
                origin,
                refs?.citedRules,
                refs?.citedLegal,
              )}
            />
          </p>
        )
      })}
    </div>
  )
}
