"""The public install page and post-install instructions."""

from html import escape
from urllib.parse import urlencode

STYLES = """
:root { color-scheme: light; font-family: system-ui, sans-serif; color: #14261e; background: #f4f6ee; }
* { box-sizing: border-box; }
body { margin: 0; }
main { max-width: 66rem; margin: 0 auto; padding: 2rem clamp(1.25rem, 5vw, 4rem) 3rem; }
header, footer { display: flex; justify-content: space-between; gap: 1rem; align-items: center; }
a { color: inherit; text-underline-offset: .2em; }
a:focus-visible { outline: 2px solid #14634c; outline-offset: 4px; }
.brand { font-weight: 750; text-decoration: none; letter-spacing: -.03em; }
.hero { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, .85fr); align-items: center;
        gap: clamp(1.5rem, 5vw, 4rem); padding: clamp(3.5rem, 12vw, 8rem) 0 3rem; }
h1 { font-size: clamp(2.75rem, 7vw, 5rem); line-height: .98; letter-spacing: -.07em; margin: 0 0 1.25rem; }
p { line-height: 1.6; }
.hero p { color: #405548; max-width: 34rem; }
.button { display: inline-block; padding: .85rem 1.15rem; margin-top: .75rem; border-radius: .5rem;
          color: white; background: #14634c; text-decoration: none; font-weight: 650; }
.button:hover { background: #0d4837; }
.example { background: #162c23; color: #e6f2e7; padding: 1.65rem; border-radius: 1rem; }
.example p { color: #e6f2e7; margin: .65rem 0 1.15rem; }
.example strong { color: #a0dbaa; font-size: .8rem; }
pre { overflow-x: auto; font-size: .85rem; padding: 1rem; background: #0e2018; border-radius: .45rem; }
footer { align-items: start; flex-wrap: wrap; border-top: 1px solid #ccd5ca; margin-top: 2rem; padding-top: 1.3rem; }
footer p { max-width: 39rem; font-size: .875rem; margin: 0; color: #405548; }
footer .credit { margin-inline-start: auto; }
.single { padding: 5rem 0 3rem; max-width: 34rem; }
#copy-invite { color: #14634c; font: inherit; font-weight: 650; background: transparent;
               border: 1px solid #85a294; border-radius: .4rem; padding: .45rem .7rem; cursor: pointer; }
@media (max-width: 45rem) { .hero { grid-template-columns: 1fr; } }
"""


def page(title, contents, *, footer_note="", metadata=""):
    note = f"<p>{footer_note}</p>" if footer_note else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Query Stakes</title>
<link rel="icon" type="image/png" sizes="64x64" href="/favicon.png">
{metadata}<style>{STYLES}</style></head>
<body><main>
<header><a class="brand" href="/">Query Stakes</a>
<a href="https://github.com/Querio-App/querystakes">View source</a></header>
{contents}
<footer>{note}<p class="credit">Built and maintained by <a href="https://querio.ai">Querio</a>.</p></footer>
</main></body></html>"""


def landing(base_url="https://querystakes.com"):
    url = escape(base_url.rstrip("/"), quote=True)
    headline = "A prediction game backed by data"
    title = f"Query Stakes | {headline}"
    description = "Make predictions in Slack on launches, sales goals, and sign-ups. Settle them with SQL against data your team maintains."
    image = f"{url}/social-preview.png"
    image_alt = "Query Stakes. Company predictions, backed by SQL."
    metadata = f"""
<link rel="canonical" href="{url}/">
<meta name="description" content="{description}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Query Stakes">
<meta property="og:url" content="{url}/">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{image}">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{image_alt}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{image}">
<meta name="twitter:image:alt" content="{image_alt}">
"""
    return page(headline, f"""
<section class="hero">
  <div><h1>{headline}</h1>
  <p>Make picks in Slack on launches, sales goals, and sign-ups. Settle each question with SQL against datasets your data team maintains.</p>
  <a class="button" href="/install">Add to Slack</a></div>
  <div class="example"><strong>EXAMPLE QUESTION</strong>
  <p>Will we hit 1,000 sign-ups in launch week?</p>
  <pre><code>SELECT COUNT(*) &gt;= 1000
FROM product_signups
WHERE signup_date &gt;= DATE '2027-01-04'
  AND signup_date &lt; DATE '2027-01-11';</code></pre>
  <p>Source · Product analytics warehouse</p></div>
</section>
""", footer_note="Query Stakes stores your workspace’s questions, picks, and scores. Your team runs the SQL directly against the warehouse. No need to share connection details.", metadata=metadata)


def onboarded(app="", team=""):
    slack_url = "https://slack.com/app_redirect?" + urlencode({"app": app, "team": team}) if app and team else "https://app.slack.com/client"
    return page("Installed", f"""
<section class="single"><h1>Add Query Stakes to a channel</h1>
<p>Open the Slack channel where you want to play and run <code id="invite-command">/invite @Query Stakes</code>.</p>
<button type="button" id="copy-invite" hidden>Copy invite command</button>
<p>Then run <code>/querystakes</code> to start a bet or <code>/querystakes open</code> to see open bets.</p>
<a class="button" href="{escape(slack_url, quote=True)}">Open Query Stakes in Slack</a>
<script>
const copy = document.getElementById("copy-invite");
if (navigator.clipboard) {{
    copy.hidden = false;
    copy.addEventListener("click", async () => {{
        try {{
            await navigator.clipboard.writeText(document.getElementById("invite-command").textContent);
            copy.textContent = "Copied";
        }} catch (error) {{
            copy.textContent = "Copy the command above";
        }}
    }});
}}
</script></section>
""")


def retry():
    return page("Installation help", """
<section class="single"><h1>Install Query Stakes</h1>
<p>Try adding the app again from this browser. If your workspace requires app approval, ask a workspace admin to approve the installation in Slack.</p>
<a class="button" href="/install">Try again</a></section>
""")
