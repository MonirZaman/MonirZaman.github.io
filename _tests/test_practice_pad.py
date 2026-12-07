"""Browser tests for Practice Pad (kidspractice/index.html).

Run from the repo root:
    pip install pytest playwright
    python -m playwright install chromium
    python -m pytest _tests -q

Jekyll skips folders that start with "_", so this file is never published.
"""
import json
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

STUB = (
    "window.__said=[];"
    "Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{"
    "speak(u){window.__said.push({text:u.text,pitch:u.pitch,rate:u.rate})},"
    "cancel(){},getVoices(){return window.__voices||[]},addEventListener(){}}});"
)

PAGE = (Path(__file__).resolve().parents[1] / "kidspractice" / "index.html").as_uri()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 400, "height": 860})
    # speechSynthesis is noisy and timing-dependent in headless runs: stub it.
    ctx.add_init_script(STUB)
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(PAGE)
    yield pg
    assert pg.errors == [], pg.errors
    ctx.close()


# ---------- helpers ----------
def stars(pg):
    return int(pg.text_content("#stars"))


def stored(pg, key):
    return pg.evaluate(f"JSON.parse(localStorage.getItem('pp_{key}'))")


def seed(pg, **items):
    for k, v in items.items():
        pg.evaluate(f"localStorage.setItem('pp_{k}', {json.dumps(json.dumps(v))})")
    pg.reload()


def close_party(pg):
    if pg.is_visible("#party"):
        pg.click("#pyes")


def math_answer(pg):
    a, b = pg.text_content("#qt").replace("=", "").split("+")
    return int(a) + int(b)


def use_math_buttons(pg):
    pg.click("#tab-math")
    if pg.is_hidden("#pad button >> nth=0"):
        pg.click("#tapToggle")


def solve_math(pg, wrong_first=False):
    n = math_answer(pg)
    if wrong_first:
        pg.click(f'#pad button[data-n="{(n + 1) % 7}"]')
    pg.click(f'#pad button[data-n="{n}"]')
    close_party(pg)


def between_answer(pg):
    t = [pg.text_content(f"#t{i}").strip() for i in range(3)]
    q = t.index("?")
    return int(t[1]) - 1 if q == 0 else int(t[0]) + 1


def use_between_buttons(pg):
    pg.click("#tab-between")
    if pg.is_hidden("#bbtns"):
        pg.click("#btap")


# ---------- stars: number line ----------
def test_starts_at_zero(page):
    assert stars(page) == 0
    assert page.text_content("#budnext") == "5 more stars to a new friend"


def test_correct_answer_gives_exactly_one_star(page):
    use_math_buttons(page)
    solve_math(page)
    assert stars(page) == 1 and stored(page, "stars") == 1
    # tapping more numbers after it is solved gives nothing
    for n in range(0, 7):
        page.click(f'#pad button[data-n="{n}"]')
    assert stars(page) == 1


def test_wrong_answer_gives_no_star_and_buddy_encourages(page):
    use_math_buttons(page)
    n = math_answer(page)
    page.click(f'#pad button[data-n="{(n + 1) % 7}"]')
    assert stars(page) == 0
    assert page.text_content("#budsay") != ""
    page.click(f'#pad button[data-n="{n}"]')
    assert stars(page) == 1  # a retry still earns the star


def test_one_star_per_problem_over_many_problems(page):
    use_math_buttons(page)
    for i in range(7):
        solve_math(page, wrong_first=(i % 2 == 0))
        page.click("#next")
    assert stars(page) == 7 and stored(page, "stars") == 7


# ---------- stars: in between ----------
def test_in_between_correct_gives_one_star(page):
    use_between_buttons(page)
    n = between_answer(page)
    page.click(f'#bbtns button[data-n="{n}"]')
    page.click(f'#bbtns button[data-n="{n}"]')
    assert stars(page) == 1


# ---------- stars: sight words ----------
def focus_word(pg, word):
    """Make `word` the card on screen: every other word is marked mastered, the
    target keeps its real box, and the page reloads (queue is sorted by box)."""
    boxes = stored(pg, "boxes") or {}
    pg.evaluate(
        "w=>{const b=JSON.parse(localStorage.getItem('pp_boxes')||'{}');"
        "for(const x of words())if(x!==w)b[x]=5;"
        "localStorage.setItem('pp_boxes',JSON.stringify(b))}",
        word,
    )
    pg.reload()
    pg.click("#tab-words")
    assert pg.text_content("#word") == word
    return boxes.get(word, 0)


