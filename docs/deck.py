"""Build docs/MandiScreen_Deck.pptx. Every number on a slide is read from the result files; tests/test_deck.py compares the saved deck with a new build.

    python docs/deck.py        needs python-pptx (requirements-extra.txt) and the pictures of docs/screenshots.mjs

Colours, fonts, footer and page number sit in the theme and the two slide layouts, so the look can be changed in one place in PowerPoint.
The original deck of 13 December 2026 is another file and is not touched.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as C
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import readme_numbers as rn  # noqa: E402

OUT, IMG = ROOT / "docs" / "MandiScreen_Deck.pptx", ROOT / "docs" / "img"
SITE = "mitunsivakumar-mandiscreen.static.hf.space"
CROPS = ("onion", "tomato", "potato", "carrot")
# The app's own colours (web/src, :root).
COLOURS = {"dk1": "24121C", "lt1": "FFFFFF", "dk2": "3A0F27", "lt2": "F6F3F5", "accent1": "A3195B", "accent2": "1F86A8", "accent3": "17603C",
           "accent4": "CF5217", "accent5": "E2C9D6", "accent6": "6A5963", "hlink": "A3195B", "folHlink": "6A5963"}
INK, WHITE, PLUM, TINT, PINK, TEAL, GREEN, ORANGE, SKIN, SOFT = (C.TEXT_1, C.BACKGROUND_1, C.TEXT_2, C.BACKGROUND_2, C.ACCENT_1, C.ACCENT_2, C.ACCENT_3, C.ACCENT_4, C.ACCENT_5, C.ACCENT_6)


def pct(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f}%"


# ── The frame: theme, master and two layouts ─────────────────────────────────
class Deck:
    def __init__(self) -> None:
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Inches(13.333), Inches(7.5)
        master = self.p.slide_master
        theme = master.part.part_related_by(RT.THEME)
        xml = theme.blob.decode("utf-8")
        for name, colour in COLOURS.items():
            xml = re.sub(rf"<a:{name}>.*?</a:{name}>", f'<a:{name}><a:srgbClr val="{colour}"/></a:{name}>', xml, flags=re.S)
        xml = re.sub(r'(<a:theme [^>]*?)name="[^"]*"', r'\1name="MandiScreen"', xml, count=1)
        theme._blob = xml.encode("utf-8")
        for layout in list(self.p.slide_layouts):
            if layout.name not in ("Title Slide", "Title Only"):
                self.p.slide_layouts.remove(layout)
        self.dark, self.light = self.p.slide_layouts
        self.dark.name, self.light.name = "Dark: opening and closing", "Light: title and content"
        for page in (master, self.dark, self.light):
            for shape in list(page.placeholders):
                if shape.placeholder_format.type in (13, 15, 16):  # slide number, footer, date: replaced by the frame below
                    shape._element.getparent().remove(shape._element)
        self._place(master.placeholders[0], 0.6, 0.45, 12.1, 0.95, 34, PLUM)
        self._place(master.placeholders[1], 0.6, 1.7, 12.1, 4.9, 16, INK)
        self._place(self.light.placeholders[0], 0.6, 0.45, 12.1, 0.95, 34, PLUM)
        self._place(self.dark.placeholders[0], 0.8, 1.35, 7.2, 1.3, 54, WHITE)
        self._place(self.dark.placeholders[1], 0.8, 2.75, 6.9, 2.0, 24, SKIN)
        self.dark.background.fill.solid()
        self.dark.background.fill.fore_color.theme_color = PLUM
        self._frame()

    @staticmethod
    def _place(shape: Any, x: float, y: float, w: float, h: float, size: int, colour: Any) -> None:
        shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)
        frame = shape.text_frame
        frame.margin_left = frame.margin_right = 0
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE if size == 34 else MSO_ANCHOR.TOP
        body = shape._element.txBody
        old = body.find(qn("a:lstStyle"))
        new = copy.deepcopy(old) if old is not None else body.makeelement(qn("a:lstStyle"), {})
        for child in list(new):
            new.remove(child)
        level = new.makeelement(qn("a:lvl1pPr"), {"marL": "0", "indent": "0", "algn": "l"})
        level.append(level.makeelement(qn("a:buNone"), {}))
        run = level.makeelement(qn("a:defRPr"), {"sz": str(size * 100), "b": "1" if size in (34, 54) else "0"})
        fill = run.makeelement(qn("a:solidFill"), {})
        fill.append(fill.makeelement(qn("a:schemeClr"), {"val": {PLUM: "tx2", INK: "tx1", WHITE: "bg1", SKIN: "accent5"}[colour]}))
        run.append(fill)
        level.append(run)
        new.append(level)
        if old is not None:
            body.replace(old, new)
        else:
            body.insert(1, new)

    def _frame(self) -> None:
        """Footer and page number, drawn once on the light layout."""
        slide = self.p.slides.add_slide(self.light)
        left = text(slide, 0.6, 6.98, 9, 0.3, [("MandiScreen · " + SITE, {})], size=11, colour=SOFT, name="Footer")
        right = text(slide, 11.7, 6.98, 1.0, 0.3, [("0", {})], size=11, colour=SOFT, align=PP_ALIGN.RIGHT, name="Page number")
        run = right._element.txBody.find(f".//{qn('a:r')}")
        run.tag = qn("a:fld")
        run.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
        run.set("type", "slidenum")
        for shape in (left, right):
            self.light.shapes._spTree.append(shape._element)
        ids = self.p.slides._sldIdLst
        self.p.part.drop_rel(ids[0].rId)
        ids.remove(ids[0])

    def slide(self, title: str, notes: str, dark: bool = False) -> Any:
        s = self.p.slides.add_slide(self.dark if dark else self.light)
        s.shapes.title.text_frame.text = title
        s.notes_slide.notes_text_frame.text = notes
        return s


# ── Pieces ───────────────────────────────────────────────────────────────────
def text(slide: Any, x: float, y: float, w: float, h: float, runs: list[tuple[str, dict[str, Any]]], size: int = 16, colour: Any = INK, align: Any = PP_ALIGN.LEFT,
         anchor: Any = MSO_ANCHOR.TOP, name: str = "Text", link: str = "") -> Any:
    """Each run is one paragraph with its own options: size, bold, colour, after. A link goes on the box, so the words keep their colour."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    write(box.text_frame, runs, size, colour, align, anchor)
    if link:
        box.click_action.hyperlink.address = link
    return box


