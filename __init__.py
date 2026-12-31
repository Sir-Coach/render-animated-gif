import bpy
import os
import subprocess
import sys
import tempfile
import shutil
import random

from bpy.types import Operator
from bpy.props import StringProperty, EnumProperty, IntProperty, BoolProperty

import imageio_ffmpeg

def _ffmpeg_executable():
    """Return ffmpeg, including binaries outside a macOS GUI app's PATH."""
    # Fixes Issue #1
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError:
        # Blender started from Finder or the Dock does not inherit the shell
        # PATH, so imageio-ffmpeg cannot see Homebrew or MacPorts binaries.
        if sys.platform == "darwin":
            found = shutil.which(
                "ffmpeg",
                path=os.pathsep.join((
                    "/opt/homebrew/bin",
                    "/usr/local/bin",
                    "/opt/local/bin",
                )),
            )
            if found:
                return found
        raise

class RENDER_OT_animated_gif(Operator):
    bl_idname = "render.animated_gif"
    bl_label = "Render Animated .GIF"
    bl_description = "Renders an animated .GIF image."
    bl_options = {'PRESET', 'REGISTER'}
    filename_ext = ".gif"

    check_existing: BoolProperty(default=True, options={'HIDDEN'},)
    filter_glob: StringProperty(default="*.gif", options={'HIDDEN'},)
    filepath: StringProperty(name="File Path", description="Path to save the GIF file", subtype='FILE_PATH', default="//render.gif",)

    # Frame Range
    range_mode: EnumProperty(
        name="Range",
        description="Choose which frame range to render",
        items=[
            ('TIMELINE', "Entire Timeline", "Use the scene timeline"),
            ('SCENE_MARKERS', "Markers", "Use timeline markers to define the range"),
            ('CUSTOM', "Custom", "Manually specify start/end frames"),
        ],
        default='TIMELINE',
    )

    start_marker: StringProperty(
        name="Start Marker",
        description="Timeline marker that defines the first frame",
        default="",
    )

    end_marker: StringProperty(
        name="End Marker",
        description="Timeline marker that defines the last frame",
        default="",
    )

    custom_start: IntProperty(
        name="Start",
        description="First frame of the rendering range",
        default=1,
    )

    custom_end: IntProperty(
        name="End",
        description="Final frame of the rendering range",
        default=250,
    )

    # Quality mode selector
    quality_mode: EnumProperty(
        name="Mode",
        description="Choose between Basic quality presets or Advanced manual control",
        items=[
            ('BASIC', "Basic", "Use quality presets"),
            ('ADVANCED', "Advanced", "Manually set colors and dithering"),
        ],
        default='BASIC',
    )

    # Basic mode: quality presets
    quality: EnumProperty(
        name="Quality Preset", description="GIF quality preset",
        items=[
            ('VERY_LOW', "Very Low", "Smallest file size, greatly reduced quality"),
            ('LOW', "Low", "Small file size, reduced quality"),
            ('MEDIUM', "Medium", "Balanced quality and file size"),
            ('HIGH', "High", "High quality, larger file size"),
            ('VERY_HIGH', "Very High", "Best quality, largest file size"),
        ],
        default='MEDIUM',
    )

    # Advanced mode: colors
    advanced_colors: IntProperty(
        name="Palette Size",
        description="Maximum number of colors in the GIF palette.\n1 is reserved for transparency",
        default=256, min=3, max=256,
    )

    # Advanced mode: dithering
    advanced_dither: EnumProperty(
        name="Dithering",
        description="Dithering algorithm used when mapping colors to the palette",
        items=[
            ('none', "None", "No dithering. Best for pixel art, flat colors.\nCan produce visible banding on gradients."),
            ('bayer', "Bayer", "Ordered dithering."),
            ('heckbert', "Heckbert", "Simple error diffusion (legacy)."),
            ('floyd_steinberg', "Floyd-Steinberg", "Classic error diffusion.\nGood general-purpose quality."),
            ('sierra2', "Sierra2", "Two-row error diffusion.\nGood quality for most content."),
            ('sierra2_4a', "Sierra2-4A", "Sierra2 'Lite' variant.\nExcellent balance of speed and quality for general use."),
            ('sierra3', "Sierra3", "Three-row error diffusion.\nSlowest to encode, but highest quality."),
            ('burkes', "Burkes", "Simplified error diffusion, faster than Sierra.\nDecent quality but faster speed."),
            ('atkinson', "Atkinson", "High-contrast error diffusion.\nCan create a stylized retro look."),
        ],
        default='sierra2_4a',
    )

    # Advanced mode: Bayer scale (only used when dither == 'bayer')
    advanced_bayer_scale: IntProperty(
        name="Bayer Scale",
        description="Scale of Bayer dithering pattern.\n0 = more visible pattern, 5 = less visible pattern",
        default=2, min=0, max=5,
    )

    scale: IntProperty(
        name="Resolution %", description="Renders the .GIF by a percentage of the current scene's resolution.\n(You can manually type a value bigger than 100%)",
        default=100, min=1, soft_max=100, subtype='PERCENTAGE',
    )

    fps_mode: EnumProperty(
        name="Mode",
        description="Choose which mode to set the GIF's frame rate or speed",
        items=[
            ('FPS', "GIF FPS", "Sets the GIF's frame rate independently of the scene's frame rate\n(lower values = slower, higher values = faster)"),
            ('SPEED', "Speed %", "Sets the GIF's playback speed as a percentage of the scene's frame rate"),
        ],
        default='SPEED',
    )

    fps: IntProperty(
        name="GIF FPS",
        description=("Sets the GIF's playback frame rate independently of the scene's frame rate\n(lower values = slower, higher values = faster)"),
        default=24, min=1, max=1000,
    )

    speed: IntProperty(
        name="Speed %",
        description="Sets the GIF's playback speed as a percentage of the scene's frame rate",
        default=100, min=1, max=2000,
    )

    loop: BoolProperty(name="Loop", description="When enabled, the GIF will loop", default=True,)
    loop_count: IntProperty(name="Loop Count", description="Number of times the GIF plays back (0 = infinite)", default=0, min=0, soft_max=999)

    def invoke(self, context, event):
        # Sync custom range with scene if still at factory defaults
        if self.custom_start == 1 and self.custom_end == 250:
            self.custom_start = context.scene.frame_start
            self.custom_end = context.scene.frame_end

        if bpy.data.filepath:
            base = os.path.splitext(bpy.path.basename(bpy.data.filepath))[0]
            directory = os.path.dirname(bpy.data.filepath)
        else:
            base = "untitled"
            directory = ""

        self.filepath = os.path.join(directory, base + ".gif")

        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        # Frame Range box
        range_box = layout.box()
        range_box.label(text="Frame Options:", icon='TIME')
        rcol = range_box.column()

        rcol.prop(self, "range_mode")

        if self.range_mode == 'CUSTOM':
            rcol.prop(self, "custom_start")
            rcol.prop(self, "custom_end")
        elif self.range_mode == 'SCENE_MARKERS':
            rcol.prop_search(
                self, "start_marker", context.scene, "timeline_markers",
                text="Start",
            )
            rcol.prop_search(
                self, "end_marker", context.scene, "timeline_markers",
                text="End",
            )

        # GIF Options (main)
        box = layout.box()
        box.label(text="GIF Options:", icon='RENDER_ANIMATION')
        col = box.column()

        # Resolution %
        col.prop(self, "scale")

        # Quality Mode radio buttons (Basic / Advanced)
        row = col.row(align=True)
        row.prop(self, "quality_mode", expand=True)

        if self.quality_mode == 'BASIC':
            col.prop(self, "quality")
        else:
            # Advanced mode: Dither → Bayer Scale (if Bayer) → Palette Size
            row = col.row(align=True)
            row.prop(self, "advanced_dither")
            if self.advanced_dither == 'bayer':
                row.prop(self, "advanced_bayer_scale", text="Scale")
            col.prop(self, "advanced_colors")

        # Playback Options
        playback_box = layout.box()
        playback_box.label(text="Playback Options:", icon='PLAY')
        pcol = playback_box.column()

        row = pcol.row(align=True)
        row.prop(self, "fps_mode", expand=True)

        if self.fps_mode == 'FPS':
            pcol.prop(self, "fps")
        else:
            pcol.prop(self, "speed")

        # Loop and count
        row = pcol.row(align=True)
        row.prop(self, "loop")
        if self.loop:
            row.prop(self, "loop_count", text="Count")

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager

        # Determine the frame range before changing render settings.
        # This operator never modifies scene.frame_start/end.
        if self.range_mode == 'TIMELINE':
            frame_start = scene.frame_start
            frame_end = scene.frame_end

        elif self.range_mode == 'CUSTOM':
            if self.custom_end < self.custom_start:
                self.report(
                    {'ERROR'},
                    "End frame must be greater than or equal to Start frame.",
                )
                return {'CANCELLED'}

            frame_start = self.custom_start
            frame_end = self.custom_end

        else:  # SCENE_MARKERS
            if not self.start_marker.strip():
                self.report({'ERROR'}, "Start marker is not specified.")
                return {'CANCELLED'}

            if not self.end_marker.strip():
                self.report({'ERROR'}, "End marker is not specified.")
                return {'CANCELLED'}

            start_marker = scene.timeline_markers.get(self.start_marker)
            if start_marker is None:
                self.report(
                    {'ERROR'},
                    f"Invalid marker name: '{self.start_marker}'.",
                )
                return {'CANCELLED'}

            end_marker = scene.timeline_markers.get(self.end_marker)
            if end_marker is None:
                self.report(
                    {'ERROR'},
                    f"Invalid marker name: '{self.end_marker}'.",
                )
                return {'CANCELLED'}

            frame_start = start_marker.frame
            frame_end = end_marker.frame
            if frame_end < frame_start:
                self.report(
                    {'ERROR'},
                    "End marker must be on the same frame as or after Start marker.",
                )
                return {'CANCELLED'}

        # Save original settings
        original_filepath = scene.render.filepath
        original_format = scene.render.image_settings.file_format
        original_use_overwrite = scene.render.use_overwrite
        original_use_file_extension = scene.render.use_file_extension
        original_res_percentage = scene.render.resolution_percentage
        original_color_mode = scene.render.image_settings.color_mode
        original_frame = scene.frame_current

        original_media_type = None
        if hasattr(scene.render.image_settings, "media_type"):
            original_media_type = scene.render.image_settings.media_type

        original_film_transparent = getattr(scene.render, "film_transparent", None)

        # Determine transparency flag
        use_transparency = bool(original_film_transparent) if original_film_transparent is not None else False

        temp_dir = tempfile.mkdtemp(prefix="temp_gif_render_")

        try:
            scene.render.resolution_percentage = self.scale

            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = 'IMAGE'

            scene.render.image_settings.file_format = 'PNG'
            scene.render.image_settings.color_mode = 'RGBA' if use_transparency else 'RGB'

            scene.render.use_overwrite = True
            scene.render.use_file_extension = True

            # Render every frame
            total_frames = frame_end - frame_start + 1

            wm.progress_begin(0, 100)

            progress_cap = random.uniform(84, 90)

            for frame_index, frame in enumerate(range(frame_start, frame_end + 1), start=1):
                scene.frame_set(frame)

                frame_path = os.path.join(temp_dir, f"frame_{frame:04d}.png")
                scene.render.filepath = frame_path

                result = bpy.ops.render.render(write_still=True)

                if 'FINISHED' not in result:
                    self.report({'ERROR'}, f"Failed to render frame {frame}")
                    return {'CANCELLED'}

                if not os.path.isfile(frame_path):
                    self.report({'ERROR'}, f"Frame {frame} was not written: {frame_path}")
                    return {'CANCELLED'}

                progress = (frame_index / total_frames) * progress_cap
                wm.progress_update(progress)

            # Output GIF path
            output_path = bpy.path.abspath(self.filepath)
            if not output_path.lower().endswith(".gif"):
                output_path += ".gif"

            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)

            ffmpeg_exe = _ffmpeg_executable()

            scene_fps = scene.render.fps / scene.render.fps_base

            if self.fps_mode == 'FPS':
                fps = self.fps
                speed_filter = None
            else:
                fps = scene_fps
                speed_factor = self.speed / 100
                speed_filter = f"setpts=PTS/{speed_factor}"

            if self.loop:
                loop_args = ["-loop", str(self.loop_count)]
            else:
                loop_args = ["-loop", "-1"]

            pattern = os.path.join(temp_dir, "frame_%04d.png")

            if use_transparency:
                reserve = ":reserve_transparent=1"
            else:
                reserve = ""

            # Determine quality parameters based on mode
            if self.quality_mode == 'BASIC':
                # Basic mode: use presets
                if self.quality == 'VERY_LOW':
                    max_colors = 64
                    dither = "none"
                elif self.quality == 'LOW':
                    max_colors = 128
                    dither = "none"
                elif self.quality == 'MEDIUM':
                    max_colors = 192
                    dither = "bayer:bayer_scale=5"
                elif self.quality == 'HIGH':
                    max_colors = 224
                    dither = "sierra2"
                else:  # 'VERY_HIGH'
                    max_colors = 256
                    dither = "sierra2_4a"
            else:
                # Advanced mode: use manual settings
                max_colors = self.advanced_colors
                if self.advanced_dither == 'bayer':
                    dither = f"bayer:bayer_scale={self.advanced_bayer_scale}"
                else:
                    dither = self.advanced_dither

            # Construct palettegen filter string
            palette_filter = (
                f"palettegen="
                f"stats_mode=diff:"
                f"max_colors={max_colors}"
                f"{reserve}"
            )

            wm.progress_update(progress_cap)

            palette_file = os.path.join(temp_dir, "palette.png")
            cmd_palette = [
                ffmpeg_exe, "-y",
                "-framerate", str(fps),
                "-start_number", str(frame_start),
                "-i", pattern,
                "-vf", palette_filter,
                palette_file,
            ]
            palette_result = subprocess.run(cmd_palette, capture_output=True, text=True)
            if palette_result.returncode != 0:
                self.report({'ERROR'}, f"FFmpeg palette generation failed:\n{palette_result.stderr}")
                return {'CANCELLED'}

            # Build dither option string for paletteuse
            if dither == "none":
                dither_opt = "dither=none"
            else:
                dither_opt = f"dither={dither}:diff_mode=rectangle"

            if speed_filter:
                filter_complex = f"{speed_filter},paletteuse={dither_opt}"
            else:
                filter_complex = f"paletteuse={dither_opt}"

            cmd = [
                ffmpeg_exe, "-y",
                "-framerate", str(fps),
                "-start_number", str(frame_start),
                "-i", pattern,
                "-i", palette_file,
                "-lavfi", filter_complex,
                *loop_args,
                output_path,
            ]

            result = subprocess.run(cmd, capture_output=True, text=True)

            if result.returncode != 0:
                self.report({'ERROR'}, "FFmpeg failed:\n" + result.stderr)
                return {'CANCELLED'}

            if not os.path.isfile(output_path):
                self.report({'ERROR'}, "FFmpeg reported success but GIF was not created.")
                return {'CANCELLED'}

            wm.progress_update(100)

            self.report({'INFO'}, f"GIF saved to {output_path}")
            return {'FINISHED'}

        except Exception as exc:
            self.report({'ERROR'}, f"GIF export failed: {exc}")
            return {'CANCELLED'}

        finally:
            wm.progress_end()

            scene.frame_set(original_frame)

            scene.render.filepath = original_filepath
            scene.render.use_overwrite = original_use_overwrite
            scene.render.use_file_extension = original_use_file_extension
            scene.render.resolution_percentage = original_res_percentage

            if original_media_type is not None:
                scene.render.image_settings.media_type = original_media_type

            scene.render.image_settings.file_format = original_format
            scene.render.image_settings.color_mode = original_color_mode

            if original_film_transparent is not None:
                scene.render.film_transparent = original_film_transparent

            shutil.rmtree(temp_dir, ignore_errors=True)


def menu_func(self, context):
    self.layout.operator(RENDER_OT_animated_gif.bl_idname, icon='PLAY',)


def register():
    bpy.utils.register_class(RENDER_OT_animated_gif)
    bpy.types.TOPBAR_MT_render.append(menu_func)


def unregister():
    bpy.types.TOPBAR_MT_render.remove(menu_func)
    bpy.utils.unregister_class(RENDER_OT_animated_gif)


if __name__ == "__main__":
    register()