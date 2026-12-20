"""Non-destructive project settings and FFmpeg rendering."""
import json
from pathlib import Path
import subprocess
import tempfile

from gi.repository import Gtk

from client import button
import photos


TRANSITIONS = {"Cut": None, "Dissolve": "fade", "Wipe": "wipeleft",
               "Slide": "slideleft", "Fade through black": "fadeblack"}
SIZES = {"Standard": "640x480", "Wide": "960x540", "HD": "1280x720", "Full HD": "1920x1080"}
DEFAULTS = dict(title="", transition="Cut", seconds=.5, music="", volume=.35, size="Wide",
                narration="", narration_start=0, narration_level=1)


EFFECTS = {
    "Original": "null",
    "Black and white": "hue=s=0",
    "Sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
    "Soft focus": "gblur=sigma=2",
    "Mirror": "hflip",
    "Ripple": "geq=lum='lum(X+W*0.015*sin(Y/H*32+T*6),Y)':"
              "cb='cb(X+W*0.015*sin(Y/H*32+T*6),Y)':cr='cr(X+W*0.015*sin(Y/H*32+T*6),Y)'",
}
CLIP = dict(effect="Original", speed=1, level=1, caption="", insert="", offset=0, transition="Project")


def clip_settings(values):
    config = {**CLIP, **values}
    if config["effect"] not in EFFECTS or config["transition"] not in ("Project", *TRANSITIONS):
        raise ValueError("Unknown clip effect or transition.")
    for key, low, high in [("speed", .5, 2), ("level", 0, 2), ("offset", 0, 86400)]:
        value = config[key]
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError("Invalid clip " + key)
    if not all(isinstance(config[k], str) for k in ("caption", "insert")):
        raise ValueError("Invalid caption or inserted video.")
    return config


