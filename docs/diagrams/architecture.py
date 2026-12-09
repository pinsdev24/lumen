"""Draw docs/images/architecture{,-dark}.svg, the system diagram in the README.

The SVG is generated so both colour schemes stay in step and boxes stay aligned:
edit the layout below and run `python3 docs/diagrams/architecture.py`.
Colours follow the frontend's design tokens (frontend/src/app/globals.css).
"""

from pathlib import Path
from xml.sax.saxutils import escape

W, H = 1600, 860
FONT = "Geist, Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

THEMES = {
    "light": {
        "bg": "#fafaf9", "surface": "#ffffff", "subtle": "#f4f4f2", "border": "#e4e4e0",
        "fg": "#1b1b1a", "muted": "#62625e", "faint": "#9b9b96", "accent": "#5b5bd6",
        "accent_soft": "#ededfb", "line": "#8a8a85",
        "pg": "#336791", "neo": "#018bff", "redis": "#d82c20", "ollama": "#1b1b1a",
    },
    "dark": {
        "bg": "#0b0b0b", "surface": "#161616", "subtle": "#1e1e1e", "border": "#2c2c2a",
        "fg": "#ededeb", "muted": "#a3a39e", "faint": "#6f6f6b", "accent": "#8b8bf0",
        "accent_soft": "#1f1f3a", "line": "#7a7a75",
        "pg": "#6a9fd0", "neo": "#4aa8ff", "redis": "#f0675d", "ollama": "#ededeb",
    },
}


class Svg:
    def __init__(self, t: dict[str, str]) -> None:
        self.t = t
        self.parts: list[str] = []

    def add(self, s: str) -> None:
        self.parts.append(s)

    def text(self, x, y, s, size=13, color="fg", weight=400, anchor="start", mono=False, spacing=0):
        fam = MONO if mono else FONT
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(
            f'<text x="{x}" y="{y}" font-family="{escape(fam)}" font-size="{size}" '
            f'font-weight="{weight}" fill="{self.t[color]}" text-anchor="{anchor}"{ls}>{escape(s)}</text>'
        )

    def box(self, x, y, w, h, fill="surface", stroke="border", r=14, dash=False, width=1):
        d = ' stroke-dasharray="5 5"' if dash else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{self.t[fill]}" '
            f'stroke="{self.t[stroke]}" stroke-width="{width}"{d}/>'
        )

    def dot(self, x, y, color, r=4):
        self.add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{self.t[color]}"/>')

    def chip(self, x, y, label, w=None, accent=False, mono=False):
        w = w or int(len(label) * (7.4 if mono else 7.0) + 22)
        self.box(x, y, w, 26, fill="accent_soft" if accent else "subtle", stroke="border", r=7)
        self.text(x + w / 2, y + 17.5, label, size=12, color="accent" if accent else "fg",
                  anchor="middle", mono=mono)
        return w

    def arrow(self, points, label=None, label_at=None, dash=False, both=False, color="line"):
        d = "M " + " L ".join(f"{x} {y}" for x, y in points)
        da = ' stroke-dasharray="6 5"' if dash else ""
        ms = ' marker-start="url(#arrow-start)"' if both else ""
        self.add(
            f'<path d="{d}" fill="none" stroke="{self.t[color]}" stroke-width="1.5"{da}{ms} '
            f'marker-end="url(#arrow)" stroke-linejoin="round"/>'
        )
        if label:
            lx, ly = label_at
            lines = label.split("\n")
            hpx = 18 * len(lines) + 6
            for i, s in enumerate(lines):
                self.text(lx, ly - hpx / 2 + 17 + 18 * i, s, size=12, color="muted", anchor="middle")

    def svg(self) -> str:
        t = self.t
        defs = (
            "<defs>"
            f'<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0 L10 5 L0 10 z" fill="{t["line"]}"/></marker>'
            f'<marker id="arrow-start" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0 L10 5 L0 10 z" fill="{t["line"]}"/></marker>'
            "</defs>"
        )
        body = "\n".join(self.parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'role="img" aria-label="Lumen system architecture">\n{defs}\n'
            f'<rect width="{W}" height="{H}" fill="{t["bg"]}"/>\n{body}\n</svg>\n'
        )


def card(s: Svg, x, y, w, h, title, subtitle, accent_color, eyebrow):
    s.text(x, y - 14, eyebrow.upper(), size=11, color="faint", weight=600, spacing=1.2)
    s.box(x, y, w, h)
    s.dot(x + 24, y + 30, accent_color, r=5)
    s.text(x + 38, y + 35, title, size=17, weight=600)
    s.text(x + 24, y + 58, subtitle, size=12.5, color="muted")