def test_word_earns_star_once_when_learned(page):
    page.click("#tab-words")
    word = page.text_content("#word")
    focus_word(page, word)
    page.click("#know")  # box 0 -> 1
    assert stars(page) == 0
    focus_word(page, word)
    page.click("#know")  # box 1 -> 2: learned
    assert stars(page) == 1


def test_practice_again_cannot_farm_stars(page):
    page.click("#tab-words")
    word = page.text_content("#word")
    for _ in range(2):
        focus_word(page, word)
        page.click("#know")
    assert stars(page) == 1
    for _ in range(3):  # "Practice again" (box -> 0), then "I know it" twice
        focus_word(page, word)
        page.click("#again")
        for _ in range(2):
            focus_word(page, word)
            page.click("#know")
    assert stars(page) == 1


def test_old_saves_count_learned_words_as_already_paid(page):
    seed(page, stars=3, boxes={"the": 3, "and": 2})
    page.evaluate("localStorage.removeItem('pp_earned')")
    page.reload()
    assert sorted(stored(page, "earned")) == ["and", "the"]
    assert stars(page) == 3


# ---------- stars: storage ----------
def test_stars_survive_reload(page):
    use_math_buttons(page)
    solve_math(page)
    page.reload()
    assert stars(page) == 1


@pytest.mark.parametrize("bad", ["abc", "-4", "null", "\"7\"", "2.9"])
def test_bad_saved_value_is_safe(page, bad):
    page.evaluate(f"localStorage.setItem('pp_stars', {json.dumps(bad)})")
    page.reload()
    expected = {"\"7\"": 7, "2.9": 2}.get(bad, 0)
    assert stars(page) == expected
    use_math_buttons(page)
    solve_math(page)
    assert stars(page) == expected + 1


def test_two_open_tabs_do_not_lose_stars(browser):
    ctx = browser.new_context()
    ctx.add_init_script(STUB)
    a, b = ctx.new_page(), ctx.new_page()
    a.goto(PAGE)
    b.goto(PAGE)
    for pg in (a, b):
        use_math_buttons(pg)
        solve_math(pg)
    assert stored(a, "stars") == 2
    ctx.close()


# ---------- friends and buddies ----------
def test_new_friend_unlocks_at_exactly_five(page):
    seed(page, stars=4)
    use_math_buttons(page)
    solve_math_no_close = math_answer(page)
    page.click(f'#pad button[data-n="{solve_math_no_close}"]')
    assert stars(page) == 5
    assert page.is_visible("#party")
    assert "Splash" in page.text_content("#ptext")


def test_each_tab_has_its_own_buddy(page):
    expected = {"math": "Bao", "between": "Puff", "words": "Melody", "phonics": "Berry", "tracing": "Tumble"}
    for tab, name in expected.items():
        page.click(f"#tab-{tab}")
        assert name in page.get_attribute("#budav", "aria-label")


def test_picking_a_buddy_changes_only_that_tab(page):
    seed(page, stars=5)
    page.click("#tab-between")
    page.click("#fopen")
    page.click('#fgrid button[data-f="tumble"]')
    assert "Tumble" in page.get_attribute("#budav", "aria-label")
    page.click("#tab-math")
    assert "Bao" in page.get_attribute("#budav", "aria-label")
    page.reload()
    page.click("#tab-between")
    assert "Tumble" in page.get_attribute("#budav", "aria-label")


def test_locked_friend_cannot_be_picked(page):
    page.click("#fopen")
    page.click('#fgrid button[data-f="zoomi"]')
    assert "30 more stars" in page.text_content("#fmsg")
    page.click("#fclose")
    assert "Bao" in page.get_attribute("#budav", "aria-label")


def test_break_prompt_after_ten_problems(page):
    seed(page, stars=36)  # no friend unlocks between 36 and 46
    use_math_buttons(page)
    for i in range(10):
        solve_math(page)
        if i < 9:
            page.click("#next")
    page.wait_for_selector("#party", state="visible", timeout=4000)
    assert page.is_visible("#party")
    assert "show a grown-up" in page.text_content("#ptext")
    page.click("#pno")
    assert page.is_hidden("#party")
    assert stars(page) == 46


# ---------- voice ----------
VOICES = [
    {"name": "Microsoft David - English (United States)", "lang": "en-US"},
    {"name": "Microsoft Zira - English (United States)", "lang": "en-US"},
    {"name": "Microsoft Jenny Online (Natural) - English (United States)", "lang": "en-US"},
    {"name": "Microsoft Ana Online (Natural) - English (United States)", "lang": "en-US"},
    {"name": "Google UK English Female", "lang": "en-GB"},
    {"name": "Microsoft Pablo - Spanish (Spain)", "lang": "es-ES"},
]


