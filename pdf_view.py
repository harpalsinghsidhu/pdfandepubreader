import os

from kivy.app import App
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window 
from kivy.graphics import Color, Rectangle 
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout 
from kivy.uix.button import Button 
from kivy.uix.label import Label 
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget 

GREY = (0.09, 0.09, 0.09, 1)
ON = (0.6, 0.5, 0, 1)


def btn(text, fn, w=None):
    b = Button(text=text, on_release=lambda *_: fn(), background_normal="",
               background_color=GREY, font_size=sp(16))
    if w:
        b.size_hint_x, b.width = None, dp(w)
    return b
    
    
class Page(Widget):
    """Shows one rendered page. Highlights are boxes stored as 0..1 fractions of
    the page image, so they stay in place whatever the screen size."""
    
    def __init__(self, view, **kw):
        super().__init__(**kw)
        self.v, self.tex, self.rects, self.cur, self.p0 = view, None, [], None, None
        self.bind(pos=self.draw, size=self.draw)
        
    def box(self):  # where the page image sits (fit inside the widget)
        tw, th = self.tex.size 
        s = min(self.width / tw, self.height / th)
        w, h = tw * s, th * s
        return self.x + (self.width - w) / 2, self.y + (self.height - h) / 2, w, h
        
    def draw(self, *_):
        self.canvas.clear()
        if not self.tex:
            return 
        x, y, w, h = self.box()
        with self.canvas:
            Color(1, 1, 1, 1)
            Rectangle(texture=self.tex, pos=(x, y), size=(w, h))
            Color(1, 0.9, 0.1, 0.35)
            for r in self.rects + ([self.cur] if self.cur else []):
                Rectangle(pos=(x + r[0] * w, y + r[1] * h),
                          size=((r[2] - r[0]) * w, (r[3] - r[1]) * h))
                          
    def norm(self, t):
        x, y, w, h = self.box()
        return min(max((t.x - x) / w, 0), 1), min(max((t.y - y) / h, 0), 1)
        
    def on_touch_down(self, t):
        if not self.tex or not self.collide_point(*t.pos):
            return False
        t.grab(self)
        if self.v.mark:
            self.p0 = self.norm(t)
            self.cur = list(self.p0) * 2
        return True
        
    def on_touch_move(self, t):
        if t.grab_current is not self:
            return False
        if self.v.mark:
            x, y = self.norm(t)
            a, b = self.p0
            self.cur = [min(a, x), min(b, y), max(a, x), max(b, y)]
            self.draw()
        return True
        
    def on_touch_up(self, t):
        if t.grab_current is not self:
            return False
        t.ungrab(self)
        if self.v.mark:
            c = self.cur
            if c and c[2] - c[0] > 0.02 and c[3] - c[1] > 0.004:
                self.rects.append(c)
                self.v.save()
            self.cur = None
            self.draw()
        elif abs(t.x - t.ox) > dp(80):  # swipe left = next page
            self.v.turn(-1 if t.x > t.ox else 1)
        return True
        
        
class PdfView(BoxLayout):
    def __init__(self, path, store, on_close, **kw):
        super().__init__(orientation="vertical", **kw)
        from jnius import autoclass  # Android only
        self.store, self.on_close, self.mark, self.i = store, on_close, False, 0
        self.tmp = os.path.join(App.get_running_app().user_data_dir, "page.png")
        self.Bitmap = autoclass("android.graphics.Bitmap")
        self.Cfg = autoclass("android.graphics.Bitmap$Config")
        self.Fmt = autoclass("android.graphics.Bitmap$CompressFormat")
        self.Out = autoclass("java.io.FileOutputStream")
        pfd = autoclass("android.os.ParcelFileDescriptor")
        self.pfd = pfd.open(autoclass("java.io.File")(path), pfd.MODE_READ_ONLY)
        self.r = autoclass("android.graphics.pdf.PdfRenderer")(self.pfd)
        self.n = self.r.getPageCount()
        self.b = store.book(path)
        
        bar = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(4))
        bar.add_widget(btn("Back", self.back, 70))
        self.info = Label(font_size=sp(14))
        bar.add_widget(self.info)
        self.tog = ToggleButton(text="Mark", background_normal="", background_down="",
                                background_color=GREY, font_size=sp(16),
                                size_hint_x=None, width=dp(70))
        self.tog.bind(state=self.set_mark)
        bar.add_widget(self.tog)
        bar.add_widget(btn("Undo", self.undo, 70))
        self.add_widget(bar)
        
        self.page = Page(self)
        self.add_widget(self.page)
        
        nav = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(4))
        nav.add_widget(btn("Prev", lambda: self.turn(-1)))
        nav.add_widget(btn("Next", lambda: self.turn(1)))
        self.add_widget(nav)
        self.show(self.b.get("page", 0))
        
    def set_mark(self, inst, state):
        self.mark = state == "down"
        inst.background_color = ON if self.mark else GREY
        
    def show(self, i):
        self.i = max(0, min(i, self.n - 1))
        pg = self.r.openPage(self.i)
        s = Window.width * 1.3 / pg.getWidth()
        w, h = int(pg.getWidth() * s), int(pg.getHeight() * s)
        bmp = self.Bitmap.createBitmap(w, h, self.Cfg.ARGB_8888)
        bmp.eraseColor(-1)  # white (0xFFFFFFFF as a signed int)
        pg.render(bmp, None, None, 1)  # 1 = RENDER_MODE_FOR_DISPLAY
        pg.close()
        out = self.Out(self.tmp)
        bmp.compress(self.Fmt.PNG, 100, out)
        out.close()
        bmp.recycle()
        self.page.tex = CoreImage(self.tmp, nocache=True).texture
        self.page.rects = self.b.setdefault("hl", {}).setdefault(str(self.i), [])
        self.page.draw()
        self.info.text = "%d / %d" % (self.i + 1, self.n)
        self.b["page"] = self.i
        self.store.save()
        
    def turn(self, d):
        if 0 <= self.i + d < self.n:
            self.show(self.i + d)
            
    def undo(self):
        if self.page.rects:
            self.page.rects.pop()
            self.page.draw()
            self.save()
            
    def save(self):
        self.store.save()
        
    def close(self):
        self.save()
        try:
            self.r.close()
            self.pfd.close()
        except Exception:
            pass 
            
    def back(self):
        self.close()
        self.on_close()
        
        