def edit_clip(window, clip):
    config = clip_settings(clip[3] if len(clip) > 3 else {})
    dialog = Gtk.Dialog(title="Clip Settings — " + Path(clip[0]).name, transient_for=window)
    grid = Gtk.Grid(column_spacing=12, row_spacing=10, border_width=14)
    dialog.get_content_area().add(grid)
    getters = {}

    def field(key, title, widget, getter):
        row = len(getters)
        getters[key] = getter
        grid.attach(Gtk.Label(label=title, xalign=1), 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

    for key, title, choices in [("effect", "Picture effect", EFFECTS),
                                ("transition", "Transition into clip", ["Project", *TRANSITIONS])]:
        combo = Gtk.ComboBoxText()
        for choice in choices:
            combo.append(choice, choice)
        combo.set_active_id(config[key])
        field(key, title, combo, combo.get_active_id)
    for key, title, minimum, maximum in [("speed", "Playback speed", .5, 2),
                                          ("level", "Original sound level", 0, 2),
                                          ("offset", "Insert at second", 0, 86400)]:
        spin = Gtk.SpinButton.new_with_range(minimum, maximum, .05)
        spin.set_value(config[key])
        field(key, title, spin, spin.get_value)
    caption = Gtk.Entry(text=config["caption"], width_chars=32)
    field("caption", "Caption", caption, caption.get_text)
    insert = Gtk.Entry(text=config["insert"], editable=False, placeholder_text="Keep original picture")
    field("insert", "Video insert", insert, insert.get_text)

    def choose():
        file = Gtk.FileChooserDialog(title="Insert Picture over Original Sound", transient_for=dialog)
        file.add_button("Cancel", Gtk.ResponseType.CANCEL)
        file.add_button("Choose", Gtk.ResponseType.OK)
        if file.run() == Gtk.ResponseType.OK:
            insert.set_text(file.get_filename())
        file.destroy()

    row = Gtk.Box(spacing=6)
    row.add(button("Choose Video…", choose))
    row.add(button("Clear", lambda: insert.set_text("")))
    grid.attach(row, 1, len(getters), 1, 1)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Apply", Gtk.ResponseType.OK)
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        clip[3:] = [{key: get() for key, get in getters.items()}]
        window.status.set_text("Choose Render Preview to see clip effects and inserts.")
    dialog.destroy()


def settings(values):
    result = {**DEFAULTS, **values}
    if result["transition"] not in TRANSITIONS or result["size"] not in SIZES:
        raise ValueError("Unknown movie effect or picture size.")
    if not 0 < result["seconds"] <= 5 or not 0 <= result["volume"] <= 1:
        raise ValueError("Invalid effect duration or audio level.")
    if not 0 <= result["narration_start"] <= 86400 or not 0 <= result["narration_level"] <= 2:
        raise ValueError("Invalid voiceover time or level.")
    for key in ("title", "music", "narration"):
        if not isinstance(result[key], str):
            raise ValueError("Missing movie title or soundtrack name.")
    return result


def edit(window):
    dialog = Gtk.Dialog(title="Project Settings", transient_for=window)
    grid = Gtk.Grid(column_spacing=14, row_spacing=10, border_width=14)
    dialog.get_content_area().add(grid)
    controls = {}
    def field(name, label, widget):
        row = len(controls)
        grid.attach(Gtk.Label(label=label, xalign=1), 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
        controls[name] = widget

    options = window.options
    field("title", "Opening title", Gtk.Entry(text=options["title"], width_chars=36))
    for name, label, choices in [("size", "Picture", SIZES), ("transition", "Between clips", TRANSITIONS)]:
        combo = Gtk.ComboBoxText()
        for choice in choices:
            combo.append(choice, choice + ("   " + choices[choice] if name == "size" else ""))
        combo.set_active_id(options[name])
        field(name, label, combo)
    for name, label, minimum, maximum in [("seconds", "Transition (seconds)", .05, 5),
                                           ("volume", "Music level", 0, 1)]:
        spin = Gtk.SpinButton.new_with_range(minimum, maximum, .05)
        spin.set_value(options[name])
        field(name, label, spin)
    track = Gtk.Entry(text=options["music"], editable=False, placeholder_text="Original sound only")
    field("music", "Soundtrack", track)

    def choose():
        file = Gtk.FileChooserDialog(title="Choose Music", transient_for=dialog)
        file.add_button("Cancel", Gtk.ResponseType.CANCEL)
        file.add_button("Choose", Gtk.ResponseType.OK)
        if file.run() == Gtk.ResponseType.OK:
            track.set_text(file.get_filename())
        file.destroy()

    row = Gtk.Box(spacing=6)
    row.add(button("Choose Music…", choose))
    row.add(button("Clear", lambda: track.set_text("")))
    grid.attach(row, 1, len(controls), 1, 1)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Apply", Gtk.ResponseType.OK)
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        window.options.update(title=controls["title"].get_text(), music=track.get_text(),
                              size=controls["size"].get_active_id(),
                              transition=controls["transition"].get_active_id(),
                              seconds=controls["seconds"].get_value(),
                              volume=controls["volume"].get_value())
        window.status.set_text("Choose Render Preview to see the finished sequence.")
    dialog.destroy()


def voiceover(window):
    dialog = Gtk.Dialog(title="Voiceover", transient_for=window)
    box = dialog.get_content_area()
    box.set_border_width(14)
    box.set_spacing(8)
    options = window.options
    path = Gtk.Entry(text=options["narration"], editable=False, width_chars=44,
                     placeholder_text="No voiceover")
    box.add(path)
    start = Gtk.SpinButton.new_with_range(0, 86400, .1)
    start.set_value(options["narration_start"])
    level = Gtk.SpinButton.new_with_range(0, 2, .05)
    level.set_value(options["narration_level"])
    for title, spin in [("Start in movie (seconds)", start), ("Voice level", level)]:
        row = Gtk.Box(spacing=12)
        row.add(Gtk.Label(label=title))
        row.pack_end(spin, False, False, 0)
        box.add(row)

    def choose():
        file = Gtk.FileChooserDialog(title="Choose Voiceover", transient_for=dialog)
        file.add_button("Cancel", Gtk.ResponseType.CANCEL)
        file.add_button("Choose", Gtk.ResponseType.OK)
        if file.run() == Gtk.ResponseType.OK:
            path.set_text(file.get_filename())
        file.destroy()

    def record():
        from alerts import error
        from gi.repository import GLib
        try:
            output = record_voice(dialog, window.gst, window.library.parent)
            if output:
                path.set_text(str(output))
        except (GLib.Error, ValueError, OSError) as exc:
            error(dialog, exc)

    row = Gtk.Box(spacing=6)
    row.add(button("Choose Audio…", choose))
    row.add(button("Record Microphone…", record))
    row.add(button("Clear", lambda: path.set_text("")))
    box.add(row)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Apply", Gtk.ResponseType.OK)
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        options.update(narration=path.get_text(), narration_start=start.get_value(),
                       narration_level=level.get_value())
    dialog.destroy()


def record_voice(parent, gst, folder, source="autoaudiosrc"):
    return record(parent, gst, folder, "Voiceover", ".wav",
                  "Record using the default microphone?",
                  source + " ! audioconvert ! audioresample ! wavenc")


def record(parent, gst, folder, title, suffix, question, source):
    dialog = Gtk.Dialog(title="Record " + title, transient_for=parent)
    dialog.get_content_area().add(Gtk.Label(label=question, margin=16))
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Record", Gtk.ResponseType.OK)
    dialog.show_all()
    response = dialog.run()
    dialog.destroy()
    if response != Gtk.ResponseType.OK:
        return
    pipe = gst.parse_launch(source + " ! filesink name=output")
    with tempfile.TemporaryDirectory(dir=folder) as directory:
        file = Path(directory) / ("recording" + suffix)
        pipe.get_by_name("output").set_property("location", str(file))
        bus = pipe.get_bus()
        dialog = Gtk.Dialog(title="Recording", transient_for=parent)
        dialog.get_content_area().add(Gtk.Label(label=f"Recording {title}…", margin=18))
        dialog.add_button("Discard", Gtk.ResponseType.CANCEL)
        dialog.add_button("Stop and Save", Gtk.ResponseType.OK)
        bus.add_signal_watch()
        failures = []

        def failed(bus, message):
            failures.append(message.parse_error()[0].message)
            dialog.response(Gtk.ResponseType.CANCEL)

        bus.connect("message::error", failed)
        bus.connect("message::eos", lambda *_: dialog.response(Gtk.ResponseType.APPLY))
        try:
            pipe.set_state(gst.State.PLAYING)
            dialog.show_all()
            response = dialog.run()
            bus.remove_signal_watch()
            if failures:
                raise ValueError(failures[0])
            if response == Gtk.ResponseType.OK:
                pipe.send_event(gst.Event.new_eos())
                result = bus.timed_pop_filtered(3 * gst.SECOND, gst.MessageType.EOS | gst.MessageType.ERROR)
                if not result or result.type != gst.MessageType.EOS:
                    raise ValueError("Could not finish the recording.")
            elif response != Gtk.ResponseType.APPLY:
                return
        finally:
            pipe.set_state(gst.State.NULL)
            dialog.destroy()
        if not file.stat().st_size:
            raise ValueError("The device returned no data.")
        with tempfile.NamedTemporaryFile(dir=folder, prefix=title + " ", suffix=suffix, delete=False) as target:
            file.replace(target.name)
            return Path(target.name)


def probe(path):
    info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                    "format=duration:stream=codec_type", "-of", "json", path])
    return json.loads(info)