def pick(pg, voices):
    return pg.evaluate("v=>{const p=pickVoice(v);return p&&p.name}", voices)


def test_prefers_natural_voice_over_old_system_voice(page):
    assert pick(page, VOICES) == "Microsoft Ana Online (Natural) - English (United States)"
    assert pick(page, VOICES[:2] + VOICES[4:]) == "Google UK English Female"
    assert pick(page, VOICES[:2]) is not None  # old voices are still better than nothing


def test_never_picks_a_non_english_voice(page):
    assert pick(page, [VOICES[5]]) is None
    assert pick(page, []) is None


def test_grown_up_voice_choice_is_kept(page):
    seed(page, voice="Microsoft Zira - English (United States)")
    assert pick(page, VOICES) == "Microsoft Zira - English (United States)"


def test_voice_picker_lists_english_voices_best_first(page):
    page.evaluate("v=>{window.__voices=v;loadVoice()}", VOICES)
    page.click("#fopen")
    page.click(".grown summary")
    opts = page.eval_on_selector_all("#vsel option", "o=>o.map(x=>x.value)")
    assert len(opts) == 5 and "Pablo" not in " ".join(opts)
    assert opts[0].startswith("Microsoft Ana")
    page.select_option("#vsel", "Microsoft Zira - English (United States)")
    assert stored(page, "voice") == "Microsoft Zira - English (United States)"


def test_speech_is_warmer_than_default(page):
    use_math_buttons(page)
    solve_math(page)
    said = page.evaluate("window.__said")
    assert said and said[0]["text"].startswith("Yes!")
    assert said[0]["pitch"] > 1 and said[0]["rate"] < 1


# ---------- phonics ----------
def ph_answer(pg):
    return pg.evaluate("__ph.word[__ph.pos]")


def ph_mode(pg, mode):
    pg.click("#tab-phonics")
    pg.click(f'#pmodes .chip[data-m="{mode}"]')


def test_phonics_correct_letter_gives_one_star(page):
    ph_mode(page, "first")
    page.click(f'#pchoices button[data-l="{ph_answer(page)}"]')
    assert stars(page) == 1
    for b in page.query_selector_all("#pchoices button"):
        b.click(force=True)
    assert stars(page) == 1
    word = page.evaluate("__ph.word")
    assert "".join(t.text_content() for t in page.query_selector_all("#pword .ptile")) == word


def test_phonics_wrong_letter_no_star_then_hint(page):
    ph_mode(page, "last")
    ans = ph_answer(page)
    wrong = [b.get_attribute("data-l") for b in page.query_selector_all("#pchoices button")
             if b.get_attribute("data-l") != ans]
    page.click(f'#pchoices button[data-l="{wrong[0]}"]')
    assert stars(page) == 0
    assert page.is_disabled(f'#pchoices button[data-l="{wrong[0]}"]')
    page.click(f'#pchoices button[data-l="{wrong[1]}"]')
    assert "phint" in page.get_attribute(f'#pchoices button[data-l="{ans}"]', "class")
    box = page.locator(f'#pchoices button[data-l="{ans}"]').bounding_box()
    row = page.locator("#pchoices").bounding_box()
    assert row["y"] - 20 <= box["y"] <= row["y"] + row["height"]  # hint stays in the row
    page.click(f'#pchoices button[data-l="{ans}"]')
    assert stars(page) == 1


@pytest.mark.parametrize("mode,pos", [("first", 0), ("middle", 1), ("last", 2)])
def test_phonics_mode_hides_the_right_letter(page, mode, pos):
    ph_mode(page, mode)
    for _ in range(8):
        tiles = [t.text_content() for t in page.query_selector_all("#pword .ptile")]
        assert tiles[pos] == "?" and tiles.count("?") == 1
        choices = [b.get_attribute("data-l") for b in page.query_selector_all("#pchoices button")]
        assert ph_answer(page) in choices
        assert len(choices) == (5 if mode == "middle" else 21) and len(set(choices)) == len(choices)
        page.click("#pnext")


def test_phonics_offers_the_whole_letter_set(page):
    out = page.evaluate("""()=>{const r=[];for(const [w] of __ph.bank)for(const pos of [0,1,2])r.push([w,pos,__ph.choices(w,pos).join('')]);return r}""")
    for w, pos, c in out:
        assert c == ("aeiou" if pos == 1 else "bcdfghjklmnpqrstvwxyz"), (w, pos)
        assert w[pos] in c


