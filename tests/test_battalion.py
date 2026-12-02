"""v2.5 THE BATALLION story section + v2.6 updates: 12 flip cards with
the generated portraits (hover flips them, tap toggles on touch),
scroll reveal via story.js; plus the footer rename ("Made by HackerP"),
the centred auth card, and the site-wide hacker cursor (cursor.js).
v2.7: centred section with neon-glow heading, 3 cards per row, green
smoke drifting behind the home page, live glowing card borders, light
corner curve.
v2.8: DeadFace card curve (18px), small continuous card pop, favicon
(the logo), green-neon Instagram + LinkedIn icons under the cards.

Server-side assertions only (the JS/CSS themselves are static files):
the home page must ship the section + cards + story.js + cursor.js,
the footer must say HackerP, and style.css must carry the flip rules,
the auth-card centering, and the custom-cursor rules.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "app" / "static" / "css" / "style.css").read_text()
STORY_JS = (ROOT / "app" / "static" / "js" / "story.js").read_text()
CURSOR_JS = (ROOT / "app" / "static" / "js" / "cursor.js").read_text()
BASE_HTML = (ROOT / "app" / "templates" / "base.html").read_text()

HANDLES = (
    "HACKERP", "C1PH3R", "GH0ST", "V01D",
    "R4ZOR", "S1REN", "N3TRUNN3R", "B1NARY",
    "V3N0M", "SH4D0W", "F0RG3", "Z3R0D4Y",
)
IMAGES = tuple("/static/img/characters/%s.webp" % h.lower() for h in HANDLES)
SIGS = (
    "First Bloods: 27", "Ciphers broken: 41",
    "Cases reconstructed: 33", "Shells popped: 58",
    "Payloads shipped: 64", "Doors opened: 89",
    "Networks owned: 52", "Binaries reversed: 73",
    "Databases drained: 47", "Messages hidden: 128",
    "Devices cracked: 36", "Zero-days found: 19",
)


def test_home_has_battalion_section_and_story():
    home = TestClient(app).get("/").text
    assert 'id="battalion"' in home
    # v2.7: the name sits in its own span for the neon glow.
    # v2.9: the "[02] //" section prefix is gone — heading is the name only.
    assert "[02] //" not in home
    assert '<h2 class="battalion-title battalion-reveal"><span class="battalion-name">THE BATALLION</span></h2>' in home
    assert 'class="battalion-name">THE BATALLION</span>' in home
    # v2.6: twelve operators, not four.
    assert "Twelve operators. One standing operation." in home
    assert "Four operators. One standing operation." not in home
    assert "that is how the Batallion was born" in home
    assert "no two soldiers carry the same orders" in home
    assert "It watches the board" in home
    assert "battalion-story" in home
    # v2.7: green smoke background layer (4 drifting blobs).
    assert 'class="smoke-layer"' in home
    assert home.count('class="smoke smoke-') == 4


def test_home_has_all_twelve_flip_cards():
    home = TestClient(app).get("/").text
    for handle in HANDLES:
        assert handle in home
    for image in IMAGES:
        assert image in home
    assert home.count('class="flip-card battalion-reveal"') == 12
    # Flip markup: front + back faces, hover/tap hint on the front.
    assert "flip-card-inner" in home
    assert "flip-face flip-front" in home
    assert "flip-face flip-back" in home
    assert "[ HOVER / TAP TO REVEAL ]" in home
    assert "[+] FLIP" not in home
    assert "[x] BACK" in home
    # Dossier content on the back of each card.
    for sig in SIGS:
        assert sig in home
    assert "Threat Level" in home
    assert "Critical" in home
    # Keyboard accessible: real buttons with pressed state + labels.
    assert 'aria-pressed="false"' in home
    assert "Activate to flip the card" in home
    # story.js is included (after home.js).
    assert "/static/js/story.js" in home
    assert home.index("/static/js/home.js") < home.index("/static/js/story.js")
    # The section sits below the hero (after the terminal).
    assert home.index('id="terminal"') < home.index('id="battalion"')


def test_story_js_reveal_and_flip_rules():
    assert "IntersectionObserver" in STORY_JS
    assert "prefers-reduced-motion" in STORY_JS
    assert "aria-pressed" in STORY_JS
    assert "flipped" in STORY_JS
    assert "battalion-reveal" in STORY_JS
    # Same entrance timing as the hero: 120ms stagger.
    assert "120" in STORY_JS
    # v2.6: hover does the flipping on mouse/keyboard; the click toggle
    # is the touch fallback only (hover: none), and focus/blur keep
    # aria-pressed in sync with the focus flip.
    assert "hover: none" in STORY_JS
    assert "touchOnly" in STORY_JS


def test_css_flip_rules_and_auth_card_centering():
    assert "transform-style: preserve-3d" in CSS
    assert "backface-visibility: hidden" in CSS
    assert "transition: transform 0.6s ease" in CSS
    assert ".flip-card-inner.flipped" in CSS
    assert "rotateY(180deg)" in CSS
    # v2.6: hover flips the card (and flips it back on mouse-out),
    # keyboard focus flips it too.
    assert ".flip-card:hover .flip-card-inner" in CSS
    assert ".flip-card:focus-within .flip-card-inner" in CSS
    # v2.7: exactly 3 cards per row on desktop (2 on tablet, 1 on
    # mobile), grid centred — no more auto-fit 4-across.
    assert "repeat(3, minmax(0, 320px))" in CSS
    assert "repeat(2, minmax(0, 320px))" in CSS
    assert "repeat(auto-fit, minmax(240px, 1fr))" not in CSS
    assert "justify-content: center" in CSS
    # Reduced motion covers the flip + the scroll reveal.
    reduced = CSS.split("@media (prefers-reduced-motion: reduce)")[1]
    assert ".flip-card-inner" in reduced
    assert ".battalion" in reduced
    # Auth card is centred (shared by login + register).
    auth = CSS.split(".auth-card {")[1].split("}")[0]
    assert "margin: 0 auto" in auth


def test_battalion_centred_glow_smoke_and_card_curve():
    # v2.7: section centred, neon glow on the name, centred story.
    battalion = CSS.split(".battalion {")[1].split("}")[0]
    assert "text-align: center" in battalion
    assert ".battalion-name" in CSS
    assert "text-shadow" in CSS
    assert "@keyframes battalion-glow" in CSS
    assert "animation: battalion-glow" in CSS
    story = CSS.split(".battalion-story {")[1].split("}")[0]
    assert "margin: 0 auto" in story
    # Cards: DeadFace curve (v2.8, was 6px) + live glowing borders
    # (pulsing, wave-offset per column).
    assert "border-radius: 18px" in CSS
    assert "border-radius: 6px" not in CSS
    # v2.8 fix: the old global `* { border-radius: 0 !important; }`
    # reset silently zeroed every radius in the file — the cards
    # computed to 0px. It must stay non-important.
    assert "border-radius: 0 !important" not in CSS
    assert "@keyframes card-glow" in CSS
    assert "animation: card-glow" in CSS
    assert ".flip-card:nth-child(3n+2)" in CSS
    # v2.8: small continuous pop on the whole card (scale property, so
    # it never fights the reveal translateY or the flip rotateY).
    assert "@keyframes card-pop" in CSS
    assert "animation: card-pop" in CSS
    assert "scale: 1.02" in CSS
    # Green smoke: fixed layer ABOVE the canvas background but below
    # all page content (v2.7.1 fix — z-index -1 + ~7% opacity made the
    # first version invisible), never intercepts input, strong enough
    # to actually see, slow drift.
    smoke_layer = CSS.split(".smoke-layer {")[1].split("}")[0]
    assert "position: fixed" in smoke_layer
    assert "z-index: 0" in smoke_layer
    assert "z-index: -1" not in smoke_layer
    assert "pointer-events: none" in smoke_layer
    assert "@keyframes smoke-drift" in CSS
    assert "animation: smoke-drift" in CSS
    assert "filter: blur(70px)" in CSS
    # v2.7.1: 3-4x stronger than the invisible first version.
    assert "rgba(0, 255, 65, 0.85)" in CSS
    assert "opacity: 0.28" in CSS
    assert ".smoke-d" in CSS
    # Header, main and footer are explicitly layered above the smoke.
    main = CSS.split(".cyber-main, main {")[1].split("}")[0]
    assert "z-index: 1" in main
    footer = CSS.split(".cyber-footer {")[1].split("}")[0]
    assert "z-index: 1" in footer
    assert "z-index: 100" in CSS  # sticky header
    # Reduced motion kills the new pulses + the smoke drift + the pop.
    reduced = CSS.split("@media (prefers-reduced-motion: reduce)")[1]
    assert ".battalion-name" in reduced
    assert ".flip-face" in reduced
    assert ".flip-card" in reduced
    assert ".smoke" in reduced
    assert "animation: none" in reduced


def test_favicon_and_social_links():
    # v2.8: the browser tab shows the ByteBatallion logo (same image as
    # the nav brand), on every page (base.html).
    assert "rel=\"icon\"" in BASE_HTML
    assert "url_for('static', path='/img/logo.png')" in BASE_HTML
    home = TestClient(app).get("/").text
    # url_for renders absolute under TestClient (http://testserver/...),
    # so match the path part, not the full href.
    assert 'rel="icon"' in home
    assert "/static/img/logo.png" in home
    # v2.8: small green-neon Instagram + LinkedIn icons, side by side,
    # under the Batallion cards — wired to the real ByteBatallion profiles.
    assert 'class="battalion-social battalion-reveal"' in home
    assert home.count('class="social-link"') == 2
    assert 'href="https://www.instagram.com/byte__battalion"' in home
    assert 'href="https://www.linkedin.com/company/byte-battalion/"' in home
    assert "ByteBatallion on Instagram" in home
    assert "ByteBatallion on LinkedIn" in home
    assert "FOLLOW THE BATALLION" in home
    assert home.index('id="battalion"') < home.index("battalion-social")
    # Icons are inline SVG (crisp at small size, theme green via CSS).
    assert "social-link" in home and "<svg" in home


def test_custom_hacker_cursor():
    # v2.6: cursor.js is included site-wide (base.html), so the custom
    # cursor is on every page, not just home. (The template source holds
    # the url_for() call; the rendered pages hold the real URL.)
    assert "cursor.js" in BASE_HTML
    assert "url_for('static', path='/js/cursor.js')" in BASE_HTML
    login = TestClient(app).get("/auth/login")
    assert login.status_code == 200
    assert "/static/js/cursor.js" in login.text
    home = TestClient(app).get("/").text
    assert "/static/js/cursor.js" in home
    # The script is a static same-origin file (CSP script-src 'self'
    # still allows it) — no inline script.
    assert "<script>" not in BASE_HTML
    # cursor.js gates on fine pointers + hover, follows with
    # requestAnimationFrame, and never blocks clicks.
    assert "(hover: hover) and (pointer: fine)" in CURSOR_JS
    assert "requestAnimationFrame" in CURSOR_JS
    assert "prefers-reduced-motion" in CURSOR_JS
    assert "custom-cursor" in CURSOR_JS
    # CSS: cursor elements never intercept clicks, native cursor is
    # hidden only when the custom one is active, touch devices and
    # reduced motion are guarded.
    assert "#bb-cursor" in CSS
    assert "#bb-cursor-ghost" in CSS
    assert "pointer-events: none" in CSS
    assert "cursor: none !important" in CSS
    assert "html.custom-cursor" in CSS
    assert "cursor-hover" in CSS
    assert "cursor-text" in CSS
    assert "@media (hover: none), (pointer: coarse)" in CSS


def test_footer_says_hackerp_not_hackerzzz():
    home = TestClient(app).get("/").text
    assert "Made by HackerP" in home
    assert "Made by Hackerzzz" not in home


def test_login_page_has_centred_auth_card():
    login = TestClient(app).get("/auth/login")
    assert login.status_code == 200
    assert 'class="card auth-card"' in login.text