def ffmpeg(work, *args):
    command = ["ffmpeg", "-nostdin", "-loglevel", "error", "-filter_complex_threads", "2", *args]
    result = subprocess.run(command, cwd=work, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr[-1500:] or "Movie rendering failed.")


def prepare_clip(work, clip, index, size):
    name, start, end = clip[:3]
    config = clip_settings(clip[3] if len(clip) > 3 else {})
    path = Path(name).absolute()
    streams = probe(path)["streams"]
    audio = any(stream["codec_type"] == "audio" for stream in streams)
    if not any(stream["codec_type"] == "video" for stream in streams):
        raise ValueError(f"{path.name} has no picture track. Choose music under Project Settings.")
    if path.suffix.casefold() in photos.SUFFIXES and path.suffix.casefold() != ".gif":
        inputs = ["-loop", "1", "-framerate", "30", "-i", path]
        if not end:
            end = start + 5
    else:
        inputs = ["-ss", str(start), "-i", path]
    if not audio:
        inputs.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    frame = size.replace("x", ":")
    filters = f"scale={frame}:force_original_aspect_ratio=decrease,pad={frame}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30"
    speed = config["speed"]
    trim = f"trim=duration={end-start}," if end else ""
    graph = [f"[0:v]{trim}setpts=(PTS-STARTPTS)/{speed},{filters},{EFFECTS[config['effect']]}[base]"]
    picture = "base"
    if config["insert"]:
        inputs.extend(["-i", Path(config["insert"]).absolute()])
        source = 1 if audio else 2
        graph.append(f"[{source}:v]{filters},setpts=PTS-STARTPTS+{config['offset']}/TB[insert]")
        graph.append("[base][insert]overlay=eof_action=pass:repeatlast=0[composite]")
        picture = "composite"
    if config["caption"]:
        file = work / f"caption{index}.txt"
        file.write_text(config["caption"])
        graph.append(f"[{picture}]drawtext=textfile={file.name}:expansion=none:fontcolor=white:"
                     "fontsize=h/18:x=(w-tw)/2:y=h-th-h/10:box=1:boxcolor=black@0.6:boxborderw=6[caption]")
        picture = "caption"
    part = work / f"{index}.mp4"
    ffmpeg(work, *inputs, "-filter_complex", ";".join(graph), "-map", f"[{picture}]",
           "-map", "0:a:0" if audio else "1:a:0", "-pix_fmt", "yuv420p", "-c:v", "libx264",
           "-c:a", "aac", "-ar", "44100", "-ac", "2",
           "-af", f"atempo={speed},volume={config['level']},apad", "-shortest", part)
    return part


