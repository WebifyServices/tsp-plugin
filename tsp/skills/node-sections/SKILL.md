---
name: node-sections
description: Put a drawing or a picture on a TSP node's card, or keep its facts in tables behind it - states and moves, amounts, timelines, messages between parties, limits, a screen or object. Use with tsp_section_catalog, the preview tool and the write tool it names, whenever you author or improve a plan, carry facts from documents into one, or reach for a long node description. Triggers on "add a section", "draw this node", "show this on the canvas", or "/tsp:node-sections".
---

# tsp:node-sections

The canvas is for seeing. A node's card shows its title and, when you give it one, a drawing or a picture. A
person takes it in at a glance or not at all. Everything you would explain in sentences belongs in
the fields and tables people read after they open the node.

## Decide

Go through the nodes one at a time and ask what a person would sketch on a whiteboard to explain
this one.

- **Nothing, the title says it.** Leave the card plain. This is the right answer for many nodes.
- **Facts to look up**, such as codes, contacts, rules or steps in a row. Write a table with
  `drawing: null`. The card stays plain and the facts wait inside.
- **Something with a shape**: it compares, overlaps, goes together, nears a limit, branches, or looks
  like something. Draw it. One section, one question, one drawing. Look at the catalog's renderers
  first: you name the columns of a table and TSP draws them well at every size. Draw by hand only
  what no renderer can say, such as a real screen, or a path that ends in one of a few places and never
  loops back.
- **Several cards want the same drawing, or another card already draws facts like these.** Never copy
  marks. When the catalog has the page Save a renderer, draw one card, save it as a renderer and draw
  the others with it. They look alike and change together, however many facts each has. To make such a
  card better, improve its renderer.
- **The real thing exists as a picture**, such as the hero on a hero node or an approved design.
  Attach that picture. Draw everything else, because TSP keeps a drawing sharp, themed and in step
  with its facts.

Then cover the words in your mind. If the drawing no longer says anything, it was a list or a
table. Send the facts alone.

## Do

1. Call `tsp_section_catalog` once with the plan's ID and read the records pages, renderers and
   examples included. It also lists the renderers made in this plan.
2. Read the node with `tsp_node_get` for its `order_revision` and sections.
3. Send your input to `tsp_section_preview` and look at the card it returns.
4. Say in one sentence what a person learns from it at a glance. If that isn't the point of the
   node, change the drawing and look again.
5. Send the same input to the write tool. A refusal names the mark and the repair: fix that, and
   use a fresh operation ID.

A table holds facts and calls nobody. When only the person can fill a cell, leave it `null` and ask on
the plan, as [Worker lifecycle](../../docs/application-sessions.md) says, with options that write
their answer into the cell.

Keep each fact in one place. Leave out of the description what a section holds. Don't redraw the
node's children, links, criteria or status: the canvas already shows them.
