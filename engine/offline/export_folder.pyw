"""Desktop launcher for the optional batch compiler."""
import contextlib
import datetime
from pathlib import Path
import queue
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser
from compile_loops import build, sources, PROFILES

events=queue.Queue()


class Progress:
    def write(self,line):
        if line.strip():
            events.put(('line',line.strip()))
    def flush(self):
        pass


def worker(folder,destination,profiles):
    try:
        with contextlib.redirect_stdout(Progress()):
            build(folder,destination,profiles)
        events.put(('done',destination))
    except Exception as exc:
        events.put(('error',str(exc)))


def launch():
    for tool in ('ffmpeg','ffprobe'):
        if not shutil.which(tool):
            messagebox.showerror('Missing tool',tool+' must be on your PATH. See START_HERE.txt.')
            return
    path=filedialog.askdirectory(title='Choose a folder of complete MP4 cycles')
    if not path:
        return
    folder=Path(path)
    try:
        items=sources(folder)
    except Exception as exc:
        messagebox.showerror('Check input folder',str(exc))
        return
    target=filedialog.askdirectory(title='Choose where to create the new export folder')
    if not target:
        return
    destination=Path(target)/datetime.datetime.now().strftime('HGPT_%Y%m%d_%H%M%S')
    profiles=list(PROFILES) if quality.get()=='both' else [quality.get()]
    status.set(f'Building {len(items)} clips in {len(profiles)} sizes. Keep this window open.')
    start.configure(state='disabled')
    thread=threading.Thread(target=worker,args=(folder,destination,profiles))
    thread.start()
    window.after(100,poll)


def poll():
    while not events.empty():
        kind,value=events.get()
        if kind=='line':
            status.set('Encoded '+value)
            continue
        start.configure(state='normal')
        if kind=='done':
            status.set('Saved to '+str(value))
            webbrowser.open((value/'LoopStudio.html').as_uri())
        else:
            status.set('Export stopped. Your source files are unchanged.')
            messagebox.showerror('Check renders and FFmpeg',value)
        return
    window.after(100,poll)


if __name__=='__main__':
    window=tk.Tk()
    window.title('Home Gym PT  /  Offline exporter')
    frame=ttk.Frame(window,padding=24)
    frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Export exercise loops',font=('Segoe UI',18,'bold')).pack(anchor='w')
    ttk.Label(frame,text='Use one complete, silent or sound-on 30 fps MP4 cycle per file. Audio is removed.').pack(anchor='w',pady=12)
    quality=tk.StringVar(value='compact')
    for value,label in [('compact','Compact  •  432 × 720'),('detail','Detail  •  600 × 1000'),('both','Both sizes')]:
        ttk.Radiobutton(frame,text=label,variable=quality,value=value).pack(anchor='w',pady=4)
    start=ttk.Button(frame,text='Choose renders and export folder',command=launch)
    start.pack(fill='x',pady=16)
    status=tk.StringVar(value='Each run creates a new folder.')
    ttk.Label(frame,textvariable=status,wraplength=480).pack(anchor='w')
    window.mainloop()
