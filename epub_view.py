import posixpath
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote 

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button 
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label 
from kivy.uix.scrollview import ScrollView
from kivy.utils import escape_markup

GREY = (0.09, 0.09, 0.09, 1)
BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
         "section", "blockquote"}
SKIP = {"script", "style", "title"}


def btn(text, fn, w=None):
    b = Button(text=text, on_release=lambda *_: fn(), background_normal="",
               background_color=GREY, font_size=sp(16))
    if w:
        b.size_hint_x, b.width = None, dp(w)
    return b
    
    
class Txt(HTMLParser):
    """Chapter HTML -> plain text, one line per block element."""
    
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0
        
    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK:
            self.out.append("\n")
            
    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK:
            self.out.append("\n")
            
    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)
            
            
class EpubView(BoxLayout):
    def __init__(self, path, store, on_close, **kw):
        super().__init__(orientation="vertical", **kw)
        self.store, self.on_close = store, on_close
        self.z = zipfile.ZipFile(path)
        self.chapters = self.spine()
        if not self.chapters:
            raise ValueError("no readable chapters")
        self.b = store.book(path)
        self.ch = min(self.b.get("ch", 0), len(self.chapters) - 1)
        self.fs = self.b.get("fs", 18)
        self.start, self.labels, self.paras, self.hls, self.want = None, [], [], [], None
        
        bar = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(4))
        bar.add_widget(btn("Back", self.back, 70))
        self.info = Label(font_size=sp(14))
        bar.add_widget(self.info)
        bar.add_widget(btn("A-", lambda: self.set_size(-2), 56))
        bar.add_widget(btn("A+", lambda: self.set_size(2), 56))
        self.add_widget(bar)
        
        self.sv = ScrollView()
        self.grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(10), padding=dp(12))
        self.grid.bind(minimum_height=self.grid.setter("height"), height=self.restore)
        self.sv.add_widget(self.grid)
        self.add_widget(self.sv)
        
        nav = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(4))
        nav.add_widget(btn("Prev", lambda: self.go(-1)))
        nav.add_widget(btn("Next", lambda: self.go(1)))
        self.add_widget(nav)
        self.load(self.b.get("y", 1))
    
    # ---- epub parsing: container.xml -> .opf -> spine (reading order)
    def spine(self):
        z = self.z
        opf = ET.fromstring(z.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
        o = ET.fromstring(z.read(opf))
        href = {i.get("id"): i.get("href") for i in o.iterfind(".//{*}manifest/{*}item")}
        base, out = posixpath.dirname(opf), []
        for r in o.iterfind(".//{*}spine/{*}itemref"):
            h = href.get(r.get("idref"))
            if h and h.lower().endswith((".xhtml", ".html", ".htm", ".xml")):
                out.append(posixpath.normpath(posixpath.join(base, unquote(h))))
        return out
        
    # ---- chapter display: one Label per paragraph (a single huge label would
    # exceed the GPU texture limit), every word is a tappable [ref]
    def load(self, y=1):
        self.start = None
        p = Txt()
        try:
            p.feed(self.z.read(self.chapters[self.ch]).decode("utf-8", "ignore"))
        except Exception:
            pass 
        lines = [" ".join(s.split()) for s in "".join(p.out).split("\n")]
        self.paras = [s for s in lines if s] or ["(no text in this chapter)"]
        self.hls = self.b.setdefault("hl", {}).setdefault(str(self.ch), [])
        self.grid.clear_widgets()
        self.labels = []
        for i in range(len(self.paras)):
            lab = Label(markup=True, size_hint_y=None, halign="left", valign="top",
                        font_size=sp(self.fs))
            lab.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                     texture_size=lambda w, v: setattr(w, "height", v[1]),
                     on_ref_press=lambda w, ref, i=i: self.tap(i, int(ref)))
            lab.text = self.markup(i)
            self.labels.append(lab)
            self.grid.add_widget(lab)
        self.info.text = "Chapter %d / %d" % (self.ch + 1, len(self.chapters))
        self.want = y
        Clock.schedule_once(lambda dt: setattr(self, "want", None), 1.5)
        
    def restore(self, *_):
        # content height settles over a few frames; keep re-applying the saved spot
        if self.want is not None:
            self.sv.scroll_y = self.want 
            
    def markup(self, pi):
        hl = {w for p, a, b in self.hls if p == pi for w in range(a, b + 1)}
        out = []
        for i, w in enumerate(self.paras[pi].split(" ")):
            t = "[ref=%d]%s[/ref]" % (i, escape_markup(w))
            if i in hl:
                t = "[color=ffd54a]%s[/color]" % t
            elif self.start == (pi, i):
                t = "[color=4fc3f7]%s[/color]" % t
            out.append(t)
        return " ".join(out)
        
    def refresh(self, pi):
        self.labels[pi].text = self.markup(pi)
        
    # ---- highlighting: tap first word, tap last word (same paragraph);
    # tap a highlighted word to remove that highlight
    def tap(self, pi, wi):
        for h in self.hls:
            if h[0] == pi and h[1] <= wi <= h[2]:
                self.hls.remove(h)
                self.refresh(pi)
                self.store.save()
                return 
        old = self.start 
        if old and old[0] == pi:
            a, b = sorted((old[1], wi))
            self.hls.append([pi, a, b])
            self.start = None
            self.store.save()
        else:
            self.start = (pi, wi)
        self.refresh(pi)
        if old and old[0] != pi:
            self.refresh(old[0])
            
    # ---- navigation + saving
    def go(self, d):
        n = self.ch + d
        if 0 <= n < len(self.chapters):
            self.ch = n
            self.save(1)
            self.load(1)
            
    def set_size(self, d):
        self.fs = max(12, min(40, self.fs + d))
        for lab in self.labels:
            lab.font_size = sp(self.fs)
        self.save()
        
    def save(self, y=None):
        self.b["ch"] = self.ch
        self.b["y"] = self.sv.scroll_y if y is None else y
        self.b["fs"] = self.fs
        self.store.save()
        
    def close(self):
        self.save()
        self.z.close()
        
    def back(self):
        self.close()
        self.on_close()
        
        
            