def render(work, parts, config, transitions):
    inputs = []
    filters = []
    durations = []
    for i, part in enumerate(parts):
        inputs.extend(["-i", part])
        durations.append(float(probe(part)["format"]["duration"]))
        filters.extend([f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[v{i}]",
                        f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]"])
    video, audio = "v0", "a0"
    elapsed = durations[0]
    for i in range(1, len(parts)):
        effect = TRANSITIONS[transitions[i]]
        overlap = min(config["seconds"], durations[i-1] / 2, durations[i] / 2) if effect else 0
        if overlap:
            offset = elapsed - overlap
            filters.append(f"[{video}][v{i}]xfade=transition={effect}:duration={overlap}:offset={offset}[pic{i}]")
            filters.append(f"[{audio}][a{i}]acrossfade=d={overlap}[snd{i}]")
        else:
            filters.append(f"[{video}][{audio}][v{i}][a{i}]concat=n=2:v=1:a=1[pic{i}][snd{i}]")
        elapsed += durations[i] - overlap
        video, audio = f"pic{i}", f"snd{i}"
    if config["title"]:
        (work / "title.txt").write_text(config["title"])
        filters.append(f"[{video}]drawtext=textfile=title.txt:expansion=none:fontcolor=white:"
                       "fontsize=h/14:x=(w-tw)/2:y=(h-th)/2:box=1:boxcolor=black@0.6:"
                       "boxborderw=12:enable='lt(t,3)'[titled]")
        video = "titled"
    if config["music"]:
        inputs.extend(["-i", Path(config["music"]).absolute()])
        filters.append(f"[{len(parts)}:a]volume={config['volume']}[music]")
        filters.append(f"[{audio}][music]amix=inputs=2:duration=first:normalize=0[mixed]")
        audio = "mixed"
    if config["narration"]:
        index = len(parts) + int(bool(config["music"]))
        inputs.extend(["-i", Path(config["narration"]).absolute()])
        delay = round(config["narration_start"] * 1000)
        filters.append(f"[{index}:a]volume={config['narration_level']},adelay={delay}:all=1[voice]")
        filters.append(f"[{audio}][voice]amix=inputs=2:duration=first:normalize=0[narrated]")
        audio = "narrated"
    ffmpeg(work, *inputs, "-filter_complex", ";".join(filters), "-map", f"[{video}]",
           "-map", f"[{audio}]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-movflags", "+faststart", "rendered.mp4")


def export_movie(clips, output, options=None, format_name="MP4"):
    if format_name not in ("MP4", "QuickTime", "PAL DV", "NTSC DV"):
        raise ValueError("Choose an export format.")
    config = settings(options or {})
    output = Path(output).absolute()
    if not clips:
        raise ValueError("Import a clip first.")
    sources = [Path(clip[0]).resolve() for clip in clips]
    transitions = []
    for clip in clips:
        local = clip_settings(clip[3] if len(clip) > 3 else {})
        if local["insert"]:
            sources.append(Path(local["insert"]).resolve())
        transition = local["transition"]
        transitions.append(config["transition"] if transition == "Project" else transition)
    if config["music"]:
        sources.append(Path(config["music"]).resolve())
    if config["narration"]:
        sources.append(Path(config["narration"]).resolve())
    if output.resolve() in sources:
        raise ValueError("Choose a different file from the source clips and music.")
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        work = Path(directory)
        parts = [prepare_clip(work, clip, i, SIZES[config["size"]]) for i, clip in enumerate(clips)]
        if config["title"] or config["music"] or config["narration"] or any(t != "Cut" for t in transitions[1:]):
            render(work, parts, config, transitions)
        else:
            (work / "clips.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
            ffmpeg(work, "-f", "concat", "-i", "clips.txt", "-c", "copy", "rendered.mp4")
        final = work / "rendered.mp4"
        if format_name == "QuickTime":
            ffmpeg(work, "-i", final, "-c", "copy", "-movflags", "+faststart", "movie.mov")
            final = work / "movie.mov"
        elif format_name.endswith(" DV"):
            target = "pal-dv" if format_name == "PAL DV" else "ntsc-dv"
            frame = "720:576" if target == "pal-dv" else "720:480"
            ffmpeg(work, "-i", final, "-target", target, "-vf", f"scale={frame}",
                   "-af", "apad=pad_dur=0.2", "-aspect", "4:3" if config["size"] == "Standard" else "16:9", "movie.dv")
            final = work / "movie.dv"
        final.replace(output)
    return output
