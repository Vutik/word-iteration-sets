#!/usr/bin/env python3 -I
"""Adds a language to the multilingual sets, offline: Apple's translator (tools/apple_translate.swift)
for the languages it has, WikDict (the offline dictionaries' source, tools/dictionaries) for the words
of one it lacks, such as Czech — titles, descriptions and examples then stay to be written by hand.
    tools/translate_sets.py nl            # translate, write build/translate-nl.json and build/translate-nl.tsv to check
    tools/translate_sets.py nl --apply    # write the checked build/translate-nl.json into the sets
    tools/translate_sets.py nl --source=wikdict   # the other source → build/translate-nl.wikdict.json
    tools/translate_sets.py nl --compare  # words the two sources translate differently → build/compare-nl.json
Words are translated from English; a noun as "the <word>", so the article comes with it and the bare
word becomes an alternate (as in the German and Spanish forms). Titles, descriptions and example
sentences too. Edit build/translate-<lang>.json before --apply to fix a translation."""
import json, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
TRANSLATOR = {"pt": "pt-BR"}  # the variant Apple translates into
APPLE = {"nl", "pt"}           # the rest go through WikDict
ARTICLES = {"nl": ("de ", "het "), "pt": ("o ", "a ", "os ", "as ")}

def sets():
    for meta_path in sorted(ROOT.glob("sets/*/set.json")):
        meta = json.loads(meta_path.read_text())
        if "en" in meta.get("languages", []) and len(meta["languages"]) >= 8:
            yield meta_path, meta, json.loads((meta_path.parent / "words.json").read_text())

def collect():
    items = {}
    for path, meta, words in sets():
        sid = path.parent.name
        items[f"{sid}|title"] = meta["title"]["en"]
        if "description" in meta: items[f"{sid}|description"] = meta["description"]["en"]
        for i, word in enumerate(words["words"]):
            en = word["forms"]["en"]
            text = en["text"]
            items[f"{sid}|w{i}"] = f"the {text}" if en.get("partOfSpeech") == "noun" and not text.startswith("the ") else text
            for j, ex in enumerate(word.get("examples", [])):
                items[f"{sid}|w{i}|e{j}"] = ex["text"] if ex["language"] == "en" else ex["translations"].get("en", "")
    return {k: v for k, v in items.items() if v}

def translate(items, lang):
    binary = Path(tempfile.gettempdir()) / "apple_translate"
    if not binary.exists():
        subprocess.run(["swiftc", "-O", "-parse-as-library", str(ROOT / "tools/apple_translate.swift"), "-o", str(binary)], check=True)
    # The same word recurs across sets (the frequency sets of eight languages share most of their
    # words): each distinct text is translated once.
    # Saved after every chunk to build/cache-<lang>.json: a run that stops resumes where it left off.
    cache_path = BUILD / f"cache-{lang}.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    todo = sorted(set(items.values()) - cache.keys())
    for start in range(0, len(todo), 50):
        chunk = todo[start:start + 50]
        payload = json.dumps([{"id": str(i), "text": t} for i, t in enumerate(chunk)])
        out = subprocess.run([str(binary), "en", TRANSLATOR.get(lang, lang)], input=payload, capture_output=True, text=True)
        if out.returncode: sys.exit(out.stderr)
        cache.update({chunk[int(i)]: t for i, t in json.loads(out.stdout).items()})
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
        print(f"  {lang}: {len(cache)}/{len(cache) + len(todo) - start - len(chunk)}", flush=True)
    return {k: cache[v] for k, v in items.items() if v in cache}