def write(frame: Any, runs: list[tuple[str, dict[str, Any]]], size: int, colour: Any, align: Any, anchor: Any) -> None:
    frame.word_wrap, frame.vertical_anchor = True, anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    for i, (words, o) in enumerate(runs):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.alignment, para.space_after = align, Pt(o.get("after", 4))
        run = para.add_run()
        run.text = words
        run.font.size, run.font.bold = Pt(o.get("size", size)), o.get("bold", False)
        run.font.color.theme_color = o.get("colour", colour)


def card(slide: Any, x: float, y: float, w: float, h: float, runs: list[tuple[str, dict[str, Any]]], fill: Any = TINT, colour: Any = INK, size: int = 15, name: str = "Card",
         number: int | None = None, anchor: Any = MSO_ANCHOR.TOP) -> None:
    box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.name, box.adjustments[0] = name, 0.12 / min(w, h)
    box.fill.solid()
    box.fill.fore_color.theme_color = fill
    box.line.fill.background()
    box.shadow.inherit = False
    left = 0.25
    if number is not None:
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.22), Inches(y + 0.2), Inches(0.46), Inches(0.46))
        dot.name = f"Number {number}"
        dot.fill.solid()
        dot.fill.fore_color.theme_color = PLUM
        dot.line.fill.background()
        dot.shadow.inherit = False
        write(dot.text_frame, [(str(number), {"bold": True, "after": 0})], 16, WHITE, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
        left = 0.85
    write(box.text_frame, runs, size, colour, PP_ALIGN.LEFT, anchor)
    frame = box.text_frame
    frame.margin_left, frame.margin_right, frame.margin_top, frame.margin_bottom = Inches(left), Inches(0.2), Inches(0.22), Inches(0.12)


def picture(slide: Any, file: str, words: str, x: float, y: float, w: float, h: float) -> None:
    """Fills the box from the top of the picture, without stretching it."""
    wide, high = Image.open(IMG / file).size
    pic = slide.shapes.add_picture(str(IMG / file), Inches(x), Inches(y), Inches(w), Inches(h))
    want = w / h
    if wide / high < want:
        pic.crop_bottom = 1 - (wide / want) / high
    else:
        pic.crop_right = 1 - (high * want) / wide
    pic.name = file
    pic._element.nvPicPr.cNvPr.set("descr", words)
    pic.line.color.theme_color, pic.line.width = SKIN, Pt(1)


def chart(slide: Any, kind: Any, box: tuple[float, float, float, float], groups: list[str], series: dict[str, tuple[list[float], Any]], form: str, title: str, words: str,
          top: float | None = None, labels: bool = True, legend: bool = True) -> Any:
    data = CategoryChartData(number_format=form)
    data.categories = groups
    for name, (values, _) in series.items():
        data.add_series(name, values)
    shape = slide.shapes.add_chart(kind, *(Inches(v) for v in box), data)
    shape.name = title
    shape._element.nvGraphicFramePr.cNvPr.set("descr", words)
    c = shape.chart
    c.font.size, c.font.name, c.font.color.theme_color = Pt(14), "+mn-lt", INK
    c.has_title = True
    c.chart_title.text_frame.text = title
    head = c.chart_title.text_frame.paragraphs[0].runs[0].font
    head.size, head.bold, head.name = Pt(16), True, "+mn-lt"
    head.color.theme_color = PLUM
    c.has_legend = legend
    if legend:
        c.legend.position, c.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        c.legend.font.size = Pt(14)
    axis = c.value_axis
    axis.has_major_gridlines, axis.visible, axis.minimum_scale = False, False, 0
    if top:
        axis.maximum_scale = top
    c.category_axis.format.line.color.theme_color = SKIN
    c.category_axis.has_major_gridlines = False
    for made, (_, colour) in zip(c.plots[0].series, series.values(), strict=True):
        if kind == XL_CHART_TYPE.LINE:
            made.smooth = False
            made.format.line.color.theme_color, made.format.line.width = colour, Pt(3)
        else:
            made.format.fill.solid()
            made.format.fill.fore_color.theme_color = colour
    if kind != XL_CHART_TYPE.LINE:
        c.plots[0].gap_width, c.plots[0].overlap = 60, -5
    if labels:
        c.plots[0].has_data_labels = True
        d = c.plots[0].data_labels
        d.number_format, d.number_format_is_linked, d.position = form, False, XL_LABEL_POSITION.OUTSIDE_END
        d.font.size, d.font.bold = Pt(14), True
    return c


def stat(slide: Any, x: float, y: float, w: float, h: float, big: str, small: str, fill: Any = TINT, colour: Any = PINK, words: Any = INK) -> None:
    card(slide, x, y, w, h, [(big, {"size": 40, "bold": True, "colour": colour, "after": 2}), (small, {"size": 15, "colour": words})], fill=fill, name=f"Number: {small[:30]}", anchor=MSO_ANCHOR.MIDDLE)


# ── The slides ───────────────────────────────────────────────────────────────
def build() -> Any:
    f, bench = rn.facts(), json.loads((ROOT / "artifacts/benchmarks.json").read_text(encoding="utf-8"))
    gates = json.loads((ROOT / "artifacts/gates.json").read_text(encoding="utf-8"))["gates"]
    head = {c: rn.headline(f["r"][c]) for c in CROPS}
    onion, methods = f["r"]["onion"], {m["id"]: m for m in f["v"]["methods"]}
    hardest = min(v["deployed_recall"] for v in onion["leave_one_ring_type_out"].values() if isinstance(v, dict))
    boards = f["v"]["crossCheck"]
    live, judged = f["live"], f["judged"]
    names = [c.capitalize() for c in CROPS]
    as_of = {c: dt.date.fromisoformat(f["crops"][c]["asOf"]) for c in CROPS}
    newest = max(as_of.values())
    day = f"{newest.day} {newest:%B %Y}"
    k = Deck()

    s = k.slide("MandiScreen", "One sentence: MandiScreen tells a farmer or a buyer if today's market price looks fair, and says why. Then go straight to the farmer on the next slide.", dark=True)
    s.placeholders[1].text_frame.text = "Is today's price fair? Onion, tomato, potato and carrot, in six Indian states and seven languages."
    text(s, 0.8, 5.3, 7.2, 1.0, [("Free, without a login", {"size": 18, "colour": WHITE}), (SITE, {"size": 18, "colour": SKIN})], name="Link", link=f"https://{SITE}")
    picture(s, "phone-ta.png", "The onion page in Tamil on a phone", 9.1, 0.75, 3.3, 6.0)

    s = k.slide("A farmer gets one number and has to guess", "Start with the person, not the software. The farmer reaches the market and hears one price. Nobody says if it is low, old or fixed. We never claim which one it is; we say when to ask. "
                "Sources: Press Information Bureau release 2345576 for the 41%, Deccan Chronicle, August 2021, for Kurnool.")
    card(s, 0.6, 1.7, 4.6, 4.9, [("41%", {"size": 88, "bold": True, "colour": WHITE, "after": 6}), ("is how much India's average onion price fell in the month to 4 December 2026, from ₹4,656 to ₹2,745 for 100 kg.", {"size": 18, "colour": WHITE, "after": 14}),
                                 ("Press Information Bureau", {"size": 12, "colour": SKIN})], fill=PLUM, name="41%", anchor=MSO_ANCHOR.MIDDLE)
    for i, (t, b) in enumerate([("It can be low", "Markets nearby may pay more. The price board does not say so."), ("It can be old", "Yesterday's price is still on the board."),
                                ("It can be fixed", "A few buyers agreed on it. In 2021 the secretary of Kurnool's market yard told a newspaper that traders usually do this.")]):
        card(s, 5.6, 1.7 + i * 1.67, 7.1, 1.55, [(t, {"size": 20, "bold": True, "colour": PLUM}), (b, {"size": 16})], number=i + 1, name=t)

    s = k.slide("Three questions, answered on one page", "This is the live page for Akole, with real government prices. Read the three boxes from left to right, as a farmer would. The extra after transport is price difference times load, minus the way there and back.")
    picture(s, "home.png", "The onion page: the price at Akole is low today, it moves normally, and three nearby markets pay more after transport", 0.6, 1.65, 6.75, 5.05)
    for i, (t, b) in enumerate([("Is the price low?", "Compared with the 15 nearest markets of the same kind."), ("Can it be trusted?", "Does it still move with the market, or has it gone quiet?"),
                                ("Where is it better?", "Which market pays more after paying for transport.")]):
        card(s, 7.75, 1.65 + i * 1.72, 4.95, 1.6, [(t, {"size": 20, "bold": True, "colour": PLUM}), (b, {"size": 16})], number=i + 1, name=t)

    s = k.slide("How a price becomes an answer", "Follow one price. It arrives with an odd spelling, is cleaned, compared, checked for innocent causes, judged and saved. If there is too little good data it stops, and the app says so.")
    steps = [("Collect", f"The government feed's whole history since 2001: {sum(f['feed'].values()) / 1e6:.1f} million reports."), ("Clean", "One name per market, impossible prices removed."),
             ("Compare", "Each price against the 15 nearest markets."), ("Rule out", "Repeated prices for all crops; rain and supply for onion."),
             ("Judge", f"Wholesale markets: an AI reads {f['inputs']} measurements of the last 25 reports. Farmers' markets: is the board up to date?"), ("Show", "One small file per market, so it opens fast and works offline.")]
    for i, (t, b) in enumerate(steps):
        card(s, 0.6 + (i % 3) * 4.13, 1.7 + (i // 3) * 2.55, 3.85, 2.35, [(t, {"size": 20, "bold": True, "colour": PLUM}), (b, {"size": 16})], number=i + 1, name=t)

    s = k.slide("When buyers fix a price, it goes quiet", "These two charts are drawings, not data. On the left the market goes its own way around its neighbours. On the right the price hardly moves although the others do. Economists call this a variance screen; it was used for fish, petrol and public tenders.")
    near = [20, 21, 23, 22, 24, 26, 25, 27, 26, 24, 23, 25]
    for i, (t, own) in enumerate([("Buyers compete", [19, 22, 22, 23, 23, 27, 24, 28, 25, 25, 22, 26]), ("Buyers have agreed", [18, 18, 18.2, 18, 18.1, 18, 18.2, 18.1, 18, 18, 18.1, 18])]):
        chart(s, XL_CHART_TYPE.LINE, (0.6 + i * 6.2, 1.6, 5.9, 3.7), [str(n) for n in range(1, 13)], {"This market": (own, PINK), "Markets nearby": (near, TEAL)}, "0", t, f"Drawing: {t.lower()}", top=30, labels=False)
    card(s, 0.6, 5.5, 12.1, 1.2, [("The AI looks for that silence, and for a price that follows the others at a fixed step below.", {"size": 18, "bold": True, "colour": PLUM}),
                                  ("Drawn to show the idea, not real data.", {"size": 14, "colour": SOFT})], name="What the AI looks for", anchor=MSO_ANCHOR.MIDDLE)

    s = k.slide("Real government prices, checked against a second source", f"All prices come from the open government feed on data.gov.in. The counts are for the six states. {boards['compared']:,} onion prices were also compared with the state market boards. Prices in this deck go up to {day}.")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, (0.6, 1.6, 7.0, 5.1), names[::-1], {"Reports": ([f["feed"][c] for c in CROPS][::-1], PINK)}, "#,##0", "Price reports since 2001", "Bar chart of price reports for each crop", top=1.2 * max(f["feed"].values()), legend=False)
    stat(s, 7.95, 1.65, 4.75, 1.55, pct(boards["same"], 1), f"of {boards['compared']:,} onion prices were the same on the state boards")
    stat(s, 7.95, 3.38, 4.75, 1.55, f"{sum(live.values()):,}", f"live price series; {sum(judged.values()):,} have enough good data for a verdict")
    stat(s, 7.95, 5.11, 4.75, 1.55, "Every day", "prices, verdicts and charts are renewed")

    s = k.slide("It finds most of the rings we hid", "Nobody publishes a list of proven rings. So we hid rings in real prices of 2025 and 2026 that the AI had never seen, and counted. This shows what it can notice. It does not show that any real market is cheating. "
                "Potato is the weakest: cold-stored potato prices move slowly anyway.")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, (0.6, 1.6, 8.3, 5.1), names, {"Rings found": ([head[c]["critical_recall"] for c in CROPS], PINK), "Flags that were rings": ([head[c]["critical_precision"] for c in CROPS], TEAL)},
          "0%", "Tested on 2025 and 2026 prices", "Rings found and flags that were rings, for each crop", top=1.12)
    low, high = min(head[c]["real_flagged"] for c in CROPS), max(head[c]["real_flagged"] for c in CROPS)
    stat(s, 9.25, 1.65, 3.45, 2.1, f"{pct(low)} to {pct(high)}", "of real prices were flagged")
    card(s, 9.25, 4.0, 3.45, 2.65, [("We planted these rings ourselves", {"size": 18, "bold": True, "colour": WHITE}), ("This shows what MandiScreen can notice, not that any real market is cheating.", {"size": 16, "colour": WHITE})], fill=PLUM,
         name="Planted rings", anchor=MSO_ANCHOR.MIDDLE)

    s = k.slide("It beats the simple methods", "Same test for all three, for onion. The old method only looks at how much a price swings. Our first version had three fixed rules. The AI finds far more of both kinds of ring.")
    shown = [("Old method: price swings", "old", SOFT), ("Our first version: fixed rules", "rule", TEAL), ("MandiScreen AI", "ai", PINK)]
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, (0.6, 1.6, 12.1, 5.1), ["Ring copies the market and pays less", "Ring holds one price"],
          {n: ([methods[i]["ring1"]["v"], methods[i]["ring2"]["v"]], colour) for n, i, colour in shown}, "0%", "Share of hidden rings found, onion", "Share of rings found by three methods", top=1.1)

    s = k.slide("Sellers, buyers and officials each get their own view", "Three real pages. A buyer sees who charges less and whether to stock up. An official sees the whole map and a list that can be shared on WhatsApp. Anyone can follow markets on the phone, without an account.")
    for i, (file, words, t, b) in enumerate([("buyer.png", "Buyer mode for potato at Kolar", "Buying", "Who charges less, with transport, and whether to stock up."), ("map.png", "Map of six states with onion prices", "The whole map", "Every market by its price against its neighbours. One tap shares the list."),
                                             ("case.png", "The box Before suspecting anyone, with checks and the next step", "Before suspecting anyone", "Each warning comes with innocent causes to check first. A person decides.")]):
        x = 0.6 + i * 4.13
        picture(s, file, words, x, 1.65, 3.85, 2.85 if file != "case.png" else 1.6)
        if file == "case.png":
            picture(s, "follow.png", "Your markets, with what changed since the last visit", x, 3.4, 3.85, 0.8)
            text(s, x, 4.27, 3.85, 0.3, [("Your markets: what changed since your last visit.", {"size": 14, "colour": SOFT})], name="Following")
        card(s, x, 4.75, 3.85, 1.95, [(t, {"size": 20, "bold": True, "colour": PLUM}), (b, {"size": 16})], name=t)

    s = k.slide("Fast, tested and free to run", f"Speed was measured on a GitHub machine with one server process and no internet delay. The public site is plain files on free hosting; the server version runs in Docker or with one double-click on Windows. Six gates: {', '.join(g['id'][3:].lower() for g in gates)}.")
    passed = sum(g["result"] == "PASS" for g in gates)
    cells = [(f"{bench['screen_p95_ms']:.0f} ms", "or less for 95 of 100 price checks, with 10 people at once"), (f"{passed} of {len(gates)}", "release gates passed: offline, clean start, repeats, bad input, reproducible, honest scope"),
             (f"{bench['server_peak_mb']:.0f} MB", "of memory at most under load"), ("7", "languages, every page, on any phone"), ("Offline", "opens without a signal after one visit"), ("₹0", "hosting for the public site")]
    for i, (big, small) in enumerate(cells):
        stat(s, 0.6 + (i % 3) * 4.13, 1.7 + (i // 3) * 2.55, 3.85, 2.35, big, small)

    s = k.slide("What it cannot do", "Say this before anyone asks. Kurnool 2021 is the one public report we could test, and the AI did not flag it. A ring that has kept prices low for years becomes the market's own normal.")
    limits = [("Prove anything", "A flag means ask first. No flag does not mean all clear: Kurnool in 2021 was not flagged."), ("Find every kind of ring", f"Only {pct(hardest)} of rings that copy the market are found when that kind is left out of training."),
              ("Judge every market", f"{sum(live.values()) - sum(judged.values())} of {sum(live.values()):,} price series are too short or too patchy. The app says so."), ("Fill gaps in the feed", "Andhra Pradesh reports almost no potato and no carrot. We show the gap.")]
    for i, (t, b) in enumerate(limits):
        card(s, 0.6 + (i % 2) * 6.2, 1.7 + (i // 2) * 2.55, 5.9, 2.35, [(t, {"size": 22, "bold": True, "colour": PLUM}), (b, {"size": 18})], name=t, anchor=MSO_ANCHOR.MIDDLE)

    s = k.slide("What we promised, and where it stands", "The first deck is of 13 December 2026. Changed means we did it another way and say why. The full list with proof is in the README.")
    rows = [("Pick a market, read a label with reasons, see who pays more", "Met", "Live site"), ("More states, longer history, Hindi", "Met", "Six states, since 2001, seven languages"), ("Then potato and tomato", "Met", "Carrot too"),
            ("Arrivals and weather", "Partly met", "Onion only; arrivals for three states"), ("A fixed rule, no AI", "Changed", "The rule missed too many rings"), ("A price check when the page opens", "Changed", "Fetched during the day instead"),
            ("Hardest unseen ring: 40% found", "Missed", f"{pct(hardest)} found"), ("A check against a real, proven ring", "Not shown", "No public list exists")]
    grid = s.shapes.add_table(len(rows) + 1, 3, Inches(0.6), Inches(1.6), Inches(12.1), Inches(5.1))
    grid.name = "Promises"
    table = grid.table
    grid._element.graphic.graphicData.tbl.tblPr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # no style, no grid: the colours below decide
    for i, w in enumerate((6.0, 1.9, 4.2)):
        table.columns[i].width = Inches(w)
    tone = {"Met": GREEN, "Partly met": ORANGE, "Changed": TEAL, "Missed": PINK, "Not shown": PINK}
    for r, row in enumerate([("Promise", "Status", "How"), *rows]):
        table.rows[r].height = Emu(int(Inches(5.1) / (len(rows) + 1)))
        for c, words in enumerate(row):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.theme_color = PLUM if r == 0 else TINT if r % 2 else WHITE
            write(cell.text_frame, [(words, {"bold": r == 0 or c == 1, "after": 0})], 16, WHITE if r == 0 else tone[words] if c == 1 else INK, PP_ALIGN.LEFT, MSO_ANCHOR.MIDDLE)
            cell.vertical_anchor, cell.margin_left = MSO_ANCHOR.MIDDLE, Inches(0.15)

    s = k.slide("Ask about your market", "End on the live page and let someone name a market. What would help most: officials who check flagged markets, so real cases can replace planted ones.", dark=True)
    s.placeholders[1].text_frame.text = "A flag is a reason to ask, not proof."
    text(s, 0.8, 4.0, 7.4, 1.6, [("What would help next", {"size": 20, "bold": True, "colour": WHITE, "after": 8}), ("Officials who check flagged markets, so real cases replace planted ones", {"size": 18, "colour": SKIN, "after": 6}),
                                 ("Native speakers who check the six translations", {"size": 18, "colour": SKIN})], name="Next")
    text(s, 0.8, 5.9, 7.2, 0.45, [(SITE, {"size": 18, "colour": WHITE})], name="Link", link=f"https://{SITE}")
    picture(s, "phone-hi.png", "The potato page in Hindi on a phone", 9.1, 0.75, 3.3, 6.0)

    k.p.core_properties.title, k.p.core_properties.author, k.p.core_properties.subject = "MandiScreen: is today's price fair?", "MandiScreen", f"Prices up to {day}"
    k.p.core_properties.created = k.p.core_properties.modified = dt.datetime.combine(newest, dt.time())
    return k.p


def said(deck: Any) -> list[str]:
    """Everything a reader can see or hear: titles, text, tables, chart values and notes."""
    out = []
    for i, slide in enumerate(deck.slides, 1):
        for shape in slide.shapes:
            if shape.has_text_frame:
                out.append(f"{i} {shape.text_frame.text}")
            if getattr(shape, "has_table", False) and shape.has_table:
                out += [f"{i} {cell.text_frame.text}" for row in shape.table.rows for cell in row.cells]
            if getattr(shape, "has_chart", False) and shape.has_chart:
                out += [f"{i} {x.name} {[round(v, 4) for v in x.values]}" for x in shape.chart.plots[0].series]
        out.append(f"{i} notes: {slide.notes_slide.notes_text_frame.text}")
    return out


if __name__ == "__main__":
    deck = build()
    deck.save(str(OUT))
    print(f"{OUT.relative_to(ROOT)}: {len(deck.slides)} slides, {OUT.stat().st_size / 1024:.0f} KB")