def test_phonics_word_bank_is_cvc(page):
    bank = page.evaluate("__ph.words.map(x=>x[0])")
    assert len(bank) >= 40 and len(set(bank)) == len(bank)
    vowels = set("aeiou")
    for w in bank:
        assert len(w) == 3 and w[0] not in vowels and w[1] in vowels and w[2] not in vowels, w


def test_phonics_mode_is_remembered(page):
    ph_mode(page, "middle")
    page.reload()
    page.click("#tab-phonics")
    assert page.get_attribute('#pmodes .chip[data-m="middle"]', "aria-pressed") == "true"


# ---------- school-sheet activities ----------
def sub(pg, tab, name):
    pg.click(f"#tab-{tab}")
    pg.click(f'#{tab} .sbtn[data-sub="{name}"]')


def trace_guide(pg, box_sel, mask_js):
    """Trace the dotted guide like a child would: follow nearby guide points, lifting the
    finger at big jumps."""
    pts = pg.evaluate(mask_js)
    box = pg.locator(box_sel + " .tr-ink").bounding_box()
    left = pts[:]
    path = [left.pop(0)]
    strokes = [path]
    while left:
        x, y = path[-1]
        k = min(range(len(left)), key=lambda i: (left[i][0] - x) ** 2 + (left[i][1] - y) ** 2)
        nxt = left.pop(k)
        if (nxt[0] - x) ** 2 + (nxt[1] - y) ** 2 > 30 ** 2:
            path = [nxt]
            strokes.append(path)
        else:
            path.append(nxt)
    for st in strokes:
        pg.mouse.move(box["x"] + st[0][0], box["y"] + st[0][1])
        pg.mouse.down()
        for x, y in st[1::2]:
            pg.mouse.move(box["x"] + x, box["y"] + y)
        pg.mouse.up()


def test_every_tab_has_its_activity_switcher(page):
    for tab, subs in {"math": ["hops", "pics"], "between": ["seq", "tens"], "words": ["cards", "star"],
                      "phonics": ["missing", "rhymepic", "flower", "letter"]}.items():
        page.click(f"#tab-{tab}")
        for s in subs:
            page.click(f'#{tab} .sbtn[data-sub="{s}"]')
            assert page.is_visible(f'#{tab} .sub[data-sub="{s}"]')
            assert page.get_attribute(f'#{tab} .sbtn[data-sub="{s}"]', "aria-pressed") == "true"
    page.reload()
    page.click("#tab-phonics")
    assert page.is_visible('#phonics .sub[data-sub="letter"]')  # last choice remembered


def test_picture_adding_right_answer_one_star(page):
    sub(page, "math", "pics")
    page.click("#paApp .atg")  # number buttons
    a, b = page.evaluate("[__sheets.pa.a, __sheets.pa.b]")
    assert len(page.query_selector_all('#paApp .obj[data-g="1"]')) == a
    assert len(page.query_selector_all('#paApp .obj[data-g="2"]')) == b
    wrong = (a + b + 1) % 11
    page.click(f'#paApp .akp button[data-n="{wrong}"]')
    assert stars(page) == 0
    page.click(f'#paApp .akp button[data-n="{a + b}"]')
    assert stars(page) == 1
    page.click(f'#paApp .akp button[data-n="{a + b}"]')
    assert stars(page) == 1


def test_picture_adding_layouts_match_the_sheets(page):
    sub(page, "math", "pics")
    seen = set()
    for _ in range(25):
        lay = page.evaluate("__sheets.pa.layout")
        seen.add(lay)
        assert page.query_selector("#paApp .pa-eq") is not None  # numbers always shown
        if lay == "row":
            assert len(page.query_selector_all("#paApp .pa-n")) == 2
        assert page.evaluate("__sheets.pa.a + __sheets.pa.b") <= 10
        page.click("#paNext")
    assert seen == {"boxes", "mixed", "row"}


def test_picture_adding_tap_to_count(page):
    sub(page, "math", "pics")
    objs = page.query_selector_all("#paApp .obj")
    for o in objs[:3]:
        o.click()
    assert [o.query_selector("i").text_content() for o in objs[:3]] == ["1", "2", "3"]


