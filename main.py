import json
import os

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window 
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button 
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label 
from kivy.uix.scrollview import ScrollView

from epub_view import EpubView
from pdf_view import PdfView

Window.clearcolor = (0, 0, 0, 1)
GREY = (0.09, 0.09, 0.09, 1)
DIRS = ["/storage/emulated/0/" + d for d in ("Download", "Documents", "Books")]


def btn(text, fn, w=None, h=None):
    b = Button(text=text, on_release=lambda *_: fn(), background_normal="",
               background_color=GREY, font_size=sp(16), shorten=True)
    b.bind(size=lambda i, s: setattr(i, "text_size", (s[0] - dp(16), s[1])))
    if w:
        b.size_hint_x, b.width = None, dp(w)
    if h:
        b.size_hint_y, b.height = None, dp(h)
    return b
    
    
class Store:
    """progress.json: last opened book, plus page/chapter/highlights per book."""
    
    def __init__(self, path):
        self.path, self.d = path, {"last": None, "books": {}}
        try:
            with open(path) as f:
                self.d.update(json.load(f))
        except (OSError, ValueError):
            pass 
            
    def book(self, p):
        return self.d["books"].setdefault(p, {})
        
    def save(self):
        try:
            with open(self.path, "w") as f:
                json.dump(self.d, f)
        except OSError:
            pass 
            
            
class ReaderApp(App):
    def build(self):
        self.store = Store(os.path.join(self.user_data_dir, "progress.json"))
        self.view = None
        self.box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        Window.bind(on_keyboard=self.on_key)
        self.show_home()
        Clock.schedule_once(self.access, 0.5)
        return self.box
        
    # ---- storage access (Android 11+ needs "All files access" to list PDFs/EPUBs)
    def access(self, *_):
        try:
            from android.permissions import request_permissions, Permission 
            request_permissions([Permission.READ_EXTERNAL_STORAGE])
        except Exception:
            pass 
        try:
            from jnius import autoclass
            if autoclass("android.os.Environment").isExternalStorageManager():
                return 
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            Uri = autoclass("android.net.Uri")
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            act.startActivity(Intent(
                Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                Uri.parse("package:" + act.getPackageName())))
        except Exception:
            pass 
            
    def scan(self):
        found = []
        for d in DIRS:
            for root, _dirs, files in os.walk(d):
                found += [os.path.join(root, f) for f in files
                          if f.lower().endswith((".pdf", ".epub"))]
        return sorted(found, key=lambda p: os.path.basename(p).lower())
        
    # ---- screens
    def show_home(self):
        self.view = None
        b = self.box
        b.clear_widgets()
        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        head.add_widget(Label(text="Library", font_size=sp(22)))
        head.add_widget(btn("Rescan", self.show_home, w=90))
        b.add_widget(head)
        
        last = self.store.d["last"]
        if last and os.path.exists(last):
            b.add_widget(btn("Continue: " + os.path.basename(last),
                             lambda: self.open(last), h=60))
                             
        books = self.scan()
        sv = ScrollView()
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(6))
        grid.bind(minimum_height=grid.setter("height"))
        for p in books:
            grid.add_widget(btn(os.path.basename(p), lambda p=p: self.open(p), h=56))
        sv.add_widget(grid)
        b.add_widget(sv)
        self.msg = Label(font_size=sp(13), size_hint_y=None, height=dp(44),
                         color=(1, 0.7, 0.4, 1), text="" if books else
                         "No books in Download, Documents or Books.\n"
                         "Allow All files access, then tap Rescan.")
        b.add_widget(self.msg)
        
    def open(self, path):
        try:
            cls = EpubView if path.lower().endswith(".epub") else PdfView
            view = cls(path, self.store, self.show_home)
        except Exception as e:
            self.msg.text = "Can't open: %s" % e
            return 
        self.store.d["last"] = path 
        self.store.save()
        self.view = view
        self.box.clear_widgets()
        self.box.add_widget(view)
        
    # ---- system events
    def on_key(self, win, key, *args):
        if key == 27 and self.view:  # system back gesture: go to library
            self.view.back()
            return True
            
    def on_pause(self):
        if self.view:
            self.view.save()
        self.store.save()
        return True
        
    def on_resume(self):
        if not self.view:
            self.show_home()  # rescan after granting file access
            
    def on_stop(self):
        self.on_pause()
        
        
if __name__ == "__main__":
    ReaderApp().run()
    
