// The one-page market report (server/report.py fills it in). Wording and colours are the app's.
#let d = json(bytes(sys.inputs.data))
#let plum = rgb("#3a0f27")
#let soft = rgb("#6b5f66")
#let edge = 0.6pt + rgb("#d9cfd5")
#let tones = (good: rgb("#1c6b46"), bad: rgb("#a3301a"), plain: plum)

#set document(title: d.name + ", " + d.title, author: "MandiScreen")
#set page(paper: "a4", margin: (x: 17mm, top: 14mm, bottom: 13mm))
#set text(font: ("Anek Latin", "Anek Tamil", "Anek Devanagari", "Anek Telugu", "Anek Kannada", "Anek Malayalam"), size: 9.6pt, fill: rgb("#241a20"), lang: d.lang)
#set par(leading: 0.62em, spacing: 0.8em)
#show heading: it => block(above: 1.1em, below: 0.55em, text(size: 11pt, weight: 700, fill: plum, it.body))

#block(fill: plum, radius: 5pt, width: 100%, inset: (x: 12pt, y: 9pt), text(fill: white, grid(columns: (1fr, auto, auto), gutter: 14pt, text(weight: 700)[MandiScreen], d.title, d.date)))
#block(above: 1.1em, below: 0.7em, text(size: 19pt, weight: 700, fill: plum, top-edge: "ascender", bottom-edge: "descender", d.name))
#text(fill: soft, d.where)

#table(columns: (auto, 1fr), stroke: (x, y) => (bottom: edge), inset: (x: 0pt, y: 5pt), column-gutter: 16pt, ..d.rows.map(r => ([#r.at(0)], text(weight: 700, r.at(1)))).flatten())

#grid(columns: (1fr, 1fr), gutter: 10pt, ..d.answers.map(a => block(stroke: edge, radius: 5pt, inset: 10pt, width: 100%)[
  #text(fill: soft, a.ask)
  #block(above: 0.7em, below: 0.7em, text(size: 13pt, weight: 700, fill: tones.at(a.tone), a.say))
  #a.more
]))

#d.reasons

#if d.chart.drawing != none [
  = #d.chart.title
  #let c = d.chart.drawing
  #let tall = 46mm
  #grid(columns: (13mm, 1fr), column-gutter: 2mm, row-gutter: 1.5mm,
    box(height: tall, width: 100%, for m in c.marks { place(top + right, dy: m.at * tall - 3pt, text(size: 7.6pt, fill: soft, m.text)) }),
    image(bytes(c.svg), format: "svg", width: 100%, height: tall, fit: "stretch"),
    [], text(size: 7.6pt, fill: soft, grid(columns: (1fr, auto), c.from, c.to)),
  )
  #let mark(color, body) = if body != "" { box(baseline: 1pt, rect(width: 10pt, height: 7pt, fill: color, radius: 1.5pt)) + h(4pt) + body + h(12pt) }
  #text(size: 8.4pt, fill: soft)[#mark(rgb("#a3195b"), d.chart.legend.at(0)) #mark(rgb("#7b7480"), d.chart.legend.at(1)) #mark(rgb("#f3e3ec"), d.chart.legend.at(2)) #mark(rgb("#f0dfc4"), d.chart.legend.at(3))]
]

#if d.clues != none [
  = #d.clues.title
  #table(columns: (1fr, auto, auto), align: (left, right, right), stroke: (x, y) => (bottom: edge), inset: (x: 0pt, y: 4.4pt), column-gutter: 18pt,
    table.header(..d.clues.head.map(h => text(size: 8.4pt, fill: soft, h))),
    ..d.clues.rows.map(r => ([#r.at(0)], text(weight: 700, r.at(1)), [#r.at(2)])).flatten())
  #for n in d.clues.notes [ #strong(n) \ ]
  #text(fill: soft, d.clues.foot)
]

#let lines(part) = [
  = #part.title
  #list(marker: text(fill: soft)[•], ..part.lines)
]
#v(0.5em)
#if d.next != none { grid(columns: (1fr, 1fr), gutter: 14pt, lines(d.next), lines(d.others)) } else { lines(d.others) }

#v(1fr)
#block(fill: rgb("#f7f0f4"), radius: 5pt, inset: 9pt, width: 100%, strong(d.ask))
#text(size: 8pt, fill: soft, d.foot.join(". ") + ".")