def test_count_by_tens_caterpillar(page):
    sub(page, "between", "tens")
    miss = page.evaluate("__sheets.ct.miss")
    bank = [int(b.text_content()) for b in page.query_selector_all("#ctBank button")]
    assert len(bank) == 6 and all((i + 1) * 10 in bank for i in miss)
    first = (miss[0] + 1) * 10
    wrong = next(v for v in bank if v != first)
    page.click(f'#ctBank button[data-v="{wrong}"]')
    assert stars(page) == 0
    for i in miss:
        page.click(f'#ctBank button[data-v="{(i + 1) * 10}"]')
    assert stars(page) == 1
    assert [s.text_content() for s in page.query_selector_all("#ctCat .seg span")] == [str(v) for v in range(10, 101, 10)]


def test_super_star_sheet_all_steps(page):
    sub(page, "words", "star")
    page.evaluate("document.querySelector('#ssOther').click()")
    w = page.evaluate("__sheets.ss.w")
    # 1 color the stars
    for el in page.query_selector_all(f'#ssBody .sst[data-w="{w}"]'):
        el.click()
    assert stars(page) == 1
    page.wait_for_selector("#ssTr")
    page.wait_for_timeout(300)
    # 2 trace the word
    trace_guide(page, "#ssTr", "__sheets.ss.tr.mask()")
    page.click("#ssTrDone")
    assert page.evaluate("__sheets.ss.tr.passed")
    page.wait_for_selector("#ssIRead", timeout=4000)
    # 3 read it
    assert w.lower() in page.text_content("#ssBody mark").lower()
    page.click("#ssIRead")
    page.wait_for_selector("#ssSlots", timeout=4000)
    # 4 cut and paste
    for ch in w:
        page.click(f'#ssTiles button[data-l="{ch}"]:not([disabled])')
    page.wait_for_selector("#ssBlank", timeout=4000)
    # 5 write it in two sentences
    for _ in range(2):
        page.wait_for_selector("#ssBlank", timeout=4000)
        for ch in w.lower():
            page.click(f'#ssTiles button[data-l="{ch}"]:not([disabled])')
        page.wait_for_timeout(1000)
    page.wait_for_selector("#party", state="visible", timeout=4000)
    assert "Splash" in page.text_content("#ptext")  # 5th star meets a new friend first
    page.click("#pno")
    page.wait_for_timeout(700)
    assert page.is_visible("#party") and "Super Star" in page.text_content("#ptext")
    assert stars(page) == 5


def test_super_star_sentences_fit_their_word(page):
    sent = page.evaluate("__sheets.SENT")
    import re
    for w, (read, w1, w2) in sent.items():
        assert re.search(rf"\b{re.escape(w)}\b", read, re.I), w
        assert w1.count("_") == 1 and w2.count("_") == 1, w


def test_rhyme_pictures_rows(page):
    sub(page, "phonics", "rhymepic")
    rows = page.query_selector_all("#rpApp .rp-row")
    for row in rows:
        t = row.query_selector(".t").get_attribute("data-w")
        others = [b for b in row.query_selector_all(".rp:not(.t)")]
        bad = [b for b in others if b.get_attribute("data-w")[1:] != t[1:]]
        if bad:
            bad[0].click()
    assert stars(page) == 0
    for row in rows:
        t = row.query_selector(".t").get_attribute("data-w")
        for b in row.query_selector_all(".rp:not(.t)"):
            if b.get_attribute("data-w")[1:] == t[1:]:
                b.click()
    assert stars(page) == 3


def test_rhyme_answers_match_the_sheets(page):
    """Answers written out by hand from her sheets, not computed with the page's own rule."""
    pictures = {"mug": {"jug", "hug"}, "nut": {"cut", "hut"}, "tan": {"van", "can"}, "sad": {"bad", "mad"},
                "jet": {"pet", "vet"}, "fit": {"sit", "kit"}, "dog": {"fog", "log"}, "cat": {"hat", "bat"},
                "sun": {"fun", "bun"}, "rug": {"mug", "bug"}, "pen": {"hen", "ten"}, "top": {"cop", "mop"}}
    flowers = {"tag": ["bag", "lag", "hog", "wag", "rag"], "met": ["let", "get", "cat", "hen", "van"],
               "fig": ["tag", "dig", "two", "rig", "gig"], "hop": ["cap", "lap", "top", "pop", "sun"],
               "bug": ["jud", "gut", "hid", "rug", "hut"]}
    flower_answers = {"tag": {"bag", "lag", "wag", "rag"}, "met": {"let", "get"}, "fig": {"dig", "rig", "gig"},
                      "hop": {"top", "pop"}, "bug": {"rug"}}
    rows = dict((t_, ws) for t_, ws in page.evaluate("__sheets.RH_ROWS"))
    assert set(rows) == set(pictures)
    for t_, ws in rows.items():
        got = {w for w in ws if page.evaluate("([a,b])=>__sheets.rhymes(a,b)", [t_, w])}
        assert got == pictures[t_], t_
    for c, ps in flowers.items():
        got = {w for w in ps if page.evaluate("([a,b])=>__sheets.rhymes(a,b)", [c, w])}
        assert got == flower_answers[c], c


