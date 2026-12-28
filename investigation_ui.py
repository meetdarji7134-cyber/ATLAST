"""Server-rendered evidence investigation and calculator interface."""

from html import escape
from urllib.parse import urlencode, urlsplit

from investigations import CLASSIFICATIONS, NAV_ITEMS


def _e(value):
    return escape(str(value), quote=True)


def _href(path, context, **changes):
    return _e(f"{path}?{urlencode(context | changes)}")


def _source_link(url, context):
    if not url:
        return ""
    if url in ("/lab", "/global", "/decisions", "/ontology", "/evaluation"):
        return f'<a href="{_href(url, context)}">Open workspace</a>'
    parsed = urlsplit(url)
    if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
        return f'<a href="{_e(url)}" rel="noopener noreferrer">Open source</a>'
    return ""


def _render_result(result, context, question=""):
    sources = result["citations"]
    numbers = {item["id"]: index for index, item in enumerate(sources, start=1)}
    messages = {
        "answered": "Analysis",
        "retrieved": "Matching evidence",
        "abstained": "Insufficient evidence",
    }
    heading = messages[result["status"]]
    claims = []
    for claim in result["claims"]:
        references = " ".join(
            f'<a href="#citation-{numbers[id_]}" aria-label="Citation {numbers[id_]}">[{numbers[id_]}]</a>'
            for id_ in claim["citation_ids"] if id_ in numbers
        )
        label = CLASSIFICATIONS.get(claim["kind"], CLASSIFICATIONS["unverified"])
        claims.append(f'<article><p><strong>{_e(label)}</strong></p>'
                      f'<p>{_e(claim["text"])} {references}</p></article>')
    citation_items = []
    for source in sources:
        index = numbers[source["id"]]
        availability = f' · T+{source["available_hour"]}h' if "available_hour" in source else ""
        metadata = _e(CLASSIFICATIONS.get(source["kind"], CLASSIFICATIONS["unverified"])) + availability
        timestamps = "".join(
            f' · {label} <time datetime="{_e(source[field])}">{_e(source[field])}</time>'
            for field, label in (("published_at", "Published"), ("available_at", "Known at"),
                                 ("effective_at", "Effective")) if source.get(field)
        )
        source_link = _source_link(source.get("url"), context)
        digest = f' · <code title="{_e(source["digest"])}">{_e(source["digest"][:12])}</code>' if source.get("digest") else ""
        citation_items.append(f"""
          <li id="citation-{index}">
            <strong>{_e(source["title"])}</strong>
            <p>{metadata}{timestamps}{digest}</p>
            <blockquote>{_e(source["excerpt"])}</blockquote>
            {source_link}
          </li>""")
    citations = f'<h3>Traceable sources</h3><ol>{"".join(citation_items)}</ol>' if citation_items else ""
    scope = result.get("scope")
    review = result.get("confidence")
    provenance = ""
    if scope and review:
        provenance = (
            f'<p><strong>{_e(review.replace("-", " ").capitalize())}</strong> · '
            f'T+{_e(scope["hours"])}h · <time datetime="{_e(scope["as_of"])}">{_e(scope["as_of"])}</time></p>'
        )
    if question:
        provenance = f'<p><strong>{_e(question)}</strong></p>' + provenance
    notices = "".join(f'<p>{_e(note)}</p>' for note in result.get("thread_notes", ()))
    claim_texts = {claim["text"] for claim in result["claims"]}
    unknowns = "".join(f'<li>{_e(text)}</li>' for text in result.get("unknowns", ()) if text not in claim_texts)
    unknowns = f'<h3>What remains uncertain</h3><ul>{unknowns}</ul>' if unknowns else ""
    advice = f'<p><strong>Next investigation</strong> · {_e(result["next_investigation"])}</p>' if result.get("next_investigation") else ""
    assumptions = result.get("assumptions", {})
    trace = result.get("calculation")
    trace_block = ""
    if assumptions and trace:
        fields = assumptions.get("inputs", {})
        model = assumptions.get("model_version") or "Case model"
        inputs = ", ".join(f"{key} {_e(value)}" for key, value in fields.items())
        tool = trace.get("tool", "Validated ATLAS calculator")
        trace_block = f'<details><summary>Calculation trace</summary><p>{_e(tool)} · {_e(model)}</p><p>{inputs}</p></details>'
    return f"""
    <section class="panel" aria-labelledby="investigation-result" aria-live="polite">
      <div class="panel-header"><h2 id="investigation-result">{heading}</h2></div>
      {provenance}
      {notices}
      {"".join(claims)}
      {trace_block}
      {unknowns}
      {advice}
      {citations}
    </section>"""


