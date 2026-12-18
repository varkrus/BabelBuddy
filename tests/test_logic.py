"""Logic tests for BabelBuddy (no audio hardware needed). Run: python tests/test_logic.py"""
import os, sys, time, queue, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np
import babelbuddy as b
R = {"pass": 0, "fail": 0}
def ok(c, m):
    R["pass" if c else "fail"] += 1
    if not c: print("FAIL", m)

# --- detection
P = b.LanguagePicker; t0 = 1000.0
p = P()
for k in range(4): p.remember("pt", 0.9, 3.0, now=t0 + k * 10)
ok(p.pick([("es", .40), ("pt", .35), ("gl", .10), ("en", .05)], 0.8, now=t0 + 45)[0] == "pt", "context")
ok(P().pick([("es", .40), ("pt", .35), ("gl", .10), ("en", .05)], 0.8, now=t0)[0] == "es", "no history")
l, c, e = P().pick([("gl", .50), ("es", .30), ("pt", .10)], 3.0, now=t0); ok(l == "es" and c > .85, "galician")
l, c, e = P().pick([("es", .42), ("en", .38), ("it", .10)], 2.5, now=t0); ok(e >= .3 and c < .6, "accent")
l, c, e = P({"es", "pt"}).pick([("it", .60), ("es", .30), ("en", .05)], 2.0, now=t0); ok(l == "es" and c > .8, "expect")
p = P()
for k in range(5): p.remember("es", .9, 4.0, now=t0 + k)
ok(p.pick([("ru", .90), ("es", .05)], 4.0, now=t0 + 10)[0] == "ru", "long clip")
now = time.time(); p = P()
for k in range(5): p.remember("pt", .9, 3.0, now=now - 60 + k * 5)
p.remember("es", .5, 1.0, now=now - 5); ok(p.favourite(b.SPEAKABLE, "es") == "pt", "favourite")
p = P(); p.remember("pt", .9, 3.0, now=t0); ok(p.recent(now=t0 + 300) == {}, "forget")
ok(all(c in b.PIPER_VOICES for c, _ in b.ALL_LANGS), "voices")
ok(set(b.TARGETS.values()) - {"auto"} == set(b.FLAGS), "targets")

# --- own-language flows
class FakeEars:
    def __init__(s, spoken, english, original): s.spoken, s.english, s.original = spoken, english, original
    def hear(s, audio, task, language=None):
        if task == "translate":
            return s.english, language or s.spoken, .95, [(s.spoken, .9), ("en", .02)]
        return s.original, language, .95, None
class FakeTr:
    def translate(s, text, src, dst): return f"<{src}->{dst}: {text}>"
def run(own, spoken, english, original, show_own=False):
    out = []
    e = b.Engine(dict(b.DEFAULTS, my_lang=own, show_own=show_own, outgoing_on=False), b.ModelCache(),
                 lambda k, pl: out.append((k, pl)))
    e.ears, e.translator, e.read_player = FakeEars(spoken, english, original), FakeTr(), None
    q = queue.Queue(); q.put((time.time(), np.zeros(b.SR * 3, dtype=np.float32)))
    t = threading.Thread(target=e._process_incoming, args=(q,)); t.start(); time.sleep(0.4); e.stop_evt.set(); t.join()
    return [pl for k, pl in out if k == "sub"]
ok(run("en", "es", "Follow me", "Sígueme") == ["[ES] Follow me"], "en/es")
ok(run("en", "en", "Nice", "Nice") == [], "skip own")
ok(run("en", "en", "Nice", "Nice", True) == ["[EN] Nice"], "show own")
ok(run("es", "en", "Nice", "Nice") == ["[EN] <en->es: Nice>"], "es/en")
ok(run("es", "pt", "Car?", "Carro?") == ["[PT] <en->es: Car?>"], "es/pt")
ok(run("es", "es", "Go", "Vamos") == [], "es skip own")
ok(run("es", "es", "Go", "Vamos", True) == ["[ES] Vamos"], "es show own")
e = b.Engine(dict(b.DEFAULTS, my_lang="es"), b.ModelCache(), lambda *a: None); e.translator = FakeTr()
ok(e.translate_any("hola", "es", "pt") == "<en->pt: <es->en: hola>>", "pivot")
ok(e.translate_any("hola", "es", "es") == "hola" and e.last_foreign == "en", "same + default")

# --- keybinds
ok(b.make_hotkey({"alt", "ctrl"}, "y") == ("ctrl+alt+y", None), "ctrl alt y")
ok(b.make_hotkey(set(), "f8") == ("f8", None), "f8")
ok(b.make_hotkey(set(), "t")[0] is None and b.make_hotkey({"shift"}, "t")[0] is None, "refuse plain/shift")
for ks in ["KP_Add", "KP_Subtract", "KP_Multiply", "KP_Divide"]:
    spec, prob = b.make_hotkey({"ctrl"}, b.tk_key_name(ks)); ok(prob is None and b.parse_hotkey(spec), ks)
ok(b.pretty_hotkey("ctrl+alt+t") == "Ctrl + Alt + T" and b.pretty_hotkey("") == "Not set", "pretty")

# --- accent colours
ok(b.accent_colors(b.DEFAULT_HUE)[0] == "#d97757", "default accent unchanged")
ok(b.accent_colors(60)[3] == "#1f1e1d" and b.accent_colors(210)[3] == "#ffffff", "readable text on accent")

# --- segmenter
rng = np.random.default_rng(0)
def noise(sec, a): return (rng.standard_normal(int(sec * b.SR)) * a).astype(np.float32)
def speech(sec, amp=0.15):
    t = np.arange(int(sec * b.SR)) / b.SR
    return (amp * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))).astype(np.float32) + noise(sec, .02)
stream = np.concatenate([noise(2, .02), speech(1.5), noise(1.5, .02), speech(2.5), noise(2, .02)])
seg = b.Segmenter(); outs = []
for i in range(0, len(stream) - b.CHUNK + 1, b.CHUNK): outs += seg.push(stream[i:i + b.CHUNK])
ok(len(outs) == 2, f"segmenter finds 2 sentences ({len(outs)})")
print(f"logic tests: {R['pass']} passed, {R['fail']} failed")