def test_rhyme_flower(page):
    sub(page, "phonics", "flower")
    for _ in range(6):
        c = page.evaluate("__sheets.fl.c")
        petals = page.query_selector_all("#flower .petal")
        need = [p for p in petals if p.get_attribute("data-w")[1:] == c[1:]]
        no = [p for p in petals if p.get_attribute("data-w")[1:] != c[1:]]
        assert 1 <= len(need) <= 4 and len(petals) == 5
        before = stars(page)
        if no:
            no[0].click()
        assert stars(page) == before
        for p in need:
            p.click()
        assert stars(page) == before + 1
        close_party(page)
        page.click("#flNext")


def test_letter_sounds_starts_with_t_then_h(page):
    sub(page, "phonics", "letter")
    for L in "th":
        assert page.evaluate("__sheets.ls.L") == L
        pics = page.query_selector_all("#lsApp .lsp")
        yes = [p for p in pics if p.get_attribute("data-w")[0] == L]
        no = [p for p in pics if p.get_attribute("data-w")[0] != L]
        assert len(pics) == 4 and len(yes) >= 2
        before = stars(page)
        if no:
            no[0].click()
            assert stars(page) == before
        for p in yes:
            p.click()
            assert p.query_selector("b").text_content() == L
        assert stars(page) == before + 1
        page.click("#lsNext")


def test_tracing_numbers_pass_and_scribble_fails(page):
    page.click("#tab-tracing")
    page.wait_for_timeout(400)
    box = page.locator("#trBox .tr-ink").bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.mouse.move(box["x"] + 40, box["y"] + 20)
    page.mouse.up()
    page.click("#trCheck")
    assert stars(page) == 0 and page.text_content("#trfb") != ""
    page.click("#trClr")
    trace_guide(page, "#trBox", "__sheets.tr.t.mask()")
    page.click("#trCheck")
    assert stars(page) == 1
    assert "ok" in page.get_attribute('#trGrid button[data-x="0"]', "class")
    page.reload()
    page.click("#tab-tracing")
    assert "ok" in page.get_attribute('#trGrid button[data-x="0"]', "class")
    assert page.evaluate("__sheets.tr.item") == "1"  # moves on to the next number


def test_tracing_letters(page):
    page.click("#tab-tracing")
    page.click('#trKinds .chip[data-k="letters"]')
    assert page.evaluate("__sheets.tr.item") == "Aa"
    page.click('#trGrid button[data-x="Tt"]')
    page.wait_for_timeout(300)
    trace_guide(page, "#trBox", "__sheets.tr.t.mask()")
    page.click("#trCheck")
    assert stars(page) == 1


# ---------- review fixes ----------
def test_tracing_pays_one_star_per_item(page):
    page.click("#tab-tracing")
    page.wait_for_timeout(300)
    trace_guide(page, "#trBox", "__sheets.tr.t.mask()")
    page.click("#trCheck")
    assert stars(page) == 1
    page.click("#trClr")  # clear and trace the same item again
    trace_guide(page, "#trBox", "__sheets.tr.t.mask()")
    page.click("#trCheck")
    page.click('#trGrid button[data-x="0"]')  # come back to a ticked item
    page.wait_for_timeout(300)
    trace_guide(page, "#trBox", "__sheets.tr.t.mask()")
    page.click("#trCheck")
    assert stars(page) == 1
    assert "already have a star" in page.text_content("#trfb")


TOUCH_TRACE = """(sel)=>{const c=document.querySelector(sel+' .tr-ink'),r=c.getBoundingClientRect(),pts=(sel==='#ssTr'?__sheets.ss.tr:__sheets.tr.t).mask();
  const ev=(type,x,y)=>c.dispatchEvent(new PointerEvent(type,{pointerId:7,pointerType:'touch',isPrimary:true,bubbles:true,cancelable:true,clientX:r.left+x,clientY:r.top+y}));
  const rows={};pts.forEach(p=>(rows[p[1]]=rows[p[1]]||[]).push(p));
  Object.values(rows).forEach(row=>{let prev=null;row.forEach(p=>{if(!prev||p[0]-prev[0]>12){if(prev)ev('pointerup',prev[0],prev[1]);ev('pointerdown',p[0],p[1])}else ev('pointermove',p[0],p[1]);prev=p});ev('pointerup',prev[0],prev[1])})}"""


