"""Wer die öffentlichen Seiten finden und lesen darf (0.15.0): robots.txt, llms.txt,
Bestätigungscodes. Dieselben Wörter und Listen wie im Webbaukasten (webbau/render.py,
Reiter „Sichtbarkeit“); test_look.py vergleicht die Listen.

Anders als dort sperrt robots.txt Suchmaschinen nie aus: vor der Freigabe steht
`noindex` an jeder Antwort, und das liest nur, wer die Seite holen darf.
Die Schalter der Instanz im Portal gehen vor: Test- und Probeinstanzen bekommen von der
Plattform immer `noindex`, und sperrt sie KI-Abrufer, beantwortet sie /robots.txt selbst.
"""
import re

import source_list as sl

AI_TRAIN = ("GPTBot", "ClaudeBot", "anthropic-ai", "CCBot", "Bytespider", "Amazonbot", "meta-externalagent",
            "Google-Extended", "cohere-ai", "Applebot-Extended")
AI_ANSWER = ("OAI-SearchBot", "ChatGPT-User", "Claude-User", "Claude-SearchBot", "PerplexityBot", "Perplexity-User",
             "MistralAI-User")
AI = (("yes", "Ja, gern"), ("answers", "Nur für Antworten"), ("no", "Nein"))
VERIFY = re.compile(r"[A-Za-z0-9_-]{8,100}")
METAS = (("verify_google", "google-site-verification"), ("verify_bing", "msvalidate.01"))
MAX_LLMS = 1000


def clean_verify(v):
    """Der Code oder das ganze <meta …>-Schnipsel, aus dem er genommen wird."""
    v = str(v or "").strip()
    m = re.search(r'content\s*=\s*["\']([^"\']*)["\']', v)
    v = m.group(1).strip() if m else v
    if v and not VERIFY.fullmatch(v):
        raise sl.Refused("Der Bestätigungscode besteht nur aus Buchstaben, Ziffern, - und _ "
                         "(oder fügen Sie das ganze <meta …>-Schnipsel ein).")
    return v


def production(env):
    """Test- und Probeinstanzen hält die Plattform aus Suchmaschinen heraus."""
    return (env.get("OAAP_INSTANCE_CHANNEL") or "production").strip() == "production"


def robots_txt(ai, sitemap=""):
    out = []
    blocked = AI_TRAIN + AI_ANSWER if ai == "no" else AI_TRAIN if ai == "answers" else ()
    if blocked:
        out.append("# KI-Dienste: " + ("nein" if ai == "no" else "nur für Antworten, nicht zum Lernen"))
        out += [f"User-agent: {b}" for b in blocked] + ["Disallow: /", ""]
    out += ["User-agent: *", "Allow: /"]
    if sitemap:
        out.append("Sitemap: " + sitemap)
    return "\n".join(out) + "\n"


def _md(s):
    return re.sub(r"([\\\[\]<>])", r"\\\1", " ".join(str(s or "").split()))


def llms_txt(title, base, groups):
    """llmstxt.org: eine Karte der Hilfe. groups = [(Thema, [(Titel, Adresse)])]."""
    out, left = [f"# {_md(title)}", "", f"> Anleitungen und Antworten. Suche als JSON: {base}/api/v1/search?q=… "
                 f"MCP-Server ohne Anmeldung: {base}/mcp"], MAX_LLMS
    for name, docs in groups:
        if docs and left > 0:
            out += ["", f"## {_md(name)}"] + [f"- [{_md(t)}]({u})" for t, u in docs[:left]]
            left -= len(docs)
    return "\n".join(out) + "\n"
