#!/usr/bin/env python3

import struct
import os
import sys
import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageTk


# ─────────────────────────────────────────────
# DAV parsing
# ─────────────────────────────────────────────

def read_u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]

def read_u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def decode_pixel(pixel, fmt):
    if fmt == "bgr555":
        b = ((pixel >> 10) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x1F) * 255 // 31
        r = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, 255)
    elif fmt == "abgr1555":
        a = 255 if (pixel >> 15) & 1 else 0
        b = ((pixel >> 10) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x1F) * 255 // 31
        r = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, a)
    elif fmt == "abgr1555inv":
        a = 0 if (pixel >> 15) & 1 else 255
        b = ((pixel >> 10) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x1F) * 255 // 31
        r = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, a)
    elif fmt == "rgb565":
        r = ((pixel >> 11) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x3F) * 255 // 63
        b = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, 255)
    elif fmt == "argb1555":
        a = 255 if (pixel >> 15) & 1 else 0
        r = ((pixel >> 10) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x1F) * 255 // 31
        b = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, a)
    elif fmt == "argb1555inv":
        a = 0 if (pixel >> 15) & 1 else 255
        r = ((pixel >> 10) & 0x1F) * 255 // 31
        g = ((pixel >> 5)  & 0x1F) * 255 // 31
        b = ((pixel >> 0)  & 0x1F) * 255 // 31
        return (r, g, b, a)
    return (0, 0, 0, 255)


def find_sections(data):
    file_size = len(data)
    markers   = []
    pos = 0
    while pos < file_size - 8:
        if data[pos:pos+4] == b'----':
            marker_pos    = pos
            pos          += 4
            content_start = pos
            while pos < file_size - 4:
                if data[pos:pos+4] == b'----':
                    break
                pos += 1
            content = data[content_start:pos].decode('ascii', errors='replace').strip()
            if data[pos:pos+4] == b'----':
                pos += 4
            markers.append((content, marker_pos, pos))
        else:
            pos += 1

    result = {}
    for i, (name, marker_off, data_start) in enumerate(markers):
        data_end = markers[i+1][1] if i+1 < len(markers) else file_size
        result[name] = (data_start, data_end)
    return result





def find_page_dimensions(pixel_count):
    preferred  = [256, 512, 128, 1024, 64]
    candidates = []
    for w in preferred:
        if pixel_count % w == 0:
            h = pixel_count // w
            candidates.append((w, h))
    side = int(math.isqrt(pixel_count))
    if side * side == pixel_count and (side, side) not in candidates:
        candidates.insert(0, (side, side))
    return candidates


PAGE_SIZE   = 131082
PAGE_HEADER = b'\x00\x00\x00\x01'
HEADER_SKIP = 10


def find_sub_pages(data, start, end):
    total = end - start
    if total % PAGE_SIZE == 0:
        count = total // PAGE_SIZE
        return [start + i * PAGE_SIZE for i in range(count)]

    # scan fallback
    pages = []
    pos   = start
    while pos < end - HEADER_SKIP:
        if data[pos:pos+4] == PAGE_HEADER and data[pos+4] < 0x10 and data[pos+5] == 0:
            pages.append(pos)
            pos += PAGE_SIZE
            continue
        pos += 1
    return pages if pages else [start]