def test_tracing_works_with_touch_and_a_cancelled_stroke(page):
    page.click("#tab-tracing")
    page.wait_for_timeout(300)
    page.evaluate("""()=>{const c=document.querySelector('#trBox .tr-ink'),r=c.getBoundingClientRect(),pts=__sheets.tr.t.mask();
      const ev=(type,x,y)=>c.dispatchEvent(new PointerEvent(type,{pointerId:7,pointerType:'touch',isPrimary:true,bubbles:true,cancelable:true,clientX:r.left+x,clientY:r.top+y}));
      // a stroke the browser cancels half way (e.g. a palm), then real tracing row by row
      ev('pointerdown',pts[0][0],pts[0][1]);ev('pointermove',pts[5][0],pts[5][1]);ev('pointercancel',pts[5][0],pts[5][1]);
      const rows={};pts.forEach(p=>(rows[p[1]]=rows[p[1]]||[]).push(p));
      Object.values(rows).forEach(row=>{let prev=null;row.forEach(p=>{if(!prev||p[0]-prev[0]>12){if(prev)ev('pointerup',prev[0],prev[1]);ev('pointerdown',p[0],p[1])}else ev('pointermove',p[0],p[1]);prev=p});ev('pointerup',prev[0],prev[1])})}""")
    page.click("#trCheck")
    assert stars(page) == 1


def ss_color(page):
    w = page.evaluate("__sheets.ss.w")
    for el in page.query_selector_all(f'#ssBody .sst[data-w="{w}"]'):
        el.click()
    return w


def test_super_star_steps_pay_once(page):
    sub(page, "words", "star")
    ss_color(page)
    page.wait_for_selector("#ssTr")
    page.wait_for_timeout(300)
    page.evaluate(TOUCH_TRACE, "#ssTr")
    page.evaluate("__sheets.ss.tr.check(true)")
    page.evaluate("__sheets.ss.tr.clear()")  # quick clear and retrace before the next step appears
    page.evaluate(TOUCH_TRACE, "#ssTr")
    page.evaluate("__sheets.ss.tr.check(true)")
    assert stars(page) == 2
    page.wait_for_selector("#ssIRead", timeout=4000)
    page.evaluate("()=>{const b=document.querySelector('#ssIRead');b.click();b.click()}")  # double tap
    page.wait_for_selector("#ssSlots", timeout=4000)
    assert page.evaluate("__sheets.ss.step") == 3  # cut and paste is not skipped


def test_super_star_another_word_during_a_pause(page):
    sub(page, "words", "star")
    ss_color(page)
    page.click("#ssOther")  # before the old word's next step appears
    w = page.evaluate("__sheets.ss.w")
    page.click(f'#ssBody .sst[data-w="{w}"] >> nth=0')
    page.wait_for_timeout(1600)
    assert page.evaluate("__sheets.ss.step") == 0
    assert len(page.query_selector_all("#ssBody .sst.col")) == 1
    page.evaluate("__sheets.ssGo(4)")  # write step: finish sentence 1, then switch word
    word = page.evaluate("__sheets.ss.w").lower()
    for ch in word:
        page.click(f'#ssTiles button[data-l="{ch}"]:not([disabled])')
    page.click("#ssOther")
    page.wait_for_timeout(1200)  # page-error check in the fixture catches stale timers


def test_super_star_leftover_tiles_are_safe(page):
    sub(page, "words", "star")
    page.evaluate("__sheets.ssGo(4)")
    word = page.evaluate("__sheets.ss.w").lower()
    for ch in word:
        page.click(f'#ssTiles button[data-l="{ch}"]:not([disabled])')
    before = stars(page)
    for b in page.query_selector_all("#ssTiles button:not([disabled])"):
        b.click()
    assert stars(page) == before


def test_break_prompt_waits_for_the_super_star(page):
    seed(page, stars=31)  # no friend unlocks for the next 10 stars
    sub(page, "math", "pics")
    page.click("#paApp .atg")
    for _ in range(8):  # 8 problems done today
        a, b = page.evaluate("[__sheets.pa.a, __sheets.pa.b]")
        page.click(f'#paApp .akp button[data-n="{a + b}"]')
        page.click("#paNext")
    sub(page, "words", "star")
    page.evaluate("__sheets.ssGo(4)")
    word = page.evaluate("__sheets.ss.w").lower()
    for _ in range(2):  # 9th and 10th: the last one finishes the sheet
        page.wait_for_selector("#ssTiles button:not([disabled])")
        for ch in word:
            page.click(f'#ssTiles button[data-l="{ch}"]:not([disabled])')
        page.wait_for_timeout(1000)
    page.wait_for_timeout(1200)
    assert "Super Star" in page.text_content("#ptext")
    page.click("#pno")
    page.wait_for_timeout(700)
    assert page.is_visible("#party") and "show a grown-up" in page.text_content("#ptext")


