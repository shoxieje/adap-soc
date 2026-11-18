---
wordmark: Agentic KYC/AML
language: vi
tokens: frontend/src/index.css
requirements: docs/product/prd.md
watermark: MẪU / SPECIMEN – SYNTHETIC
---

# Brand

What every screen and every wireframe looks and sounds like. Owner: Lead. The frontmatter above and the
parts marked **checked** are what a wireframe checker enforces; the wireframes are in
[wireframes/](wireframes/).

## Name

- The wordmark is the text **Agentic KYC/AML**, set in the UI font at medium weight. There is no
  logo image. **checked**
- The product is two flows, shown in this order and given equal weight: **KYC** (an applicant is
  onboarded) and then **AML** (their transactions are monitored). Navigation, the wireframe set
  and the demo all follow that order.

## Colour

- Monochrome. Black, white and greys carry the whole interface.
- The only colours are the three outcome dots (GREEN, AMBER, RED) and the destructive red on an
  action that cannot be undone. Colour therefore always means risk or danger, never decoration.
- An outcome is never shown by colour alone: the dot always sits next to its word.
- Values live in one place, `frontend/src/index.css` (`:root` and `.dark`). Nothing else defines
  a colour. Wireframes load `docs/design/wireframes/tokens.css`, which is generated from that
  file. **checked**

## Type and shape

- System fonts (`--font-sans`, `--font-mono`), so Vietnamese renders natively and nothing loads.
  No other font family. **checked**
- One radius, 6px (`--radius`), on every control, card and placeholder.
- Hierarchy comes from size, weight and space, not from colour or borders. One primary button
  per screen.

## Voice

- **Vietnamese first.** All applicant and staff copy is Vietnamese. English stays only for terms
  the industry keeps in English (KYC, AML, CCCD, OCR). **checked** (`lang="vi"`)
- Plain and short. Address the applicant as "bạn". Say what to do next, not what went wrong
  inside the system.
- Guidance is specific: "Ảnh bị loá, hãy nghiêng thẻ" and not "Ảnh không hợp lệ".
- A risk failure gets generic wording. No score, threshold or failing check name is ever shown to
  an applicant (FR-6, S-9).
- Anything an LLM wrote is labelled "Do AI viết, không có giá trị quyết định" (FR-11).

## Layout

- Applicant screens are designed for a phone first (390px wide), one task per screen, the
  primary action at the bottom.
- Staff screens (reviewer, admin) are designed for a desktop (1280px wide): a queue on the left,
  the case on the right.

## Images

- No real person, card or ID number, in a wireframe or anywhere else. Camera views and photos
  are grey placeholders with a label.
- Any drawing of a CCCD uses our own layout and carries the visible watermark
  "MẪU / SPECIMEN – SYNTHETIC". **checked**

## Never

- A second accent colour, a gradient or a shadow used for emphasis.
- A colour, font or radius written as a literal value instead of a token.
- Copy that blames the applicant or reveals why a risk check failed.