def _semantic_suggestions(sources, context):
    if not sources:
        return ""
    rows = []
    for source in sources:
        classification = CLASSIFICATIONS.get(source["kind"], CLASSIFICATIONS["unverified"])
        rows.append(f"""<li>
          <strong>{_e(source["title"])}</strong>
          <p>{_e(classification)} · Query similarity {_e(source["query_similarity"])} · T+{source["available_hour"]}h</p>
          <blockquote>{_e(source["excerpt"])}</blockquote>
          {_source_link(source.get("url"), context)}
        </li>""")
    return f"""
    <section class="panel" aria-labelledby="semantic-suggestions">
      <div class="panel-header"><h2 id="semantic-suggestions">Related source suggestions</h2>
        <span class="chip">Local MiniLM</span></div>
      <p>Ranked by text similarity. These suggestions are separate from the cited answer.</p>
      <ul>{"".join(rows)}</ul>
    </section>"""


def render_investigation(view, context, question="", result=None, *, semantic_ready=False, thread=None):
    """Render the deterministic investigation alongside the current case scope."""
    form_fields = "".join(
        f'<input type="hidden" name="{_e(key)}" value="{_e(value)}">' for key, value in context.items()
        if key not in ("q", "thread")
    )
    if thread:
        form_fields += f'<input type="hidden" name="thread" value="{_e(thread)}">'
    examples = "".join(
        f'<li><a href="{_href("/investigate", context, q=example)}">{_e(example)}</a></li>'
        for example in NAV_ITEMS
    )
    checkpoints = " · ".join(
        f'<a href="{_href("/investigate", context, hours=hour, q=question)}"'
        f'{chr(32) + "aria-current=page" if view["hours"] == hour else ""}>T+{hour}h</a>'
        for hour in (0, 24, 48, 384)
    )
    content = _render_result(result, context, question) if result else ""
    suggestions = _semantic_suggestions(result.get("semantic_suggestions", []), context) if result else ""
    if result and result.get("retrieval_mode") == "lexical_fallback":
        mode = "Deterministic analyst · Model ranking unavailable for this turn"
    else:
        mode = "Deterministic answers · Local model suggestions" if semantic_ready else "Deterministic analyst"
    label = "Follow-up question" if thread else "Investigation question"
    field_value = "" if thread else question
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Investigations | ATLAS</title>
<link rel="stylesheet" href="/atlas.css">
<link rel="stylesheet" href="/core-v2.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to investigation</a>
<header class="masthead"><div class="mast-inner">
  <a class="brand" href="{_href("/", context)}"><span class="brand-icon" aria-hidden="true"></span>ATLAS</a>
  <nav class="mast-nav" aria-label="Workspaces">
    <a href="{_href("/", context)}">Command Center</a>
    <a href="{_href("/global", context)}">Global Intelligence</a>
    <a href="{_href("/lab", context)}">Simulation Lab</a>
  </nav>
  <span class="mode"><span aria-hidden="true"></span>{mode}</span>
</div></header>
<main class="container" id="main">
  <div class="hero">
    <div><h1>Investigations</h1>
      <p>{_e(view["case"]["title"])} · {_e(view["site"]["name"])} · T+{view["hours"]}h</p></div>
  </div>
  <div class="top-grid">
    <section class="panel" aria-labelledby="investigation-question">
      <div class="panel-header"><h2 id="investigation-question">Ask about this case</h2>
        <span class="chip">Offline</span></div>
      <form action="/investigate" method="get">
        {form_fields}
        <label for="investigation-q">{label}</label>
        <input id="investigation-q" name="q" type="search" value="{_e(field_value)}"
               maxlength="240" required>
        <button type="submit">Investigate</button>
      </form>
      <p>Evidence follows this case and cutoff. Follow-ups can carry calculated assumptions within the same scope.</p>
      {'<p><a href="' + _href("/investigate", {key: value for key, value in context.items() if key not in ("q", "thread")}) + '">Start a fresh investigation</a></p>' if thread else ""}
      <nav aria-label="Investigation replay checkpoints">{checkpoints}</nav>
    </section>
    <section class="panel" aria-labelledby="example-queries">
      <div class="panel-header"><h2 id="example-queries">Try a question</h2></div>
      <ul>{examples}</ul>
    </section>
  </div>
  {content}
  {suggestions}
  <section class="panel" aria-labelledby="local-evidence-heading">
    <div class="panel-header"><h2 id="local-evidence-heading">Local financial evidence</h2></div>
    <p><a href="/world?tab=feed">Open the global source and event registry</a>.</p>
  </section>
</main>
</body></html>"""