def test_count_with_me_stops_on_next_problem(page):
    sub(page, "math", "pics")
    page.click("#paCount")
    page.click("#paNext")
    page.wait_for_timeout(1200)  # the old count would still be running now
    page.click("#paApp .obj >> nth=0")
    page.wait_for_timeout(600)
    assert page.text_content("#paApp .obj >> nth=0 >> i") == "1"
    assert page.query_selector_all("#paApp .obj.cnt").__len__() == 1


def test_new_problems_dont_pile_up_listeners(browser):
    ctx = browser.new_context()
    ctx.add_init_script(STUB + """
      window.__tm=0;const A=EventTarget.prototype.addEventListener,R=EventTarget.prototype.removeEventListener;
      EventTarget.prototype.addEventListener=function(t,f,o){if(t==='tapmode')window.__tm++;return A.call(this,t,f,o)};
      EventTarget.prototype.removeEventListener=function(t,f,o){if(t==='tapmode')window.__tm--;return R.call(this,t,f,o)};""")
    pg = ctx.new_page()
    pg.goto(PAGE)
    sub(pg, "math", "pics")
    for _ in range(10):
        pg.click("#paNext")
    assert pg.evaluate("window.__tm") == 1
    pg.click("#paApp .atg")  # the one live box still follows the setting
    assert pg.is_visible("#paApp .akp")
    ctx.close()


def test_hidden_tabs_stay_quiet(page):
    seed(page, sub_phonics="letter")
    page.wait_for_timeout(500)
    assert not any("begin with" in s["text"] for s in page.evaluate("window.__said"))
    page.click("#tab-phonics")
    assert any("begin with" in s["text"] for s in page.evaluate("window.__said"))


def test_black_and_grey_emoji_are_kept(page):
    assert page.evaluate(r"__sheets.emojiOk('\u26ab')")  # black circle: dot
    assert page.evaluate(r"__sheets.emojiOk('\u{1F578}\uFE0F')")  # spider web
    words = page.evaluate("__ph.bank.map(x=>x[0])")
    assert "dot" in words and "web" in words
    assert not page.evaluate(r"__sheets.emojiOk('\u{10FFFD}')")  # a missing glyph is rejected


def test_picture_adding_reads_handwriting(page):
    sub(page, "math", "pics")
    a, b = page.evaluate("[__sheets.pa.a, __sheets.pa.b]")
    box = page.locator("#paApp .ansbox canvas").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 12)  # write a "1"
    page.mouse.down()
    for k in range(1, 11):
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 12 + k * (box["height"] - 24) / 10)
    page.mouse.up()
    tpl = len(page.evaluate("JSON.parse(localStorage.getItem('pp_tpl')||'[]')"))
    page.click("#paApp .achk")
    assert page.is_visible("#paApp .acf") and page.text_content("#paApp .arn") == "1"  # a+b is never 1
    assert stars(page) == 0
    page.click("#paApp .an")  # "No" - she shows what she meant
    page.click(f'#paApp .afp button[data-n="{a + b}"]')
    assert stars(page) == 1
    assert len(page.evaluate("JSON.parse(localStorage.getItem('pp_tpl')||'[]')")) > tpl or a + b >= 10


def test_number_grid_fill_in_order(page):
    sub(page, "between", "grid")
    page.click("#ngApp .atg")
    miss = page.evaluate("__sheets.ng.miss")
    shown = [c.text_content() for c in page.query_selector_all("#ngApp .ngc")]
    assert len(shown) == 21 and sum(1 for x in shown if x == "") == len(miss)
    page.click(f'#ngApp .akp button[data-n="{(miss[0] + 1) % 21}"]')
    assert stars(page) == 0
    for n in miss:
        page.wait_for_selector(f'#ngApp .ngc.now[data-n="{n}"]')
        page.click(f'#ngApp .akp button[data-n="{n}"]')
    page.wait_for_timeout(700)
    assert [c.text_content() for c in page.query_selector_all("#ngApp .ngc")] == [str(i) for i in range(21)]
    assert stars(page) == 1