def draw(theme: str) -> str:
    s = Svg(THEMES[theme])

    # ---- row 1: client, API, messaging, workers
    A = (40, 100, 250, 380)
    B = (360, 100, 290, 380)
    C = (720, 100, 250, 380)
    D = (1040, 100, 520, 380)

    x, y, w, h = A
    card(s, x, y, w, h, "Web app", "Next.js · TypeScript · urql", "accent", "Client")
    for i, label in enumerate(["Ask", "Compare", "Graph", "Pipeline", "Chunks"]):
        s.chip(x + 24 + (i % 3) * 70, y + 86 + (i // 3) * 36, label, w=62)
    s.text(x + 24, y + 186, "Live views", size=12, color="faint", weight=600)
    for i, line in enumerate(["Pipeline stages as they run", "Answers token by token",
                              "Cited passages in pdf.js", "Graph explorer (d3)"]):
        s.text(x + 24, y + 210 + i * 22, "· " + line, size=12.5, color="muted")
    s.box(x + 24, y + 310, w - 48, 46, fill="subtle", r=9)
    s.text(x + w / 2, y + 329, "Static demo build", size=12, anchor="middle", weight=500)
    s.text(x + w / 2, y + 347, "replays a recorded snapshot", size=11.5, color="muted", anchor="middle")

    x, y, w, h = B
    card(s, x, y, w, h, "API", "FastAPI · Strawberry GraphQL", "accent", "API")
    rows = [
        ("POST", "/graphql", "queries and mutations"),
        ("WS", "/graphql", "subscriptions: runEvents,\nquestionEvents"),
        ("POST", "/api/documents", "PDF upload, stored by SHA-256"),
        ("GET", "/api/documents/{id}/file", "PDF for the viewer"),
    ]
    yy = y + 84
    for verb, path, desc in rows:
        bh = 64 if "\n" in desc else 48
        s.box(x + 20, yy, w - 40, bh, fill="subtle", r=9)
        vw = s.chip(x + 30, yy + 10, verb, w=46, accent=True, mono=True)
        s.text(x + 30 + vw + 10, yy + 27, path, size=12, mono=True)
        for i, d in enumerate(desc.split("\n")):
            s.text(x + 30 + vw + 10, yy + 43 + i * 15, d, size=11.5, color="muted")
        yy += bh + 8

    x, y, w, h = C
    card(s, x, y, w, h, "Redis", "Queue and event streams", "redis", "Messaging")
    items = [
        ("arq job queue", "run_pipeline · answer_question"),
        ("Stream per pipeline run", "started · progress · completed"),
        ("Stream per question", "routed · retrieval · token · answered"),
    ]
    for i, (a, b) in enumerate(items):
        yy = y + 84 + i * 72
        s.box(x + 20, yy, w - 40, 60, fill="subtle", r=9)
        s.text(x + 34, yy + 25, a, size=13, weight=500)
        s.text(x + 34, yy + 44, b, size=11.5, color="muted")
    s.text(x + 20, y + 330, "A late subscriber reads from the", size=11.5, color="faint")
    s.text(x + 20, y + 347, "start, so no event is ever missed.", size=11.5, color="faint")

    x, y, w, h = D
    card(s, x, y, w, h, "Worker", "arq · async Python 3.12", "accent", "Workers")
    # ingestion job
    s.box(x + 20, y + 80, w - 40, 128, fill="subtle", r=10)
    s.text(x + 36, y + 104, "Ingestion job", size=13, weight=600)
    s.text(x + w - 36, y + 104, "vector index first, then the graph", size=11.5, color="muted", anchor="end")
    cx = x + 36
    for label in ["parse", "chunk", "embed", "index"]:
        cw = s.chip(cx, y + 118, label, mono=True)
        cx += cw + 18
    cx = x + 36
    for label in ["extract", "resolve", "communities", "summarize"]:
        cw = s.chip(cx, y + 160, label, mono=True, accent=True)
        cx += cw + 18
    # answer job
    s.box(x + 20, y + 222, w - 40, 134, fill="subtle", r=10)
    s.text(x + 36, y + 246, "Answer job", size=13, weight=600)
    s.text(x + w - 36, y + 246, "one trace per answer", size=11.5, color="muted", anchor="end")
    cx = x + 36
    for label in ["route", "retrieve", "generate", "check citations"]:
        cw = s.chip(cx, y + 260, label, mono=True)
        cx += cw + 18
    s.text(x + 36, y + 314, "Retrieval: Vector · Graph local · Graph global · Fused", size=12, color="muted")
    s.text(x + 36, y + 334, "Every strategy returns numbered Postgres chunks.", size=12, color="muted")

    # ---- row 2: storage, models, observability
    P = (360, 620, 290, 190)
    N = (720, 620, 250, 190)
    M = (1040, 620, 250, 190)
    O = (1310, 620, 250, 190)

    x, y, w, h = P
    card(s, x, y, w, h, "Postgres 16", "pgvector · full-text search", "pg", "Storage")
    for i, line in enumerate(["documents, runs, stage events", "chunks + embeddings (HNSW)",
                              "tsvector keyword index (GIN)", "questions: answer, scores, path"]):
        s.text(x + 24, y + 92 + i * 22, "· " + line, size=12.5, color="muted")

    x, y, w, h = N
    card(s, x, y, w, h, "Neo4j 5", "Knowledge graph", "neo", "Graph")
    for i, line in enumerate(["entities + vector index", "relations with weights",
                              "communities and reports", "links back to chunk ids"]):
        s.text(x + 24, y + 92 + i * 22, "· " + line, size=12.5, color="muted")

    x, y, w, h = M
    card(s, x, y, w, h, "Models", "Configured by environment", "ollama", "Models")
    for i, line in enumerate(["Ollama (default, local)", "Claude · OpenAI-compatible",
                              "nomic-embed-text embeddings", "fastembed cross-encoder (ONNX)"]):
        s.text(x + 24, y + 92 + i * 22, "· " + line, size=12.5, color="muted")

    x, y, w, h = O
    s.text(x, y - 14, "OBSERVABILITY", size=11, color="faint", weight=600, spacing=1.2)
    s.box(x, y, w, h, dash=True)
    s.dot(x + 24, y + 30, "faint", r=5)
    s.text(x + 38, y + 35, "Jaeger", size=17, weight=600)
    s.text(x + 24, y + 58, "OpenTelemetry · optional", size=12.5, color="muted")
    for i, line in enumerate(["a trace per pipeline run", "a trace per answer",
                              "route · retrieve · generate", "gen_ai.* token usage"]):
        s.text(x + 24, y + 92 + i * 22, "· " + line, size=12.5, color="muted")

    # ---- arrows, row 1
    ay = 270
    s.arrow([(290, ay - 22), (360, ay - 22)], "GraphQL\nHTTP · WS", (325, ay - 66))
    s.arrow([(360, ay + 22), (290, ay + 22)], "events", (325, ay + 46))
    s.arrow([(650, ay - 22), (720, ay - 22)], "enqueue", (685, ay - 48))
    s.arrow([(720, ay + 22), (650, ay + 22)], "events", (685, ay + 46))
    s.arrow([(970, ay - 22), (1040, ay - 22)], "jobs", (1005, ay - 48))
    s.arrow([(1040, ay + 22), (970, ay + 22)], "events", (1005, ay + 46))

    # ---- data access: API and worker reach both stores through one bus
    bus = 550
    s.add(f'<path d="M 470 480 L 470 {bus} M 1100 480 L 1100 {bus} M 470 {bus} L 1100 {bus}" '
          f'fill="none" stroke="{s.t["line"]}" stroke-width="1.5" stroke-linejoin="round"/>')
    s.arrow([(505, bus), (505, 620)])
    s.arrow([(845, bus), (845, 620)])
    s.text(478, 520, "reads", size=12, color="muted")
    s.text(1092, 520, "reads, writes", size=12, color="muted", anchor="end")
    s.box(600, bus - 13, 150, 26, fill="bg", stroke="bg", r=6)
    s.text(675, bus + 4, "SQLAlchemy · Bolt", size=12, color="muted", anchor="middle")
    s.arrow([(1230, 480), (1230, 620)])
    s.text(1240, 540, "embed · extract", size=12, color="muted")
    s.text(1240, 558, "answer", size=12, color="muted")
    s.arrow([(1450, 480), (1450, 620)], dash=True)
    s.text(1460, 549, "OTLP traces", size=12, color="muted")

    # footer
    s.text(40, H - 24, "Lumen · system architecture", size=12, color="faint", weight=500)
    s.text(W - 40, H - 24, "One docker compose stack · runs locally with no API key", size=12,
           color="faint", anchor="end")
    return s.svg()


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "images"
    for theme in THEMES:
        name = "architecture.svg" if theme == "light" else "architecture-dark.svg"
        (out / name).write_text(draw(theme), encoding="utf-8")
        print("wrote", out / name)