def wikdict(items, lang):
    """A word with no Apple translation: its English form in WikDict's en-<lang>, with the same part of
    speech, then any, then the singular; failing that, the set's other forms through <code>-<lang>."""
    import importlib.util, sqlite3, collections
    spec = importlib.util.spec_from_file_location("dicts", ROOT / "tools/dictionaries/build.py")
    dicts = importlib.util.module_from_spec(spec); spec.loader.exec_module(dicts)
    tables = {}
    def table(code):
        if code not in tables:
            best = {}
            try:
                with sqlite3.connect(dicts.download(f"{code}-{lang}")) as source:
                    for word, pos, sense, translations, rank, reliable in dicts.meanings(source, collections.Counter()):
                        for key in ((word.lower(), pos), (word.lower(), "*")):
                            if key not in best or (reliable, rank) > best[key][0]:
                                best[key] = ((reliable, rank), translations[0])
            except Exception as error:
                print(f"  {code}-{lang}: {error}")
            tables[code] = best
        return tables[code]
    def bare(text, code, pos):
        text = text.strip()
        if pos == "verb" and code == "en" and text.startswith("to "): text = text[3:]
        for article in ("the ", "a ", "an ", "der ", "die ", "das ", "el ", "la ", "los ", "las ", "le ", "les ", "l'", "il ", "lo ", "gli ", "i "):
            if text.lower().startswith(article) and code != "en" or (code == "en" and article in ("the ", "a ", "an ") and text.lower().startswith(article)):
                return text[len(article):]
        return text
    out = {}
    for key, (forms, pos) in items.items():
        en = bare(forms["en"], "en", pos).lower()
        t = table("en")
        hit = t.get((en, pos)) or t.get((en, "*"))
        if not hit and en.endswith("s"):
            hit = t.get((en[:-1], "*")) or (en.endswith("es") and t.get((en[:-2], "*")))
        for code in ("pl", "de", "ru", "fr", "es", "it"):
            if hit or code not in forms: break
            word = bare(forms[code], code, pos).lower()
            hit = table(code).get((word, pos)) or table(code).get((word, "*"))
        if hit: out[key] = hit[1]
    return out

def lower_first(text, source):
    return text[:1].lower() + text[1:] if text and source[:1].islower() else text

def form(text, lang, noun):
    text = text.strip().rstrip(".")
    if noun:
        for article in ARTICLES.get(lang, ()):
            if text.lower().startswith(article):
                return {"text": text[:len(article)].lower() + text[len(article):], "alternates": [text[len(article):]]}
    return text

def collect_words():
    items = {}
    for path, meta, words in sets():
        for i, word in enumerate(words["words"]):
            en = word["forms"]["en"]
            forms = {code: (f if isinstance(f, str) else f["text"]) for code, f in word["forms"].items()}
            items[f"{path.parent.name}|w{i}"] = (forms, en.get("partOfSpeech"))
    return items

def compare(lang):
    """Words where Apple and WikDict disagree (articles and case aside): build/compare-<lang>.json,
    the list to check by hand. Needs both runs: <lang> --source=apple and <lang> --source=wikdict."""
    runs = {name: json.loads((BUILD / f"translate-{lang}{suffix}.json").read_text())
            for name, suffix in (("apple", "" if lang in APPLE else ".apple"),
                                 ("wikdict", ".wikdict" if lang in APPLE else ""))}
    def bare(form):
        text = form if isinstance(form, str) else (form or {}).get("text", "")
        text = text.lower().strip()
        for article in ARTICLES.get(lang, ()):
            if text.startswith(article): return text[len(article):]
        return text
    differ, same, seen = [], 0, set()
    for sid, entry in runs["apple"].items():
        for a, w in zip(entry["words"], runs["wikdict"][sid]["words"]):
            if a["en"] in seen: continue
            seen.add(a["en"])
            if bare(a["form"]) == bare(w["form"]): same += 1
            else: differ.append({"en": a["en"], "apple": a["form"], "wikdict": w["form"]})
    out = BUILD / f"compare-{lang}.json"
    out.write_text(json.dumps(differ, ensure_ascii=False, indent=1))
    print(f"{lang}: {same} agree, {len(differ)} differ → {out}")