def decode_page(data, page_start, page_end, fmt):
    pixel_start = page_start + HEADER_SKIP
    pixel_bytes = page_end - pixel_start
    pixel_count = pixel_bytes // 2

    if pixel_count <= 0:
        return None

    dims = find_page_dimensions(pixel_count)
    if not dims:
        # fallback
        for w in range(512, 0, -1):
            if pixel_count % w == 0:
                dims = [(w, pixel_count // w)]
                break
    if not dims:
        return None

    w, h = dims[0]
    pixels = []
    for i in range(w * h):
        pos = pixel_start + i * 2
        if pos + 2 > len(data):
            pixels.append((0, 0, 0, 0))
            continue
        pix = read_u16(data, pos)
        pixels.append(decode_pixel(pix, fmt))

    img = Image.new('RGBA', (w, h))
    img.putdata(pixels)
    return img


def parse_exp_tex(data, start, end):
    """4-byte count header then 8-byte records: id(u16) page(u16) param(u16) pad(u16)"""
    size    = end - start
    entries = []
    if size < 4:
        return entries
    count = read_u32(data, start)
    pos   = start + 4
    for i in range(count):
        base = pos + i * 8
        if base + 8 > end:
            break
        entries.append({
            "id":    read_u16(data, base+0),
            "page":  read_u16(data, base+2),
            "param": read_u16(data, base+4),
        })
    return entries


def load_dav(path, fmt="bgr555"):
    with open(path, "rb") as f:
        data = f.read()

    if data[0:4] != b'VDX7':
        raise ValueError("Not a VDX7 file")

    sections = find_sections(data)

    exp_key  = next((k for k in sections if 'Exp' in k), None)
    page_key = next((k for k in sections if 'Page' in k), None)



    exp_tex = []
    if exp_key:
        s, e    = sections[exp_key]
        exp_tex = parse_exp_tex(data, s, e)

    pages = []
    if page_key:
        s, e       = sections[page_key]
        page_offs  = find_sub_pages(data, s, e)
        for i, poff in enumerate(page_offs):
            pend = page_offs[i+1] if i+1 < len(page_offs) else e
            img  = decode_page(data, poff, pend, fmt)
            if img:
                pages.append(img)

    return exp_tex, pages



# ─────────────────────────────────────────────
# GUI
# ─────────────────────────────────────────────

FORMATS = ["bgr555", "abgr1555", "abgr1555inv", "argb1555", "argb1555inv", "rgb565"]
BG_DARK   = "#1a1a1a"
BG_PANEL  = "#242424"
BG_CARD   = "#2e2e2e"
FG_TEXT   = "#e8e8e8"
FG_DIM    = "#888888"
ACCENT    = "#c8a96e"
ACCENT2   = "#6e9ec8"
FONT_MAIN = ("Courier New", 10)
FONT_BOLD = ("Courier New", 10, "bold")
FONT_MONO = ("Courier New", 9)


class DAVViewer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DAV Texture Viewer")
        self.geometry("1200x800")
        self.configure(bg=BG_DARK)
        self.minsize(800, 600)

        self.dav_data    = None

        self.exp_tex     = []
        self.pages       = []
        self.current_fmt = tk.StringVar(value="argb1555inv")
        self.zoom        = tk.IntVar(value=2)
        self.view_mode   = tk.StringVar(value="pages")
        self.current_path = None

        self._build_ui()
        self._apply_style()

    def _apply_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame",       background=BG_DARK)
        style.configure("Panel.TFrame", background=BG_PANEL)
        style.configure("TLabel",       background=BG_DARK,  foreground=FG_TEXT,
                        font=FONT_MAIN)
        style.configure("Dim.TLabel",   background=BG_PANEL, foreground=FG_DIM,
                        font=FONT_MONO)
        style.configure("Title.TLabel", background=BG_DARK,  foreground=ACCENT,
                        font=("Courier New", 13, "bold"))
        style.configure("TButton",      background=BG_CARD,  foreground=FG_TEXT,
                        font=FONT_BOLD, relief="flat", borderwidth=0)
        style.map("TButton",
                  background=[("active", ACCENT), ("pressed", ACCENT)],
                  foreground=[("active", BG_DARK)])
        style.configure("TCombobox",    fieldbackground=BG_CARD, background=BG_CARD,
                        foreground=FG_TEXT, font=FONT_MONO)
        style.configure("TScrollbar",   background=BG_PANEL, troughcolor=BG_DARK,
                        arrowcolor=FG_DIM)
        style.configure("TScale",       background=BG_DARK, troughcolor=BG_CARD)

    def _build_ui(self):
        # ── top bar ──────────────────────────────
        top = tk.Frame(self, bg=BG_DARK, pady=8, padx=12)
        top.pack(fill="x", side="top")

        tk.Label(top, text="DAV VIEWER", bg=BG_DARK, fg=ACCENT,
                 font=("Courier New", 14, "bold")).pack(side="left", padx=(0, 20))

        ttk.Button(top, text="Open .dav file",
                   command=self._open_file).pack(side="left", padx=4)

        ttk.Button(top, text="Export all pages",
                   command=self._export_pages).pack(side="left", padx=4)

        # format selector
        tk.Label(top, text="Format:", bg=BG_DARK, fg=FG_DIM,
                 font=FONT_MONO).pack(side="left", padx=(16, 4))
        fmt_box = ttk.Combobox(top, textvariable=self.current_fmt,
                               values=FORMATS, width=14, state="readonly")
        fmt_box.pack(side="left", padx=4)
        fmt_box.bind("<<ComboboxSelected>>", lambda e: self._reload_fmt())

        # view mode
        tk.Label(top, text="View:", bg=BG_DARK, fg=FG_DIM,
                 font=FONT_MONO).pack(side="left", padx=(16, 4))


        # zoom
        tk.Label(top, text="Zoom:", bg=BG_DARK, fg=FG_DIM,
                 font=FONT_MONO).pack(side="left", padx=(16, 4))
        for z in [1, 2, 4]:
            tk.Radiobutton(top, text=f"{z}x", variable=self.zoom, value=z,
                           bg=BG_DARK, fg=FG_TEXT, selectcolor=BG_CARD,
                           activebackground=BG_DARK, activeforeground=ACCENT,
                           font=FONT_MAIN, command=self._refresh_grid
                           ).pack(side="left", padx=2)

        self.status_label = tk.Label(top, text="No file loaded",
                                     bg=BG_DARK, fg=FG_DIM, font=FONT_MONO)
        self.status_label.pack(side="right", padx=8)

        # ── main split ───────────────────────────
        main = tk.Frame(self, bg=BG_DARK)
        main.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # left: thumbnail grid
        left = tk.Frame(main, bg=BG_PANEL, width=820)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        left.pack_propagate(False)

        grid_header = tk.Frame(left, bg=BG_PANEL, pady=4)
        grid_header.pack(fill="x", padx=8)
        self.grid_title = tk.Label(grid_header, text="Texture Pages",
                                   bg=BG_PANEL, fg=ACCENT, font=FONT_BOLD)
        self.grid_title.pack(side="left")

        # scrollable canvas for grid
        canvas_frame = tk.Frame(left, bg=BG_PANEL)
        canvas_frame.pack(fill="both", expand=True, padx=4, pady=4)

        self.canvas = tk.Canvas(canvas_frame, bg=BG_PANEL,
                                highlightthickness=0)
        vbar = ttk.Scrollbar(canvas_frame, orient="vertical",
                             command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.grid_frame = tk.Frame(self.canvas, bg=BG_PANEL)
        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.grid_frame, anchor="nw")

        self.grid_frame.bind("<Configure>", self._on_grid_resize)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<MouseWheel>", self._on_scroll)
        self.canvas.bind("<Button-4>",   self._on_scroll)
        self.canvas.bind("<Button-5>",   self._on_scroll)

        # right: detail panel
        right = tk.Frame(main, bg=BG_PANEL, width=320)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        tk.Label(right, text="DETAIL", bg=BG_PANEL, fg=ACCENT,
                 font=FONT_BOLD, pady=8).pack()

        self.detail_canvas = tk.Canvas(right, bg=BG_CARD,
                                       width=280, height=280,
                                       highlightthickness=1,
                                       highlightbackground=ACCENT)
        self.detail_canvas.pack(padx=16, pady=8)

        self.detail_info = tk.Label(right, text="Click a texture to inspect",
                                    bg=BG_PANEL, fg=FG_DIM, font=FONT_MONO,
                                    justify="left", wraplength=280)
        self.detail_info.pack(padx=16, pady=4, anchor="w")

        ttk.Button(right, text="Export this texture",
                   command=self._export_selected).pack(padx=16, pady=4, fill="x")

        self.selected_img  = None
        self.selected_info = None
        self._thumb_refs   = []  # keep references to avoid GC

    def _on_grid_resize(self, event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_resize(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)

    def _on_scroll(self, event):
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        else:
            self.canvas.yview_scroll(1, "units")

    def _open_file(self):
        path = filedialog.askopenfilename(
            title="Open DAV file",
            filetypes=[("DAV files", "*.dav"), ("All files", "*.*")]
        )
        if not path:
            return
        self._load_file(path)

    def _load_file(self, path):
        self.current_path = path
        fmt = self.current_fmt.get()
        self.status_label.config(text="Loading...")
        self.update()
        try:
            self.exp_tex, self.pages = load_dav(path, fmt)
            name = os.path.basename(path)
            self.status_label.config(
                text=f"{name}  |  {len(self.pages)} pages  |  "
            )
            self._refresh_grid()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load file:\n{e}")
            self.status_label.config(text="Error loading file")

    def _reload_fmt(self):
        if self.current_path:
            self._load_file(self.current_path)

    def _refresh_grid(self):
        # clear grid
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self._thumb_refs = []

        zoom    = self.zoom.get()
        mode    = self.view_mode.get()
        col_max = 4

        self.grid_title.config(text=f"Texture Pages ({len(self.pages)})")
        items = [(f"Page {i}", img, None)
            for i, img in enumerate(self.pages)]


        for idx, (label, img, meta) in enumerate(items):
            row = idx // col_max
            col = idx % col_max

            cell = tk.Frame(self.grid_frame, bg=BG_CARD,
                            padx=3, pady=3, cursor="hand2")
            cell.grid(row=row, column=col, padx=4, pady=4, sticky="nw")

            if img:
                thumb_size = 128 * zoom
                thumb = img.copy()
                thumb.thumbnail((thumb_size, thumb_size), Image.NEAREST)
                # checkerboard background for transparency
                bg_img = self._make_checker(thumb.size)
                bg_img.paste(thumb, mask=thumb.split()[3] if thumb.mode == 'RGBA' else None)
                tk_img = ImageTk.PhotoImage(bg_img)
                self._thumb_refs.append(tk_img)
                lbl = tk.Label(cell, image=tk_img, bg=BG_CARD, cursor="hand2")
                lbl.pack()
            else:
                lbl = tk.Label(cell, text="(empty)", bg=BG_CARD, fg=FG_DIM,
                               font=FONT_MONO, width=12, height=6)
                lbl.pack()

            tk.Label(cell, text=label, bg=BG_CARD, fg=FG_DIM,
                     font=FONT_MONO).pack()

            # click to select
            capture_img  = img
            capture_meta = meta
            capture_lbl  = label
            for w in [cell, lbl]:
                w.bind("<Button-1>",
                       lambda e, i=capture_img, m=capture_meta, l=capture_lbl:
                       self._select(i, m, l))

        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _make_checker(self, size, square=8):
        """Create a checkerboard pattern image for transparency preview"""
        w, h  = size
        img   = Image.new('RGB', (w, h))
        light = (200, 200, 200)
        dark  = (140, 140, 140)
        for y in range(h):
            for x in range(w):
                c = light if ((x // square) + (y // square)) % 2 == 0 else dark
                img.putpixel((x, y), c)
        return img

    def _select(self, img, meta, label):
        self.selected_img  = img
        self.selected_info = (meta, label)

        self.detail_canvas.delete("all")

        if img:
            # draw checkerboard
            cw = self.detail_canvas.winfo_width()  or 280
            ch = self.detail_canvas.winfo_height() or 280
            checker = self._make_checker((cw, ch), 12)

            # scale image to fit detail canvas
            scale = min(cw / img.width, ch / img.height, 4)
            dw    = max(1, int(img.width  * scale))
            dh    = max(1, int(img.height * scale))
            scaled = img.resize((dw, dh), Image.NEAREST)

            checker.paste(scaled,
                          ((cw - dw) // 2, (ch - dh) // 2),
                          mask=scaled.split()[3] if scaled.mode == 'RGBA' else None)
            self._detail_img_ref = ImageTk.PhotoImage(checker)
            self.detail_canvas.create_image(0, 0, anchor="nw",
                                            image=self._detail_img_ref)

        if meta:
            info = (f"Index:  {meta['index']}\n"
                    f"X:      {meta['x']}\n"
                    f"Y:      {meta['y']}\n"
                    f"Width:  {meta['width']}\n"
                    f"Height: {meta['height']}")
        else:
            info = label

        self.detail_info.config(text=info)

    def _export_selected(self):
        if not self.selected_img:
            messagebox.showinfo("Export", "No texture selected")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            title="Export texture"
        )
        if path:
            self.selected_img.save(path)
            messagebox.showinfo("Exported", f"Saved to:\n{path}")

    def _export_pages(self):
        if not self.pages:
            messagebox.showinfo("Export", "No pages loaded")
            return
        folder = filedialog.askdirectory(title="Export pages to folder")
        if not folder:
            return
        base = os.path.splitext(os.path.basename(self.current_path))[0]
        for i, page in enumerate(self.pages):
            out = os.path.join(folder, f"{base}_page_{i:03d}.png")
            page.save(out)
        messagebox.showinfo("Exported",
                            f"Saved {len(self.pages)} pages to:\n{folder}")


# ─────────────────────────────────────────────

def main():
    app = DAVViewer()
    # if a file was passed as argument, open it directly
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        app.after(100, lambda: app._load_file(sys.argv[1]))
    app.mainloop()


if __name__ == "__main__":
    main()