def main():
    lang = sys.argv[1]
    BUILD.mkdir(exist_ok=True)
    default = "apple" if lang in APPLE else "wikdict"
    source = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--source=")), default)
    assert source in ("apple", "wikdict"), source
    # The default source writes translate-<lang>.json; the other one translate-<lang>.<source>.json.
    plan_path = BUILD / (f"translate-{lang}.json" if source == default else f"translate-{lang}.{source}.json")
    if "--compare" in sys.argv:
        return compare(lang)
    if "--apply" not in sys.argv:
        if source == "apple":
            items = collect(); done = translate(items, lang)
        else:
            items = collect_words(); done = wikdict(items, lang)
        # Hand-written translations, by English form, for what no source has (tools/translations/<lang>.json).
        overrides_path = ROOT / "tools/translations" / f"{lang}.json"
        overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
        # Titles, descriptions and examples written or checked by hand (tools/translations/<lang>-sets.json):
        # they win over the machine translation; the frequency sets' title and description follow a template.
        sets_path = ROOT / "tools/translations" / f"{lang}-sets.json"
        texts = json.loads(sets_path.read_text()) if sets_path.exists() else {}
        def set_text(sid, field):
            top = texts.get("top_words")
            if top and sid.startswith("top-words-"):
                _, _, code, part = sid.split("-")
                n = int(part); span = f"{(n - 1) * 100 + 1}–{n * 100}"
                return top[field].format(language=top["languages"][code], range=span)
            return texts.get(field + "s", {}).get(sid) or done.get(f"{sid}|{field}")
        plan, rows = {}, ["set\tid\ten\tde\tfr\tes\t" + lang]
        for path, meta, words in sets():
            sid = path.parent.name
            entry = {"title": set_text(sid, "title"), "description": set_text(sid, "description"), "words": []}
            rows.append(f"{sid}\ttitle\t{meta['title']['en']}\t{meta['title'].get('de','')}\t{meta['title'].get('fr','')}\t{meta['title'].get('es','')}\t{entry['title']}")
            for i, word in enumerate(words["words"]):
                en = word["forms"]["en"]; noun = en.get("partOfSpeech") == "noun"
                f = form(lower_first(overrides.get(en["text"]) or done.get(f"{sid}|w{i}", ""), en["text"]), lang, noun)
                examples = []
                for j, ex in enumerate(word.get("examples", [])):
                    original = ex["text"] if ex["language"] == "en" else ex["translations"].get("en", "")
                    examples.append(texts.get("examples", {}).get(ex["text"]) or texts.get("examples", {}).get(original) or done.get(f"{sid}|w{i}|e{j}"))
                entry["words"].append({"en": en["text"], "form": f, "examples": examples})
                show = lambda x: x if isinstance(x, str) else x["text"]
                fs = word["forms"]
                rows.append(f"{sid}\tw{i}\t{en['text']}\t{show(fs.get('de',''))}\t{show(fs.get('fr',''))}\t{show(fs.get('es',''))}\t{show(f)}")
            plan[sid] = entry
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1))
        (BUILD / f"translate-{lang}.tsv").write_text("\n".join(rows) + "\n")
        print(f"{len(items)} strings → {plan_path} and {plan_path.with_suffix('.tsv')}")
        return
    plan = json.loads(plan_path.read_text())
    for path, meta, words in sets():
        entry = plan[path.parent.name]
        if entry.get("title"): meta["title"][lang] = entry["title"]
        if entry.get("description"): meta.setdefault("description", {})[lang] = entry["description"]
        if lang not in meta["languages"]: meta["languages"].append(lang)
        for word, new in zip(words["words"], entry["words"]):
            assert word["forms"]["en"]["text"] == new["en"], (path, new["en"])
            if new["form"]: word["forms"][lang] = new["form"]
            for ex, text in zip(word.get("examples", []), new["examples"]):
                if text: ex.setdefault("translations", {})[lang] = text
        path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        (path.parent / "words.json").write_text(json.dumps(words, ensure_ascii=False, indent=1) + "\n")
    print("applied; run tools/build.py")

if __name__ == "__main__":
    main()
